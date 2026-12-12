"""A háttér és a vezérlők közös szünetállapota."""

from PyQt6.QtCore import QSettings


def pause_settings(runtime):
    settings = QSettings(str(runtime / "controls.ini"), QSettings.Format.IniFormat)
    settings.sync()
    return settings


def is_paused(runtime):
    return pause_settings(runtime).value("paused", False, type=bool)


def set_paused(runtime, paused):
    runtime.mkdir(mode=0o700, exist_ok=True)
    settings = pause_settings(runtime)
    settings.setValue("paused", paused)
    settings.sync()
