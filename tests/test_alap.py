"""Alapok: minden modul betölthető, minden használt név létezik, verziószám rendben."""
import builtins
import dis
import importlib
import types

import pytest

MODULES = ["common", "frissites", "elemek", "messenger", "localsend", "tavoli", "kozeli", "naptar",
           "fajlkezelo", "ftp_fotok", "ftp_nezet", "ftp_oldal", "zar", "beallitasok", "rendszer", "idojaras", "kezdolap", "kdeconnect", "web", "telefon", "ablak", "main"]


def _globals_used(code):
    out = set()
    for ins in dis.get_instructions(code):
        if ins.opname in ("LOAD_GLOBAL", "LOAD_NAME") and isinstance(ins.argval, str):
            out.add(ins.argval)
    for c in code.co_consts:
        if isinstance(c, types.CodeType):
            out |= _globals_used(c)
    return out


@pytest.mark.parametrize("name", MODULES)
def test_modul_betoltheto_es_nincs_hianyzo_nev(app, name):
    mod = importlib.import_module("kapocs." + name)
    src = open(mod.__file__, encoding="utf-8").read()
    code = compile(src, mod.__file__, "exec")
    missing = [n for n in _globals_used(code) if n not in vars(mod) and not hasattr(builtins, n)]
    assert not missing, f"{name}: hiányzó nevek: {missing}"


def test_verzioszam():
    from kapocs.common import APP_VERSION
    from kapocs.frissites import version_tuple
    assert version_tuple(APP_VERSION) >= (1, 8)
    assert version_tuple("1.7.1") > version_tuple("1.7") and version_tuple("1.10") > version_tuple("1.9")


def test_valtozasok_tartalmazza_a_jelenlegi_verziot():
    from kapocs.common import APP_VERSION
    from kapocs.frissites import load_changes
    assert APP_VERSION in dict(load_changes()), "a valtozasok.txt-ből hiányzik az új verzió"


def test_ikonok_megvannak(app):
    from kapocs.common import lucide_pixmap, ICON_DIR
    import os
    assert os.path.isfile(os.path.join(ICON_DIR, "LICENSE-lucide.txt"))
    for n in ("house", "cpu", "download", "eject", "settings"):
        assert lucide_pixmap(n, 24) is not None, n
