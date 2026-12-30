"""Kódos, kétirányú beszélgetés. Az üzenetek csak a munkamenet memóriájában élnek."""
from dataclasses import dataclass
import getpass
import importlib.util
import json
import math
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlencode
import uuid

from PyQt6 import sip
from PyQt6.QtCore import QProcess, QSize, Qt, QTimer, QUrl, QUrlQuery, pyqtSignal
from PyQt6.QtGui import QIcon, QImageReader, QPixmap
from PyQt6.QtWidgets import (QApplication, QBoxLayout, QFrame, QHBoxLayout, QLabel, QLineEdit,
                             QPlainTextEdit, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout, QWidget)

from .common import open_external
from .elemek import card_frame, confirm
from .nyelv import Own, tr
from .atvitel_stilus import accent, base_style, panel, solid, themed, translate
from .kuldes_valaszto import pick
from .szelfujas import MAX_TILES, Kep, Szelfujas
from .szoveg_effekt import TextIn, enabled as effects_enabled
from .elo_beszelgetes_worker import MAX_RECORD, MAX_TEXT

READ_MINUTES_KEY = "chat/read_minutes"
HEARTBEAT_SECONDS = 15
PEER_OFFLINE_SECONDS = 45
KEEP_ALIVE_SECONDS = 5 * 60               # a 3.4.10 előtti Kapocs 15 perc csend után magától bontana
CODE = re.compile(r"[0-9]{1,10}(?:-[a-z]+){2,8}", re.ASCII)
MESSAGE_ID = re.compile(r"[0-9a-f]{32}", re.ASCII)
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


def mail_program() -> str:
    """A mailto: hivatkozásokhoz beállított program; "" ha nincs. Ismeretlen rendszeren feltételezi, hogy van."""
    exe = shutil.which("xdg-mime")
    if not exe:
        return "?"
    try:
        result = subprocess.run([exe, "query", "default", "x-scheme-handler/mailto"],
                                capture_output=True, text=True, timeout=3)
    except (OSError, subprocess.SubprocessError):
        return "?"
    return result.stdout.strip()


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
    read: bool = False
    transfer: object = None
    temporary: str = ""
    bubble: QFrame = None
    stamp: QLabel = None                   # a név és a hátralévő idő
    who: str = ""


class _ChatInput(QPlainTextEdit):
    """Enter lenyomására elküldi az üzenetet; Shift+Enter új sort nyit."""
    send_requested = pyqtSignal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            mods = event.modifiers() & (Qt.KeyboardModifier.ShiftModifier
                                        | Qt.KeyboardModifier.ControlModifier
                                        | Qt.KeyboardModifier.AltModifier)
            if not mods:
                event.accept()
                self.send_requested.emit()
                return
        super().keyPressEvent(event)


class LiveChat(QFrame):
    unread_changed = pyqtSignal(int)
    presence_changed = pyqtSignal()

    def __init__(self, ctrl, transfer_class, wormhole_path):
        super().__init__()
        card_frame(self)
        themed(self, lambda: base_style() + translate(
            "QFrame#card {background:#fcfdff;border:1px solid #d5deea;border-radius:8px;}"))
        self.setMinimumHeight(212)
        self.ctrl, self.transfer_class, self.wormhole_path = ctrl, transfer_class, wormhole_path
        self.messages = {}
        self.partial = b""
        self.ready = False
        self.peer_online = False
        self.peer_seen = 0.0
        self.last_heartbeat = 0.0
        self.last_keep_alive = 0.0
        self._peer_name_custom = False
        self._last_unread = 0
        self.attachment = None
        self.proc = QProcess(self)
        self.proc.readyReadStandardOutput.connect(self._receive)
        self.proc.readyReadStandardError.connect(self.proc.readAllStandardError)
        self.proc.finished.connect(self._finished)
        self.proc.errorOccurred.connect(self._process_error)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(7, 6, 7, 6)
        layout.setSpacing(4)
        header = QHBoxLayout()
        self.end_button = QPushButton("Beszélgetés lezárása")
        self.end_button.clicked.connect(self._confirm_stop)
        header.addWidget(self.end_button)
        header.addWidget(QLabel("<b>Élő beszélgetés</b>"))
        self.peer_name = QLineEdit(tr("Másik fél"))
        self.peer_name.setPlaceholderText("Másik fél neve")
        self.peer_name.setMaxLength(40)
        self.peer_name.setMaximumWidth(170)
        self.peer_name.setToolTip("A másik fél neve (szerkeszthető)")
        self.peer_name.textEdited.connect(self._on_peer_name_edited)
        header.addWidget(self.peer_name)
        self.online_badge = QLabel()
        self.online_badge.hide()
        header.addWidget(self.online_badge)
        self.connection = QLabel("Nincs kapcsolat")
        self.connection.setWordWrap(True)
        self.connection.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        header.addWidget(self.connection, 1)
        layout.addLayout(header)

        self.pair_controls = QWidget()
        self.pair_layout = pair = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.pair_controls)
        pair.setContentsMargins(0, 0, 0, 0)
        code_group = QHBoxLayout()
        code_group.setContentsMargins(0, 0, 0, 0)
        self.code = QLineEdit()
        self.code.setPlaceholderText("Beszélgetési kód")
        self.code.setMaxLength(100)
        self.code.textChanged.connect(self._controls)
        self.code.returnPressed.connect(self._join)
        code_group.addWidget(self.code, 1)
        self.make_code = QPushButton("Új kód")
        self.make_code.clicked.connect(lambda: self._start(""))
        code_group.addWidget(self.make_code)
        self.copy_code = QPushButton("Kód másolása")
        self.copy_code.clicked.connect(lambda: QApplication.clipboard().setText(self.code.text()))
        code_group.addWidget(self.copy_code)
        self.join = QPushButton("Csatlakozás")
        self.join.clicked.connect(self._join)
        code_group.addWidget(self.join)
        pair.addLayout(code_group, 3)

        email_group = QHBoxLayout()
        email_group.setContentsMargins(0, 0, 0, 0)
        self.email_input = QLineEdit()
        self.email_input.setPlaceholderText("E-mail cím a kód küldéséhez")
        self.email_input.setMaxLength(160)
        self.email_input.returnPressed.connect(self._send_code_email)
        email_group.addWidget(self.email_input, 1)
        self.email_send = QPushButton("Küldés e-mailben")
        self.email_send.clicked.connect(self._send_code_email)
        email_group.addWidget(self.email_send)
        pair.addLayout(email_group, 2)
        layout.addWidget(self.pair_controls)

        self.composer = QWidget()
        self.compose = compose = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.composer)
        compose.setContentsMargins(0, 0, 0, 0)
        self.text = _ChatInput()
        self.text.setPlaceholderText("Üzenet írása… (Enter: küldés, Shift+Enter: új sor)")
        self.text.setFixedHeight(43)
        self.text.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.text.send_requested.connect(self._send)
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
        accent(self.send, "blue")
        accent(self.join, "blue")
        accent(self.end_button, "red")
        accent(attach, "teal")
        accent(clip, "purple")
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
        w = event.size().width()
        self.compose.setDirection(QBoxLayout.Direction.LeftToRight if w >= 635 else QBoxLayout.Direction.TopToBottom)
        self.pair_layout.setDirection(QBoxLayout.Direction.LeftToRight if w >= 760 else QBoxLayout.Direction.TopToBottom)

    def display_peer_name(self) -> str:
        return self.peer_name.text().strip() or tr("Másik fél")

    def _on_peer_name_edited(self, _text):
        self._peer_name_custom = True

    def _my_name(self) -> str:
        try:
            return getpass.getuser()[:40]
        except Exception:
            return ""

    def unread_count(self) -> int:
        return sum(1 for m in self.messages.values() if not m.sent and not m.read)

    def _emit_unread(self):
        count = self.unread_count()
        if count != self._last_unread:
            self._last_unread = count
            self.unread_changed.emit(count)

    def _update_presence(self):
        if not self.ready:
            self.online_badge.hide()
            self.online_badge.clear()
        elif self.peer_online:
            self.online_badge.setText("● Online")
            themed(self.online_badge, "color: #16804b; font-weight: 600;")
            self.online_badge.show()
        else:
            self.online_badge.setText("● Offline")
            themed(self.online_badge, "color: #b45309; font-weight: 600;")
            self.online_badge.show()
        self.presence_changed.emit()

    def _notify_user(self, title: str, body: str):
        fn = getattr(self.ctrl, "_notify", None)
        if not callable(fn):
            return
        if hasattr(self.ctrl, "opt") and not self.ctrl.opt("notifications", True):
            return
        win = getattr(self.ctrl, "window", None)
        page = None
        if win is not None:
            home = getattr(win, "home_page", None)
            in_card = home is not None and hasattr(home, "c_messages") and self.parentWidget() is home.c_messages
            page = getattr(win, "home_index" if in_card else "remote_index", None)
        icon = getattr(self.ctrl, "remote_icon", None) or getattr(self.ctrl, "app_icon", None) or QIcon()
        fn(title, body, icon, 5000, page=page)

    def _confirm_stop(self):
        if self.proc.state() == QProcess.ProcessState.NotRunning and not self.ready and not self.messages:
            return
        question = "Tényleg be akarod zárni a beszélgetést?"
        if any(self._transferring(message) for message in self.messages.values()):
            question = "Tényleg be akarod zárni a beszélgetést? A folyamatban lévő fájlküldés is megszakad."
        if confirm(self.window(), question):
            self.stop()

    def _send_code_email(self):
        code = self.code.text().strip().lower()
        if not CODE.fullmatch(code):
            self.connection.setText("Előbb hozz létre vagy írj be egy beszélgetési kódot.")
            return
        addr = self.email_input.text().strip()
        if not EMAIL_RE.fullmatch(addr):
            self.connection.setText("Adj meg egy érvényes e-mail címet.")
            self.email_input.setFocus()
            return
        url = QUrl()
        url.setScheme("mailto")
        url.setPath(addr)
        subject = "Kapocs – élő beszélgetési kód"
        body = f"Szia!\n\nCsatlakozz az élő beszélgetéshez a Kapocsban ezzel a kóddal:\n{code}\n"
        query = QUrlQuery()
        query.addQueryItem("subject", subject)
        query.addQueryItem("body", body)
        url.setQuery(query)
        if mail_program() and open_external(url):
            self.connection.setText(f"Levél előkészítve a levelezőprogramban: {addr}. Elküldeni ott tudod.")
            return
        # nincs beállított levelezőprogram: a Gmail levélírója a böngészőben
        gmail = QUrl("https://mail.google.com/mail/")
        gmail.setQuery(urlencode(dict(view="cm", fs="1", to=addr, su=subject, body=body)))
        if open_external(gmail):
            self.connection.setText(f"Nincs beállított levelezőprogram, ezért a Gmail nyílt meg: {addr}. "
                                    "Elküldeni ott tudod.")
        else:
            self.connection.setText("Nem sikerült levelezőt nyitni. A Kód másolása gombbal küldd el a kódot.")

    def _controls(self, *_):
        running = self.proc.state() != QProcess.ProcessState.NotRunning
        available = importlib.util.find_spec("wormhole") is not None
        code = self.code.text().strip().lower()
        self.pair_controls.setVisible(not self.ready)
        self.make_code.setEnabled(available and not running)
        self.join.setEnabled(available and not running)
        self.code.setReadOnly(running)
        self.copy_code.setEnabled(running and bool(code))
        self.email_send.setEnabled(bool(CODE.fullmatch(code)))
        self.end_button.setEnabled(running or self.ready or bool(self.messages))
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
        if self.proc.state() != QProcess.ProcessState.NotRunning:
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
                now = time.monotonic()
                self.ready = True
                self.peer_online = True
                self.peer_seen = now
                self.last_heartbeat = now
                self.last_keep_alive = now
                self.code.clear()
                self.connection.setText("Csatlakoztatva")
                self._update_presence()
                self._controls()
                self.timer.start()
                name = self._my_name()
                if name:
                    self._write(dict(type="hello", id=uuid.uuid4().hex, name=name))
                self._notify_user("Élő beszélgetés", f"{self.display_peer_name()} csatlakozott.")
            elif event.get("event") == "closed":
                if self.ready:
                    reason = f"{self.display_peer_name()} kilépett – az üzenetek törölve."
                    self._notify_user("Élő beszélgetés", reason)
                    self.stop(notify=False, reason=reason)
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
            if not self._write(dict(type="text", id=identifier, text=text, minutes=minutes)):
                self.connection.setText("Az üzenetet nem sikerült elküldeni.")
                return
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
            reason = f"{self.display_peer_name()} kilépett – az üzenetek törölve."
            self._notify_user("Élő beszélgetés", reason)
            self.stop(notify=False, reason=reason)
            return
        self.peer_seen = time.monotonic()
        if not self.peer_online:
            self.peer_online = True
            self._update_presence()
        if kind == "ping":
            self._write(dict(type="pong", id=uuid.uuid4().hex))
            return
        if kind == "pong":
            return
        if kind == "hello":
            name = packet.get("name")
            if isinstance(name, str) and 0 < len(name.strip()) <= 40 and not self._peer_name_custom:
                self.peer_name.setText(name.strip())
            return
        if kind == "read":
            message = self.messages.get(identifier)
            if message and message.sent and not message.read:
                message.read = True
                message.expires = time.monotonic() + 60 * min(message.minutes, read_minutes(packet.get("minutes")))
                message.status.setText("Olvasva")
                themed(message.status, "color: #16804b;")
            return
        if identifier in self.messages or len(self.messages) >= 500:
            return
        minutes = min(self._minutes(), read_minutes(packet.get("minutes")))
        if kind == "text":
            text = packet.get("text")
            if isinstance(text, str) and 0 < len(text) <= MAX_TEXT:
                self._add(identifier, text, False, minutes)
                preview = not hasattr(self.ctrl, "opt") or self.ctrl.opt("notif_preview", True)
                locked = getattr(self.ctrl, "locked", False)
                body = Own(text[:140]) if (preview and not locked) else "Új üzenet érkezett."
                self._notify_user(f"Élő beszélgetés – {self.display_peer_name()}", body)
        elif kind == "file":
            name, code = packet.get("name"), packet.get("code")
            if isinstance(name, str) and 0 < len(name) <= 255 and isinstance(code, str) and CODE.fullmatch(code):
                message, content = self._add(identifier, name, False, minutes)
                download = QPushButton("Letöltés")
                download.clicked.connect(lambda: self._download(message, content, download, code))
                content.addWidget(download)
                preview = not hasattr(self.ctrl, "opt") or self.ctrl.opt("notif_preview", True)
                locked = getattr(self.ctrl, "locked", False)
                body = f"Fájl érkezett: {name}" if (preview and not locked) else "Új fájl érkezett."
                self._notify_user(f"Élő beszélgetés – {self.display_peer_name()}", body)

    def _add(self, identifier, text, sent, minutes):
        bubble = QFrame()
        panel(bubble, "#e0f7eb" if sent else "#e1f3ff", "#addcc9" if sent else "#accfe7", cover=True)
        content = QVBoxLayout(bubble)
        row = QHBoxLayout()
        stamp = QLabel()
        stamp.setTextFormat(Qt.TextFormat.PlainText)
        themed(stamp, "font-weight:600; font-size:11px; color:#38576a;")
        content.addWidget(stamp)
        label = QLabel(text)
        label.own_text = True                              # a partner szövege, nem felirat
        label.setTextFormat(Qt.TextFormat.PlainText)
        label.setWordWrap(True)
        label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        row.addWidget(label, 1)
        status = QLabel("Olvasatlan" if sent else "")
        if sent:
            themed(status, "color: #bd3232;")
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
        message = ChatMessage(line, status, sent, minutes, expires=time.monotonic() + 60 * minutes, read=False,
                              bubble=bubble, stamp=stamp,
                              who=tr("Én") if sent else self.display_peer_name())
        self.messages[identifier] = message
        self._show_left(message, time.monotonic())
        self._emit_unread()
        if follow_tail:
            QTimer.singleShot(0, self._scroll_to_end)
        if effects_enabled() and self.isVisible():
            TextIn(label, solid("#e0f7eb" if sent else "#e1f3ff"))
        return message, content

    def _scroll_to_end(self):
        scrollbar = self.scroll.verticalScrollBar()
        scrollbar.setValue(scrollbar.maximum())

    @staticmethod
    def _transferring(message) -> bool:
        """Megy-e már a fájl tartalma. Ilyenkor az üzenet megvárja a végét, és csak utána indul az ideje; amelyik
        átvitel a megadott időn belül el sem kezdődött, a többi üzenethez hasonlóan lejár."""
        transfer = message.transfer
        return (transfer is not None and not sip.isdeleted(transfer) and transfer.running()
                and transfer.transferring)

    def _show_left(self, message, now):
        """A név mellett az látszik, mennyi idő múlva tűnik el az üzenet."""
        if self._transferring(message):
            text = tr("az átvitel után tűnik el")
        else:
            left = max(0, math.ceil(message.expires - now))
            text = f"{tr('eltűnik:')} {left // 60}:{left % 60:02d}"
        text = f"{message.who}  ·  {text}"
        if text != message.stamp.text():
            message.stamp.setText(text)

    def _tick(self):
        now = time.monotonic()
        if self.ready:
            if now - self.last_heartbeat >= HEARTBEAT_SECONDS:
                self.last_heartbeat = now
                self._write(dict(type="ping", id=uuid.uuid4().hex))
            if now - self.last_keep_alive >= KEEP_ALIVE_SECONDS:
                # A régi Kapocs a pinget nem veszi tevékenységnek, az olvasási jelzést igen; ilyen azonosítójú
                # üzenet nincs, ezért más hatása nincs.
                self.last_keep_alive = now
                self._write(dict(type="read", id=uuid.uuid4().hex, minutes=self._minutes()))
            online = (now - self.peer_seen) < PEER_OFFLINE_SECONDS
            if online != self.peer_online:
                self.peer_online = online
                self._update_presence()
        can_read = self.isVisible() and self.window().isActiveWindow() and not getattr(self.ctrl, "locked", False)
        viewport = self.scroll.viewport()
        expired = []
        for identifier, message in list(self.messages.items()):
            if self._transferring(message):
                message.expires = now + 60 * message.minutes
            if message.expires and message.expires <= now:
                expired.append(identifier)
            elif not message.sent and not message.read and can_read:
                bounds = message.widget.rect()
                bounds.moveTopLeft(message.widget.mapTo(viewport, bounds.topLeft()))
                if viewport.rect().intersects(bounds) and self._write(
                        dict(type="read", id=identifier, minutes=message.minutes)):
                    message.read = True
                    message.expires = now + 60 * message.minutes
            self._show_left(message, now)
        self._remove(*expired)
        self._emit_unread()
        if not self.ready and not self.messages:              # a kilépés után befejezett fájl üzenete is lejárt
            self.timer.stop()
            self._controls()

    def _pick_file(self):
        for path in pick(self.ctrl, self.window(), "Fájl csatolása"):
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

    def _remove(self, *identifiers):
        """Az üzenetek törlése. A látszó buborékok ugyanúgy porladnak el, mint a véglegesen törölt fájl."""
        pictures = []
        for identifier in identifiers:
            message = self.messages.pop(identifier)
            transfer = message.transfer
            if transfer is not None and not sip.isdeleted(transfer):
                transfer.abort()
            if message.temporary:
                Path(message.temporary).unlink(missing_ok=True)
            picture = self._picture(message.bubble) if len(pictures) < MAX_TILES else None
            if picture is not None:
                gap = QWidget()                                  # a helye üresen marad, amíg a buborék elporlad
                gap.setFixedHeight(message.widget.height())
                self.log.insertWidget(self.log.indexOf(message.widget), gap)
                pictures.append((picture, gap))
            self.log.removeWidget(message.widget)
            message.widget.hide()
            message.widget.deleteLater()
        if pictures:
            self._blow_away(*zip(*pictures))
        self._emit_unread()

    def _picture(self, bubble):
        """A buborék látszó részének képe; None, ha nem látszik, vagy az effekt ki van kapcsolva."""
        window = self.window()
        if (not effects_enabled() or not self._opt("glass_break") or not bubble.isVisible() or window.isMinimized()
                or getattr(self.ctrl, "locked", False) or getattr(self.ctrl, "closing", False)):
            return None
        seen = bubble.visibleRegion().boundingRect()
        if seen.isEmpty():
            return None
        return Kep.part(bubble, seen)

    def _opt(self, key):
        return not hasattr(self.ctrl, "opt") or self.ctrl.opt(key, True)

    def _blow_away(self, pictures, gaps):
        effect = Szelfujas.play(self.window(), list(pictures), self._opt("glass_break_sound"))

        def close_up():
            for gap in gaps:
                if not sip.isdeleted(gap):
                    gap.hide()
                    gap.deleteLater()
        if effect is None:
            close_up()
            return
        effect.follow(self.scroll)                               # másik oldalra lépve abbamarad
        effect.settled.connect(close_up)
        effect.finished.connect(close_up)
        bar = self.scroll.verticalScrollBar()
        last = [bar.value()]

        def scrolled(value):                                     # görgetéskor a helyével együtt mozog
            effect.move(effect.x(), effect.y() + last[0] - value)
            last[0] = value
        bar.valueChanged.connect(scrolled)
        effect.settled.connect(lambda: bar.valueChanged.disconnect(scrolled))
        effect.finished.connect(lambda: effect.free or bar.valueChanged.disconnect(scrolled))

    def _reset(self, status, *, keep_transfers=False):
        """keep_transfers: nem a felhasználó zárta le, ezért a már futó fájlátvitelek végigmennek."""
        self.ready = False
        self.peer_online = False
        self.peer_seen = 0.0
        self.last_heartbeat = 0.0
        self.last_keep_alive = 0.0
        self._peer_name_custom = False
        self.peer_name.setText(tr("Másik fél"))
        self.timer.stop()
        self.connection.setText(status)
        self.code.clear()
        self.text.clear()
        self._clear_attachment()
        self._remove(*(identifier for identifier, message in self.messages.items()
                       if not (keep_transfers and self._transferring(message))))
        if self.messages:
            self.timer.start()
        self.partial = b""
        self._update_presence()
        self._emit_unread()
        self._controls()

    def _finished(self, *_):
        if self.ready:
            reason = f"{self.display_peer_name()} kilépett – az üzenetek törölve."
            self._notify_user("Élő beszélgetés", reason)
            self._reset(reason, keep_transfers=True)
        else:
            self._reset("A beszélgetés lezárult.", keep_transfers=True)

    def _process_error(self, error):
        if error == QProcess.ProcessError.FailedToStart:
            self._reset("Nem sikerült elindítani a beszélgetést.", keep_transfers=True)

    def stop(self, *, notify=True, reason="A beszélgetés lezárult."):
        """notify=False: a másik fél lépett ki; ilyenkor a már futó fájlátvitelek végigmennek."""
        graceful = notify and self._write(dict(type="close", id=uuid.uuid4().hex))
        self._reset(reason, keep_transfers=not notify)
        if self.proc.state() != QProcess.ProcessState.NotRunning:
            if graceful:
                self.proc.closeWriteChannel()
                if self.proc.waitForFinished(550):
                    return
            self.proc.kill()
            self.proc.waitForFinished(700)
