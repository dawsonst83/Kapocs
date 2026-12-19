"""Külön Firefox-ablak, a felhasználó saját profiljával."""
import json
import shutil
import subprocess
import uuid

from PyQt6.QtCore import QPoint, QRect, QTimer, QUrl
from PyQt6.QtWidgets import QMessageBox


def placement(rect):
    box = dict(x=rect.x(), y=rect.y(), width=rect.width(), height=rect.height())
    return r"""
let done = false;
function place(w) {
    if (done || !w.normalWindow || w.transient ||
        !/^(firefox(-esr)?|org\.mozilla\.firefox)$/i.test(String(w.resourceClass))) return;
    done = true;
    workspace.windowAdded.disconnect(place);
    w.setMaximize(false, false);
    w.frameGeometry = BOX;
}
workspace.windowAdded.connect(place);
""".replace("BOX", json.dumps(box))


def align_next(card):
    from .desktop.programablak import _run_script, _unload
    rect = QRect(card.mapToGlobal(QPoint()), card.size()).intersected(card.screen().availableGeometry())
    if rect.width() < 300 or rect.height() < 200:
        return
    name = "kapocs-firefox-" + uuid.uuid4().hex
    if _run_script(name, placement(rect)):
        QTimer.singleShot(6000, lambda: _unload(name))
        return name


def launch(parent, address, *, install=False):
    browser = shutil.which("firefox") or shutil.which("firefox-esr")
    if not browser:
        QMessageBox.warning(parent, "Firefox", "A Firefox nem található. Telepítsd, vagy válaszd a beépített böngészőt.")
        return
    url = QUrl(address)
    if install:
        from .letoltes import signed_extension
        path = signed_extension()
        if not path:
            QMessageBox.warning(parent, "Kapocs letöltő", "Hiányzik az aláírt Firefox-bővítmény.")
            return
        url = QUrl.fromLocalFile(path)
    elif not url.isValid() or url.scheme() not in ("http", "https") or not url.host():
        QMessageBox.warning(parent, "Firefox", "Csak HTTP és HTTPS webcím nyitható meg.")
        return
    if not install:
        from .biztonsag import allowed_address
        if not allowed_address(url, parent.settings):
            QMessageBox.warning(parent, "Firefox", "A Kapocs letiltotta a gyanús webcímet.")
            return
    watcher = None
    if not install and parent.settings.value("opt/firefox_align", True, type=bool):
        watcher = align_next(parent)
    try:
        subprocess.Popen([browser, "-new-window", bytes(url.toEncoded()).decode("ascii")],
                         start_new_session=True)
    except OSError as exc:
        if watcher:
            from .desktop.programablak import _unload
            _unload(watcher)
        QMessageBox.warning(parent, "Firefox", str(exc))
