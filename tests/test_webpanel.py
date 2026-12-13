"""A WebEngine saját eseményhurkot és tiszta böngészőprofilt kap."""
import subprocess
import sys
from pathlib import Path


def test_web_panel(tmp_path):
    import os
    env = dict(os.environ, HOME=str(tmp_path))
    (tmp_path / ".config/autostart").mkdir(parents=True)
    subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "tests/webpanel_scenario.py"],
        cwd=Path(__file__).resolve().parents[1], env=env, check=True, timeout=60,
    )
