"""A tesztek szétosztása a GitHub négy gépe között: minden fájl pontosan egy részbe kerül, közel egyforma idővel."""
import json
import os
import subprocess
import sys
from pathlib import Path

from conftest import split_files

HERE = Path(__file__).resolve().parent


def test_minden_fajl_egy_reszbe_kerul_es_kiegyenlitett():
    seconds = json.loads((HERE / "idok.json").read_text(encoding="utf-8"))
    counts = {path.name: 5 for path in HERE.glob("test_*.py")}
    where = split_files(counts, seconds, 4)
    assert set(where) == set(counts) and set(where.values()) == {1, 2, 3, 4}
    assert where == split_files(dict(reversed(counts.items())), seconds, 4)        # minden gépen ugyanaz az eredmény
    load = [sum(seconds.get(n, 3.0) for n, part in where.items() if part == i) for i in (1, 2, 3, 4)]
    longest = max(seconds.values(), default=0)
    assert max(load) - min(load) <= max(longest, 3.0)


def test_uj_fajl_is_lefut_meres_nelkul():
    assert split_files({"test_uj.py": 3}, {}, 4) == {"test_uj.py": 1}


def test_a_reszek_egyutt_mindent_lefuttatnak():
    """A valódi kapcsolóval: két fájl két részben, átfedés és kimaradás nélkül."""
    files = ["tests/test_nyelv.py", "tests/test_felosztas.py"]
    seen = []
    for part in ("1/2", "2/2"):
        out = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--collect-only", *files],
                             cwd=HERE.parent, env=dict(os.environ, KAPOCS_RESZ=part), capture_output=True, text=True,
                             timeout=60).stdout
        seen.append({line.split("::")[0] for line in out.splitlines() if "::" in line})
    assert sorted(map(len, seen)) == [1, 1] and seen[0] | seen[1] == set(files)
