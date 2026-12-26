"""Külön bekapcsolható asztali funkciók."""
import json
import os
from pathlib import Path

from . import felulet, rejtett
from PyQt6.QtCore import QObject, Qt, QEvent, QVariantAnimation, QEasingCurve, QRectF
from PyQt6.QtGui import QCursor, QPainter, QColor, QPen, QRadialGradient, QShortcut, QKeySequence
from PyQt6.QtWidgets import QDialogButtonBox, QTreeView, QGraphicsEffect, QToolButton, QComboBox, QAbstractSpinBox
from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QFileDialog, QGroupBox, QHBoxLayout,
                             QInputDialog, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
                             QTextBrowser, QVBoxLayout, QWidget)

from . import biztonsag as security
from . import extra_adatok as data
from .common import built_page, save_dir

GROUPS = (
    ("Megjelenés", (
        ("dynamic", "Dinamikus üveg", "A Prizma feliratainak és ikonjainak kontrasztja a háttérképet követi."),
        ("rim", "Fénykövető üvegperem", "A fény követi az egeret a kártyák, gombok, beviteli mezők, meghajtók, fájlok és mappák peremén."),
        ("lift", "Lebegő gombok", "Az egér alatti gomb finoman megemelkedik. Energiatakarékos módban szünetel."),
        ("themes", "Saját témák", "Az elmentett üveg-, szín- és ikonbeállítások név szerinti kezelése."))),
    ("Biztonság", (
        ("shield", "Adatvédelmi pajzs", "A Kapocs főablakát takarja el. Az értesítések szünetelnek."),
        ("center", "Biztonsági központ", "Kapcsolatok, eszközök és a helyi eseménynapló."),
        ("vault", "Titkosított fájlszéf", "Jelszavas másolatok, legfeljebb 15 MiB fájlonként. Az eredeti megmarad."),
        ("panic", "Vészlezárás", "Kapocs-jelszó kell. Leállítja a webes elérést, párosításokat, csevegést és fájlküldést."))),
    ("Kényelem", (
        ("search", "Gyorskereső", "Oldalak, beállítások, letöltések és az aktuális mappa fájljai."),
        ("preview", "Fülelőnézet", "Az egér alatt megmutatja a lap kicsinyített képét vagy az ablak adatait."),
        ("spaces", "Munkaterületek", "A kezdőlapi kártyák elrendezése, méretei és láthatósága."),
        ("history", "Időgép", "Az utolsó 20 felületi beállítás mentése. Jelszavak és jogosultságok nélkül."),
        ("eco", "Energiatakarékos mód", "Ritkább rendszerfigyelés, szünetelő egéreffektek. A riasztások változatlanok."))))
KEYS = dict(shield="Ctrl+Alt+Shift+H", panic="Ctrl+Alt+Shift+L", search="Ctrl+Alt+Shift+K", center="Ctrl+Alt+Shift+B",
            vault="Ctrl+Alt+Shift+V", themes="Ctrl+Alt+Shift+T", spaces="Ctrl+Alt+Shift+M", history="Ctrl+Alt+Shift+I")
NAMES = {key: title for _, rows in GROUPS for key, title, _ in rows}


def enabled(st, key):
    return st.value("extra/" + key, key in ("spaces", "rim", "dynamic", "preview"), type=bool)


def settings_tab(form, layout):
    form.extra_checks = {}
    hint = QLabel("A kapcsolók mentés után lépnek életbe. A gyorsbillentyűk a Kapocs ablakában működnek.")
    hint.setWordWrap(True)
    layout.addWidget(hint)
    for title, rows in GROUPS:
        group = QGroupBox(title)
        layout.addWidget(group)
        column = QVBoxLayout(group)
        for key, label, tip in rows:
            row = QHBoxLayout()
            column.addLayout(row)
            check = QCheckBox(label)
            check.setMinimumWidth(192)
            check.setChecked(enabled(form.ctrl.settings, key))
            form.extra_checks[key] = check
            row.addWidget(check)
            info = QLabel(tip)
            info.setWordWrap(True)
            row.addWidget(info, 1)
            if key in KEYS:
                button = QPushButton(("Indítás" if key in ("shield", "panic") else "Megnyitás") + " · " + KEYS[key])
                button.setEnabled(check.isChecked())
                if check.isChecked():
                    check.toggled.connect(button.setEnabled)
                button.clicked.connect(lambda _, k=key: form.ctrl.extras.run(k))
                row.addWidget(button)
    layout.addStretch()


def save_options(form):
    st = form.ctrl.settings
    for key, check in form.extra_checks.items():
        st.setValue("extra/" + key, check.isChecked())
    form.glass_lab.save()
    if enabled(st, "history"):
        data.remember(st, "history")
    form.ctrl.extras.refresh()


def text_shadows(home, active, light):
    from PyQt6.QtWidgets import QGraphicsDropShadowEffect
    for label in (home.hello, home.date):
        effect = label.graphicsEffect()
        if effect and effect.objectName() != "kapocs_dynamic":
            continue
        if not active:
            if effect:
                label.setGraphicsEffect(None)
            continue
        if not effect:
            effect = QGraphicsDropShadowEffect(label)
            effect.setObjectName("kapocs_dynamic")
            effect.setOffset(0, 1)
            effect.setBlurRadius(4)
            label.setGraphicsEffect(effect)
        effect.setColor(QColor(0, 0, 0, 195) if light else QColor(255, 255, 255, 200))


def light_ink(samples, fill):
    """A háttér és az üveg kevert színén hasonlítja össze a két szövegszínt."""
    from .csillogas import contrast
    alpha = fill.alphaF()
    rgb = fill.getRgb()[:3]
    mean = tuple(sum(channel) / len(samples) for channel in zip(*samples))
    surface = tuple(a * alpha + b * (1 - alpha) for a, b in zip(rgb, mean))
    return contrast(surface, (245, 247, 255)) > contrast(surface, (21, 33, 62))


class Glow(QWidget):
    def __init__(self, card, compact=False):
        super().__init__(card)
        self.compact = compact
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        radius = min(95, max(24, self.height())) if self.compact else 145
        light = QRadialGradient(self.mapFromGlobal(QCursor.pos()).toPointF(), radius)
        light.setColorAt(0, QColor(255, 255, 255, 245))
        light.setColorAt(.55, QColor(127, 219, 255, 155))
        light.setColorAt(1, QColor(127, 219, 255, 0))
        corner = min(8, self.height() / 4) if self.compact else 13
        p.setPen(QPen(light, 2 if self.compact else 3))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), corner, corner)
        p.end()


class FileGlow(Glow):
    """Egyetlen átlátszó perem követi a látható sort vagy ikont."""
    def follow(self, repaint=True):
        viewport = self.parentWidget()
        view = viewport.parentWidget()
        pos = viewport.mapFromGlobal(QCursor.pos())
        index = view.indexAt(pos)
        if not index.isValid() or not viewport.rect().contains(pos):
            self.hide()
            return
        rect = view.visualRect(index)
        if isinstance(view, QTreeView):
            rect.setLeft(0)
            rect.setRight(viewport.width() - 1)
        self.setGeometry(rect)
        self.show()
        if repaint:
            self.update()


class ButtonLift(QGraphicsEffect):
    """Csak a rajz mozdul el, a kattintási terület változatlan."""
    def __init__(self, button):
        super().__init__(button)
        self.progress = 0.0
        self.animation = QVariantAnimation(self)
        self.animation.setDuration(felulet.duration(140))
        self.animation.setStartValue(0.0)
        self.animation.setEndValue(1.0)
        self.animation.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.animation.valueChanged.connect(self.frame)
        self.animation.finished.connect(self.release, Qt.ConnectionType.QueuedConnection)

    def release(self):
        if self.progress == 0 and self.animation.direction() == QVariantAnimation.Direction.Backward:
            self.parent().setGraphicsEffect(None)

    def frame(self, value):
        self.progress = value
        self.update()

    def boundingRectFor(self, rect):
        return rect.adjusted(-5, -9, 5, 4)

    def draw(self, painter):
        # A drawSource közvetlen rajzoláskor figyelmen kívül hagyhatja az eltolást.
        pixmap, _ = self.sourcePixmap(Qt.CoordinateSystem.LogicalCoordinates,
                                           QGraphicsEffect.PixmapPadMode.NoPad)
        if pixmap.isNull():
            self.drawSource(painter)
            return
        rect = QRectF(self.sourceBoundingRect())
        t = self.progress
        # A kész feliratot ne nagyítsuk, fizikai képpontonként emeljük.
        scale = pixmap.devicePixelRatio()
        rect.translate(0, -round(6 * t * scale) / scale)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, False)
        if not isinstance(self.parent(), QCheckBox):
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(0, 0, 0, round(75 * t)))
            painter.drawRoundedRect(rect.translated(0, 4 * t), 7, 7)
        painter.drawPixmap(rect.topLeft(), pixmap)
        painter.restore()


class Extras(QObject):
    def __init__(self, ctrl):
        super().__init__(ctrl.window)
        self.ctrl, self.w, self.st = ctrl, ctrl.window, ctrl.settings
        self.shield = None
        self.in_dialog = False
        self.button = self.glow = self.control_glow = None
        self.lift = self.rim = False
        self.shortcuts = {}
        for key, seq in KEYS.items():
            shortcut = QShortcut(QKeySequence(seq), self.w)
            shortcut.activated.connect(lambda k=key: self.run(k))
            self.shortcuts[key] = shortcut
        self.refresh()

    def refresh(self):
        for key, shortcut in self.shortcuts.items():
            shortcut.setEnabled(enabled(self.st, key))
        home = self.w.home_page
        eco = enabled(self.st, "eco")
        for part in (home, getattr(home, "minis", None)):          # a gépadatok és a kis mérők üteme
            if hasattr(part, "set_pace"):
                part.set_pace()
        self.clear_button()
        self.clear_glow()
        self.clear_glow(compact=True)
        for effect in self.w.findChildren(ButtonLift):
            effect.parent().setGraphicsEffect(None)
        self.lift = not eco and enabled(self.st, "lift")
        self.rim = not eco and enabled(self.st, "rim")
        for bar in (getattr(self.w, "side", None), getattr(home, "header_glass", None)):
            if bar is not None:
                bar.follow_light = self.rim
                bar.update()
        app = QApplication.instance()
        app.removeEventFilter(self)
        self.w.removeEventFilter(self)
        if self.lift or self.rim:
            app.installEventFilter(self)
        else:
            self.w.installEventFilter(self)
        self.hover_card = self.hover_control = None
        if not enabled(self.st, "shield"):
            self.unshield()

    def clear_button(self, animate=False):
        from PyQt6 import sip
        button, self.button = self.button, None
        if button is not None and not sip.isdeleted(button) and isinstance(button.graphicsEffect(), ButtonLift):
            animation = button.graphicsEffect().animation
            if animate and animation.currentTime() > 0:
                animation.setDirection(QVariantAnimation.Direction.Backward)
                animation.start()
            else:
                button.setGraphicsEffect(None)

    def clear_glow(self, compact=False):
        from PyQt6 import sip
        if compact:
            glow, self.control_glow = self.control_glow, None
        else:
            glow, self.glow = self.glow, None
        if glow is not None and not sip.isdeleted(glow):
            glow.hide()
            glow.deleteLater()

    def show_glow(self, obj, compact):
        self.clear_glow(compact)
        obj.setAttribute(Qt.WidgetAttribute.WA_Hover)
        if compact and obj.property("kapocsFileItems"):
            self.control_glow = FileGlow(obj)
            self.control_glow.follow()
            return
        glow = Glow(obj, compact)
        if compact:
            self.control_glow = glow
        else:
            self.glow = glow
        glow.setGeometry(obj.rect())
        glow.show()

    def eventFilter(self, obj, event):
        kind = event.type()
        if kind in (QEvent.Type.HoverMove, QEvent.Type.Leave) and getattr(obj, "follow_light", False):
            obj.update()
        if obj is self.w and self.shield and kind == QEvent.Type.Resize:
            self.shield.setGeometry(self.w.rect())
        if kind in (QEvent.Type.Leave, QEvent.Type.Hide, QEvent.Type.EnabledChange):
            if obj is self.hover_control:
                self.hover_control = None
                self.clear_glow(compact=True)
                self.clear_button(animate=kind == QEvent.Type.Leave)
            if obj is self.hover_card:
                self.hover_card = None
                self.clear_glow()
        elif obj is self.hover_control and isinstance(self.control_glow, FileGlow):
            if kind in (QEvent.Type.HoverMove, QEvent.Type.Resize):
                self.control_glow.follow()
            elif kind == QEvent.Type.Paint:
                # Görgetés és átrendezés álló egér mellett is cserélheti a sort.
                self.control_glow.follow(repaint=False)
        elif kind in (QEvent.Type.HoverMove, QEvent.Type.Resize):
            if obj is self.hover_control or obj is self.hover_card:
                glow = self.control_glow if obj is self.hover_control else self.glow
                if glow is not None:
                    if kind == QEvent.Type.Resize:
                        glow.setGeometry(obj.rect())
                    glow.update()
        elif kind == QEvent.Type.Enter and isinstance(obj, QWidget):
            if (self.ctrl.locked or self.shield or not obj.isEnabled()
                    or not self.w.isAncestorOf(obj) or QApplication.mouseButtons()):
                return False
            button = isinstance(obj, (QPushButton, QToolButton, QCheckBox))
            if self.rim and obj.property("kapocsFileItems"):
                self.hover_control = obj
                self.show_glow(obj, compact=True)
            elif button or isinstance(obj, (QLineEdit, QComboBox, QAbstractSpinBox)):
                self.hover_control = obj
                if self.rim:
                    self.show_glow(obj, compact=True)
                # A párbeszédablak alsó gombsorán az emelést levághatja a szülő.
                if (self.lift and button and not isinstance(obj.parentWidget(), QDialogButtonBox)
                        and (obj.graphicsEffect() is None or isinstance(obj.graphicsEffect(), ButtonLift))):
                    self.clear_button()
                    self.button = obj
                    effect = obj.graphicsEffect()
                    if effect is None:
                        effect = ButtonLift(obj)
                        obj.setGraphicsEffect(effect)
                    effect.animation.setDirection(QVariantAnimation.Direction.Forward)
                    effect.animation.start()
            elif self.rim and (obj.objectName() in ("card", "hcard") or obj.property("kapocsCard")
                               or any(obj is card for card, _ in self.w.home_page.dash.cards.values())):
                if not self.w.home_page.dash.editing:
                    self.hover_card = obj
                    self.show_glow(obj, compact=False)
        return False

    def unshield(self):
        if self.shield:
            self.shield.hide()
            self.shield.deleteLater()
            self.shield = None
            self.w.central.setEnabled(True)
            for key, shortcut in self.shortcuts.items():
                shortcut.setEnabled(enabled(self.st, key))

    def toggle_shield(self):
        if self.shield:
            self.unshield()
            return
        manager = getattr(self.w, "_quick_windows", None)
        if manager is not None:
            manager.preview.clear()
        self.shield = QPushButton("Adatvédelmi pajzs aktív\nKattints a visszatéréshez · Ctrl+Alt+Shift+H", self.w)
        self.shield.setStyleSheet("background:#101a31;color:white;font-size:20px;border:0;")
        self.shield.setGeometry(self.w.rect())
        self.shield.clicked.connect(self.unshield)
        self.w.central.setEnabled(False)
        for key, shortcut in self.shortcuts.items():
            if key not in ("panic", "shield"):
                shortcut.setEnabled(False)
        self.shield.show()
        self.shield.raise_()
        self.shield.setFocus()

    def run(self, key):
        if self.ctrl.locked or not enabled(self.st, key) or (self.shield and key not in ("shield", "panic")):
            return
        self.in_dialog = True
        try:
            if key in data.KEYS:
                self.profile(key)
            elif key == "shield":
                self.toggle_shield()
            else:
                getattr(self, key)()
        except (ValueError, KeyError, OSError) as exc:
            QMessageBox.warning(self.w, NAMES[key], str(exc))
        finally:
            self.in_dialog = False

    def panic(self):
        c = self.ctrl
        if not c.lock_enabled():
            QMessageBox.warning(self.w, "Vészlezárás", "Előbb állíts be zárolási jelszót a Kapocsban.")
            return
        self.unshield()
        c.web.bridge.suspended = True
        c.lock()
        c.web.stop()
        c.web.save_sessions({})
        c.web.new_pin()
        c.stop_nearby()
        self.w.remote_page.chat.stop()
        for card in self.w.remote_page.cards.cards():
            card.abort()
        phone = built_page(self.w, "phone_page")
        if phone is not None:
            phone.screen_card.stop(wait=False)
        security.event("Vészlezárás – a webes párosítások törölve")

    def center(self):
        c = self.ctrl
        dialog = QDialog(self.w)
        dialog.setWindowTitle(NAMES["center"])
        dialog.resize(640, 490)
        box = QVBoxLayout(dialog)
        text = QTextBrowser()
        box.addWidget(text)
        def update():
            if c.locked:
                dialog.reject()
                return
            rows = ["Telefonos webelérés  ·  " + ("aktív" if c.web.httpd else "kikapcsolva"),
                    "Helyi fájlküldés  ·  " + ("aktív" if c.ls_core else "kikapcsolva"),
                    f"Folyamatban lévő átvitelek  ·  {len(c._busy_cards())}",
                    f"Aktív letöltések  ·  {len(c.downloads.active())}", "", "Párosított webes eszközök"]
            rows += [str(dev.get("name", "Telefon")) for dev in c.web.sessions().values() if isinstance(dev, dict)] or ["–"]
            rows += ["", "Közeli eszközök"]
            if c.ls_core:
                with c.ls_core.lock:
                    rows += [dev.alias for dev in c.ls_core.devices.values()]
            rows += ["", "Megbízható eszközök", *c.trusted_devices().values(), "", "Legutóbbi biztonsági események"]
            if security.LOG.is_file():
                rows += security.LOG.read_text(encoding="utf-8", errors="replace").splitlines()[-50:][::-1]
            text.setPlainText("\n".join(rows))
        update()
        button = QPushButton("Frissítés")
        button.clicked.connect(update)
        box.addWidget(button)
        dialog.exec()
        dialog.deleteLater()

    def profile(self, kind):
        title = NAMES[kind]
        records = data.profiles(self.st, kind)
        choices = ["Betöltés", "Törlés"] if records else []
        if kind != "history":
            choices.insert(0, "Mentett beállítások elnevezése")
        if not choices:
            QMessageBox.information(self.w, title, "Még nincs mentett állapot.")
            return
        action, ok = QInputDialog.getItem(self.w, title, "Művelet", choices, 0, False)
        if not ok or self.ctrl.locked:
            return
        if action.startswith("Mentett"):
            name, ok = QInputDialog.getText(self.w, title, "Új név")
            name = name.strip()[:64]
            if ok and name and not self.ctrl.locked:
                if name in records:
                    raise ValueError("Ez a név már foglalt.")
                if kind == "spaces":
                    home = self.w.home_page
                    ratios = {cid: card.data["panel_pct"] for cid, card in home.web_cards.items()}
                    self.st.setValue("workspace/ratios", json.dumps(ratios))
                data.remember(self.st, kind, name)
            return
        name, ok = QInputDialog.getItem(self.w, title, "Mentett állapot", list(reversed(records)), 0, False)
        if not ok or self.ctrl.locked:
            return
        if action == "Törlés":
            if QMessageBox.question(self.w, title, "Törlöd a kiválasztott mentést?") == QMessageBox.StandardButton.Yes:
                del records[name]
                self.st.setValue("local_profiles/" + kind, json.dumps(records, ensure_ascii=False))
            return
        if QMessageBox.question(self.w, title, "Betöltöd a mentést? A még el nem mentett módosítások elvesznek.") != QMessageBox.StandardButton.Yes:
            return
        if self.ctrl.locked:
            return
        if self.w.settings_form:
            self.w.settings_form.reject()
        if enabled(self.st, "history") and kind != "history":
            data.remember(self.st, "history")
        data.restore(self.st, kind, name)
        home = self.w.home_page
        if kind != "themes":
            from .kezdolap_racs import load_layout
            home.dash.layout_data = load_layout(self.st, home.dash.defaults)
            home.dash.load_positions()
            if kind == "spaces":
                from .kezdolap_web import clamp_panel_pct
                try:
                    ratios = json.loads(self.st.value("workspace/ratios", "{}"))
                except (TypeError, ValueError):
                    ratios = {}
                if isinstance(ratios, dict):
                    for cid, card in home.web_cards.items():
                        if cid in ratios:
                            card.data["panel_pct"] = clamp_panel_pct(ratios[cid])
                    home._save_webcards()
                    home.web_title_changed.emit()
                from .desktop.programablak import _quick_pane
                manager = getattr(self.w, "_quick_windows", None)
                if manager is not None and (pane := _quick_pane(self.w)) is not None:
                    manager.resize_windows(pane)
            home._dash_changed()
        self.ctrl.apply_look()
        self.w.update_sidebar()
        home.apply_chart_style(self.ctrl.opt("fancy_charts", True))
        self.refresh()

    def vault(self):
        title = NAMES["vault"]
        action, ok = QInputDialog.getItem(self.w, title, "A széfben az eredeti fájlnév is titkosított.",
                                          ["Titkosított másolat készítése", "Másolat kimentése"], 0, False)
        if not ok or self.ctrl.locked:
            return
        adding = action.startswith("Titkosított")
        if adding:
            path, _ = QFileDialog.getOpenFileName(self.w, "Dokumentum hozzáadása")
            if not path or self.ctrl.locked:
                return
            source = Path(path)
            if not source.is_file() or source.stat().st_size > data.MAX_FILE:
                raise ValueError("Válassz legfeljebb 15 MiB méretű fájlt.")
        else:
            files = sorted((p.name for p in data.vault_dir().glob("*.ksz")), reverse=True)
            if not files:
                QMessageBox.information(self.w, title, "A széf még üres.")
                return
            name, ok = QInputDialog.getItem(self.w, title, "Mentés dátum és azonosító szerint", files, 0, False)
            if not ok or self.ctrl.locked:
                return
            source = data.vault_dir() / name
        password, ok = QInputDialog.getText(self.w, title, "Jelszó (nem állítható vissza)", QLineEdit.EchoMode.Password)
        if not ok or self.ctrl.locked:
            return
        if adding:
            again, ok = QInputDialog.getText(self.w, title, "Jelszó ismét", QLineEdit.EchoMode.Password)
            if not ok or self.ctrl.locked:
                return
            if again != password:
                raise ValueError("A két jelszó eltér.")
            dest = data.seal(source, password)
            QMessageBox.information(self.w, title, "Ellenőrzött másolat készült. Az eredeti megmaradt.\n" + dest.name)
        else:
            name, contents = data.unseal(source, password)
            path, _ = QFileDialog.getSaveFileName(self.w, "Titkosítatlan másolat új fájlba", str(Path(save_dir()) / name))
            if path and not self.ctrl.locked:
                data.write_new(path, contents)

    def search(self):
        w = self.w
        dialog = QDialog(w)
        dialog.setWindowTitle("Keresés a Kapocsban")
        dialog.resize(640, 430)
        layout = QVBoxLayout(dialog)
        field = QLineEdit()
        field.setPlaceholderText("Funkció, beállítás, letöltés vagy fájlnév…")
        layout.addWidget(field)
        results = QListWidget()
        layout.addWidget(results)
        rows = []
        for label, key in (("Kezdőlap", "home"), ("Letöltések", "downloads"), ("Telefon", "phone"),
                           ("Programok", "programs"), ("Fájlküldés", "remote"), ("Takarítás", "clean")):
            rows.append((label, lambda k=key: w.select(getattr(w, k + "_index"))))
        def settings(tab):
            if w.settings_form:
                w.stack.setCurrentIndex(w.settings_index)
                w.settings_form.show_tab(tab)
            else:
                w.open_settings(tab)
        for label, tab in (("Általános", "general"), ("Kezdőlap", "home"), ("Üveghatás", "glass"),
                           ("Biztonság", "security"), ("Meghajtók", "drives"), ("Extrák", "extras"),
                           ("Üvegeffektek", "effects"),
                           ("Üzenetküldés", "messaging"), ("Fájlküldés", "send")):
            rows.append(("Beállítások · " + label, lambda t=tab: settings(t)))
        for key, label in NAMES.items():
            direct = key in KEYS and key not in ("search", "panic") and enabled(self.st, key)
            rows.append((label, (lambda k=key: self.run(k)) if direct else lambda: settings("extras")))
        for item in self.ctrl.downloads.items:
            if item.name:
                rows.append(("Letöltés · " + item.name, lambda i=item: self.show_file(i.path)
                             if i.state == "done" and i.path else w.select(w.downloads_index)))
        folder = w.files_page.current() or save_dir()
        excluded = getattr(getattr(w.files_page, "model", None), "excluded", ())
        listed = rejtett.names(folder)
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if os.path.splitext(entry.name)[1].casefold() in excluded and not entry.is_dir():
                        continue
                    if not entry.name.startswith(".") and entry.name not in listed:
                        rows.append(("Fájlok · " + entry.name, lambda p=entry.path: self.show_file(p)))
                    if len(rows) >= 5000:
                        break
        except OSError:
            pass
        matches = []
        def filter_rows(text):
            terms = text.casefold().split()
            matches[:] = [(s, fn) for s, fn in rows if all(t in s.casefold() for t in terms)][:100]
            results.clear()
            results.addItems([s for s, _ in matches])
            results.setCurrentRow(0)
        field.textChanged.connect(filter_rows)
        field.returnPressed.connect(dialog.accept)
        results.itemActivated.connect(dialog.accept)
        filter_rows("")
        if dialog.exec() and not self.ctrl.locked and results.currentRow() >= 0:
            matches[results.currentRow()][1]()
        dialog.deleteLater()

    def show_file(self, path):
        if not os.path.exists(path) or not self.w.show_in_files(path):
            QMessageBox.information(self.w, "Keresés", "A fájl nem érhető el a Kapocs fájlkezelőjében.")
