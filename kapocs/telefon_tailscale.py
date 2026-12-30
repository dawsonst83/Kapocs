"""Telefon és tablet oldal, Tailscale kártya: mihez férhet hozzá a telefon házon kívülről. A házi wifire ez nem
vonatkozik. Nincs Mentés gomb: minden pipa azonnal érvényes."""
from .kezdolap import *  # noqa: F401,F403
from .nyelv import tr
from .telefon_kartyak import CARDS_KEY, card_choices, card_chosen, chosen_cards
from .web import AWAY_FOLDERS_KEY, AWAY_KEY, AWAY_RIGHTS, away_folders
from . import web as _web

TWO_COLUMNS = 900                                    # ennél keskenyebb oldalon a kártyák listája alulra kerül


class CheckList(QWidget):
    """Pipálható sorok egymás alatt. Nem QListWidget: annak a jelölőnégyzetei az átlátszó háttéren feketék lennének,
    és külön görgetősávja volna az oldalon belül."""
    changed = pyqtSignal()

    def __init__(self):
        super().__init__()
        self.lay = QVBoxLayout(self)
        self.lay.setContentsMargins(8, 2, 0, 2)
        self.lay.setSpacing(6)
        self.rows = []

    def add(self, label, data, checked):
        short = label if len(label) <= 64 else label[:30] + "…" + label[-33:]
        row = QCheckBox(short.replace("&", "&&"))
        row.key = data
        row.setToolTip(label)
        row.setChecked(checked)
        row.toggled.connect(lambda _on: self.changed.emit())
        self.lay.addWidget(row)
        self.rows.append(row)
        return row

    def clear(self):
        for row in self.rows:
            self.lay.removeWidget(row)
            row.hide()
            row.deleteLater()
        self.rows = []

    def checked(self):
        return [row.key for row in self.rows if row.isChecked()]


class TailscaleCard(HCard):
    def __init__(self, ctrl, parent=None):
        super().__init__(parent=parent)
        self.ctrl, self.loading, self.touched = ctrl, True, set()
        self.lay.setSpacing(8)
        self.away_on = QCheckBox("Elérhető a Kapocs Tailscale-en keresztül")
        self.lay.addWidget(self.away_on)
        self.inner = QWidget()
        self.columns = QBoxLayout(QBoxLayout.Direction.LeftToRight, self.inner)
        self.columns.setContentsMargins(22, 0, 0, 0)
        self.columns.setSpacing(24)
        left = QVBoxLayout()
        left.setSpacing(8)
        self.columns.addLayout(left, 1)
        self.away_checks = {}
        self.away_list = CheckList()
        for key, _default, text in AWAY_RIGHTS:
            check = self.away_checks[key] = QCheckBox(text)
            left.addWidget(check)
            if key == "files":
                left.addWidget(self.away_list)
                self.away_add = QPushButton("Mappa hozzáadása…")
                self.away_add.clicked.connect(self._pick_folder)
                left.addWidget(self.away_add, 0, Qt.AlignmentFlag.AlignLeft)
                left.addWidget(self._hint("Csak a kipipált mappák és a bennük lévők érhetők el. "
                                          "A hozzáadott mappa a pipa kivételével kerül le a listáról."))
        left.addStretch(1)
        self.away_cards_box = QWidget()
        right = QVBoxLayout(self.away_cards_box)
        right.setContentsMargins(0, 0, 0, 0)
        right.addWidget(QLabel("A Kezdőlap kártyái a telefonon:"))
        self.away_cards = CheckList()
        self.cards_missing = []
        right.addWidget(self.away_cards)
        row = QHBoxLayout()
        for text, state in (("Mind", True), ("Egyik sem", False)):
            button = QPushButton(text)
            button.clicked.connect(lambda _, value=state: [c.setChecked(value) for c in self.away_cards.rows])
            row.addWidget(button)
        row.addStretch(1)
        right.addLayout(row)
        right.addStretch(1)
        self.columns.addWidget(self.away_cards_box, 1)
        self.lay.addWidget(self.inner)
        self.state = self._hint("")
        self.state.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.lay.addWidget(self.state)

        self.save_timer = QTimer(self, singleShot=True, interval=0)       # a „Mind” sok pipája egyetlen mentés
        self.save_timer.timeout.connect(self.save)
        for check in (self.away_on, *self.away_checks.values()):
            check.toggled.connect(lambda _on: self._changed("rights"))
        self.away_list.changed.connect(lambda: self._changed("folders"))
        self.away_cards.changed.connect(lambda: self._changed("cards"))
        self.state_timer = QTimer(self, interval=3000)
        self.state_timer.timeout.connect(self.show_state)
        self.load()

    @staticmethod
    def _hint(text):
        label = QLabel(text)
        label.setWordWrap(True)
        label.setProperty("muted", True)
        return label

    def fit_width(self, width):
        D = QBoxLayout.Direction
        self.columns.setDirection(D.LeftToRight if width >= TWO_COLUMNS else D.TopToBottom)

    def showEvent(self, e):
        super().showEvent(e)
        self.load()                                  # közben új meghajtó vagy kártya kerülhetett a gépre
        self.state_timer.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.state_timer.stop()

    # --- betöltés
    def load(self):
        if self.touched:
            self.save()
        st = self.ctrl.settings
        self.loading = True
        try:
            self.away_on.setChecked(st.value(AWAY_KEY, True, type=bool))
            for key, default, _text in AWAY_RIGHTS:
                self.away_checks[key].setChecked(st.value(f"tailscale/{key}", default, type=bool))
            self.away_list.clear()
            chosen = {os.path.realpath(p): p for p in away_folders(st)}
            for name, path in self.ctrl.web.roots():
                label = name if path in name or short_path(path) in name else f"{name} ({short_path(path)})"
                self.away_list.add(label, path, chosen.pop(os.path.realpath(path), None) is not None)
            for path in chosen.values():             # külön hozzáadott mappa, vagy most nem csatolt meghajtó
                self.away_list.add(short_path(path) + ("" if os.path.isdir(path) else " (most nem elérhető)"), path, True)
            self.away_cards.clear()
            cards = chosen_cards(st)
            for cid, label in card_choices(self.ctrl):
                self.away_cards.add(label, cid, card_chosen(cid, cards))
            # a most nem létező (pl. kihúzott meghajtó) kártyák pipája megmarad
            self.cards_missing = sorted((cards or set()) - {row.key for row in self.away_cards.rows})
        finally:
            self.loading = False
        self._sync()
        self.show_state()

    def _sync(self):
        self.inner.setEnabled(self.away_on.isChecked())
        self.away_cards_box.setEnabled(self.away_checks["home"].isChecked())
        files = self.away_checks["files"].isChecked()
        self.away_list.setEnabled(files)
        self.away_checks["upload"].setEnabled(files)

    def show_state(self):
        ip = _web.tailscale_ipv4()
        text = (f"✓ A Tailscale fut, a gép címe: {ip}" if ip else
                "A Tailscale most nem fut ezen a gépen. Telepítés: sudo pacman -S tailscale, majd "
                "sudo systemctl enable --now tailscaled és sudo tailscale up")
        text += ("\nA módosítás azonnal érvényes. Feljebb a „Kapocs a telefon böngészőjében” is legyen bekapcsolva. "
                 "A rejtett fájlok sosem érhetők el. A házi wifin a párosított telefon mindent elér.")
        if self.state.text() != text:
            self.state.setText(text)

    # --- mentés
    def _changed(self, what):
        if self.loading:
            return
        self.touched.add(what)
        self._sync()
        self.save_timer.start()

    def save(self):
        """Csak azt írja, amihez hozzányúltak: az érintetlen listák az alapértelmezést követik tovább."""
        self.save_timer.stop()
        touched, self.touched = self.touched, set()
        st = self.ctrl.settings
        if "rights" in touched:
            st.setValue(AWAY_KEY, self.away_on.isChecked())
            for key, check in self.away_checks.items():
                st.setValue(f"tailscale/{key}", check.isChecked())
        if "folders" in touched:
            st.setValue(AWAY_FOLDERS_KEY, json.dumps(self.away_list.checked(), ensure_ascii=False))
        if "cards" in touched:
            st.setValue(CARDS_KEY, json.dumps(self.away_cards.checked() + self.cards_missing, ensure_ascii=False))
        if touched:
            st.sync()                                # a webszerver a következő kérésnél már ezt lássa

    # --- mappa hozzáadása
    def _pick_folder(self):
        path = QFileDialog.getExistingDirectory(self.window(), tr("Melyik mappa legyen elérhető a telefonról?"),
                                                os.path.expanduser("~"))
        error = self.add_folder(path) if path else ""
        if error:
            QMessageBox.information(self.window(), APP_NAME, error)

    def add_folder(self, path) -> str:
        """Egy mappa felvétele kipipálva (ha már a listán van, csak a pipa); hibaüzenet vagy ""."""
        real = os.path.realpath(path)
        if real == "/" or any(part.startswith(".") for part in real.split(os.sep)):
            return ("A teljes fájlrendszer és a rejtett mappák nem tehetők elérhetővé, mert jelszavak és kulcsok "
                    "lehetnek bennük.")
        item = next((row for row in self.away_list.rows if os.path.realpath(row.key) == real), None)
        if item is None:
            self.away_list.add(short_path(path), path, True)
            self._changed("folders")
        else:
            item.setChecked(True)
        self.away_checks["files"].setChecked(True)
        return ""
