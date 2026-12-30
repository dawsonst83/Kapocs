"""Letöltési sor, mentési hely és a fájltípus szerinti szűrés."""
import os
import shutil
from urllib.parse import urlsplit

from PyQt6.QtCore import Qt, QSettings, QTimer
from PyQt6.QtWidgets import (QApplication, QBoxLayout, QButtonGroup, QCheckBox, QFileDialog, QFrame, QGridLayout,
                             QHBoxLayout, QLabel, QMessageBox, QPushButton, QScrollArea, QSizePolicy,
                             QVBoxLayout, QWidget)

from .atvitel_stilus import glass_fill, panel, themed
from .common import APP_ID, APP_NAME, human_size, on_dark, save_dir
from .elemek import confirm
from .nyelv import tr
from .torrent import is_magnet
from .video import is_video_url


def category(item):
    kind = getattr(item, "kind", "")
    if kind == "torrent":
        return "Torrent"
    name = getattr(item, "final_name", "") or item.name or urlsplit(item.url).path
    return "Videó" if kind == "video" else category_of_name(name)


def category_of_name(name):
    name = name.lower()
    if name.endswith((".mp4", ".mkv", ".avi", ".mov", ".webm", ".m4v", ".wmv")):
        return "Videó"
    if name.endswith((".zip", ".rar", ".7z", ".tar", ".gz", ".xz", ".bz2", ".tgz", ".zst")):
        return "Archívum"
    return "Egyéb"


# Választható: a letöltések típus szerint külön mappába (Beállítások → Általános)
BY_TYPE_KEY = "save/by_type"
TYPE_FOLDERS = (("Videó", "save/type/video"), ("Archívum", "save/type/archive"), ("Torrent", "save/type/torrent"))


def type_folder(kind: str) -> str:
    """A típushoz választott mappa; "" ha nincs ilyen, ki van kapcsolva, vagy most nem írható (pl. lecsatolt lemez)."""
    from .letoltes import safe_download_folder
    st = QSettings(APP_ID, APP_ID)
    key = dict(TYPE_FOLDERS).get(kind)
    if key is None or not st.value(BY_TYPE_KEY, False, type=bool):
        return ""
    return safe_download_folder(str(st.value(key, "") or ""))


def sorted_folder(folder: str, name: str) -> str:
    """Hova kerüljön egy fájl: csak az általános mentési mappába szánt letöltést rendezi, a külön megadott hely marad."""
    if os.path.realpath(folder) != os.path.realpath(save_dir()):
        return folder
    return type_folder(category_of_name(name)) or folder


class DownloadGrid(QScrollArea):
    def __init__(self):
        super().__init__()
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setStyleSheet("QScrollArea, QWidget#downloadsBody {background:transparent;}")
        body = QWidget()
        body.setObjectName("downloadsBody")
        self.grid = QGridLayout(body)
        self.grid.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.grid.setContentsMargins(0, 0, 0, 0)
        self.grid.setSpacing(8)
        self.setWidget(body)
        self.previous = None
        self.setMinimumHeight(124)

    def arrange(self, cards, columns):
        key = (tuple(id(c) for c in cards), columns)
        if key == self.previous:
            return
        self.previous = key
        while self.grid.count():
            self.grid.takeAt(0)
        for col in range(2):
            self.grid.setColumnStretch(col, int(col < columns))
        for index, card in enumerate(cards):
            self.grid.addWidget(card, index // columns, index % columns)
            card.show()


def folded_width(layout, boxes, side_by_side: bool) -> int:
    """Egy függőleges elrendezés legkisebb szélessége, ha a benne lévő, átforduló sorok (boxes) elemei
    egymás mellett, illetve egymás alatt vannak – függetlenül attól, hogy most épp hogyan állnak."""
    widths = [0]
    for i in range(layout.count()):
        item = layout.itemAt(i)
        box = item.layout()
        if any(box is b for b in boxes):
            parts = [box.itemAt(k).minimumSize().width() for k in range(box.count())]
            widths.append(sum(parts) + max(0, box.spacing()) * (len(parts) - 1) if side_by_side
                          else max(parts, default=0))
        else:
            widths.append(item.minimumSize().width())
    margins = layout.contentsMargins()
    return max(widths) + margins.left() + margins.right()


class DownloadTools(QFrame):
    def __init__(self, page):
        super().__init__()
        self.page = page
        self.kind = "Összes"
        self.pending = set()
        self.power_check = QTimer(self, singleShot=True, interval=500)
        self.power_check.timeout.connect(self._finish_batch)
        panel(self, "#f7fafd")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(7, 5, 7, 5)
        layout.setSpacing(4)
        self.rows = []
        for _ in range(4):
            row = QHBoxLayout()
            row.setSpacing(5)
            self.rows.append(row)
        top, destination, bottom, options = self.rows
        top.addWidget(QLabel("Párhuzamos letöltések"))
        self.numbers = QButtonGroup(self)
        for n in range(1, 11):
            button = self._button(self.numbers, str(n), n)
            button.setFixedWidth(25)
            button.setChecked(n == page.mgr.max_parallel)
            top.addWidget(button)
        self.numbers.idClicked.connect(page.mgr.set_max_parallel)
        self.folder = QPushButton()
        self.folder.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.folder.clicked.connect(self._choose_folder)
        destination.addWidget(self.folder, 1)
        self.space = QLabel()
        destination.addWidget(self.space)
        self.filters = QButtonGroup(self)
        # A meglévő gombazonosítók a megjelenítési sorrendtől függetlenek.
        for n, label in ((0, "Összes"), (1, "Videó"), (2, "Archívum"), (4, "HTTP"), (3, "Torrent")):
            button = self._button(self.filters, label, n)
            button.setChecked(not n)
            if label == "HTTP":
                button.setToolTip("Közvetlen HTTP- és HTTPS-letöltések")
            bottom.addWidget(button)
        self.filters.buttonClicked.connect(self._filter)
        bottom.addStretch()
        self.clip = QCheckBox("Vágólap figyelése")
        self.clip.setToolTip("A másolt hivatkozást a megfelelő üres mezőbe írja. A letöltés kézzel indítható.")
        self.clip.toggled.connect(self._watch)
        options.addWidget(self.clip)
        self.power = QCheckBox("Leállítás kész után")
        self.power.setToolTip("Az aktív letöltések sikeres befejezésekor megerősítést kér a gép leállításához.")
        self.power.toggled.connect(self._arm)
        options.addWidget(self.power)
        options.addStretch()
        options.addWidget(page.clear_btn)
        self.lines = []
        for left, right in ((top, destination), (bottom, options)):
            line = QBoxLayout(QBoxLayout.Direction.LeftToRight)
            line.addLayout(left)
            line.addLayout(right, 1)
            layout.addLayout(line)
            self.lines.append(line)
        self.disk_timer = QTimer(self, interval=15000)
        self.disk_timer.timeout.connect(self.update_disk)            # csak amíg az oldal látszik (showEvent)
        self.update_disk()

    def showEvent(self, event):
        super().showEvent(event)
        self.update_disk()
        self.disk_timer.start()

    def hideEvent(self, event):
        super().hideEvent(event)
        self.disk_timer.stop()

    @staticmethod
    def _button(group, text, n):
        b = QPushButton(text)
        b.setCheckable(True)
        themed(b, lambda: "QPushButton {padding:4px;}"
               f"QPushButton:checked {{background:{glass_fill((58, 104, 214), 190, 235)}; color:{'#FFFFFF' if on_dark() else '#0E2C66'};"
               " border:1px solid rgba(40,84,190,200); font-weight:700;}")
        group.addButton(b, n)
        return b

    def _filter(self, button):
        self.kind = button.text()
        self.page.selected_status = None
        self.page._update_summary()

    def update_disk(self):
        path = save_dir()
        self.folder.setToolTip("Mentési hely módosítása (a fogadott fájlokra is vonatkozik)\n" + path)
        self._folder_text(path)
        try:
            while not os.path.exists(path) and os.path.dirname(path) != path:
                path = os.path.dirname(path)
            self.space.setText("Szabad: " + human_size(shutil.disk_usage(path).free))
        except OSError:
            self.space.setText("Szabad: —")

    def _folder_text(self, path):
        text = self.folder.fontMetrics().elidedText(path, Qt.TextElideMode.ElideMiddle,
                                                   max(0, self.folder.width() - 115))
        self.folder.setText((text + "   " if text else "") + "Módosítás…")

    def minimumSizeHint(self):
        """Mindig a keskeny elrendezés szélessége (lásd: DownloadsPage.minimumSizeHint)."""
        size = super().minimumSizeHint()
        size.setWidth(folded_width(self.layout(), self.lines, side_by_side=False))
        return size

    def resizeEvent(self, event):
        super().resizeEvent(event)
        wide = event.size().width() >= max(930, folded_width(self.layout(), self.lines, side_by_side=True))
        for line in self.lines:
            line.setDirection(QBoxLayout.Direction.LeftToRight if wide else QBoxLayout.Direction.TopToBottom)
        QTimer.singleShot(0, self.update_folder_text)

    def update_folder_text(self):
        self._folder_text(save_dir())

    def _choose_folder(self):
        from .letoltes import safe_download_folder
        path = QFileDialog.getExistingDirectory(self, tr("Mentési hely módosítása"), save_dir())
        if not path:
            return
        if not safe_download_folder(path):
            QMessageBox.warning(self, APP_NAME, "Ebbe a mappába nem lehet letölteni.")
            return
        QSettings(APP_ID, APP_ID).setValue("save/dir", path)
        if self.page.ctrl:
            self.page.ctrl.save_dir_changed()
        self.update_disk()

    def _watch(self, enabled):
        clip = QApplication.clipboard()
        if enabled:
            clip.dataChanged.connect(self._paste_link)
            self._paste_link()
        else:
            clip.dataChanged.disconnect(self._paste_link)

    def _paste_link(self):
        from .letoltes import valid_url
        if not self.clip.isChecked() or getattr(self.page.ctrl, "locked", False):
            return
        value = QApplication.clipboard().text().strip()
        if len(value) > 8192 or any(c.isspace() for c in value) or not (valid_url(value) or is_magnet(value)):
            return
        field = self.page.video_link if is_video_url(value) else self.page.link
        if not field.text():
            field.setText(value)

    def _arm(self, enabled):
        self.pending = {d.id for d in self.page.mgr.active()} if enabled else set()
        if enabled and not self.pending:
            self.power.setChecked(False)

    def refresh(self):
        mgr = self.page.mgr
        self.power.setEnabled(bool(mgr.active()) or self.power.isChecked())
        if self.power.isChecked():
            self.pending.update(d.id for d in mgr.active())
            if not mgr.active() and not self.power_check.isActive():
                self.power_check.start()

    def _finish_batch(self):
        mgr = self.page.mgr
        if not self.pending or mgr.active() or mgr.closing:
            return
        states = {d.id: d.state for d in mgr.items}
        success = all(states.get(i) in ("done", "seeding", "seed_wait") for i in self.pending)
        self.power.setChecked(False)
        if success and not getattr(self.page.ctrl, "locked", False):
            if confirm(self.window(), "A letöltések elkészültek. Leállítod a számítógépet? A visszaosztás is leáll."):
                from .rendszer import power_action
                if not mgr.active() and not mgr.closing and not power_action("shutdown"):
                    QMessageBox.warning(self, APP_NAME, "A leállítás nem sikerült.")
