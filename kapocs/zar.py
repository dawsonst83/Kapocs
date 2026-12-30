"""Jelszavas védelem: zárolt állapotban a Kapocs ablaka csak a jelszó megadása után mutat
bármit. A jelszót nem tárolja, csak egy sózott, lassú (scrypt) lenyomatot róla."""
from .elemek import *  # noqa: F401,F403

from PyQt6.QtCore import QEvent as _QEvent


def hash_password(pw: str) -> str:
    salt = secrets.token_bytes(16)
    h = hashlib.scrypt(pw.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return f"scrypt${salt.hex()}${h.hex()}"


def check_password(pw: str, stored: str) -> bool:
    try:
        kind, salt, h = stored.split("$")
        if kind != "scrypt":
            return False
        calc = hashlib.scrypt(pw.encode("utf-8"), salt=bytes.fromhex(salt), n=2 ** 14, r=8, p=1, dklen=32)
        return secrets.compare_digest(calc.hex(), h)
    except (ValueError, TypeError):
        return False


class LockScreen(QWidget):
    """A teljes ablakot eltakaró zárképernyő jelszómezővel."""
    unlocked = pyqtSignal()

    def __init__(self, ctrl, parent=None):
        super().__init__(parent)
        self.ctrl = ctrl
        self.fails = 0
        self.wait_until = 0.0
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("lock")
        self.apply_look()
        outer = QVBoxLayout(self)
        outer.addStretch(1)
        card = QFrame()
        card.setObjectName("lockcard")
        card.setFixedWidth(360)
        lay = QVBoxLayout(card)
        lay.setContentsMargins(28, 26, 28, 24)
        lay.setSpacing(10)
        icon = QLabel()
        icon.setPixmap(ctrl.app_icon.pixmap(64, 64))
        icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(icon)
        title = QLabel(f"<b>{APP_NAME} zárolva</b>")
        f = title.font()
        f.setPixelSize(18)
        title.setFont(f)
        title.setAlignment(Qt.AlignmentFlag.AlignCenter)
        lay.addWidget(title)
        self.pw = QLineEdit()
        self.pw.setEchoMode(QLineEdit.EchoMode.Password)
        self.pw.setPlaceholderText("Jelszó")
        self.pw.setMinimumHeight(36)
        self.pw.returnPressed.connect(self.try_unlock)
        lay.addWidget(self.pw)
        self.msg = QLabel("")
        self.msg.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.msg.setStyleSheet("color: #B03A2E;")
        lay.addWidget(self.msg)
        b = QPushButton("Feloldás")
        b.setMinimumHeight(34)
        b.setDefault(True)
        b.clicked.connect(self.try_unlock)
        lay.addWidget(b)
        row = QHBoxLayout()
        row.addStretch(1)
        row.addWidget(card)
        row.addStretch(1)
        outer.addLayout(row)
        outer.addStretch(1)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)

    def apply_look(self):
        if is_dark():
            self.setStyleSheet("QWidget#lock { background: rgba(0,0,0,70); }"
                               "QFrame#lockcard { background: rgba(28,33,40,225); "
                               "border: 1px solid rgba(255,255,255,40); border-radius: 18px; }")
        else:
            self.setStyleSheet("QWidget#lock { background: rgba(255,255,255,60); }"
                               "QFrame#lockcard { background: rgba(255,255,255,215); "
                               "border: 1px solid rgba(0,0,0,30); border-radius: 18px; }")

    def showEvent(self, e):
        super().showEvent(e)
        self.pw.clear()
        self.msg.setText("")
        QTimer.singleShot(0, self.pw.setFocus)

    def _tick(self):
        left = int(self.wait_until - time.time() + 0.99)
        if left > 0:
            self.msg.setText(f"Túl sok hibás próbálkozás. Várj {left} mp-et.")
        else:
            self.timer.stop()
            self.msg.setText("")
            self.pw.setEnabled(True)
            self.pw.setFocus()

    def try_unlock(self):
        if time.time() < self.wait_until:
            return
        stored = str(self.ctrl.settings.value("lock/hash", "") or "")
        if stored and check_password(self.pw.text(), stored):
            self.fails = 0
            self.pw.clear()
            self.unlocked.emit()
            return
        from .biztonsag import event
        event("Sikertelen feloldás")
        self.fails += 1
        self.pw.clear()
        if self.fails >= 5:                     # 5 hiba után egyre hosszabb várakozás
            self.wait_until = time.time() + min(300, 30 * (self.fails - 4))
            self.pw.setEnabled(False)
            self.timer.start(500)
            self._tick()
        else:
            self.msg.setText("Hibás jelszó.")


class IdleWatcher(QObject):
    """Egér/billentyű tevékenység figyelése az egész alkalmazásban (tétlenségi zároláshoz)."""
    def __init__(self, parent=None):
        super().__init__(parent)
        self.last = time.monotonic()

    def eventFilter(self, obj, ev):
        if ev.type() in (_QEvent.Type.MouseButtonPress, _QEvent.Type.KeyPress,
                         _QEvent.Type.Wheel, _QEvent.Type.MouseMove):
            self.last = time.monotonic()
        return False


class PasswordDialog(QDialog):
    """Jelszó beállítása / módosítása / kikapcsolása (a régi jelszó megadásával)."""
    def __init__(self, ctrl, mode: str, parent=None):
        super().__init__(parent)
        self.ctrl, self.mode = ctrl, mode           # mode: set | change | remove
        self.setWindowTitle({"set": "Jelszó beállítása", "change": "Jelszó módosítása",
                             "remove": "Jelszavas védelem kikapcsolása"}[mode] + f" – {APP_NAME}")
        form = QFormLayout(self)
        self.old = self.new1 = self.new2 = None
        if mode in ("change", "remove"):
            self.old = QLineEdit()
            self.old.setEchoMode(QLineEdit.EchoMode.Password)
            form.addRow("Jelenlegi jelszó:", self.old)
        if mode in ("set", "change"):
            self.new1 = QLineEdit()
            self.new1.setEchoMode(QLineEdit.EchoMode.Password)
            self.new2 = QLineEdit()
            self.new2.setEchoMode(QLineEdit.EchoMode.Password)
            form.addRow("Új jelszó:", self.new1)
            form.addRow("Új jelszó még egyszer:", self.new2)
            hint = QLabel("Legalább 4 karakter. Ha elfelejted, a Kapocs beállításaiból törölhető\n"
                          "(~/.config/kapocs/kapocs.conf, a [lock] rész).")
            hint.setStyleSheet("color: palette(placeholder-text);")
            hint.setWordWrap(True)
            form.addRow(hint)
        self.err = QLabel("")
        self.err.setStyleSheet("color: #B03A2E;")
        form.addRow(self.err)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.button(QDialogButtonBox.StandardButton.Ok).setText("Mentés")
        bb.button(QDialogButtonBox.StandardButton.Cancel).setText("Mégse")
        bb.accepted.connect(self._ok)
        bb.rejected.connect(self.reject)
        form.addRow(bb)

    def _ok(self):
        st = self.ctrl.settings
        if self.old is not None and not check_password(self.old.text(), str(st.value("lock/hash", "") or "")):
            self.err.setText("A jelenlegi jelszó hibás.")
            return
        if self.mode == "remove":
            st.remove("lock/hash")
            self.accept()
            return
        if len(self.new1.text()) < 4:
            self.err.setText("A jelszó legalább 4 karakter legyen.")
            return
        if self.new1.text() != self.new2.text():
            self.err.setText("A két új jelszó nem egyezik.")
            return
        st.setValue("lock/hash", hash_password(self.new1.text()))
        self.accept()


# a többi modul innen importál mindent (az aláhúzásos neveket is)
__all__ = [n for n in list(globals()) if not n.startswith("__")]
