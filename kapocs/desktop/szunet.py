"""A háttér és a vezérlők közös szünetállapota."""

from PyQt6.QtCore import QFileSystemWatcher, QSettings


def pause_settings(runtime):
    settings = QSettings(str(runtime / "controls.ini"), QSettings.Format.IniFormat)
    settings.sync()
    return settings


def watch_paused(runtime, parent, changed):
    """A szünetállapotot más folyamat is átírhatja: a mappa változásakor szól, nem kell kérdezgetni."""
    runtime.mkdir(mode=0o700, exist_ok=True)
    watcher = QFileSystemWatcher([str(runtime)], parent)
    watcher.directoryChanged.connect(changed)
    return watcher


def is_paused(runtime):
    return pause_settings(runtime).value("paused", False, type=bool)


def set_paused(runtime, paused):
    runtime.mkdir(mode=0o700, exist_ok=True)
    settings = pause_settings(runtime)
    settings.setValue("paused", paused)
    settings.sync()
