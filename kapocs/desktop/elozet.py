"""Programfülek előnézete. A külső ablakot közvetlenül a KWin rajzolja."""
import uuid

from PyQt6.QtCore import QPoint, Qt, QTimer
from PyQt6.QtWidgets import QLabel


def thumbnail_source(window_id, x, y):
    uid = uuid.UUID(str(window_id))
    return f"""import QtQuick
import QtQuick.Window
import org.kde.kwin as KWin

Window {{
    id: popup
    x: {int(x)}
    y: {int(y)}
    width: 272
    height: 164
    color: "#e5103045"
    flags: Qt.ToolTip | Qt.FramelessWindowHint | Qt.WindowDoesNotAcceptFocus | Qt.WindowTransparentForInput
    visible: thumb.client !== null && lifetime.running
    KWin.WindowThumbnail {{
        id: thumb
        anchors.fill: parent
        anchors.margins: 5
        wId: "{uid}"
    }}
    Timer {{ id: lifetime; interval: 5000; running: true }}
}}
"""


class Preview:
    def __init__(self, manager):
        self.manager = manager
        self.button = self.popup = self.script = None
        self.timer = QTimer(manager, interval=5000, singleShot=True)
        self.timer.timeout.connect(self.clear)

    def clear(self):
        self.timer.stop()
        self.button = None
        if self.popup is not None:
            self.popup.hide()
            self.popup.deleteLater()
            self.popup = None
        if self.script:
            from .programablak import _unload
            _unload(self.script)
            self.script = None

    def show(self, button):
        from ..extrak import enabled
        from .programablak import _run_script
        self.clear()
        manager = self.manager
        ctrl = manager.window.ctrl
        if (not hasattr(ctrl, "settings") or ctrl.locked or getattr(getattr(ctrl, "extras", None), "shield", None)
                or not enabled(ctrl.settings, "preview") or enabled(ctrl.settings, "eco")):
            return False
        area = button.screen().availableGeometry()
        pos = button.mapToGlobal(QPoint(0, button.height() + 4))
        x = max(area.left(), min(pos.x(), area.right() - 272))
        y = max(area.top(), min(pos.y(), area.bottom() - 164))
        if button.is_web:
            key = next((k for k, b in manager.web_buttons.items() if b is button), None)
            card = manager.window.home_page.web_cards.get(key[4:]) if key else None
            if card is None or card.private_profile is not None:
                return False
            view = card.view
            if view is None or not card.loaded or card.firefox_mode:
                return False
            # A már betöltött, háttérben lévő Qt lapot is le lehet rajzolni.
            # Új lapot ezért nem töltünk be, képernyőképet nem mentünk.
            image = view.grab()
            if image.isNull():
                return False
            self.popup = QLabel(manager.window, Qt.WindowType.ToolTip)
            self.popup.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
            self.popup.setStyleSheet("background:#103045; padding:4px; border:1px solid #65d8e8")
            self.popup.setPixmap(image.scaled(260, 152, Qt.AspectRatioMode.KeepAspectRatio,
                                              Qt.TransformationMode.SmoothTransformation))
            self.popup.adjustSize()
            self.popup.move(x, y)
            self.popup.show()
        else:
            target = next((e["id"] for e in manager.entries.values() if e["button"] is button), None)
            if not target:
                return False
            try:
                source = thumbnail_source(target, x, y)
            except ValueError:
                return False
            name = "kapocs-preview-" + uuid.uuid4().hex
            if not _run_script(name, source, qml=True):
                return False
            self.script = name
        self.button = button
        self.timer.start()
        return True
