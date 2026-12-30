"""Kapocs – kényelmi beállítások, profilok és munkamenet."""
import os
from PyQt6.QtCore import Qt, QTimer, QMimeData, QSize, QUrl, QRectF
from PyQt6.QtGui import QIcon, QPainter, QColor, QPen, QPixmap, QImage, QKeySequence, QShortcut
from PyQt6.QtWidgets import (QApplication, QCheckBox, QGroupBox, QVBoxLayout, QHBoxLayout,
    QPushButton, QComboBox, QInputDialog, QDialog, QListWidget, QListWidgetItem, QLineEdit, QLabel)

OPTIONS = {
    "folder_colors": "Egyedi mappaszínek a jobb gombos menüben",
    "folder_preview": "Mappák tartalmának előnézete az ikonon",
    "quick_preview": "Gyorsnézet a szóköz billentyűvel",
    "icon_glint": "Fénycsillanás az ikonon rámutatáskor",
    "clip_history": "Vágólap-előzmények (Ctrl+Shift+V, csak memóriában)",
    "file_undo": "Fájlműveletek visszavonása (Ctrl+Z)",
    "tray_progress": "Letöltési folyamat a tálcaikonon",
    "glass_profiles": "Saját üvegtémák mentése és betöltése",
    "restore_session": "Újraindításkor a mappák és lapok visszaállítása",
}


def controls(form):
    group = QGroupBox("Kényelmi funkciók")
    layout = QVBoxLayout(group)
    form.comfort = {}
    for key, title in OPTIONS.items():
        check = QCheckBox(title)
        check.setChecked(form.ctrl.opt(key, True))
        layout.addWidget(check)
        form.comfort[key] = check
    hint = QLabel("A vágólap utolsó 20 eleme zároláskor és kilépéskor törlődik. "
                  "A másolt szövegek érzékeny adatokat is tartalmazhatnak.")
    hint.setWordWrap(True)
    layout.addWidget(hint)
    return group


def profiles(form):
    group = QGroupBox("Saját üvegtémák")
    row = QHBoxLayout(group)
    combo = QComboBox()
    combo.own_text = True                                  # a felhasználó adta a témák nevét
    row.addWidget(combo, 1)
    form.saved_glass = dict(form.ctrl.settings.value("glass/profiles", {}, type=dict))
    combo.addItems(sorted(form.saved_glass))
    def save():
        name, ok = QInputDialog.getText(form, "Téma mentése", "Téma neve:")
        name = name.strip()[:60]
        if not ok or not name:
            return
        form.saved_glass[name] = dict(ui={k: v.value() for k, v in form.ui_sliders.items()},
            shade=form.glass_shade.value(), clear=form.glass_clear.value(),
            tint=form.own_tint, strength=form.tint_strength.value(), pane=form.pane_clear.value(),
            folder=form.folder_color_box.currentData(), ink=dict(form.ink),
            effect=form.effects.effects.checkedId(), speed=form.effects.speeds.checkedId(),
            reduced=form.effects.reduced.isChecked(), glass=form.glass.isChecked(),
            glint=form.comfort["icon_glint"].isChecked(), style=form.icon_look.currentData())
        if combo.findText(name) < 0:
            combo.addItem(name)
        combo.setCurrentText(name)
    def load():
        d = form.saved_glass.get(combo.currentText())
        if not d:
            return
        for key, value in d.get("ui", {}).items():
            if key in form.ui_sliders:
                form.ui_sliders[key].setValue(value)
        form.glass.setChecked(d["glass"])
        form.glass_shade.setValue(d["shade"])
        form.glass_clear.setValue(d["clear"])
        form.own_tint = d["tint"]
        form._show_tint()
        form.tint_strength.setValue(d["strength"])
        form.pane_clear.setValue(d["pane"])
        form._set_ink(**d["ink"])
        form.pick_folder_color(d["folder"])
        form.icon_look.setCurrentIndex(max(0, form.icon_look.findData(d["style"])))
        form.comfort["icon_glint"].setChecked(d["glint"])
        for buttons, key in ((form.effects.effects, "effect"), (form.effects.speeds, "speed")):
            button = buttons.button(d[key])
            if button:
                button.click()
        form.effects.reduced.setChecked(d["reduced"])
    def remove():
        if combo.currentIndex() >= 0:
            form.saved_glass.pop(combo.currentText(), None)
            combo.removeItem(combo.currentIndex())
    for name, fn in (("Mentés névvel…", save), ("Betöltés", load), ("Törlés", remove)):
        b = QPushButton(name)
        b.clicked.connect(fn)
        row.addWidget(b)
    group.setEnabled(form.comfort["glass_profiles"].isChecked())
    form.comfort["glass_profiles"].toggled.connect(group.setEnabled)
    return group


def save_options(form, st):
    for key, check in form.comfort.items():
        st.setValue("opt/"+key, check.isChecked())
    st.setValue("glass/profiles", form.saved_glass)
    if not form.comfort["restore_session"].isChecked():
        st.remove("session/resume")
    ctrl = form.ctrl
    if hasattr(ctrl, "comfort"):
        ctrl.comfort.apply()


def progress_icon(icon, downloads):
    active = downloads.running()
    if not active:
        return icon
    total = sum(d.total or 0 for d in active)
    fraction = min(1., sum(d.done or 0 for d in active)/total) if total else .12
    pix = QPixmap(64, 64)
    pix.fill(Qt.GlobalColor.transparent)
    p = QPainter(pix)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    icon.paint(p, 6, 6, 52, 52)
    r = QRectF(3, 3, 58, 58)
    p.setPen(QPen(QColor("#213b58"), 5))
    p.drawEllipse(r)
    p.setPen(QPen(QColor("#48ebff"), 5))
    if total:
        p.drawArc(r, 1440, -round(5760*fraction))
    else:
        for i in range(8):
            p.drawArc(r, i*720, 340)
    p.end()
    return QIcon(pix)


class Comfort:
    def __init__(self, ctrl):
        self.ctrl = ctrl
        self.entries = []
        self.dialog = None
        self.last = None
        self.timer = QTimer(ctrl.window, interval=1000)
        self.timer.timeout.connect(self.tick)
        ctrl.downloads.item_changed.connect(lambda item: self.wake() if item.state == "running" else None)
        QApplication.clipboard().dataChanged.connect(self.capture)
        self.shortcut = QShortcut(QKeySequence("Ctrl+Shift+V"), ctrl.window, activated=self.history)
        self.apply()

    def apply(self):
        c = self.ctrl
        self.shortcut.setEnabled(c.opt("clip_history", True))
        if not self.shortcut.isEnabled():
            self.clear()
        self.timer.stop()
        self.wake()
        c.window.files_page.tools.apply()
        c.refresh_counts()

    def wake(self):
        """A tálcaikon haladásjelzője csak letöltés közben számol."""
        c = self.ctrl
        if not self.timer.isActive() and c.tray and not getattr(c, "closing", False) and c.opt("tray_progress", True):
            self.timer.start()

    def tick(self):
        active = self.ctrl.downloads.running()
        if not active:
            self.timer.stop()
        state = tuple((d.done, d.total) for d in active)
        if state != self.last:
            self.last = state
            self.ctrl.refresh_counts()

    def clear(self):
        self.entries.clear()
        if self.dialog:
            self.dialog.reject()

    def capture(self):
        c = self.ctrl
        if c.locked or c.quitting or not self.shortcut.isEnabled():
            return
        focus = QApplication.focusWidget()
        if isinstance(focus, QLineEdit) and focus.echoMode() != QLineEdit.EchoMode.Normal:
            return
        md = QApplication.clipboard().mimeData()
        if not md or any(x in f.lower() for f in md.formats() for x in ("password", "secret", "sensitive")):
            return
        if md.hasUrls():
            urls = md.urls()
            if len(urls)>100 or not all(url.isLocalFile() for url in urls):
                return
            value = [u.toLocalFile() for u in urls]
            title = " · ".join(os.path.basename(x) for x in value)
        elif md.hasImage():
            value = QApplication.clipboard().image()
            if value.isNull() or value.sizeInBytes() > 4000000:
                return
            title = f"Kép · {value.width()} × {value.height()}"
        elif md.hasText():
            value = md.text()
            if not value.strip() or len(value)>65536:
                return
            title = " ".join(value.split())
        else:
            return
        self.entries.insert(0, (title[:110], value))
        del self.entries[20:]

    def history(self):
        if self.ctrl.locked or not self.shortcut.isEnabled() or self.dialog:
            return
        dialog = self.dialog = QDialog(self.ctrl.window)
        dialog.setWindowTitle("Vágólap • Kiválasztás másoláshoz")
        dialog.resize(530, 380)
        layout = QVBoxLayout(dialog)
        items = QListWidget()
        items.setStyleSheet("QListWidget::item{border:1px solid rgba(126,185,225,120);border-radius:9px;padding:10px;margin:3px} QListWidget::item:selected{background:rgba(38,135,210,155)}")
        items.setIconSize(QSize(64, 48))
        layout.addWidget(items)
        entries = self.entries.copy()
        for title, value in entries:
            item = QListWidgetItem(title, items)
            if isinstance(value, QImage):
                item.setIcon(QIcon(QPixmap.fromImage(value)))
        if not entries:
            layout.addWidget(QLabel("A vágólap-előzmények még üresek."))
        def copy(item):
            value = entries[items.row(item)][1]
            md = QMimeData()
            if isinstance(value, list):
                md.setUrls([QUrl.fromLocalFile(x) for x in value])
            elif isinstance(value, QImage):
                md.setImageData(value)
            else:
                md.setText(value)
            dialog.accept()
            QApplication.clipboard().setMimeData(md)
        items.itemActivated.connect(copy)
        erase = QPushButton("Előzmények törlése")
        erase.clicked.connect(self.clear)
        layout.addWidget(erase)
        dialog.exec()
        self.dialog = None
        dialog.deleteLater()


    def remember(self, key="session/resume"):
        from .kezdolap_web import WebCard
        w = self.ctrl.window
        for card in w.findChildren(WebCard):
            card.save_tabs()
        fp = w.files_page
        index = w.stack.currentIndex()
        if index == w.settings_index:
            index = int(w.settings.value("last", w.home_index))
        page = next((name for name in ("files", "downloads", "programs", "clean", "home", "remote",
                     "ftp", "phone", "router") if getattr(w, name+"_index", None) == index), "")
        service = next((s.key for s in self.ctrl.services if w.stack.widget(index) == s.view), "")
        folder = fp.current() if fp.drive else ""
        self.ctrl.settings.setValue(key, dict(page=page, service=service, folder=folder,
            root=fp.drive.path if fp.drive else "", history=fp.history[-15:], future=fp.future[-15:]))
        self.ctrl.settings.sync()

    def restore(self, normal):
        c = self.ctrl
        st = c.settings
        data = {}
        if st.value("performance/recover", False, type=bool):      # összeomlás után ez a frissebb
            data = st.value("session/checkpoint", {}, type=dict)
        data = data or st.value("session/resume", {}, type=dict)
        st.remove("session/resume")
        st.remove("session/checkpoint")
        if not data or not c.opt("restore_session", True):
            return
        if not normal:                         # jegyzettel, kereséssel vagy magnet linkkel indult: a következő rendes indításé
            st.setValue("session/resume", data)
            return
        if c.locked:
            self.after_unlock = data
            return
        self.resume(data)

    def resume(self, data):
        w = self.ctrl.window
        folder, root = data.get("folder"), data.get("root")
        if data.get("page") == "files" and folder and os.path.isdir(folder):
            w.open_folder(folder, root=root if root and os.path.isdir(root) else folder)
            fp = w.files_page
            fp.history = list(data.get("history", []))
            fp.future = list(data.get("future", []))
            fp._update_nav()
        else:
            index = next((i for i, svc in enumerate(self.ctrl.services) if svc.key == data.get("service")),
                         getattr(w, data.get("page", "")+"_index", w.home_index))
            w.select(index)
