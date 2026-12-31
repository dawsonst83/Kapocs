"""A fájlkezelő helyi menüjéből elérhető nézetek és mentett műveletek."""
from collections import Counter
from datetime import datetime
import json
import math
import os
import time
import subprocess
import shutil
from pathlib import Path
import threading
from urllib.parse import urlsplit

from PyQt6.QtCore import (Qt, QSize, QUrl, QMimeData, pyqtSignal, QTimer, QVariantAnimation,
                          QObject, QThreadPool, QDateTime)
from PyQt6.QtGui import QColor, QDrag, QIcon, QPixmap, QBrush, QPen, QPainter, QImage
from PyQt6.QtWidgets import (QDialog, QVBoxLayout, QLabel, QPushButton, QListWidget,
    QListWidgetItem, QMessageBox, QInputDialog, QFileDialog, QColorDialog, QGraphicsView,
    QGraphicsScene, QSlider, QDateTimeEdit, QDialogButtonBox, QFormLayout, QLineEdit,
    QSpinBox, QCheckBox, QPlainTextEdit)
from . import mappamuvelet as ops
from . import felulet, rejtett

ROLE = Qt.ItemDataRole.UserRole


def read(page, key):
    return json.loads(page.ctrl.settings.value("workshop/" + key, "{}"))


def put(page, key, name, value):
    data = read(page, key)
    if value is None:
        data.pop(name, None)
    else:
        data[name] = value
    page.ctrl.settings.setValue("workshop/" + key, json.dumps(data, ensure_ascii=False))


def form(parent, title, fields):
    dlg = QDialog(parent)
    dlg.setWindowTitle(title)
    layout = QFormLayout(dlg)
    inputs = []
    for label, default in fields:
        if isinstance(default, bool):
            box = QCheckBox()
            box.setChecked(default)
        elif isinstance(default, int):
            box = QSpinBox()
            box.setRange(0, 1000000)
            box.setValue(default)
        else:
            box = QLineEdit(default)
        layout.addRow(label, box)
        inputs.append(box)
    b = QDialogButtonBox.StandardButton
    buttons = QDialogButtonBox(b.Ok | b.Cancel)
    buttons.accepted.connect(dlg.accept)
    buttons.rejected.connect(dlg.reject)
    layout.addRow(buttons)
    if dlg.exec():
        return [w.isChecked() if isinstance(w, QCheckBox) else w.value() if isinstance(w, QSpinBox)
                else w.text().strip() for w in inputs]


class Files(QListWidget):
    def startDrag(self, actions):
        urls = [QUrl.fromLocalFile(i.data(ROLE)) for i in self.selectedItems() if i.data(ROLE)]
        if urls:
            drag = QDrag(self)
            mime = QMimeData()
            mime.setUrls(urls)
            drag.setMimeData(mime)
            drag.exec(Qt.DropAction.CopyAction)


class Panel(QDialog):
    ready = pyqtSignal(object, object)

    def __init__(self, page, title, root):
        super().__init__(page)
        self.page, self.root = page, Path(root)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        self.setWindowTitle("Kapocs  •  " + title)
        self.resize(750, 510)
        self.box = QVBoxLayout(self)
        self.info = QLabel()
        self.info.setTextFormat(Qt.TextFormat.PlainText)
        self.info.setWordWrap(True)
        self.info.setText(str(root))
        self.box.addWidget(self.info)
        self.list = Files()
        self.list.setSelectionMode(Files.SelectionMode.ExtendedSelection)
        self.list.setDragEnabled(True)
        self.list.itemActivated.connect(self.open_item)
        self.box.addWidget(self.list)
        self.stop = threading.Event()
        self.finished.connect(lambda _: self.stop.set())
        self.ready.connect(self.finish)
        self.show()

    def open_item(self, item):
        path = item.data(ROLE)
        if path:
            self.page._open_path(path)

    def row(self, text, path=None, color=None):
        item = QListWidgetItem(text, self.list)
        if path:
            item.setData(ROLE, str(path))
            item.setToolTip(str(path))
        if color:
            item.setForeground(QColor(color))
        return item

    def button(self, text, action):
        button = QPushButton(text)
        button.clicked.connect(lambda: action())
        self.box.addWidget(button)
        return button

    def run(self, work, show, writing=False):
        self.callback = show
        self.info.setText("Folyamatban…  " + str(self.root))
        self.writing = writing
        def worker():
            try:
                result, error = work(self.stop.is_set), None
            except Exception as exc:
                result, error = None, str(exc)
            try:
                self.ready.emit(result, error)
            except RuntimeError:
                pass
        threading.Thread(target=worker, daemon=not writing).start()

    def reject(self):
        if not getattr(self, "writing", False):
            super().reject()

    def finish(self, result, error):
        self.writing = False
        if error is not None:
            self.info.setText("Hiba • " + error)
            return
        self.info.setText(str(self.root))
        self.callback(result)

    def plan(self, dest, pairs):
        if not pairs:
            self.info.setText("Nincs új másolható fájl.")
            return
        def commit():
            if QMessageBox.question(self, "Másolás", f"{len(pairs)} új fájl készül itt: {dest}\nFolytatod?") != QMessageBox.StandardButton.Yes:
                return
            button.setEnabled(False)
            self.run(lambda stop: ops.copy_new(self.root, dest, pairs),
                     lambda n: self.info.setText(f"{n} fájl elkészült • {dest}"), True)
        button = self.button(f"{len(pairs)} hiányzó fájl másolása ide: {dest}", commit)


def dashboard(page, root, mapping):
    win = Panel(page, "Tárhelytérkép" if mapping else "Mappaműszerfal", root)
    def show(data):
        total = sum(v[0] for v in data.values())
        win.info.setText(f"{root}   •   {len(data)} fájl   •   {total/2**20:.2f} MiB")
        parts = Counter()
        for name, info in data.items():
            parts[Path(name).parts[0] if mapping else ops.kind(name)] += info[0]
        scene = QGraphicsScene(win)
        chart = QGraphicsView(scene)
        chart.setRenderHint(QPainter.RenderHint.Antialiasing)
        win.box.insertWidget(1, chart)
        pen = QPen(QColor("#ffffff"))
        if mapping:
            def tile(items, x, y, w, h):
                if not items:
                    return
                if len(items) == 1:
                    name, size = items[0]
                    rect = scene.addRect(x, y, w, h, pen, QBrush(QColor(ops.COLORS[ops.kind(name)])))
                    rect.setToolTip(f"{name} • {size:,} B")
                    rect.path = root/name
                    if w > 50 and h > 24:
                        label = scene.addSimpleText(chart.fontMetrics().elidedText(name, Qt.TextElideMode.ElideRight, int(w)-8))
                        label.setPos(x+4, y+1)
                        label.path = root/name
                    return
                s = sum(v for _, v in items)
                n, a = 1, items[0][1]
                while a < s/2 and n < len(items)-1:
                    a += items[n][1]
                    n += 1
                r = a/s
                if w > h:
                    tile(items[:n], x, y, w*r, h)
                    tile(items[n:], x+w*r, y, w*(1-r), h)
                else:
                    tile(items[:n], x, y, w, h*r)
                    tile(items[n:], x, y+h*r, w, h*(1-r))
            tile([(k,v) for k,v in parts.most_common(300) if v], 0, 0, 650, 182)
            def clicked(event):
                path = getattr(chart.itemAt(event.pos()), "path", None)
                if path:
                    if path.is_dir():
                        dashboard(page, path, True)
                    else:
                        page.reveal(str(path))
            chart.mouseDoubleClickEvent = clicked
            for key, size in parts.most_common():
                win.row(f"{size:,} B   {key}", root/key)
        else:
            arcs = []
            for name, size in parts.most_common():
                arc = scene.addEllipse(0, 0, 164, 164, pen, QBrush(QColor(ops.COLORS[name])))
                arcs.append((arc, size/max(total, 1)))
                win.row(f"●  {name}   {size:,} B", color=ops.COLORS[name])
            def draw(t):
                start = 0
                for arc, ratio in arcs:
                    arc.setStartAngle(start)
                    span = round(5760*ratio*t)
                    arc.setSpanAngle(span)
                    start += span
            animate(win, draw)
            for title, index in [("Legnagyobb fájlok", 0), ("Legutóbbi módosítások", 1)]:
                win.row("— " + title + " —")
                for name in sorted(data, key=lambda p: data[p][index], reverse=True)[:8]:
                    size, stamp = data[name][:2]
                    win.row(f"{datetime.fromtimestamp(stamp/1e9):%Y-%m-%d %H:%M}   {size:,} B   {name}", root/name)
    win.run(lambda stop: ops.scan(root, stop), show)


def animate(win, draw):
    if not win.page.light.on("fWorkshop") or felulet.quiet_motion():
        draw(1.)
        return
    anim = win.animation = QVariantAnimation(win)
    anim.setStartValue(0.)
    anim.setEndValue(1.)
    anim.setDuration(380)
    anim.valueChanged.connect(draw)
    anim.start()


def timeline(page, root):
    win = Panel(page, "Időgép • kézi állapotfelvételek", root)
    def show(now):
        history = read(page, "timeline").get(str(root), [])
        if len(now) > 20000:
            win.info.setText("Legfeljebb 20 000 fájl rögzíthető. Válassz kisebb mappát.")
            return
        history.append([datetime.now().strftime("%Y-%m-%d %H:%M:%S"), now])
        history = history[-12:]
        put(page, "timeline", str(root), history)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(0, len(history)-1)
        win.box.insertWidget(1, slider)
        def select(n):
            win.list.clear()
            date, old = history[n]
            win.info.setText(f"{date} → most  •  {len(history)} felvétel  •  csak metaadatok")
            for status, name in ops.changes(old, now):
                win.row(f"{status}  •  {name}", root/name if name in now else None)
            if not win.list.count():
                win.row("Nincs változás. Új felvételhez nyisd meg ismét az Időgépet.")
        slider.valueChanged.connect(select)
        select(0)
        def clear():
            if QMessageBox.question(win, "Időgép", "Törlöd a mappa állapotfelvételeit?") == QMessageBox.StandardButton.Yes:
                put(page, "timeline", str(root), None)
                win.close()
        win.button("Felvételek törlése…", clear)
    win.run(lambda stop: ops.scan(root, stop), show)


def search(page, root, saved=None):
    if saved:
        path, query = saved
        root = Path(path)
    else:
        fields = form(page, "Intelligens mappa", [("Fájlnév", "*"), ("Szöveg vagy PDF tartalma", ""),
            ("Címke", ""), ("Legalább ennyi MiB", 0), ("Mentés ezen a néven (opcionális)", "")])
        if not fields:
            return
        pattern, text, tag, minimum, name = fields
        query = [pattern or "*", text, tag, minimum*2**20]
        if name:
            put(page, "search", name, [str(root), query])
    labels = read(page, "labels")
    win = Panel(page, "Intelligens mappa", root)
    def work(stop):
        data = ops.scan(root, stop)
        found, errors = [], 0
        for key, info in data.items():
            if stop():
                break
            try:
                if ops.matches(root/key, query, info, labels.get(str(root/key), [""])[0]):
                    found.append(key)
            except (OSError, subprocess.SubprocessError):
                errors += 1
        return found, errors
    def show(result):
        found, errors = result
        win.info.setText(f"{root} • {len(found)} találat • {errors} olvasási hiba")
        for key in found:
            win.row(key, root/key)
    win.run(work, show)


def pair(page, root, dest=None):
    if not dest:
        other = page.main.second if page.main is page else page.main
        dest = QFileDialog.getExistingDirectory(page, "Célmappa", other.current() if other else str(root))
    if not dest:
        return
    dest = Path(dest)
    if root.resolve().is_relative_to(dest.resolve()) or dest.resolve().is_relative_to(root.resolve()):
        QMessageBox.warning(page, "Mappapár", "Két egymástól független mappát válassz.")
        return
    win = Panel(page, "Összehasonlítás és mappapárosítás", root)
    def show(rows):
        win.info.setText(f"{root} → {dest}   •   {len(rows)} eltérés")
        for status, name in rows:
            win.row(f"{status}   •   {name}", (dest if status == "Csak a célban" else root)/name,
                    "#339fd3" if status == "Csak a forrásban" else "#cf8734" if "újabb" in status else "#af78da")
        win.button("Mappapár megjegyzése", lambda: put(page, "pairs", str(root), str(dest)))
        if any(s == "Csak a forrásban" for s, _ in rows):
            win.plan(dest, [(n,n) for s,n in rows if s == "Csak a forrásban"])
    win.run(lambda stop: ops.compare(root, dest, stop), show)


def view(page, root, mode):
    win = Panel(page, mode, root)
    labels = read(page, "labels")
    if mode == "Kitekintő":
        win.resize(430, 340)
        win.setWindowFlag(Qt.WindowType.Tool)
        win.show()
        def visit(folder):
            try:
                paths = sorted((p for p in folder.iterdir() if not p.name.startswith(".") and not p.is_symlink() and not rejtett.hidden(p)),
                               key=lambda p: (not p.is_dir(), p.name.casefold()))
            except OSError as exc:
                win.info.setText(str(exc))
                return
            win.list.clear()
            win.info.setText(str(folder))
            if folder != root:
                win.row("↑  Vissza", folder.parent)
            for path in paths:
                win.row(("▸  " if path.is_dir() else "") + path.name, path)
        def activate(item):
            path = Path(item.data(ROLE))
            if path.is_dir():
                visit(path)
            else:
                win.open_item(item)
        win.list.itemActivated.disconnect(win.open_item)
        win.list.itemActivated.connect(activate)
        visit(root)
        return
    if mode == "Galériafal":
        from .elokep import make_thumb, kind_of
        win.list.setViewMode(Files.ViewMode.IconMode)
        win.list.setResizeMode(Files.ResizeMode.Adjust)
        win.list.setIconSize(QSize(190, 160))
        win.list.setWordWrap(True)
        def gallery(stop):
            images = []
            for path in root.iterdir():
                if stop() or len(images) >= 150:
                    break
                if not path.name.startswith(".") and not path.is_symlink() and path.is_file() and not rejtett.hidden(path):
                    if kind_of(str(path)):
                        image = make_thumb(str(path))
                    elif path.suffix.lower() == ".pdf" and shutil.which("pdftoppm"):
                        preview = subprocess.run(["pdftoppm", "-singlefile", "-scale-to", "220", "-png",
                                                  str(path)], timeout=12, capture_output=True)
                        image = QImage.fromData(preview.stdout)
                    elif path.suffix.lower()[1:] in ops.TEXT:
                        with path.open("rb") as stream:
                            text = stream.read(1024).decode("utf8", "replace")
                        image = QImage(180, 214, QImage.Format.Format_RGB32)
                        image.fill(QColor("#faf8f2"))
                        painter = QPainter(image)
                        painter.drawText(image.rect().adjusted(8,8,-8,-8), Qt.TextFlag.TextWordWrap, text)
                        painter.end()
                    else:
                        continue
                    if image is not None and not image.isNull():
                        images.append((path, image))
            return images
        def display(images):
            win.info.setText(f"{root} • {len(images)} előnézet (legfeljebb 150)")
            for path, image in images:
                item = win.row(path.name, path)
                item.setIcon(QIcon(QPixmap.fromImage(image)))
                item.setSizeHint(QSize(max(115, min(200, int(160*image.width()/image.height()))), 207))
        win.run(gallery, display)
        return
    def show(data):
        rows = []
        for name, info in data.items():
            label, color = labels.get(str(root/name), ("", None))
            rows.append((ops.group(mode, name, info, label), name, color))
        win.list.setViewMode(Files.ViewMode.IconMode)
        win.list.setMovement(Files.Movement.Static)
        win.list.setResizeMode(Files.ResizeMode.Adjust)
        win.list.setIconSize(QSize(44, 44))
        win.list.setWordWrap(True)
        last = None
        for group, name, color in sorted(rows):
            if last != group:
                header = win.row("—  " + group + "  —", color=color)
                header.setSizeHint(QSize(win.list.viewport().width()-26, 34))
                header.setFlags(Qt.ItemFlag.NoItemFlags)
                last = group
            item = win.row(name, root/name, color)
            item.setSizeHint(QSize(118, 94))
            item.setIcon(win.style().standardIcon(win.style().StandardPixmap.SP_FileIcon))
        animate(win, lambda t: win.list.setSpacing(round((1-t)*12)))
    win.run(lambda stop: ops.scan(root, stop, False), show)


def organize(page, root, mode):
    win = Panel(page, "Rendszerezés • új másolatok", root)
    labels = read(page, "labels")
    def show(data):
        pairs = []
        for name, info in data.items():
            label = labels.get(str(root/name), [""])[0]
            category = ops.group(mode, name, info, label)
            if category in ("", ".", "..") or "/" in category or category.startswith("."):
                win.row("Érvénytelen kategória: " + category)
                continue
            target = Path(category)/name
            if (root/target).exists():
                win.row("Kimarad • " + str(target))
            else:
                win.row(f"{name}  →  {target}", root/name)
                pairs.append((name, target))
        win.plan(root, pairs)
    win.run(lambda stop: ops.scan(root, stop, False), show)


def tag(page, paths):
    name, ok = QInputDialog.getText(page, "Színes címke", "Név (üresen eltávolítja)")
    if not ok:
        return
    name = name.strip()
    if name:
        color = QColorDialog.getColor(QColor("#438fec"), page)
        if not color.isValid():
            return
    for p in paths:
        put(page, "labels", p, [name, color.name()] if name else None)
    for pane in (page.main, page.main.second):
        if pane:
            pane.icons.labels = read(page, "labels")
            pane.icons.viewport().update()


def shelf(page, name, paths):
    if not name:
        name, ok = QInputDialog.getText(page, "Új polc", "Polc neve")
        if not ok or not name.strip():
            return
        name = name.strip()
    def add():
        old = read(page, "shelves").get(name, [])
        put(page, "shelves", name, list(dict.fromkeys(old + paths)))
    if name not in read(page, "shelves"):
        add()
    win = Panel(page, "Polc • " + name, name)
    def refresh():
        win.list.clear()
        for p in read(page, "shelves").get(name, []):
            win.row(p, p)
    def remove():
        selected = {i.data(ROLE) for i in win.list.selectedItems()}
        left = [p for p in read(page, "shelves").get(name, []) if p not in selected]
        put(page, "shelves", name, left or None)
        refresh()
    refresh()
    if paths:
        win.button("Fájlkezelő kijelölésének hozzáadása", lambda: (add(), refresh()))
    win.button("Kijelöltek levétele a polcról", remove)
    main = getattr(page.ctrl, "shelf", None)
    if main and main.enabled():
        win.button("Átadás a Kapocs polcnak", lambda: main.add(read(page, "shelves").get(name, []), show=True))


def note(page, root):
    key = str(root)
    text, stamp = read(page, "notes").get(key, ["", 0])
    win = Panel(page, "Mappajegyzet", root)
    win.list.hide()
    editor = QPlainTextEdit()
    editor.setPlainText(text)
    editor.setPlaceholderText("Jegyzet, teendők…")
    enabled = QCheckBox("Emlékeztető a fájlkezelőben")
    enabled.setChecked(bool(stamp))
    date = QDateTimeEdit(QDateTime.fromSecsSinceEpoch(stamp) if stamp else QDateTime.currentDateTime().addSecs(3600))
    date.setCalendarPopup(True)
    for widget in (editor, enabled, date):
        win.box.addWidget(widget)
    def save():
        value = editor.toPlainText()
        put(page, "notes", key, [value, date.dateTime().toSecsSinceEpoch() if enabled.isChecked() else 0] if value else None)
        win.close()
    win.button("Mentés", save)


def reminders(page):
    if getattr(page.ctrl, "locked", False):
        return
    for key, (text, stamp) in read(page, "notes").items():
        if stamp and stamp <= QDateTime.currentSecsSinceEpoch():
            put(page, "notes", key, [text, 0])
            message = QMessageBox(page)
            message.setTextFormat(Qt.TextFormat.PlainText)
            message.setText(key + "\n" + text)
            message.setWindowTitle("Mappajegyzet")
            message.open()


def downloads(page, paths):
    win = Panel(page, "Letöltési előzmények", "A Kapocs letöltési listája • csak a forrás gépneve látható")
    for item in page.ctrl.downloads.items:
        path = getattr(item, "path", "")
        if path and (path in paths or not paths and Path(path).parent == Path(page.current())):
            try:
                host = urlsplit(getattr(item, "url", "")).hostname
            except ValueError:
                host = None
            date = datetime.fromtimestamp(getattr(item, "ended", 0) or item.added)
            win.row(f"{date:%Y-%m-%d %H:%M}   {host or '—'}   {Path(path).name}", path)
    if not win.list.count():
        win.row("Nincs hozzá tartozó bejegyzés.")


def phones(page):
    win = Panel(page, "Telefon mint meghajtó", "A KDE Connectben már csatolt tárhelyek")
    kdc = getattr(page.ctrl, "kdc", None)
    for did, name in (kdc.sftp_devices() if kdc else []):
        state = kdc.sftp_status(did)
        if state["mounted"] and state["point"]:
            for folder in state["dirs"] or [state["point"]]:
                win.button(f"{name} • {folder}", lambda f=folder, n=name, r=state["point"], d=did:
                           page.ctrl.window.open_folder(f, n, root=r, key=f"kdc:{d}"))
    if win.box.count() == 2:
        win.row("Előbb csatold a tárhelyet a Telefon oldalon.")


def process(page, paths, preset=None):
    if not preset:
        result = form(page, "Új műveletsor", [("Név", ""), ("Sorszám előtti szöveg", "Kapocs-"),
                      ("Max. szélesség, PNG (0 = eredeti)", 0), ("ZIP-be csomagolás", True)])
        if not result:
            return
        name, *preset = result
        if not preset[0] or "/" in preset[0]:
            QMessageBox.warning(page, "Műveletsor", "Adj meg érvényes előtagot.")
            return
        if name:
            put(page, "recipes", name, preset)
    dest = QFileDialog.getExistingDirectory(page, "Új fájlok helye", page.current())
    if not dest:
        return
    win = Panel(page, "Műveletsor", dest)
    prefix, width, archive = preset
    for i, p in enumerate(paths, 1):
        win.row(f"{p} → {prefix}{i:03d}" + (".png" if width else Path(p).suffix))
    def start():
        button.setEnabled(False)
        win.run(lambda stop: ops.recipe(list(map(Path, paths)), dest, prefix, width, archive),
                lambda n: win.info.setText(f"{n} kimenet elkészült • {dest}"), True)
    button = win.button(f"Indítás • {width or 'eredeti'} " + (prefix + ".zip" if archive else ""), start)


def menu(parent, page, paths, folder):
    root = Path(folder)
    m = parent.addMenu("Fájlműhely")
    def action(menu, title, function, *args):
        menu.addAction(title, lambda checked=False: function(page, *args))
    action(m, "Mappaműszerfal", dashboard, root, False)
    action(m, "Tárhelytérkép", dashboard, root, True)
    action(m, "Kitekintő", view, root, "Kitekintő")
    action(m, "Galériafal", view, root, "Galériafal")
    action(m, "Időgép • állapot rögzítése", timeline, root)
    action(m, "Mappajegyzet és emlékeztető", note, root)
    if paths:
        action(m, "Színes címke…", tag, paths)
    m.addSeparator()
    searches = m.addMenu("Intelligens mappák")
    action(searches, "Új keresés…", search, root)
    for name, query in read(page, "search").items():
        action(searches, name, search, root, query)
    groups = m.addMenu("Mágneses csoportok")
    rules = m.addMenu("Rendszerezés másolatokkal")
    for mode in ("Típus", "Méret", "Dátum", "Címke"):
        action(groups, mode, view, root, mode)
        action(rules, mode, organize, root, mode)
    action(m, "Mappák összehasonlítása…", pair, root)
    target = read(page, "pairs").get(str(root))
    if target:
        action(m, "Párosított mappa → " + target, pair, root, target)
    shelves = m.addMenu("Névvel mentett polcok")
    action(shelves, "Új polc…", shelf, "", paths)
    for name in read(page, "shelves"):
        action(shelves, name, shelf, name, paths)
    if paths and all(Path(p).is_file() and not Path(p).is_symlink() for p in paths):
        recipes = m.addMenu("Műveletsorok")
        action(recipes, "Új műveletsor…", process, paths)
        for name, preset in read(page, "recipes").items():
            action(recipes, name, process, paths, preset)
    action(m, "Telefon mint meghajtó", phones)
    action(m, "Letöltési előzmények", downloads, paths)


class FolderLayers(QObject):
    ready = pyqtSignal(str, object)

    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.cache = {}
        self.pool = QThreadPool(self)
        self.pool.setMaxThreadCount(2)
        self.ready.connect(self.loaded)

    def loaded(self, path, values):
        self.cache[path] = (time.monotonic(), values)
        if len(self.cache) > 512:
            self.cache.pop(next(iter(self.cache)))
        self.page.icons.viewport().update()

    def paint(self, painter, index, rect):
        path = index.model().filePath(index)
        label = self.page.icons.labels.get(path)
        if label:
            painter.fillRect(rect.x()+4, rect.y()+4, 12, 12, QColor(label[1]))
        if not self.page.light.on("fComposition") or not index.model().isDir(index):
            return
        stamp, values = self.cache.get(path, (-100., {}))
        if time.monotonic() - stamp > 30 and self.pool.activeThreadCount() < 2:
            def worker():
                counts = Counter()
                try:
                    if not Path(path).is_symlink():
                        hidden = rejtett.names(path)
                        with os.scandir(path) as entries:
                            for n, entry in enumerate(entries):
                                if n >= 1000:
                                    break
                                if entry.name not in hidden and not entry.name.startswith(".") and entry.is_file(follow_symlinks=False):
                                    counts[ops.kind(entry.name)] += entry.stat(follow_symlinks=False).st_size
                except OSError:
                    pass
                self.ready.emit(path, counts)
            self.cache[path] = (time.monotonic(), values)
            self.pool.start(worker)
        total = sum(values.values())
        if total:
            width = self.page.icons.iconSize().width()
            x = rect.center().x() - width//3
            y = rect.top() + width*2//3
            for key, size in values.items():
                color = QColor(ops.COLORS[key])
                color.setAlpha(175)
                h = round((width//3)*min(1, .2 + math.log2(total+1)/40)*size/total)
                painter.fillRect(x, y-h, width*2//3, h, color)
                y -= h


def setup(page):
    page.icons.labels = read(page, "labels")
    page.icons.folder_layers = FolderLayers(page)
    if page.main is page:
        timer = QTimer(page)
        timer.timeout.connect(lambda: reminders(page))
        timer.start(30000)
