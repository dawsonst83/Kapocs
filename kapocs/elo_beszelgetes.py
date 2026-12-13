"""Kódos, kétirányú beszélgetés. Az üzenetek csak a munkamenet memóriájában élnek."""
from dataclasses import dataclass
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile
import time
import uuid

from PyQt6 import sip
from PyQt6.QtCore import QProcess, QSize, Qt, QTimer
from PyQt6.QtGui import QImageReader, QPixmap
from PyQt6.QtWidgets import (QApplication, QBoxLayout, QFileDialog, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from .elemek import card_frame
from .elo_beszelgetes_worker import MAX_RECORD, MAX_TEXT

READ_MINUTES_KEY = "chat/read_minutes"
CODE = re.compile(r"[0-9]{1,10}(?:-[a-z]+){2,8}", re.ASCII)
MESSAGE_ID = re.compile(r"[0-9a-f]{32}", re.ASCII)


def read_minutes(value=5):
    try:
        return max(5, min(60, int(value)))
    except (TypeError, ValueError, OverflowError):
        return 5


@dataclass
class ChatMessage:
    widget: QWidget
    status: QLabel
    sent: bool
    minutes: int
    expires: float = 0
    transfer: object = None
    temporary: str = ""


class LiveChat(QFrame):
    def __init__(self, ctrl, transfer_class, wormhole_path):
        super().__init__()
        card_frame(self)
        self.setMaximumWidth(820)
        self.setFixedHeight(380)
        self.ctrl, self.transfer_class, self.wormhole_path = ctrl, transfer_class, wormhole_path
        self.messages = {}
        self.finishing_transfers = {}
        self.partial = b""
        self.ready = False
        self.attachment = None
        self.proc = QProcess(self)
        self.proc.readyReadStandardOutput.connect(self._receive)
        self.proc.readyReadStandardError.connect(self.proc.readAllStandardError)
        self.proc.finished.connect(self._finished)
        self.proc.errorOccurred.connect(self._process_error)

        layout = QVBoxLayout(self)
        header = QHBoxLayout()
        header.addWidget(QLabel("<b>Élő beszélgetés</b>"))
        self.connection = QLabel("Nincs kapcsolat")
        self.connection.setWordWrap(True)
        self.connection.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        header.addWidget(self.connection, 1)
        self.end_button = QPushButton("Beszélgetés lezárása")
        self.end_button.clicked.connect(self.stop)
        header.addWidget(self.end_button)
        layout.addLayout(header)

        self.pair_controls = QWidget()
        pair = QHBoxLayout(self.pair_controls)
        pair.setContentsMargins(0, 0, 0, 0)
        self.code = QLineEdit()
        self.code.setPlaceholderText("Beszélgetési kód")
        self.code.setMaxLength(100)
        self.code.returnPressed.connect(self._join)
        pair.addWidget(self.code, 1)
        self.make_code = QPushButton("Új kód")
        self.make_code.clicked.connect(lambda: self._start(""))
        pair.addWidget(self.make_code)
        self.copy_code = QPushButton("Kód másolása")
        self.copy_code.clicked.connect(lambda: QApplication.clipboard().setText(self.code.text()))
        pair.addWidget(self.copy_code)
        self.join = QPushButton("Csatlakozás")
        self.join.clicked.connect(self._join)
        pair.addWidget(self.join)
        layout.addWidget(self.pair_controls)

        self.composer = QWidget()
        self.compose = compose = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.composer)
        compose.setContentsMargins(0, 0, 0, 0)
        self.text = QPlainTextEdit()
        self.text.setPlaceholderText("Üzenet írása…")
        self.text.setFixedHeight(59)
        self.text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        compose.addWidget(self.text, 1)
        actions = QHBoxLayout()
        attach = QPushButton("Fájl csatolása")
        attach.clicked.connect(self._pick_file)
        actions.addWidget(attach)
        clip = QPushButton("Vágólap csatolása")
        clip.clicked.connect(self._paste)
        actions.addWidget(clip)
        self.send = QPushButton("Küldés")
        self.send.clicked.connect(self._send)
        actions.addWidget(self.send)
        compose.addLayout(actions)
        layout.addWidget(self.composer)

        self.attachment_row = QWidget()
        attach_row = QHBoxLayout(self.attachment_row)
        attach_row.setContentsMargins(0, 0, 0, 0)
        self.attachment_label = QLabel()
        self.attachment_label.setTextFormat(Qt.TextFormat.PlainText)
        self.attachment_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        attach_row.addWidget(self.attachment_label, 1)
        remove = QPushButton("Csatolmány levétele")
        remove.clicked.connect(self._clear_attachment)
        attach_row.addWidget(remove)
        layout.addWidget(self.attachment_row)
        self.attachment_row.hide()

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        body = QWidget()
        self.log = QVBoxLayout(body)
        self.log.addStretch(1)
        self.scroll.setWidget(body)
        layout.addWidget(self.scroll, 1)
        self.timer = QTimer(self, interval=500)
        self.timer.timeout.connect(self._tick)
        self._controls()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        direction = QBoxLayout.Direction.LeftToRight if event.size().width() >= 635 else QBoxLayout.Direction.TopToBottom
        self.compose.setDirection(direction)

    def _controls(self):
        running = self.proc.state() != QProcess.ProcessState.NotRunning
        available = importlib.util.find_spec("wormhole") is not None
        self.pair_controls.setVisible(not self.ready)
        self.make_code.setEnabled(available and not running)
        self.join.setEnabled(available and not running)
        self.code.setReadOnly(running)
        self.copy_code.setEnabled(running and bool(self.code.text()))
        self.end_button.setEnabled(running)
        self.composer.setEnabled(self.ready)
        if not available:
            self.connection.setText("Az élő beszélgetéshez szükséges a magic-wormhole csomag.")

    def _join(self):
        code = self.code.text().strip().lower()
        if not CODE.fullmatch(code):
            self.connection.setText("Írd be a másik féltől kapott beszélgetési kódot.")
            return
        self._start(code)

    def _start(self, code):
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            return
        self.partial = b""
        self.connection.setText("Kapcsolódás…" if code else "Kód kérése…")
        self.code.setText(code)
        self.proc.start(sys.executable, [str(Path(__file__).with_name("elo_beszelgetes_worker.py"))])
        self.proc.write(json.dumps({"code": code}).encode() + b"\n")
        self._controls()

    def _receive(self):
        self.partial += bytes(self.proc.readAllStandardOutput())
        lines = self.partial.split(b"\n")
        self.partial = lines.pop()
        if len(self.partial) > MAX_RECORD * 6:
            self.stop()
            return
        for line in lines:
            try:
                event = json.loads(line)
            except ValueError:
                continue
            if event.get("event") == "code":
                self.code.setText(event["code"])
                self.connection.setText("Add át a kódot a másik félnek.")
                self._controls()
            elif event.get("event") == "connected":
                self.ready = True
                self.code.clear()
                self.connection.setText("● Csatlakoztatva")
                self._controls()
                self.timer.start()
            elif event.get("event") == "packet" and self.ready:
                self._packet(event["packet"])

    def _write(self, packet):
        if not self.ready:
            return False
        data = (json.dumps(packet, ensure_ascii=False) + "\n").encode()
        return len(data) <= MAX_RECORD and self.proc.write(data) == len(data)

    def _minutes(self):
        return read_minutes(self.ctrl.settings.value(READ_MINUTES_KEY, 5))

    def _send(self):
        text = self.text.toPlainText().strip()
        if len(text) > MAX_TEXT:
            self.connection.setText(f"Egy üzenet legfeljebb {MAX_TEXT} karakter lehet.")
            return
        if not self.ready:
            return
        if len(self.messages) >= 500:
            self.connection.setText("A beszélgetés megtelt. Várd meg, amíg üzenetek tűnnek el.")
            return
        if text:
            identifier = uuid.uuid4().hex
            minutes = self._minutes()
            if self._write(dict(type="text", id=identifier, text=text, minutes=minutes)):
                self._add(identifier, text, True, minutes)
                self.text.clear()
        if self.attachment:
            self._send_file()

    def _packet(self, packet):
        identifier = packet.get("id")
        if not isinstance(identifier, str) or not MESSAGE_ID.fullmatch(identifier):
            return
        kind = packet.get("type")
        if kind == "close":
            self.stop(notify=False)
            return
        if kind == "read":
            message = self.messages.get(identifier)
            if message and message.sent and not message.expires:
                message.expires = time.monotonic() + 60 * min(message.minutes, read_minutes(packet.get("minutes")))
                message.status.setText("Olvasva")
                message.status.setStyleSheet("color: #16804b")
            return
        if identifier in self.messages or len(self.messages) >= 500:
            return
        minutes = min(self._minutes(), read_minutes(packet.get("minutes")))
        if kind == "text":
            text = packet.get("text")
            if isinstance(text, str) and 0 < len(text) <= MAX_TEXT:
                self._add(identifier, text, False, minutes)
        elif kind == "file":
            name, code = packet.get("name"), packet.get("code")
            if isinstance(name, str) and 0 < len(name) <= 255 and isinstance(code, str) and CODE.fullmatch(code):
                message, content = self._add(identifier, name, False, minutes)
                download = QPushButton("Letöltés")
                download.clicked.connect(lambda: self._download(message, content, download, code))
                content.addWidget(download)

    def _add(self, identifier, text, sent, minutes):
        bubble = QFrame()
        card_frame(bubble)
        content = QVBoxLayout(bubble)
        row = QHBoxLayout()
        label = QLabel(text)
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(label, 1)
        status = QLabel("Olvasatlan" if sent else "")
        if sent:
            status.setStyleSheet("color: #bd3232")
            row.addWidget(status)
        content.addLayout(row)
        line = QWidget()
        align = QHBoxLayout(line)
        align.setContentsMargins(0, 0, 0, 0)
        if sent:
            align.addStretch(1)
        align.addWidget(bubble, 4)
        if not sent:
            align.addStretch(1)
        scrollbar = self.scroll.verticalScrollBar()
        follow_tail = sent or scrollbar.value() >= scrollbar.maximum() - 4
        self.log.insertWidget(self.log.count() - 1, line)
        message = ChatMessage(line, status, sent, minutes)
        self.messages[identifier] = message
        if follow_tail:
            QTimer.singleShot(0, self._scroll_to_end)
        return message, content

    def _scroll_to_end(self):
        scrollbar = self.scroll.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    def _tick(self):
        now = time.monotonic()
        can_read = self.isVisible() and self.window().isActiveWindow() and not getattr(self.ctrl, "locked", False)
        viewport = self.scroll.viewport()
        for identifier, message in list(self.messages.items()):
            if message.expires and message.expires <= now:
                self._remove(identifier, preserve_transfer=True)
            elif not message.sent and not message.expires and can_read:
                bounds = message.widget.rect()
                bounds.moveTopLeft(message.widget.mapTo(viewport, bounds.topLeft()))
                if viewport.rect().intersects(bounds) and self._write(
                        dict(type="read", id=identifier, minutes=message.minutes)):
                    message.expires = now + 60 * message.minutes

    def _pick_file(self):
        path, _ = QFileDialog.getOpenFileName(self, "Fájl csatolása")
        if path:
            self._set_attachment(path, "")

    def _paste(self):
        clipboard = QApplication.clipboard()
        if clipboard.mimeData().hasImage():
            image = clipboard.image()
            if image.isNull():
                return
            with tempfile.NamedTemporaryFile(prefix="kapocs-chat-", suffix=".png", delete=False) as file:
                path = file.name
            if image.save(path, "PNG"):
                self._set_attachment(path, path)
            else:
                Path(path).unlink(missing_ok=True)
        elif clipboard.text():
            self.text.insertPlainText(clipboard.text()[:MAX_TEXT])

    def _set_attachment(self, path, temporary):
        self._clear_attachment()
        self.attachment = (path, temporary)
        self.attachment_label.setText("Vágólap.png" if temporary else os.path.basename(path))
        self.attachment_row.show()

    def _clear_attachment(self):
        if self.attachment and self.attachment[1]:
            Path(self.attachment[1]).unlink(missing_ok=True)
        self.attachment = None
        self.attachment_label.clear()
        self.attachment_row.hide()

    def _send_file(self):
        exe = self.wormhole_path()
        if not exe:
            self.connection.setText("A fájlküldéshez szükséges a magic-wormhole parancs.")
            return
        path, temporary = self.attachment
        if not os.path.isfile(path):
            self.connection.setText("A csatolt fájl már nem található.")
            self._clear_attachment()
            return
        name = "Vágólap.png" if temporary else os.path.basename(path)[:255]
        identifier = uuid.uuid4().hex
        minutes = self._minutes()
        message, content = self._add(identifier, name, True, minutes)
        self.attachment = None
        self._clear_attachment()
        message.temporary = temporary
        transfer = self.transfer_class(self.ctrl, exe, "send", path=path, chat=True)
        message.transfer = transfer
        content.addWidget(transfer)
        transfer.code_ready.connect(lambda code: self._write(
            dict(type="file", id=identifier, name=name, code=code, minutes=minutes)))
        transfer.start()

    def _download(self, message, content, button, code):
        exe = self.wormhole_path()
        if not exe or message.transfer:
            return
        button.setEnabled(False)
        transfer = self.transfer_class(self.ctrl, exe, "receive", code=code, chat=True)
        message.transfer = transfer
        content.addWidget(transfer)
        transfer.files_received.connect(lambda paths: self._show_image(content, paths))
        transfer.start()

    def _show_image(self, content, paths):
        if not paths or Path(paths[0]).suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
            return
        reader = QImageReader(paths[0])
        reader.setAutoDetectImageFormat(False)
        reader.setFormat({".png": b"png", ".webp": b"webp"}.get(Path(paths[0]).suffix.lower(), b"jpeg"))
        size = reader.size()
        if not size.isValid() or size.width() * size.height() > 25_000_000:
            return
        size.scale(QSize(275, 160), Qt.AspectRatioMode.KeepAspectRatio)
        reader.setScaledSize(size)
        pixmap = QPixmap.fromImage(reader.read())
        if not pixmap.isNull():
            label = QLabel()
            label.setPixmap(pixmap)
            content.addWidget(label)

    def _finish_detached_transfer(self, transfer):
        temporary = self.finishing_transfers.pop(transfer, "")
        if temporary:
            Path(temporary).unlink(missing_ok=True)
        transfer.deleteLater()

    def _remove(self, identifier, *, preserve_transfer=False):
        message = self.messages.pop(identifier)
        transfer = message.transfer
        if transfer is not None and not sip.isdeleted(transfer):
            if preserve_transfer and transfer.transferring and transfer.running():
                transfer.hide()
                transfer.setParent(self)
                self.finishing_transfers[transfer] = message.temporary
                message.temporary = ""
                transfer.proc.finished.connect(lambda: self._finish_detached_transfer(transfer))
            else:
                transfer.abort()
        if message.temporary:
            Path(message.temporary).unlink(missing_ok=True)
        self.log.removeWidget(message.widget)
        message.widget.hide()
        message.widget.deleteLater()

    def _reset(self, status):
        self.ready = False
        self.timer.stop()
        self.connection.setText(status)
        self.code.clear()
        self.text.clear()
        self._clear_attachment()
        for identifier in list(self.messages):
            self._remove(identifier)
        for transfer in list(self.finishing_transfers):
            transfer.abort()
            if transfer in self.finishing_transfers:
                self._finish_detached_transfer(transfer)
        self.partial = b""
        self._controls()

    def _finished(self, *_):
        self._reset("A beszélgetés lezárult.")

    def _process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._reset("Nem sikerült elindítani a beszélgetést.")

    def stop(self, *, notify=True):
        graceful = notify and self._write(dict(type="close", id=uuid.uuid4().hex))
        self._reset("A beszélgetés lezárult.")
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            if graceful:
                self.proc.closeWriteChannel()
                if self.proc.waitForFinished(550):
                    return
            self.proc.kill()
            self.proc.waitForFinished(700)
