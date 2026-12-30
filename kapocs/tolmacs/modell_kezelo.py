"""AI-modellek: a tolmács letölthető részeinek ablaka, és a háttérben futó letöltések."""
import threading

from PyQt6.QtCore import QObject, Qt, QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices, QIcon
from PyQt6.QtWidgets import (QFrame, QGridLayout, QHBoxLayout, QLabel, QProgressBar, QPushButton, QScrollArea, QSizePolicy, QVBoxLayout,
                             QWidget)

from ..common import lucide_pixmap
from ..elemek import confirm
from ..nyelv import tr
from ..uveglap import icon_ink
from ..uvegkerdes import MARGINS, GlassDialog
from . import modellek


def size_text(count) -> str:
    """A letöltések mérete, ahogy a forrásuk is számolja (1 MB = 1 000 000 bájt)."""
    return f"{count / 1e9:.1f} GB".replace(".", ",") if count >= 1e9 else f"{count / 1e6:.0f} MB"


class Downloads(QObject):
    """Egyszerre egy rész települ, a többi sorban áll. Az ablak bezárása nem szakítja meg."""
    changed = pyqtSignal()
    finished = pyqtSignal(str, str)                      # (rész, hibaüzenet vagy üres)
    _step = pyqtSignal(str, float, float, str)
    _over = pyqtSignal(str, str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.queue, self.job, self.now, self.errors, self.removing = [], None, (0.0, 1.0, ""), {}, ""
        self.thread = None
        self._step.connect(self._stepped)
        self._over.connect(self._ended)

    @property
    def busy(self) -> str:
        return self.job.model.key if self.job is not None else ""

    def add(self, keys):
        for key in keys:
            if key != self.busy and key not in self.queue:
                self.errors.pop(key, None)
                self.queue.append(key)
        self._next()
        self.changed.emit()

    def cancel(self, key):
        """A letöltött rész megmarad, a Letöltés onnan folytatja."""
        if key == self.busy:
            self.job.cancel()
        elif key in self.queue:
            self.queue.remove(key)
            self.changed.emit()

    def remove(self, key):
        """Eltávolítás a háttérben: a sok apró fájl törlése lassabb gépen eltarthat."""
        if self.removing or self.busy:
            return
        self.removing = key
        threading.Thread(target=self._removed, args=(key,), name="kapocs-tolmacs-torles", daemon=True).start()
        self.changed.emit()

    def _removed(self, key):
        try:
            modellek.remove(key)
            problem = ""
        except (OSError, RuntimeError) as error:
            problem = str(error)
        self._over.emit(key, problem)

    def _next(self):
        if self.job is not None or self.removing or not self.queue:
            return
        key = self.queue.pop(0)
        self.now = (0.0, 1.0, "Előkészítés…")
        self.job = modellek.Install(modellek.BY_KEY[key], lambda done, total, text: self._step.emit(key, float(done), float(total), text))
        self.thread = threading.Thread(target=self._work, args=(self.job,), name="kapocs-tolmacs-letoltes", daemon=True)
        self.thread.start()

    def _work(self, job):
        try:
            job.run()
            problem = ""
        except modellek.Cancelled:
            problem = "Megszakítva. A Letöltés gombbal onnan folytatható, ahol tartott."
        except RuntimeError as error:
            problem = str(error)
        except Exception as error:                       # noqa: BLE001 – a sor ne akadjon el
            problem = f"{type(error).__name__}: {error}"
        try:
            self._over.emit(job.model.key, problem)
        except RuntimeError:                             # közben kilépett a Kapocs
            pass

    def _stepped(self, key, done, total, text):
        if key == self.busy:
            self.now = (done, total or 1.0, text)
            self.changed.emit()

    def _ended(self, key, problem):
        if key == self.removing:
            self.removing = ""
        else:
            self.job = self.thread = None
            if problem and key == "motor":               # nélküle a sor többi része sem települhet
                self.queue.clear()
        if problem:
            self.errors[key] = problem
        else:
            self.errors.pop(key, None)
        self._next()
        self.changed.emit()
        self.finished.emit(key, problem)

    def shutdown(self):
        self.blockSignals(True)
        self.queue.clear()
        if self.job is not None:
            self.job.cancel()
        if self.thread is not None:
            self.thread.join(3)


def scroll_style() -> str:
    return """QDialog#glassDialog QScrollArea, QDialog#glassDialog QScrollArea > QWidget > QWidget {background:transparent; border:0;}
        QDialog#glassDialog QFrame#row {background:rgba(255,255,255,30); border:1px solid rgba(255,255,255,70); border-radius:12px;}
        QDialog#glassDialog QFrame#row QPushButton {padding:3px 12px; border-radius:12px;}"""


class Needed(GlassDialog):
    """Mi hiányzik az indításhoz: név, méret, licenc, forrás. Csak a gombra kezd letölteni."""

    def __init__(self, parent, keys):
        super().__init__(parent, bare=True)
        self.setWindowTitle(tr("Élő tolmács – hiányzó részek"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*MARGINS)
        lay.setSpacing(10)
        lay.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)
        title = QLabel("Letölthető részek kellenek hozzá")
        title.setObjectName("glassTitle")
        lay.addWidget(title)
        about = QLabel("Ezek nincsenek a Kapocsban. Egyszer kell letölteni őket, utána internet nélkül is működik.")
        about.setWordWrap(True)
        about.setFixedWidth(500)
        lay.addWidget(about)
        found = [modellek.BY_KEY[k] for k in keys]
        labels = [title, about]
        for m in found:
            text = QLabel(f"<b>{tr(m.title)}</b> – {size_text(m.size)}<br>{tr('Licenc:')} {tr(m.licence)}<br>"
                          f"{tr('Forrás:')} {m.source.removeprefix('https://')}")
            text.setTextFormat(Qt.TextFormat.RichText)
            text.setWordWrap(True)
            text.setFixedWidth(500)
            lay.addWidget(text)
            labels.append(text)
        row = QHBoxLayout()
        self.total = QLabel(f"{tr('Összesen:')} {size_text(sum(m.size for m in found))}")
        row.addWidget(self.total, 1)
        self.go, self.no = QPushButton("Letöltés"), QPushButton("Most nem")
        self.own_look(self.go, self.no)
        self.go.clicked.connect(self.accept)
        self.no.clicked.connect(self.reject)
        self.go.setDefault(True)
        row.addWidget(self.go)
        row.addWidget(self.no)
        lay.addLayout(row)
        self.shade(self.total, *labels)


class Row(QFrame):
    """Egy letölthető rész sora."""

    def __init__(self, window, model):
        super().__init__()
        self.window_, self.model = window, model
        self.setObjectName("row")
        grid = QGridLayout(self)
        grid.setContentsMargins(12, 8, 10, 8)
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(2)
        self.name = QLabel(tr(model.title))
        self.name.setStyleSheet("font-weight:600;")
        self.state = QLabel()
        self.state.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.about = QLabel()
        self.about.setTextFormat(Qt.TextFormat.PlainText)
        self.about.setWordWrap(True)
        self.about.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.bar = QProgressBar()
        self.bar.setTextVisible(False)
        self.play = self._button("", window.sample, "Hangpróba")
        self.link = self._button("", lambda _key: QDesktopServices.openUrl(QUrl(model.source)), "A forrás és a licenc megnyitása a böngészőben")
        self.act = self._button("", window.act)
        self.drop = self._button("Eltávolítás", window.remove)
        self.play.setVisible(model.group == "hang")
        grid.addWidget(self.name, 0, 0)
        grid.addWidget(self.state, 0, 1)
        for n, button in enumerate((self.play, self.link, self.act, self.drop)):
            grid.addWidget(button, 0, 2 + n)
        grid.addWidget(self.about, 1, 0, 1, 6)
        grid.addWidget(self.bar, 2, 0, 1, 6)
        grid.setColumnStretch(0, 1)
        window.own_look(self.play, self.link, self.act, self.drop)

    def _button(self, text, action, tip=""):
        button = QPushButton(text)
        button.setAutoDefault(False)
        button.setToolTip(tip)
        button.setAccessibleName(tr(tip or text))
        button.clicked.connect(lambda: action(self.model.key))
        return button

    def refresh(self):
        key, jobs = self.model.key, self.window_.jobs
        state, active, waiting = modellek.state(key), jobs.busy == key, key in jobs.queue
        ink = icon_ink()
        for button, name in ((self.play, "play"), (self.link, "external-link")):
            mark = lucide_pixmap(name, 48, ink, raw=True)
            button.setIcon(QIcon(mark) if mark is not None else QIcon())
        self.play.setEnabled(modellek.usable(key) and modellek.usable("motor") and not jobs.removing)
        text = tr(self.model.note) + (" · " if self.model.note else "") + f"{tr('Licenc:')} {tr(self.model.licence)}"
        problem = jobs.errors.get(key, "")
        self.about.setText(f"{tr(problem)}\n{text}" if problem else text)
        self.bar.setVisible(active)
        if active:
            done, total, step = jobs.now
            self.bar.setRange(0, 1000 if done < total and done else 0)
            self.bar.setValue(round(1000 * done / total))
            self.state.setText(f"{size_text(done)} / {size_text(total)}" if 0 < done < total else tr(step))
        elif waiting:
            self.state.setText(tr("Sorban áll"))
        elif jobs.removing == key:
            self.state.setText(tr("Eltávolítás…"))
        else:
            self.state.setText({"": size_text(self.model.size), "kesz": "✓ " + tr("Telepítve"), "regi": tr("Frissíthető")}[state])
        self.act.setText(tr("Mégse") if active or waiting else {"": tr("Letöltés"), "regi": tr("Frissítés")}.get(state, ""))
        self.act.setVisible(active or waiting or state != "kesz")
        self.act.setEnabled(jobs.removing != key)
        self.drop.setVisible(bool(state) and not active and not waiting)
        self.drop.setEnabled(not jobs.busy and not jobs.removing)


class Manager(GlassDialog):
    """A letölthető részek szakaszokban; a méret, a licenc és a forrás a letöltés előtt látszik."""

    def __init__(self, owner, parent):
        super().__init__(parent, bare=True)
        self.owner, self.jobs = owner, owner.downloads
        self.setAttribute(Qt.WidgetAttribute.WA_QuitOnClose, False)
        self.setWindowModality(Qt.WindowModality.NonModal)
        self.setWindowTitle(tr("AI-modellek"))
        lay = QVBoxLayout(self)
        lay.setContentsMargins(*MARGINS)
        lay.setSpacing(8)
        head = QHBoxLayout()
        self.title = QLabel("AI-modellek")
        self.title.setObjectName("glassTitle")
        self.shut = QPushButton("Bezárás")
        self.shut.clicked.connect(self.close)
        self.shut.setAutoDefault(False)
        head.addWidget(self.title, 1)
        head.addWidget(self.shut)
        lay.addLayout(head)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        inside = QWidget()
        rows = QVBoxLayout(inside)
        rows.setContentsMargins(0, 0, 8, 0)
        rows.setSpacing(6)
        self.rows, heads = {}, []
        for group, name in modellek.GROUPS:
            label = QLabel(tr(name).upper())
            label.setStyleSheet("font-weight:700; letter-spacing:1px; padding-top:6px;")
            rows.addWidget(label)
            heads.append(label)
            for model in modellek.MODELS:
                if model.group == group:
                    self.rows[model.key] = Row(self, model)
                    rows.addWidget(self.rows[model.key])
        rows.addStretch(1)
        area.setWidget(inside)
        lay.addWidget(area, 1)
        foot = QHBoxLayout()
        self.room = QLabel()
        self.leftover = QPushButton("Félkész letöltések törlése")
        self.leftover.clicked.connect(self._clear)
        self.folder = QPushButton("Tárhely kezelése")
        self.folder.setToolTip("A tolmács mappájának megnyitása")
        self.folder.clicked.connect(self._open_folder)
        foot.addWidget(self.room, 1)
        foot.addWidget(self.leftover)
        foot.addWidget(self.folder)
        lay.addLayout(foot)
        for button in (self.leftover, self.folder):
            button.setAutoDefault(False)
        self.own_look(self.shut, self.leftover, self.folder)
        self.shade(self.title, self.room, *heads)
        self.jobs.changed.connect(self.refresh)
        self.jobs.finished.connect(self._measure)
        self.resize(690, 640)
        self.refresh()
        self._measure()

    def apply_ink(self):
        super().apply_ink()
        self.setStyleSheet(self.styleSheet() + scroll_style())
        if hasattr(self, "rows"):
            self.refresh()

    def refresh(self):
        for row in self.rows.values():
            row.refresh()

    def _measure(self, *_):
        used, half = modellek.used(), 0 if self.jobs.busy else modellek.leftovers()
        self.room.setText(f"{tr('Összes hely:')} {size_text(used)}")
        self.leftover.setVisible(half > 0)

    def showEvent(self, event):
        super().showEvent(event)
        self.refresh()
        self._measure()

    # --- gombok
    def act(self, key):
        if key == self.jobs.busy or key in self.jobs.queue:
            self.jobs.cancel(key)
            return
        if self.owner.engine.process is not None and modellek.state(key):
            self._say("Előbb állítsd le a tolmácsot.")
            return
        if key == "cuda" and not confirm(self, "Az NVIDIA zárt forráskódú könyvtárát tölti le a PyPI-ról. A telepítésével elfogadod az NVIDIA CUDA "
                                         "Toolkit licencfeltételeit; a feltételek a sor hivatkozásán nyílnak meg.\n\nLetöltsem?"):
            return
        first = ["motor"] if key != "motor" and modellek.BY_KEY[key].group in ("forditas", "gyorsitas") and not modellek.usable("motor") else []
        self.jobs.add([*first, key])

    def remove(self, key):
        if self.owner.engine.process is not None:
            self._say("Előbb állítsd le a tolmácsot.")
            return
        if confirm(self, tr("Eltávolítod: {név}?").format(név=tr(modellek.BY_KEY[key].title)) + "\n\n" +
                   tr("Később újra letölthető.")):
            self.jobs.remove(key)

    def sample(self, key):
        self.owner.engine.sample(key)

    def _say(self, text):
        self.room.setText(tr(text))

    def _clear(self):
        if not self.jobs.busy:
            modellek.clear_leftovers()
            self._measure()

    def _open_folder(self):
        modellek.base().mkdir(parents=True, exist_ok=True)
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(modellek.base())))


def ask_for(parent, keys) -> bool:
    dialog = Needed(parent, keys)
    try:
        return dialog.exec() == Needed.DialogCode.Accepted
    finally:
        dialog.deleteLater()
