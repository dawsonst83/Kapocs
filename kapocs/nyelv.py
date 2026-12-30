"""A Kapocs feliratainak nyelve. A magyar forrásszöveg a tartalék.

A nyelvi fájl kulcsa a magyar szöveg. A `{…}` helyőrzős kulcsok sablonok: a már kitöltött szövegre is
illenek („12 fájl” ← „{0} fájl”). A behelyettesített érték (név, útvonal, szám) változatlan marad,
a `{0:t}` helyőrzőé viszont maga is felirat, azt is lefordítjuk."""
import json
import re
from pathlib import Path
from PyQt6.QtCore import QDateTime, QEvent, QObject, QLocale, QLibraryInfo, QTranslator, Qt
from PyQt6.QtWidgets import (QAbstractButton, QAbstractSpinBox, QComboBox, QGroupBox, QInputDialog, QLabel,
                             QLineEdit, QMenu, QPlainTextEdit, QPushButton, QTableWidget, QTabWidget, QTextEdit,
                             QTreeWidget)

LANGUAGES = {"hu": "Magyar", "en": "English", "de": "Deutsch"}
KEY = "interface/language"
CACHE_LIMIT = 4000
SHORT = 8            # ennél kevesebb betűs, jelölés nélküli sablon („{0} elem”) csak számra illik
language = "hu"
texts = {}
templates = []       # (leghosszabb állandó rész, minta, helyőrzők, szám kell-e, több sor-e, fordítás), a legpontosabb elöl
cache = {}

# A több feliratból összerakott szöveg határai, a legerősebbel kezdve: sor és felsorolás, HTML-jel, mondat, kettőspont.
_JOINTS = tuple(map(re.compile, (r"\s+[·•|]\s+|\s*[\n\t]\s*|<br>|\s{2,}", r"<[^<>]+>", r"(?<=[.!?…])\s+",
                                 r"(?<=:)\s+|\s+(?=[–(])")))
_EDGE = re.compile(r"([^\w<{&]*)(.*?)(\)?[.:!]?)", re.DOTALL)      # jel, ikon vagy zárójel a felirat szélén
_SIGNS = re.compile(r"[:<>–→•·…⚠✅✓📤(]")
_MARK = re.compile(r"\{(\w+)(:t)?(?::[^{}]*)?\}")


class Own(str):
    """A felhasználótól vagy mástól kapott szöveg (üzenet, jegyzet): sosem fordítjuk le."""


def _template(key, value):
    """A sablon felismerő mintája, vagy None, ha túl kevés benne az állandó szöveg."""
    parts, names, pattern, last = [], [], "", 0
    for mark in _MARK.finditer(key):
        parts.append(key[last:mark.start()])
        pattern += re.escape(parts[-1])
        if mark[1] in names:
            pattern += rf"(?P=g{names.index(mark[1])})"
        else:
            pattern += f"(?P<g{len(names)}>.*?)"
            names.append(mark[1])
        last = mark.end()
    parts.append(key[last:])
    pattern += re.escape(parts[-1])
    fixed = "".join(parts)
    letters = sum(c.isalpha() for c in re.sub(r"<[^>]*>", "", fixed))
    if not names or letters < 2:
        return None
    number = letters < SHORT and not _SIGNS.search(fixed)
    joined = any(_JOINTS[0].search(p) for p in parts)
    own = {m[1] for m in _MARK.finditer(value) if m[2]}      # ezek értékét is lefordítjuk, így állhat több feliratból
    plain = [f"g{i}" for i, name in enumerate(names) if name not in own]
    return letters, max(parts, key=len), re.compile(pattern, re.DOTALL), names, number, not joined and plain, value


def _load(data):
    global texts, templates
    texts = {k.strip(): v.strip() for k, v in data.items()} | data        # a keresett szöveg szélső szóközeit a _fill leveszi
    found = [t for t in (_template(k, v) for k, v in texts.items() if "{" in k and k == k.strip()) if t]
    templates = [t[1:] for t in sorted(found, key=lambda t: -t[0])]
    cache.clear()


def _match(value, joint=None):
    """A kitöltött sablon fordítása vagy None. Egysoros sablon értéke nem nyúlhat át a szomszéd feliratba
    (és `joint` határon sem)."""
    for part, pattern, names, number, plain, translated in templates:
        if part not in value:
            continue
        match = pattern.fullmatch(value)
        if match is None:
            continue
        if number and not any(v[:1].isdigit() for v in match.groups()):
            continue
        if plain and any(_JOINTS[0].search(v) or joint is not None and joint.search(v) for v in match.group(*plain, 0)[:-1]):
            continue
        values = {name: match[f"g{i}"] for i, name in enumerate(names)}
        return _MARK.sub(lambda m: tr(values[m[1]]) if m[2] else values.get(m[1], m[0]), translated)
    return None


def _joined(value, joint):
    """Több feliratból összerakott szöveg: elöl vagy hátul a leghosszabb ismert rész, a maradék külön."""
    cuts = [(m.start(), m.end()) for m in joint.finditer(value)]
    for start, end in reversed(cuts):
        known = texts.get(value[:start]) or _match(value[:start], joint)
        if known is not None:
            return known + value[start:end] + tr(value[end:])
    for start, end in cuts:
        known = texts.get(value[end:])
        if known is not None:
            return tr(value[:start]) + value[start:end] + known
    done, last = [], 0
    for start, end in cuts:
        done += [tr(value[last:start]), value[start:end]]
        last = end
    return "".join(done) + tr(value[last:])


def _fill(value):
    core = value.strip()
    if core and core != value:                              # ikon melletti vagy összefűzött darab: a szóköz marad
        start = value.index(core)
        return value[:start] + tr(core) + value[start + len(core):]
    found = _match(value)
    if found is not None:
        return found
    before, core, after = _EDGE.fullmatch(value).groups()
    if core != value:
        for part, rest in ((core + after, ""), (core, after)):
            found = texts.get(part) or (_match(part) if part != value else None)
            if found is not None:
                return before + found + rest
    for joint in _JOINTS:
        if joint.search(value):
            return _joined(value, joint)
    return before + tr(core) + after if core != value else value


def tr(value):
    if not texts or not value or not isinstance(value, str) or isinstance(value, Own):
        return value
    found = texts.get(value)
    if found is not None:
        return found
    found = cache.get(value)
    if found is None:
        found = _fill(value)
        if len(cache) >= CACHE_LIMIT:
            cache.clear()
        cache[value] = found
    return found


_WEB = re.compile(r"""(?<=[>'"`}])(\s*)([^<>'"`{}$]*[^<>'"`{}$\s])(\s*)(?=[<'"`$])""")


def web(source):
    """A telefonos weblap állandó részeinek (HTML és a benne lévő szkript) feliratai. Csak a saját szövegünkre
    hívható, a gép adataira nem. Az idézőjel a szkriptet törné el, ezért nyomdaira cseréljük."""
    if not texts:
        return source

    def change(m):
        found = texts.get(m[2])
        if found is None:
            return m[0]
        return m[1] + found.replace("'", "’").replace('"', "”").replace("`", "’").replace("<", "‹") + m[3]
    return _WEB.sub(change, source)


def install(app, settings):
    global language
    code = settings.value(KEY, "hu")
    language = code if code in LANGUAGES else "hu"
    _load({})
    if language == "hu":
        return
    try:
        _load(json.loads(Path(__file__).with_name(f"ui_{language}.json").read_text(encoding="utf-8")))
    except (OSError, ValueError):
        language = "hu"
        return
    app.qt_language = QTranslator(app)
    if app.qt_language.load("qtbase_" + language, QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(app.qt_language)
    app.ui_language = Labels(app)
    app.installEventFilter(app.ui_language)


def _change(read, write, *where):
    """Csak a valóban változó feliratot írja át."""
    old = read(*where)
    new = tr(old)
    if new != old:
        write(*where, new)


def translate_menu(menu):
    """A tálcamenüt az asztal rajzolja ki, ott nincs megjelenítési esemény."""
    for action in menu.actions():
        if action.data() is None:
            _change(action.text, action.setText)
        if action.menu() is not None:
            translate_menu(action.menu())


def _own(obj):
    """Weboldal neve, üzenet, fájlnév: nem a Kapocs felirata, változatlan marad."""
    return hasattr(obj, "is_web") or hasattr(obj, "own_text")


class Labels(QObject):
    def eventFilter(self, obj, event):
        kind = event.type()
        if kind == QEvent.Type.Paint:
            # a megjelenítés után átírt felirat (állapot, számláló) az első kirajzolása előtt fordul le
            if isinstance(obj, (QLabel, QAbstractButton)) and not _own(obj):
                _change(obj.text, obj.setText)
        elif kind == QEvent.Type.ToolTip:
            if hasattr(obj, "toolTip") and not _own(obj):
                _change(obj.toolTip, obj.setToolTip)
        elif kind == QEvent.Type.WindowTitleChange:
            if hasattr(obj, "windowTitle") and not _own(obj):
                _change(obj.windowTitle, obj.setWindowTitle)
        elif kind == QEvent.Type.Show and not _own(obj):
            self._shown(obj)
        return False

    @staticmethod
    def _shown(obj):
        if isinstance(obj, QMenu):
            for action in obj.actions():
                if action.data() is None:
                    _change(action.text, action.setText)
        elif isinstance(obj, QTabWidget):
            for i in range(obj.count()):
                _change(obj.tabText, obj.setTabText, i)
        elif isinstance(obj, QGroupBox):
            _change(obj.title, obj.setTitle)
        elif isinstance(obj, (QLineEdit, QPlainTextEdit, QTextEdit)):
            _change(obj.placeholderText, obj.setPlaceholderText)
        elif isinstance(obj, (QLabel, QAbstractButton)):
            _change(obj.text, obj.setText)
        elif isinstance(obj, QComboBox):
            if not obj.isEditable() and not isinstance(obj.window(), QInputDialog):      # a kérdés a kiválasztott szöveget adja vissza
                for i in range(obj.count()):
                    _change(obj.itemText, obj.setItemText, i)
        elif isinstance(obj, QAbstractSpinBox):
            _change(obj.specialValueText, obj.setSpecialValueText)
            if hasattr(obj, "suffix"):
                _change(obj.suffix, obj.setSuffix)
        elif isinstance(obj, QTreeWidget):
            head = obj.headerItem()
            for i in range(obj.columnCount()):
                _change(head.text, head.setText, i)
        elif isinstance(obj, QTableWidget):
            for i in range(obj.columnCount()):
                item = obj.horizontalHeaderItem(i)
                if item is not None:
                    _change(item.text, item.setText)
        if hasattr(obj, "windowTitle") and obj.isWindow():
            _change(obj.windowTitle, obj.setWindowTitle)
        if hasattr(obj, "toolTip"):
            _change(obj.toolTip, obj.setToolTip)


def selector(home):
    button = QPushButton(language.upper() + " ▾")
    button.setFixedSize(39, 19)
    button.setCursor(Qt.CursorShape.PointingHandCursor)
    button.setAccessibleName("Nyelv / Language / Sprache")
    button.setToolTip(button.accessibleName())
    button.setStyleSheet("QPushButton {background:#164f60;color:white;border:1px solid #78c6ce;"
                         "border-radius:5px;font-size:10px;font-weight:bold;padding:0;}"
                         "QPushButton::menu-indicator {image:none;width:0;}")
    menu = QMenu(button)
    menu.setStyleSheet("QMenu {background:#192d41;color:white;border:1px solid #648698;"
                       "border-radius:6px;padding:3px;font-size:11px;}"
                       "QMenu::item {padding:4px 8px;border-radius:4px;}"
                       "QMenu::item:selected {background:#205967;}")
    for code, label in LANGUAGES.items():
        action = menu.addAction(f"{code.upper()}  {label}" + ("  ✓" if code == language else ""))
        action.setData(code)
        if code != language:
            action.triggered.connect(lambda _, c=code: home.ctrl.request_restart(language=c))
    button.setMenu(menu)
    return button


def date_text(now, week):
    locale = QLocale(language)
    day = locale.dayName(now.isoweekday())
    month = locale.monthName(now.month)
    if language == "de":
        return f"{day}, {now.day}. {month} · KW {week} · {now:%H:%M}"
    return f"{day}, {month} {now.day} · Week {week} · {now:%H:%M}"


_DATES = {"month": ("MMMM yyyy", "MMMM yyyy"), "day": ("dddd, MMM d", "dddd, d. MMM"),
          "full": ("dddd, MMMM d, yyyy, HH:mm", "dddd, d. MMMM yyyy, HH:mm"),
          "field": ("yyyy-MM-dd", "dd.MM.yyyy")}


def date_form(kind, hungarian=""):
    """A dátum alakja a felület nyelvén (magyarul a hívóé)."""
    return hungarian if language == "hu" else _DATES[kind][language == "de"]


def dated(kind, moment, hungarian):
    """Dátum a felület nyelvén; `hungarian` a kész magyar szöveg."""
    if language == "hu":
        return hungarian
    return QLocale(language).toString(QDateTime(moment.year, moment.month, moment.day, getattr(moment, "hour", 0),
                                                getattr(moment, "minute", 0)), _DATES[kind][language == "de"])


def day_short(number, hungarian):
    """A hét napja röviden (0: hétfő)."""
    return hungarian if language == "hu" else QLocale(language).dayName(number + 1, QLocale.FormatType.ShortFormat)
