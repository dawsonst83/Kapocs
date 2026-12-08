"""KDE Connect: a név, akku, értesítések kiolvasása D-Bus-on (ál-szolgáltatással, saját buszon)."""
import json
import os
import shutil
import subprocess
import sys

import pytest

HERE = os.path.dirname(os.path.abspath(__file__))


@pytest.mark.skipif(not shutil.which("dbus-run-session"), reason="nincs dbus-run-session")
def test_kdeconnect_adatok():
    script = (f'"{sys.executable}" "{HERE}/kdc_fake_service.py" & sleep 2; '
              f'"{sys.executable}" "{HERE}/kdc_probe.py"; kill %1')
    out = subprocess.run(["dbus-run-session", "--", "bash", "-c", script], capture_output=True,
                         text=True, timeout=60).stdout
    line = [ln for ln in out.splitlines() if ln.startswith("{")][-1]
    data = json.loads(line)
    assert data["available"]
    d = data["devices"][0]
    assert d["name"] == "Galaxy Tab S9" and d["type"] == "tablet"
    assert d["charge"] == 64 and d["charging"] is False and d["notifications"] == 2
    assert d["signal"] is None and d["net"] == ""          # nincs térerő-szolgáltatás: üres, nem hibaszöveg
