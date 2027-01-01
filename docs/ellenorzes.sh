#!/usr/bin/env bash
# Kizárólag a helyi HEAD csomagját vizsgálja. Nem ír a tárolóba.
set -Eeuo pipefail
export GIT_OPTIONAL_LOCKS=0 GIT_TERMINAL_PROMPT=0
hiba() { echo "[HIBA] $*" >&2; exit 1; }
ok() { echo "[OK] $*"; }
trap 'hiba "Sikertelen ellenőrzés a(z) $LINENO. sorban."' ERR
case "$*" in
    "") online=0 ;;
    --github) online=1 ;;
    --help|-h)
        echo "Használat: bash docs/ellenorzes.sh [--github]"
        echo "Alapból csomagellenőrzés és négy pytest-rész (részenként legfeljebb 20 perc). A --github névtelenül lekéri a nyilvános ágakat és címkéket."
        echo "Kilépési kód: 0 siker, 1 hiba, 2 eltérő munkapéldány."
        exit 0 ;;
    *) hiba "Ismeretlen kapcsoló. Súgó: --help" ;;
esac
for p in git openssl curl python3 timeout tar realpath mktemp sort; do
    command -v "$p" >/dev/null || hiba "Hiányzó program: $p"
done
cd "$(dirname "$(realpath "$0")")/.."
[[ "$(git rev-parse --show-toplevel)" == "$(pwd -P)" ]] || hiba "Hibás projektmappa."
sha=$(git rev-parse --verify HEAD)
echo "Ellenőrzött commit: ${sha:0:12}"
status=$(git status --porcelain)
if [[ -n "$status" ]]; then echo "[FIGYELEM] A nem commitolt változások kimaradnak a tesztekből és a csomagból."; fi
for op in MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD rebase-apply rebase-merge; do
    [[ ! -e "$(git rev-parse --git-path "$op")" ]] || hiba "Félbemaradt Git-művelet: $op"
done
git fsck --connectivity-only --no-dangling
tmp=$(mktemp -d)
tmp=$(realpath "$tmp")
trap 'rm -rf -- "$tmp"' EXIT
git ls-tree -rl "$sha" | awk '$4+0 > 104857600 {exit 1}' || hiba "Fájlméret-ellenőrzési hiba vagy 100 MiB feletti fájl."
git ls-tree -rz --name-only "$sha" > "$tmp/names"
if grep -ziEq '(^|/)(\.env($|\.)|id_rsa$|id_ed25519$|Kapocs kulcsok/)|\.(key|p12|pfx)$' "$tmp/names"; then
    hiba "Érzékenynek tűnő fájlnév a commitban."
fi
ok "Git-objektumok kapcsolatai, fájlméretek és fájlnévminta."
v=$(git show "$sha:kapocs/common.py" | sed -n 's/^APP_VERSION *= *"\([^"]*\)".*/\1/p')
[[ $v =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || hiba "Hibás APP_VERSION."
git archive --format=tar.gz --prefix="Kapocs-$v/" -o "$tmp/csomag.tar.gz" "$sha"
tar -xzf "$tmp/csomag.tar.gz" -C "$tmp"
dir="$tmp/Kapocs-$v"
(
    cd "$dir"
    for script in docs/{kiadas,napi-feltoltes}.sh; do bash -n "$script"; done
    grep -Fxq "## $v" kapocs/valtozasok.txt || hiba "Hiányzó változáslista: $v"
    grep -Fxq "pkgver=$v" PKGBUILD || hiba "Eltérő PKGBUILD verzió."
    openssl pkey -pubin -in kapocs/update-public.pem -noout || hiba "Hibás nyilvános kulcs."
    PYTHONPYCACHEPREFIX="$tmp/pyc" python3 -m compileall -q kapocs
)
ok "Kapocs $v csomagolása, kibontása, verziói, szkriptjei, nyilvános kulcsa és Python-fordítása."
repo=$(sed -n 's/^UPDATE_REPO *= *"\([^"]*\)".*/\1/p' "$dir/kapocs/frissites.py")
[[ $repo =~ ^[a-zA-Z0-9_.-]+/[a-zA-Z0-9_.-]+$ ]] || hiba "Hibás UPDATE_REPO."
for mode in '' --push; do
    remote=$(git remote get-url $mode origin)
    case "${remote%.git}" in
        "https://github.com/$repo"|"git@github.com:$repo"|"ssh://git@github.com/$repo") ;;
        *) hiba "Az origin címe eltér a frissítési tárolótól vagy nem támogatott." ;;
    esac
done
ok "Az origin és a frissítési tároló egyezik."
if (( online )); then
    (cd "$tmp" && GIT_CONFIG_NOSYSTEM=1 GIT_CONFIG_GLOBAL=/dev/null GIT_ASKPASS=/bin/false \
        git -c credential.helper= ls-remote --refs "https://github.com/$repo.git" \
        refs/heads/main refs/heads/napi 'refs/tags/v*') > "$tmp/refs" || hiba "A GitHub névtelenül nem érhető el."
    base=$(awk '$2=="refs/heads/main"{print $1}' "$tmp/refs")
    [[ -n "$base" ]] || hiba "Nincs távoli main ág."
    daily=$(awk '$2=="refs/heads/napi"{print $1}' "$tmp/refs")
    if [[ -n "$daily" ]]; then
        git merge-base --is-ancestor "$daily" "$sha" || hiba "A napi ág előrébb jár, eltér vagy helyben ismeretlen."
    fi
    latest=$(sed -nE 's#.*refs/tags/v([0-9]+\.[0-9]+\.[0-9]+)$#\1#p' "$tmp/refs" | sort -V | tail -1)
    if [[ -n "$latest" ]]; then
        [[ "$latest" != "$v" && "$(printf '%s\n' "$latest" "$v" | sort -V | tail -1)" == "$v" ]] || hiba "Már van azonos vagy újabb címke: $latest"
    fi
    ok "GitHub ágak és verziócímkék lekérdezve."
else
    echo "[INFO] Offline mód. A helyi origin/main elavult lehet."
    base=$(git rev-parse --verify refs/remotes/origin/main) || hiba "Nincs helyi origin/main. Próbáld a --github kapcsolót."
fi
git merge-base --is-ancestor "$base" "$sha" || hiba "A main nem igazolható előzményként. Ellenőrizd az ágakat."
git diff --check "$base" "$sha" || hiba "Formázási hiba a módosításokban."
ok "A main előzmény, a módosítások formázása rendben."
# A becsomagolt commitot vizsgáljuk, az aktuális munkamappától elkülönítve.
[[ -f "$dir/tests/conftest.py" && -f "$dir/tests/idok.json" ]] || hiba "Hiányos tesztcsomag."
py=${KAPOCS_PYTHON:-python3}
"$py" -c 'import sys, pytest, PyQt6.QtWebEngineCore, nacl, numpy
print("Python", sys.version.split()[0], "pytest", pytest.__version__)
if sys.version_info[:2] != (3,12): print("[INFO] A GitHub Python 3.12-t használ.")' ||
    hiba "Hiányzó tesztfüggőség. A KAPOCS_PYTHON változóval kiválaszthatod a tesztkörnyezet Pythonját."
failed=()
for part in 1 2 3 4; do
    echo "=== Kapocs pytest $part/4 ==="
    run="$tmp/run-$part"
    mkdir -p "$run/home" "$run/tmp" "$run/src"
    tar -xzf "$tmp/csomag.tar.gz" -C "$run/src"
    if (
        cd "$run/src/Kapocs-$v" || exit 1
        export HOME="$run/home" TMPDIR="$run/tmp" KAPOCS_RESZ="$part/4"
        export QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox --disable-gpu"
        unset PYTEST_ADDOPTS PYTEST_CURRENT_TEST
        timeout --kill-after=15s 20m "$py" -m pytest -q tests -rs --tb=short --junitxml="$tmp/resz-$part.xml"
    ); then
        ok "pytest $part/4"
    else
        code=$?
        echo "[HIBA] pytest $part/4, kilépési kód: $code" >&2
        failed+=("$part")
    fi
done
(( ${#failed[@]} == 0 )) || hiba "Sikertelen pytest-részek: ${failed[*]}. A kiadási ellenőrzés sikertelen."
python3 - "$tmp" <<'PYTEST_REPORT'
import sys, pathlib, xml.etree.ElementTree as ET
passed = skipped = 0
for part in range(1, 5):
    cases = ET.parse(pathlib.Path(sys.argv[1]) / f"resz-{part}.xml").findall(".//testcase")
    n = sum(c.find("skipped") is not None for c in cases)
    if len(cases) == n or any(c.find("failure") is not None or c.find("error") is not None for c in cases):
        sys.exit(f"Nem igazolható sikeres futás: {part}/4")
    passed += len(cases) - n
    skipped += n
print(f"pytest összesen: {passed} sikeres, {skipped} kihagyott.")
if skipped:
    print("[FIGYELEM] A kihagyott tesztek okai a részeredményekben láthatók.")
PYTEST_REPORT
echo "Nem vizsgáltam az írási jogosultságot, a privát aláírást és a GitHub Actions tesztjeit."
if [[ -n "$status" || "$(git rev-parse HEAD)" != "$sha" || -n "$(git status --porcelain)" ]]; then
    echo "Commit után ismételd meg az ellenőrzést."; exit 2
fi
ok "Az ellenőrzések sikerültek. Feltöltés nem történt."
