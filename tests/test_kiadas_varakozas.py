"""A kiadó szkript várakozása a GitHub próbáira: a bejelentkezett fiókkal kérdez, és kiírja, ha betelt a keret."""
import os
import subprocess

import pytest

SCRIPT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs", "kiadas.sh")
GOOD = '{"check_runs": [{"status": "completed", "conclusion": "success"}]}'
BAD = '{"check_runs": [{"status": "completed", "conclusion": "failure"}]}'


def _run(tmp_path, answers, gh=True, remaining=0):
    """A szkript várakozó részét futtatja, álgépi gh, curl és sleep paranccsal; answers: a válaszok sorban ("": hiba)."""
    text = open(SCRIPT, encoding="utf-8").read()
    part = text[text.index("GH=0 "):text.index('lepes "Mi van most kiadva?"')]
    for n, answer in enumerate(answers, 1):
        (tmp_path / f"valasz{n}").write_text(answer)
    fake = '''#!/bin/bash
[[ "$1 $2" == "auth status" ]] && exit GHRC
echo "NEV $*" >> naplo
if [[ "$*" == *rate_limit* ]]; then
    echo "{\\"resources\\": {\\"core\\": {\\"remaining\\": MARADT, \\"reset\\": $(( $(date +%s) + 300 ))}}}"; exit 0
fi
n=$(( $(cat szam 2>/dev/null || echo 0) + 1 )); echo $n > szam
[[ -s valasz$n ]] || exit 1
cat valasz$n
'''
    tools = tmp_path / "bin"
    tools.mkdir()
    for name in ("gh", "curl"):
        (tools / name).write_text(fake.replace("NEV", name).replace("GHRC", "0" if gh else "1")
                                  .replace("MARADT", str(remaining)))
    (tools / "sleep").write_text('#!/bin/bash\necho "sleep $1" >> naplo\n')
    for tool in tools.iterdir():
        tool.chmod(0o755)
    env = {k: v for k, v in os.environ.items() if not k.startswith("KAPOCS_")}
    env.update(PATH=f"{tools}:{env['PATH']}", KAPOCS_KOROK="4", LC_ALL="C.UTF-8")
    head = 'set -uo pipefail\nTAROLO=a/b\nAPI=https://pelda.test\nhiba() { echo "HIBA: $1"; exit 1; }\n'
    done = subprocess.run(["bash", "-c", head + part + "\nprobak abc"], cwd=tmp_path, env=env,
                          capture_output=True, text=True, timeout=60)
    return done, (tmp_path / "naplo").read_text().splitlines()


def test_a_bejelentkezett_fiokkal_kerdez(tmp_path):
    done, log = _run(tmp_path, ['{"check_runs": []}', GOOD])
    assert done.returncode == 0 and "Minden próba sikeres." in done.stdout, done.stderr
    assert log == ["gh api repos/a/b/commits/abc/check-runs", "sleep 45", "gh api repos/a/b/commits/abc/check-runs"]


@pytest.mark.parametrize("gh", [True, False])
def test_betelt_keretnel_kiirja_mikor_folytatja(tmp_path, gh):
    done, log = _run(tmp_path, ["", GOOD], gh=gh)
    assert done.returncode == 0 and "Minden próba sikeres." in done.stdout, done.stderr
    assert "kerete betelt" in done.stdout and "-kor magától folytatom" in done.stdout
    waits = [int(line.split()[1]) for line in log if line.startswith("sleep")]
    assert len(waits) == 1 and 295 <= waits[0] <= 306                     # egyszer vár, a keret indulásáig
    assert all(line.startswith("gh" if gh else "curl") for line in log if not line.startswith("sleep"))


def test_halozati_hibanal_probalkozik_aztan_feladja(tmp_path):
    done, log = _run(tmp_path, [], remaining=12)
    assert done.returncode == 1 and "még nem fejeződtek be" in done.stdout and "betelt" not in done.stdout
    assert log.count("sleep 45") == 4


def test_sikertelen_probanal_megall(tmp_path):
    done, _log = _run(tmp_path, [BAD])
    assert done.returncode == 1 and "nem adok ki semmit" in done.stdout
