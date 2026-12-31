"""Kategóriák és helyi keresés a beállítások között."""
import unicodedata
from pathlib import Path

from PyQt6.QtCore import Qt, QSize, QTimer
from PyQt6.QtGui import QKeySequence, QShortcut
from PyQt6.QtWidgets import (QAbstractButton, QBoxLayout, QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel,
                             QGridLayout, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                             QSpinBox, QToolButton, QVBoxLayout, QWidget)
from .nyelv import tr

ORDER = ("general", "system", "glass", "home", "messaging", "drives", "downloads", "send",
         "translation", "security", "extras", "components", "updates", "about")
TITLES = {"glass": "Megjelenés", "messaging": "Kommunikáció", "drives": "Fájlkezelés", "send": "Hálózat"}
ALIASES = {"system": "cpu ram gpu hardver gépteszt konfiguráció benchmark teljesítmény",
           "send": "fájlküldés internet sebesség ping vpn wifi hálózat",
           "translation": "tolmács whisper opus magyar hang fordító",
           "components": "telepítés törlés tárhely függőségek AI modell",
           "glass": "téma üveghatás színek animációk"}
# Csak visszafordítható mezők. A jelszavak, fiókok, útvonalak és eszközengedélyek kimaradnak.
DEFAULTS = {
    "general": dict(hidden=True, files_tree=True, close_to_tray=True, badge=True, shared_list=True),
    "updates": dict(auto_update=True),
    "system": dict(test_enabled=True, performance="legacy", recovery=False, alerts=True, check_updates=True),
    "home": dict(start_home=True, fancy_charts=True, show_vacuum=True, cal_notify=10,
                 firefox_align=True, firefox_downloads=True, firefox_cookies=False),
    "glass": dict(look="system", glass=True, intro=True, classic_intro=False, slide_pages=True,
                  slide_web=True, intro_sound=True, desktop_prism=True, glass_break=True, move_dust=True,
                  glass_break_sound=True),
    "messaging": dict(notify=True, preview=True),
    "drives": dict(drive_icons=False, hide_drives_btn=False, shelf=True, shelf_tab=True, files_thumbs=True),
    "downloads": dict(show_downloads=True, by_type=False, up_limit=0, down_limit=0),
    "send": dict(speed_enabled=True, show_remote=True, show_nearby=True, clip_auto=True),
    "security": dict(lock_hide=True, lock_idle=10),
    "translation": dict(translate=True),
    "extras": dict(notes_check=True),
}


def normalized(text):
    return "".join(c for c in unicodedata.normalize("NFD", text.casefold()) if not unicodedata.combining(c))


def advanced(layout, group):
    toggle = QToolButton()
    toggle.setText(tr("Haladó beállítások") + " · " + tr(group.title()))
    toggle.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
    toggle.setArrowType(Qt.ArrowType.RightArrow)
    toggle.setCheckable(True)
    toggle.toggled.connect(group.setVisible)
    toggle.toggled.connect(lambda on: toggle.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow))
    group.expander = toggle
    group.hide()
    at = layout.count()
    if at and layout.itemAt(at - 1).spacerItem():
        at -= 1
    layout.insertWidget(at, toggle)
    layout.insertWidget(at + 1, group)


class Search(QLineEdit):
    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.returnPressed.emit()
            event.accept()
        else:
            super().keyPressEvent(event)


class Menu(QWidget):
    def __init__(self, form):
        super().__init__(form)
        self.form, self.tabs = form, form.tabs
        from .common import mac_tile_icon
        symbols = {"system": ("zap", "#cf7500"), "downloads": ("download", "#6366f1"),
                   "security": ("shield", "#168158"), "extras": ("layout-grid", "#7c3aed"),
                   "components": ("package", "#b46525"), "translation": ("headphones", "#db4972"),
                   "updates": ("refresh-cw", "#1578b5"), "about": ("info", "#1578b5")}
        self.icons = {key: mac_tile_icon(glyph, color, letter=self.name(key)[0])
                      for key, (glyph, color) in symbols.items()}
        self.targets = []
        self.categories = {}
        box = QGroupBox(tr("Látható kategóriák"))
        grid = QGridLayout(box)
        hint = QLabel(tr("Az elrejtett kategóriák kereséssel továbbra is elérhetők. A funkciók működése nem változik."))
        hint.setWordWrap(True)
        grid.addWidget(hint, 0, 0, 1, 2)
        for i, key in enumerate(ORDER[1:]):
            toggle = QCheckBox(self.name(key))
            toggle.setChecked(form.ctrl.settings.value("settings/menu/" + key, True, type=bool))
            toggle.toggled.connect(self.categories_changed)
            self.categories[key] = toggle
            grid.addWidget(toggle, 1 + i // 2, i % 2)
        self.category_box = box
        form._pages[0].layout().insertWidget(0, box)
        header = QToolButton()
        header.setCheckable(True)
        header.setText(tr("Kategóriák megjelenítése és elrejtése"))
        header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        header.setArrowType(Qt.ArrowType.RightArrow)
        header.toggled.connect(box.setVisible)
        header.toggled.connect(lambda on: header.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow))
        box.expander = header
        box.hide()
        form._pages[0].layout().insertWidget(0, header)
        folder = Path(__file__).parent.as_posix()
        style = f"""
            QCheckBox {{ spacing: 8px; min-height: 26px; }}
            QCheckBox::indicator {{ width:42px; height:22px; background:transparent;
                border:1px solid transparent; border-radius:11px; image:url("{folder}/kapcsolo-ki.svg"); }}
            QCheckBox::indicator:checked {{ image:url("{folder}/kapcsolo-be.svg"); }}
            QCheckBox::indicator:focus, QCheckBox::indicator:hover {{ border-color:palette(highlight); }}
            QCheckBox::indicator:disabled {{ border-color:palette(mid); }}
        """
        for check in self.tabs.findChildren(QCheckBox):
            if not check.isTristate():
                check.setStyleSheet(check.styleSheet() + style)
                if not check.toolTip():
                    check.setToolTip(check.text())
        self.tabs.setStyleSheet("QTabWidget::pane { border: 0; }")
        self.pending = None
        self.jump = QTimer(self, singleShot=True)
        self.jump.timeout.connect(self.reveal)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.search = Search()
        self.search.setPlaceholderText(tr("Keresés a beállításokban…") + "  Ctrl+F")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumHeight(34)
        shortcut = QShortcut(QKeySequence.StandardKey.Find, form)
        shortcut.activated.connect(self.search.setFocus)
        shortcut.activated.connect(self.search.selectAll)
        self.compact = QComboBox()
        self.compact.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        layout.addWidget(self.compact)
        body = QHBoxLayout()
        layout.addLayout(body, 1)
        self.list = QListWidget()
        self.list.setAccessibleName(tr("Beállítások"))
        self.list.setFixedWidth(60)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setVerticalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.verticalScrollBar().valueChanged.connect(self._stop_names)
        self.list.setIconSize(QSize(20, 20))
        self.list.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setSpacing(1)
        body.addWidget(self.list)
        right = QVBoxLayout()
        body.addLayout(right, 1)
        head = QHBoxLayout()
        right.addLayout(head)
        self.title = QLabel()
        font = self.title.font()
        font.setBold(True)
        font.setPointSizeF(max(12, font.pointSizeF() + 2))
        self.title.setFont(font)
        head.addWidget(self.title, 1)
        self.switch = QPushButton()
        self.switch.setAutoDefault(False)
        self.switch.clicked.connect(self.switch_look)
        head.addWidget(self.switch)
        self.feedback = QLabel()
        head.addWidget(self.feedback)
        self.feedback_timer = QTimer(self, singleShot=True, interval=3000)
        self.feedback_timer.timeout.connect(self.feedback.clear)
        self.empty = QLabel(tr("Nincs találat. Próbálj rövidebb keresőkifejezést."))
        self.empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty.setWordWrap(True)
        right.addWidget(self.empty, 1)
        right.addWidget(self.tabs, 1)
        self.reset = QPushButton(tr("Alapértékek…"))
        self.reset.setAutoDefault(False)
        self.reset.clicked.connect(self.defaults)
        self.search.textChanged.connect(self.populate)
        self.search.returnPressed.connect(self.first)
        self.list.currentRowChanged.connect(self.choose)
        self.compact.activated.connect(self.choose)
        self.tabs.currentChanged.connect(self.sync)
        self.flex_rows = {}
        for key in ("glass", "translation"):
            page = form._pages[form.TABS.index(key)]
            for row in page.findChildren(QHBoxLayout):
                if row.minimumSize().width() > 520:
                    self.flex_rows[row] = row.minimumSize().width()
        self.populate()
        self.adapt()

    def restyle(self, *_):
        from .common import glass_css, on_dark, page_text, LIST_COVER
        from .profil import active
        mode = self.form.performance.currentData()
        if mode == "auto":
            mode = active(self.form.ctrl.settings) if self.form.ctrl.settings.value("performance/mode") == "auto" else "normal"
        enabled = self.form.glass.isChecked() and mode != "eco"
        dark = on_dark()
        ink = page_text("#f2f7ff" if dark else "#142b40")
        first = glass_css(*((49, 65, 87) if dark else (255, 255, 255)), 198, dark, LIST_COVER)
        last = glass_css(*((17, 26, 40) if dark else (214, 233, 248)), 148, dark, LIST_COVER)
        edge = "rgba(181,215,255,90)" if dark else "rgba(76,120,165,80)"
        panel = (f"background:qlineargradient(x1:0,y1:0,x2:0.35,y2:1,stop:0 {first},stop:1 {last});"
                 f"color:{ink}; border:1px solid {edge}; border-top-color:rgba(255,255,255,165);"
                 "border-radius:12px;") if enabled else ""
        self.form.settings_footer.setStyleSheet("QFrame#settingsFooter {" + panel + "}" if enabled else "")
        self.search.setStyleSheet("QLineEdit {" + panel + "padding:1px 10px;} "
                                  "QLineEdit:focus {border:1px solid palette(highlight);}" if enabled else "")
        self.compact.setStyleSheet("QComboBox {" + panel + "padding:6px;}" if enabled else "")
        self.list.setStyleSheet("QListWidget {" + (panel or "border:0;background:transparent;") +
                                "padding:3px;} QListWidget::item {border-radius:8px; padding:0px;} "
                                "QListWidget::item:hover:!selected {background:rgba(77,154,219,40);} "
                                "QListWidget::item:selected {background:palette(highlight);color:palette(highlighted-text);}")
        css = "QTabWidget::pane {border:0; background:transparent;}"
        if enabled:
            css += ("QGroupBox {" + panel + "padding-top:27px;margin:2px 0px;} "
                    "QGroupBox::title {subcontrol-origin:border;subcontrol-position:top left;"
                    "padding:7px 12px 0px 12px;font-weight:bold;}")
        self.tabs.setStyleSheet(css)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.adapt()

    def _stop_names(self):
        from .elemek import SideButton
        for button in self.list.viewport().findChildren(SideButton):
            button._hide_whole()

    def adapt(self):
        small = self.width() < 945
        available = self.width() - (0 if small else self.list.width() + 6) - 74
        for row, needed in self.flex_rows.items():
            row.setDirection(QBoxLayout.Direction.TopToBottom if needed > available
                             else QBoxLayout.Direction.LeftToRight)
        self.list.setVisible(not small)
        self.compact.setVisible(small and bool(self.targets))

    def name(self, key):
        return tr(TITLES.get(key, self.tabs.tabText(self.form.TABS.index(key))))

    def categories_changed(self):
        if not self.search.text().strip():
            self.populate()

    def save(self):
        for key, toggle in self.categories.items():
            self.form.ctrl.settings.setValue("settings/menu/" + key, toggle.isChecked())

    def populate(self, text=""):
        words = normalized(text).split()
        self.jump.stop()
        self.list.blockSignals(True)
        self._stop_names()
        self.list.clear()
        self.compact.clear()
        self.targets.clear()
        matches = []
        for key in ORDER + (("effects",) if words else ()):
            if not words and key in self.categories and not self.categories[key].isChecked():
                continue
            index = self.form.TABS.index(key)
            page = self.form._pages[index]
            title = self.name(key)
            groups = page.findChildren(QGroupBox) if words else []
            options = []
            for group in groups:
                if group is self.category_box:
                    continue
                labels = [group.title()] + [w.text() for w in group.findChildren((QAbstractButton, QLabel))]
                if all(word in normalized(" ".join(labels)) for word in words):
                    options.append(group)
            if not options:
                labels = [title, ALIASES.get(key, "")]
                if words:
                    labels += [w.text() for w in page.findChildren((QAbstractButton, QLabel)) if not self.category_box.isAncestorOf(w)]
                if all(word in normalized(" ".join(labels)) for word in words):
                    options.append(None)
            for group in options:
                label = title if group is None else title + " · " + group.title()
                priority = 0 if all(w in normalized(group.title() if group else title) for w in words) else 1
                matches.append((priority, key, group, label, index))
        for _, key, group, label, index in sorted(matches, key=lambda match: match[0]):
            icon = self.icons.get(key, self.tabs.tabIcon(index))
            if icon.isNull():
                from .common import mac_tile_icon
                icon = mac_tile_icon(letter=self.name(key)[0])
            from .elemek import SideButton
            item = QListWidgetItem(self.list)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, label)
            item.setSizeHint(QSize(44, 52))
            button = SideButton(icon, label, label=label)
            button.names_alone = True
            button.setAccessibleName(label)
            button.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            button.clicked.connect(lambda checked, row=len(self.targets): self.choose(row))
            self.list.setItemWidget(item, button)
            self.compact.addItem(icon, label)
            self.targets.append((key, group))
        self.list.blockSignals(False)
        self.empty.setVisible(not self.targets)
        self.tabs.setVisible(bool(self.targets))
        self.adapt()
        if words and self.targets:
            self.choose(0)
        else:
            self.sync(self.tabs.currentIndex())

    def first(self):
        if self.targets:
            self.choose(max(0, self.list.currentRow()))
            (self.list if self.list.isVisible() else self.compact).setFocus()

    def choose(self, row):
        if row < 0 or row >= len(self.targets):
            return
        key, group = self.targets[row]
        self.tabs.setCurrentIndex(self.form.TABS.index(key))
        self.sync(self.tabs.currentIndex(), row)
        self.jump.stop()
        if group is not None:
            current = group
            while current is not None:
                if hasattr(current, "expander"):
                    current.expander.setChecked(True)
                current = current.parentWidget()
            self.pending = group
            self.jump.start(0)
        elif self.search.text():
            self.tabs.currentWidget().verticalScrollBar().setValue(0)

    def reveal(self):
        scroll = self.tabs.currentWidget()
        if scroll.isAncestorOf(self.pending):
            scroll.verticalScrollBar().setValue(self.pending.mapTo(scroll.widget(), self.pending.rect().topLeft()).y() - 8)

    def sync(self, index, row=None):
        key = self.form.TABS[index]
        self.title.setText(self.name(key) if self.targets else "")
        self.reset.setVisible(key in DEFAULTS and bool(self.targets))
        self.switch.setVisible(key in ("glass", "effects") and bool(self.targets))
        self.switch.setText(tr("Üvegeffektek") if key == "glass" else tr("Megjelenés"))
        if row is None:
            effective = "glass" if key == "effects" and not self.search.text().strip() else key
            row = next((i for i, (k, _) in enumerate(self.targets) if k == effective), -1)
        self.list.blockSignals(True)
        self.list.setCurrentRow(row)
        self.list.blockSignals(False)
        self.compact.setCurrentIndex(row)
        for i in range(self.list.count()):
            self.list.itemWidget(self.list.item(i)).setChecked(i == row)

    def switch_look(self):
        self.form.show_tab("effects" if self.form.TABS[self.tabs.currentIndex()] == "glass" else "glass")

    def saved(self):
        self.feedback.setText(tr("Mentve"))
        self.feedback_timer.start()

    def defaults(self):
        key = self.form.TABS[self.tabs.currentIndex()]
        if key not in DEFAULTS:
            return
        changes = [(getattr(self.form, name), value) for name, value in DEFAULTS[key].items()]
        if key == "general":
            changes += [(toggle, True) for toggle in self.categories.values()]
        if key == "translation":
            from .tolmacs.beallitasok import DEFAULTS as values
            fields = self.form.translation.fields
            changes += [(fields[k], values[k]) for k in ("profil", "whisper", "hang", "eszkoz", "felzarkozas") if k in fields]
        if key == "extras":
            changes.extend((field, name in ("spaces", "rim", "dynamic", "preview", "search"))
                           for name, field in self.form.extra_checks.items())
        prompt = self.name(key) + "\n" + tr("Visszaállítod a kategória alapbeállításait? A módosításokat az Alkalmaz vagy a Mentés gombbal véglegesítheted.")
        if QMessageBox.question(self, tr("Alapértékek"), prompt, QMessageBox.StandardButton.Yes |
                                QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        for widget, value in changes:
            if isinstance(widget, QComboBox):
                index = widget.findData(value)
                if index >= 0:
                    widget.setCurrentIndex(index)
            elif isinstance(widget, QCheckBox):
                widget.setChecked(value)
            elif isinstance(widget, QSpinBox):
                widget.setValue(value)
