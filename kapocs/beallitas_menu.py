"""Kategóriák és helyi keresés a beállítások között."""
import unicodedata
from pathlib import Path

from PyQt6.QtCore import Qt, QSize, QTimer, QElapsedTimer, QRectF
from PyQt6.QtGui import QKeySequence, QShortcut, QPainter, QColor, QLinearGradient
from PyQt6.QtWidgets import (QAbstractButton, QBoxLayout, QCheckBox, QComboBox, QGroupBox, QHBoxLayout, QLabel,
                             QGridLayout, QLineEdit, QListWidget, QListWidgetItem, QMessageBox, QPushButton,
                             QSpinBox, QToolButton, QVBoxLayout, QWidget)
from .nyelv import tr

ORDER = ("general", "glass", "effects", "home", "messaging", "drives", "downloads", "send",
         "translation", "security", "extras", "components", "about")
TITLES = {"glass": "Megjelenés", "messaging": "Kommunikáció", "drives": "Fájlkezelés", "send": "Hálózat"}
ALIASES = {"effects": "fájleffektek fájl effektek legyező görgővel buborék összeolvadás",
           "about": "frissítések visszaállítás",
           "general": "cpu ram gpu hardver gépteszt konfiguráció benchmark teljesítmény",
           "send": "fájlküldés internet sebesség ping vpn wifi hálózat",
           "translation": "tolmács whisper opus magyar hang fordító",
           "components": "telepítés törlés tárhely függőségek AI modell",
           "glass": "téma üveghatás színek animációk"}
# Csak visszafordítható mezők. A jelszavak, fiókok, útvonalak és eszközengedélyek kimaradnak.
DEFAULTS = {
    "general": dict(hidden=True, files_tree=True, close_to_tray=True, badge=True, shared_list=True,
                    test_enabled=True, performance="legacy", recovery=False, alerts=True, check_updates=True),
    "about": dict(auto_update=True),
    "home": dict(start_home=True, fancy_charts=True, show_vacuum=True, cal_notify=10,
                 firefox_align=True, firefox_downloads=True, firefox_cookies=False),
    "glass": dict(look="system", glass=True, intro=True, startup_guard=True, classic_intro=False, slide_pages=True,
                  slide_web=True, intro_sound=True, desktop_prism=True, glass_break=True, move_dust=True, transfer_glass=True,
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


class _VerticalNames(QWidget):
    """Az oldalsáv hulláma a felső ikonsor alatt."""
    def __init__(self, parent):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.levels = {}
        self.targets = {}
        self.clock = QElapsedTimer()
        self.timer = QTimer(self, interval=16, timerType=Qt.TimerType.PreciseTimer)
        self.timer.timeout.connect(self.step)
        self.hide()

    def clear(self):
        self.timer.stop()
        self.levels.clear()
        self.targets.clear()
        self.hide()

    def follow(self, button, x):
        panel = self.parentWidget()
        strip = panel.list
        row = strip.indexAt(button.geometry().center()).row()
        if row < 0:
            return
        y = strip.geometry().bottom() + 1
        self.setGeometry(0, y, panel.width(), max(0, panel.height() - y))
        center = max(0., min(strip.count()-1, row + x / button.width() - .5))
        self.targets.clear()
        for i in range(max(0, row-2), min(strip.count(), row+3)):
            dist = abs(i - center)
            b = strip.itemWidget(strip.item(i))
            if dist < 2 and b and strip.viewport().rect().contains(b.geometry().center()):
                self.targets[b] = 1 - .54 * dist if dist <= 1 else .46 * (2 - dist)
                self.levels.setdefault(b, 0.)
        self.raise_()
        self.show()
        self.animate()

    def animate(self):
        if not self.timer.isActive():
            self.clock.start()
            self.timer.start()

    def retract(self):
        self.targets.clear()
        if self.levels:
            self.animate()

    def step(self):
        from .felulet import duration
        elapsed = self.clock.restart()
        moving = False
        for button, level in tuple(self.levels.items()):
            target = self.targets.get(button, 0.)
            ms = duration(165 if target else 145)
            level = target + (level-target) * .01 ** (elapsed / max(1, ms))
            if abs(level-target) < .005:
                level = target
            else:
                moving = True
            if level:
                self.levels[button] = level
            else:
                del self.levels[button]
        if not moving:
            self.timer.stop()
        if not self.levels:
            self.hide()
        self.update()

    def paintEvent(self, event):
        from .common import on_dark
        dark = on_dark()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        f = self.font()
        f.setBold(True)
        p.setFont(f)
        fm = p.fontMetrics()
        for b, level in self.levels.items():
            pos = b.mapTo(self.parentWidget(), b.rect().center())
            width = b.width() - 3
            length = min(self.height()-3, max(152, fm.horizontalAdvance(b.accessibleName())+24))
            reach = length * (.83 * level/.46 if level <= .46 else .83+.17*(level-.46)/.54)
            if reach < 5:
                continue
            p.save()
            p.setOpacity(level)
            p.translate(pos.x()-width/2, reach)
            p.rotate(-90)
            r = QRectF(1, 1, reach-2, width-2)
            g = QLinearGradient(r.topLeft(), r.bottomLeft())
            colors = (("#8beeff", "#167990", "#06506a", "#43cbdc") if b.isChecked() else
                      ("#97d7e8", "#356989", "#123e5c", "#549ab8") if dark else
                      ("#ffffff", "#d0f1ff", "#8acbea", "#edffff"))
            for at, color in zip((0, .13, .86, 1), colors):
                tint = QColor(color)
                tint.setAlpha(232)
                g.setColorAt(at, tint)
            p.setBrush(g)
            p.setPen(QColor(193, 230, 255, 215))
            p.drawRoundedRect(r, 10, 10)
            p.setPen(QColor("#ffffff" if dark or b.isChecked() else "#12303c"))
            label = fm.elidedText(b.accessibleName(), Qt.TextElideMode.ElideRight, max(0, int(reach)-16))
            p.drawText(r, Qt.AlignmentFlag.AlignCenter, label)
            p.restore()
        p.end()


class Menu(QWidget):
    def __init__(self, form):
        super().__init__(form)
        self.form, self.tabs = form, form.tabs
        from .common import mac_tile_icon
        symbols = {"downloads": ("download", "#6366f1"),
                   "security": ("shield", "#168158"), "extras": ("layout-grid", "#7c3aed"),
                   "components": ("package", "#b46525"), "translation": ("headphones", "#db4972"),
                   "about": ("info", "#1578b5")}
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
        form._pages[0].layout().insertWidget(1, box)
        header = QToolButton()
        header.setCheckable(True)
        header.setText(tr("Kategóriák megjelenítése és elrejtése"))
        header.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        header.setArrowType(Qt.ArrowType.RightArrow)
        header.toggled.connect(box.setVisible)
        header.toggled.connect(lambda on: header.setArrowType(Qt.ArrowType.DownArrow if on else Qt.ArrowType.RightArrow))
        box.expander = header
        box.hide()
        form._pages[0].layout().insertWidget(1, header)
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
        self.hover_name = _VerticalNames(self)
        self.list = QListWidget()
        self.list.setAccessibleName(tr("Beállítások"))
        self.list.setFlow(QListWidget.Flow.LeftToRight)
        self.list.setWrapping(False)
        self.list.setFixedHeight(64)
        self.list.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.list.setHorizontalScrollMode(QListWidget.ScrollMode.ScrollPerPixel)
        self.list.horizontalScrollBar().valueChanged.connect(self._stop_names)
        self.list.setSpacing(1)
        layout.addWidget(self.list)
        right = QVBoxLayout()
        layout.addLayout(right, 1)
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
        self._stop_names()
        self.adapt()

    def _stop_names(self):
        self.hover_name.clear()

    def eventFilter(self, obj, event):
        if event.type() in (event.Type.Enter, event.Type.MouseMove):
            if not obj.isDown():
                self.hover_name.follow(obj, event.position().x())
        elif event.type() == event.Type.Leave:
            self.hover_name.retract()
        elif event.type() in (event.Type.MouseButtonPress, event.Type.Hide):
            self._stop_names()
        return False

    def adapt(self):
        small = self.width() < 360
        available = self.width() - 74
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
        for key in ORDER:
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
            item = QListWidgetItem(self.list)
            item.setData(Qt.ItemDataRole.AccessibleTextRole, label)
            item.setSizeHint(QSize(46, 38))
            button = QToolButton()
            button.setProperty("keepColor", True)
            button.setIcon(icon)
            button.setIconSize(QSize(28, 28))
            button.setCheckable(True)
            button.setStyleSheet("QToolButton {background: transparent; border: 0; padding: 0;}")
            button.setMouseTracking(True)
            button.installEventFilter(self)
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
            row = next((i for i, (k, _) in enumerate(self.targets) if k == key), -1)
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
        if key == "glass":
            from .atviteli_uveg import OPTIONS
            for name, _, default, _, _ in OPTIONS:
                self.form.flow_sliders[name].setValue(default)
        for widget, value in changes:
            if isinstance(widget, QComboBox):
                index = widget.findData(value)
                if index >= 0:
                    widget.setCurrentIndex(index)
            elif isinstance(widget, QCheckBox):
                widget.setChecked(value)
            elif isinstance(widget, QSpinBox):
                widget.setValue(value)
