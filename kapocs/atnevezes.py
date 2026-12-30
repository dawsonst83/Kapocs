"""Tömeges átnevezés (Shift+F6): minta, keresés–csere, sorszám, dátum, kis-/nagybetű – élő előnézettel.

A minta jelei: {név} (az eredeti név kiterjesztés nélkül, a keresés–csere után), {sorszám},
{dátum} (a fájl módosítási napja: 2026-12-11), {idő} (14-30-05). A kiterjesztés megmarad.
Csak akkor nevez át, ha minden sor rendben (nincs ütközés, üres vagy tiltott név); az átnevezés két
lépésben, ideiglenes neveken át történik, így a láncok (1→2, 2→3) sem írják felül egymást.
"""
import os
import re
import uuid
from datetime import datetime

from .common import *  # noqa: F401,F403
from .elemek import *  # noqa: F401,F403
from . import nyelv
from PyQt6.QtWidgets import QComboBox, QFormLayout, QTableWidget, QTableWidgetItem, QHeaderView  # noqa: E402

CASES = (("", "Változatlan"), ("lower", "kisbetűs"), ("upper", "NAGYBETŰS"), ("title", "Szavak Eleje Nagy"))
SORTS = (("name", "név szerint"), ("date", "dátum szerint (legrégebbi elöl)"), ("given", "a kijelölés sorrendjében"))
BAD_CHARS = set('/\0')
TOKENS = {"hu": ("{név}", "{sorszám}", "{dátum}", "{idő}"), "en": ("{name}", "{number}", "{date}", "{time}"),
          "de": ("{Name}", "{Nummer}", "{Datum}", "{Zeit}")}      # bármelyik nyelvű jel mindig érvényes


def natural_key(s: str):
    """„kép2” a „kép10” előtt."""
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", s)]


def order(paths, how="name"):
    if how == "date":
        def mt(p):
            try:
                return os.path.getmtime(p)
            except OSError:
                return 0
        return sorted(paths, key=lambda p: (mt(p), natural_key(os.path.basename(p))))
    if how == "name":
        return sorted(paths, key=lambda p: natural_key(os.path.basename(p)))
    return list(paths)


def _case(s: str, how: str) -> str:
    return s.lower() if how == "lower" else s.upper() if how == "upper" else s.title() if how == "title" else s


def new_name(path: str, i: int, pattern="{név}", find="", replace="", regex=False, case="", start=1,
             digits=3) -> str:
    """Egy fájl új neve (csak a név, mappa nélkül). ValueError: hibás reguláris kifejezés."""
    base = os.path.basename(path)
    stem, ext = os.path.splitext(base) if not os.path.isdir(path) else (base, "")
    if find:
        stem = re.sub(find, replace, stem) if regex else stem.replace(find, replace)
    try:
        when = datetime.fromtimestamp(os.path.getmtime(path))
    except OSError:
        when = datetime.now()
    values = (stem, str(start + i).zfill(max(1, digits)), f"{when:%Y-%m-%d}", f"{when:%H-%M-%S}")
    known = {token: value for tokens in TOKENS.values() for token, value in zip(tokens, values)}
    out = re.sub(r"\{\w+\}", lambda m: known.get(m[0], m[0]), pattern or "{név}")
    return _case(out, case).strip() + ext


def plan(paths, sort="name", **opts) -> list:
    """[(régi út, új út, hiba)] – hiba üres, ha a sor rendben van."""
    ordered = order(paths, sort)
    try:
        names = [new_name(p, i, **opts) for i, p in enumerate(ordered)]
    except re.error as e:
        return [(p, p, f"hibás keresőkifejezés: {e}") for p in ordered]
    moving = {os.path.normpath(p) for p in ordered}
    out, seen = [], {}
    for p, n in zip(ordered, names):
        target = os.path.join(os.path.dirname(p), n)
        err = ""
        if not os.path.splitext(n)[0] or n in (".", ".."):
            err = "üres név"
        elif BAD_CHARS & set(n):
            err = "tiltott jel a névben (/)"
        elif os.path.normpath(target) in seen:
            err = "ugyanez a név kétszer"
        elif os.path.lexists(target) and os.path.normpath(target) not in moving:
            err = "már van ilyen nevű fájl"
        seen[os.path.normpath(target)] = True
        out.append((p, target, err))
    return out


def apply(rows) -> list:
    """Átnevezés két lépésben (ideiglenes nevekkel). Visszaad: hibalista (üres = minden rendben).
    Ha menet közben hiba van, a már átnevezetteket visszanevezi."""
    todo = [(a, b) for a, b, err in rows if not err and os.path.normpath(a) != os.path.normpath(b)]
    if any(err for _a, _b, err in rows):
        return ["Van hibás sor – nem neveztem át semmit."]
    tag = uuid.uuid4().hex[:8]
    temp, done = [], []
    try:
        for i, (a, b) in enumerate(todo):
            t = os.path.join(os.path.dirname(a), f".kapocs-atnevezes-{tag}-{i}")
            os.rename(a, t)
            temp.append((a, t, b))
        for a, t, b in temp:
            if os.path.lexists(b):
                raise OSError(f"közben létrejött: {os.path.basename(b)}")
            os.rename(t, b)
            done.append((a, t, b))
    except OSError as e:
        for a, t, b in reversed(done):                    # vissza: új → ideiglenes
            try:
                os.rename(b, t)
            except OSError:
                pass
        for a, t, _b in reversed(temp):                   # ideiglenes → eredeti
            try:
                os.rename(t, a)
            except OSError:
                pass
        return [f"Nem sikerült, minden visszaállt: {getattr(e, 'strerror', None) or e}"]
    return []


class BulkRenameDialog(QDialog):
    """A kijelölt fájlok tömeges átnevezése, élő előnézettel (Régi név → Új név)."""

    def __init__(self, paths, parent=None):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.paths = [p for p in paths if os.path.lexists(p)]
        self.rows = []
        self.setWindowTitle(f"Tömeges átnevezés – {len(self.paths)} elem")
        self.resize(820, 560)
        lay = QVBoxLayout(self)
        form = QFormLayout()
        self.pattern = QLineEdit(TOKENS[nyelv.language][0])
        self.pattern.setToolTip("Jelek: {név} · {sorszám} · {dátum} (módosítás napja) · {idő}\n"
                                "Pl. Nyaralás {sorszám} – vagy {dátum} {név}")
        form.addRow("Új név minta:", self.pattern)
        tokens = QHBoxLayout()
        for t in TOKENS[nyelv.language]:
            b = QPushButton(t)
            b.setFlat(True)
            b.clicked.connect(lambda _=False, t=t: self.pattern.insert(t))
            tokens.addWidget(b)
        tokens.addStretch(1)
        form.addRow("", tokens)
        fr = QHBoxLayout()
        self.find = QLineEdit()
        self.find.setPlaceholderText("Keresés (a régi névben)")
        self.repl = QLineEdit()
        self.repl.setPlaceholderText("Csere erre")
        self.regex = QCheckBox("reguláris kif.")
        fr.addWidget(self.find, 1)
        fr.addWidget(self.repl, 1)
        fr.addWidget(self.regex)
        form.addRow("Keresés – csere:", fr)
        nr = QHBoxLayout()
        self.start = QSpinBox()
        self.start.setRange(0, 999999)
        self.start.setValue(1)
        self.digits = QSpinBox()
        self.digits.setRange(1, 8)
        self.digits.setValue(3)
        self.digits.setSuffix(" jegy")
        self.sort = QComboBox()
        for k, t in SORTS:
            self.sort.addItem(t, k)
        nr.addWidget(QLabel("kezdés:"))
        nr.addWidget(self.start)
        nr.addWidget(self.digits)
        nr.addSpacing(16)
        nr.addWidget(QLabel("sorrend:"))
        nr.addWidget(self.sort)
        nr.addStretch(1)
        form.addRow("Sorszám:", nr)
        self.case = QComboBox()
        for k, t in CASES:
            self.case.addItem(t, k)
        form.addRow("Kis-/nagybetű:", self.case)
        lay.addLayout(form)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels(["Régi név", "Új név"])
        self.table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        lay.addWidget(self.table, 1)
        self.info = QLabel()
        self.info.setWordWrap(True)
        lay.addWidget(self.info)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        self.ok = bb.button(QDialogButtonBox.StandardButton.Ok)
        self.ok.setText("Átnevezés")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        for w in (self.pattern, self.find, self.repl):
            w.textChanged.connect(self.refresh)
        for w in (self.start, self.digits):
            w.valueChanged.connect(self.refresh)
        for w in (self.sort, self.case):
            w.currentIndexChanged.connect(self.refresh)
        self.regex.toggled.connect(self.refresh)
        self.refresh()

    def options(self) -> dict:
        return dict(sort=self.sort.currentData(), pattern=self.pattern.text(), find=self.find.text(),
                    replace=self.repl.text(), regex=self.regex.isChecked(), case=self.case.currentData(),
                    start=self.start.value(), digits=self.digits.value())

    def refresh(self, *_):
        self.rows = plan(self.paths, **self.options())
        self.table.setRowCount(len(self.rows))
        bad = changed = 0
        for r, (a, b, err) in enumerate(self.rows):
            old = QTableWidgetItem(os.path.basename(a))
            new = QTableWidgetItem(os.path.basename(b) + (f"   ⚠ {err}" if err else ""))
            if err:
                bad += 1
                new.setForeground(QColor("#D9453A"))
            elif os.path.basename(a) != os.path.basename(b):
                changed += 1
                f = new.font()
                f.setBold(True)
                new.setFont(f)
            self.table.setItem(r, 0, old)
            self.table.setItem(r, 1, new)
        self.ok.setEnabled(bad == 0 and changed > 0)
        self.info.setText(f"⚠ {bad} sor hibás – javítsd, és csak utána nevezhető át." if bad
                          else f"{changed} elem kap új nevet." if changed else "Nincs változás.")

    def accept(self):
        errs = apply(self.rows)
        if errs:
            QMessageBox.warning(self, APP_NAME, "\n".join(errs))
            self.refresh()
            return
        super().accept()


__all__ = ["BulkRenameDialog", "plan", "apply", "new_name", "natural_key", "order"]
