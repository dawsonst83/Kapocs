"""Külön bekapcsolható asztali funkciók."""
import os
from pathlib import Path

from PyQt6.QtCore import QObject, QTimer, Qt, QEvent, QVariantAnimation, QEasingCurve, QRectF
from PyQt6.QtGui import QCursor, QPainter, QColor, QPen, QRadialGradient, QShortcut, QKeySequence
from PyQt6.QtWidgets import QGraphicsDropShadowEffect
from PyQt6.QtWidgets import (QApplication, QCheckBox, QDialog, QFileDialog, QGroupBox, QHBoxLayout,
                             QInputDialog, QLabel, QLineEdit, QListWidget, QMessageBox, QPushButton,
                             QTextBrowser, QVBoxLayout, QWidget)

from . import biztonsag as security
from . import extra_adatok as data
from .common import save_dir

GROUPS = (
    ("Megjelenés", (
        ("dynamic", "Dinamikus üveg", "A Prizma feliratainak és ikonjainak kontrasztja a háttérképet követi."),
        ("rim", "Fénykövető üvegperem", "A kezdőlapi kártyák peremén fény követi az egeret."),
        ("lift", "Lebegő kártyák", "A kezdőlapi kártya megemelkedik és nagyobb lesz. Energiatakarékos módban szünetel."),
        ("themes", "Saját témák", "Az elmentett üveg-, szín- és ikonbeállítások név szerinti kezelése."))),
    ("Biztonság", (
        ("shield", "Adatvédelmi pajzs", "A Kapocs főablakát takarja el. Az értesítések szünetelnek."),
        ("center", "Biztonsági központ", "Kapcsolatok, eszközök és a helyi eseménynapló."),
        ("vault", "Titkosított fájlszéf", "Jelszavas másolatok, legfeljebb 15 MiB fájlonként. Az eredeti megmarad."),
        ("panic", "Vészlezárás", "Kapocs-jelszó kell. Leállítja a webes elérést, párosításokat, csevegést és fájlküldést."))),
    ("Kényelem", (
        ("search", "Gyorskereső", "Oldalak, beállítások, letöltések és az aktuális mappa fájljai."),
        ("spaces", "Munkaterületek", "A kezdőlapi kártyák elrendezése, méretei és láthatósága."),
        ("history", "Időgép", "Az utolsó 20 felületi beállítás mentése. Jelszavak és jogosultságok nélkül."),
        ("eco", "Energiatakarékos mód", "Ritkább rendszerfigyelés, szünetelő egéreffektek. A riasztások változatlanok."))))
KEYS = dict(shield="Ctrl+Alt+Shift+H", panic="Ctrl+Alt+Shift+L", search="Ctrl+Alt+Shift+K", center="Ctrl+Alt+Shift+B",
            vault="Ctrl+Alt+Shift+V", themes="Ctrl+Alt+Shift+T", spaces="Ctrl+Alt+Shift+M", history="Ctrl+Alt+Shift+I")
NAMES = {key: title for _, rows in GROUPS for key, title, _ in rows}


def enabled(st, key):
    return st.value("extra/" + key, False, type=bool)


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
    def __init__(self, card):
        super().__init__(card)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground)

    def paintEvent(self, event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        light = QRadialGradient(self.mapFromGlobal(QCursor.pos()).toPointF(), 145)
        light.setColorAt(0, QColor(255, 255, 255, 245))
        light.setColorAt(.55, QColor(127, 219, 255, 155))
        light.setColorAt(1, QColor(127, 219, 255, 0))
        p.setPen(QPen(light, 3))
        p.drawRoundedRect(QRectF(self.rect()).adjusted(2, 2, -2, -2), 13, 13)
        p.end()


class Extras(QObject):
    def __init__(self, ctrl):
        super().__init__(ctrl.window)
        self.ctrl, self.w, self.st = ctrl, ctrl.window, ctrl.settings
        self.shield = None
        self.in_dialog = False
        self.card = self.glow = None
        self.motions = {}
        self.timer = QTimer(self, interval=40)
        self.timer.timeout.connect(self.hover)
        self.shortcuts = {}
        for key, seq in KEYS.items():
            shortcut = QShortcut(QKeySequence(seq), self.w)
            shortcut.activated.connect(lambda k=key: self.run(k))
            self.shortcuts[key] = shortcut
        self.w.installEventFilter(self)
        self.refresh()

    def refresh(self):
        for key, shortcut in self.shortcuts.items():
            shortcut.setEnabled(enabled(self.st, key))
        home = self.w.home_page
        eco = enabled(self.st, "eco")
        home.timer.setInterval(10000 if eco else 2000)
        home.clock_timer.setInterval(10000 if eco else 2000)
        self.lift, self.rim = enabled(self.st, "lift"), enabled(self.st, "rim")
        self.reset_hover()
        self.timer.stop()
        if not eco and (self.lift or self.rim):
            self.timer.start()
        if not enabled(self.st, "shield"):
            self.unshield()

    def finish_motion(self, card):
        from PyQt6 import sip
        motion = self.motions.pop(card, None)
        if motion is None:
            return
        animation, origin, last, shadow = motion
        animation.stop()
        animation.deleteLater()
        if not sip.isdeleted(card):
            if card.geometry() == last:
                card.setGeometry(origin)
            if shadow is not None and card.graphicsEffect() is shadow:
                card.setGraphicsEffect(None)

    def lift_card(self, card):
        from PyQt6 import sip
        if card in self.motions:
            animation = self.motions[card][0]
            animation.setDirection(QVariantAnimation.Direction.Forward)
            return
        origin = card.geometry()
        shadow = None
        if card.graphicsEffect() is None:
            shadow = QGraphicsDropShadowEffect(card)
            shadow.setColor(QColor(0, 0, 0, 0))
            card.setGraphicsEffect(shadow)
        animation = QVariantAnimation(self)
        animation.setDuration(220)
        animation.setStartValue(0.0)
        animation.setEndValue(1.0)
        animation.setEasingCurve(QEasingCurve.Type.InOutCubic)
        motion = [animation, origin, origin, shadow]
        self.motions[card] = motion

        def frame(t):
            if sip.isdeleted(card) or card.geometry() != motion[2]:
                self.finish_motion(card)
                return
            dx = round(origin.width() * .015 * t)
            dy = round(origin.height() * .015 * t)
            up = round(10 * t)
            card.setGeometry(origin.adjusted(-dx, -dy - up, dx, dy - up))
            motion[2] = card.geometry()
            if shadow is not None and not sip.isdeleted(shadow):
                shadow.setOffset(0, 8 * t)
                shadow.setBlurRadius(4 + 20 * t)
                shadow.setColor(QColor(0, 0, 0, round(115 * t)))

        def finished():
            if animation.direction() == QVariantAnimation.Direction.Backward:
                self.finish_motion(card)

        animation.valueChanged.connect(frame)
        animation.finished.connect(finished)
        animation.start()

    def reset_hover(self, smooth=False):
        from PyQt6 import sip
        if not smooth:
            for card in list(self.motions):
                self.finish_motion(card)
        elif self.card in self.motions:
            animation = self.motions[self.card][0]
            animation.setDirection(QVariantAnimation.Direction.Backward)
            if animation.state() == QVariantAnimation.State.Stopped:
                animation.start()
        if self.glow is not None and not sip.isdeleted(self.glow):
            self.glow.hide()
            self.glow.deleteLater()
        self.card = self.glow = None

    def hover(self):
        home = self.w.home_page
        dash = home.dash
        target = None
        if home.isVisible() and not (self.ctrl.locked or self.shield or dash.editing or QApplication.mouseButtons()):
            pos = QCursor.pos()
            for card, _ in dash.cards.values():
                bounds = self.motions[card][1] if card in self.motions else card.geometry()
                if card.isVisible() and bounds.contains(card.parentWidget().mapFromGlobal(pos)):
                    target = card
                    break
        if target is not self.card:
            self.reset_hover(smooth=not dash.editing)
            if target is not None:
                self.card = target
                if self.lift:
                    self.lift_card(target)
                if self.rim:
                    self.glow = Glow(target)
                    self.glow.show()
        if target is None:
            return
        if self.glow:
            self.glow.setGeometry(target.rect())
            self.glow.update()

    def eventFilter(self, obj, event):
        if self.shield and event.type() == QEvent.Type.Resize:
            self.shield.setGeometry(self.w.rect())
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
        self.w.phone_page.screen_card.stop(wait=False)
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
                data.remember(self.st, kind, name)
            return
        name, ok = QInputDialog.getItem(self.w, title, "Mentett állapot", list(reversed(records)), 0, False)
        if not ok or self.ctrl.locked:
            return
        if action == "Törlés":
            if QMessageBox.question(self.w, title, "Törlöd a kiválasztott mentést?") == QMessageBox.StandardButton.Yes:
                import json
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
        try:
            with os.scandir(folder) as entries:
                for entry in entries:
                    if not entry.name.startswith("."):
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
