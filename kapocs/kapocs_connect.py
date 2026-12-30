"""A telefonról indítható lejátszás és a párosított böngészők korlátozása."""
from PyQt6.QtWidgets import QCheckBox, QDialog, QDialogButtonBox, QLabel, QVBoxLayout

from .nyelv import tr


def rights(session, allowed):
    if session is None:
        return frozenset()
    saved = session.get("rights")
    if "rights" in session:
        allowed = allowed.intersection(x for x in saved if isinstance(x, str)) if isinstance(saved, list) else frozenset()
    return allowed if "files" in allowed else allowed.difference({"upload"})


def edit(parent, web, key):
    from .web import AWAY_RIGHTS, ALL_RIGHTS
    session = web.sessions().get(key)
    if not session:
        return
    dialog = QDialog(parent)
    dialog.setWindowTitle(tr("Böngésző jogosultságai – ") + str(session.get("name", "Telefon")))
    layout = QVBoxLayout(dialog)
    layout.addWidget(QLabel("A Tailscale külön korlátozásai is érvényesek."))
    titles = dict(home="Kezdőlap", files="Fájlok megnyitása és letöltése", upload="Feltöltés",
                  remote="Távirányító, média és vágólap", lists="Közös listák", downloads="Letöltések")
    boxes = {}
    for name, _, _ in AWAY_RIGHTS:
        boxes[name] = box = QCheckBox(titles[name])
        box.setChecked(name in rights(session, ALL_RIGHTS))
        layout.addWidget(box)
    boxes["upload"].setEnabled(boxes["files"].isChecked())
    boxes["files"].toggled.connect(boxes["upload"].setEnabled)
    buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
    buttons.accepted.connect(dialog.accept)
    buttons.rejected.connect(dialog.reject)
    layout.addWidget(buttons)
    if dialog.exec():
        with web.lock:
            sessions = web.sessions()
            if key in sessions:
                sessions[key]["rights"] = [k for k, b in boxes.items() if b.isEnabled() and b.isChecked()]
                web.save_sessions(sessions)


def media(action):
    if action not in ("Previous", "PlayPause", "Next"):
        return False
    from PyQt6.QtDBus import QDBusConnection, QDBusMessage
    bus = QDBusConnection.sessionBus()
    if not bus.isConnected():
        return False
    players = sorted(n for n in bus.interface().registeredServiceNames().value() if n.startswith("org.mpris.MediaPlayer2."))
    if not players:
        return False
    path = "/org/mpris/MediaPlayer2"
    interface = "org.mpris.MediaPlayer2.Player"
    chosen = players[0]
    for player in players[:8]:
        query = QDBusMessage.createMethodCall(player, path, "org.freedesktop.DBus.Properties", "Get")
        query.setArguments([interface, "PlaybackStatus"])
        if bus.call(query, timeout=250).arguments() == ["Playing"]:
            chosen = player
            break
    reply = bus.call(QDBusMessage.createMethodCall(chosen, path, interface, action), timeout=700)
    return reply.type() == QDBusMessage.MessageType.ReplyMessage
