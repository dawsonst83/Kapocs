"""A Kapocs feliratainak nyelve. A magyar forrásszöveg a tartalék."""
import json
from pathlib import Path
from PyQt6.QtCore import QEvent, QObject, QLocale, QLibraryInfo, QTranslator, Qt
from PyQt6.QtWidgets import (QAbstractButton, QDialog, QGroupBox, QLabel, QLineEdit,
                             QMenu, QPushButton, QTabWidget, QToolButton)

LANGUAGES = {"hu": "Magyar", "en": "English", "de": "Deutsch"}
KEY = "interface/language"
language = "hu"
texts = {}


def tr(value):
    return texts.get(value, value)


def install(app, settings):
    global language, texts
    code = settings.value(KEY, "hu")
    language = code if code in LANGUAGES else "hu"
    texts = {}
    if language == "hu":
        return
    try:
        texts = json.loads(Path(__file__).with_name(f"ui_{language}.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        language = "hu"
        return
    app.qt_language = QTranslator(app)
    if app.qt_language.load("qtbase_" + language, QLibraryInfo.path(QLibraryInfo.LibraryPath.TranslationsPath)):
        app.installTranslator(app.qt_language)
    app.ui_language = Labels(app)
    app.installEventFilter(app.ui_language)


class Labels(QObject):
    def eventFilter(self, obj, event):
        if event.type() != QEvent.Type.Show:
            return False
        if isinstance(obj, QMenu):
            for action in obj.actions():
                if action.text() in texts and action.data() is None:
                    action.setText(tr(action.text()))
        elif isinstance(obj, QTabWidget):
            for i in range(obj.count()):
                if obj.tabText(i) in texts:
                    obj.setTabText(i, tr(obj.tabText(i)))
        elif isinstance(obj, QGroupBox):
            if obj.title() in texts:
                obj.setTitle(tr(obj.title()))
        elif isinstance(obj, QLineEdit):
            if obj.placeholderText() in texts:
                obj.setPlaceholderText(tr(obj.placeholderText()))
        elif isinstance(obj, (QLabel, QAbstractButton)) and not hasattr(obj, "is_web"):
            if obj.text() in texts:
                obj.setText(tr(obj.text()))
        elif isinstance(obj, QDialog) and obj.windowTitle() in texts:
            obj.setWindowTitle(tr(obj.windowTitle()))
        if hasattr(obj, "toolTip") and obj.toolTip() in texts:
            obj.setToolTip(tr(obj.toolTip()))
        return False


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
