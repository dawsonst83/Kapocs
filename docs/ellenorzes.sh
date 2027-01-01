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
        echo "Alapból csomagellenőrzés és négy párhuzamos pytest-rész (részenként legfeljebb 20 perc). A --github névtelenül lekéri a nyilvános ágakat és címkéket."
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
# Külön forrásfa, Qt-beállítások és ideiglenes fájlok minden folyamathoz.
for part in 1 2 3 4; do
    run="$tmp/run-$part"
    mkdir -p "$run"/{home,tmp,src,config,cache,data,runtime}
    chmod 700 "$run/runtime"
    tar -xzf "$tmp/csomag.tar.gz" -C "$run/src"
done

pids=()
stop_workers() {
    trap '' INT TERM HUP
    for pid in "${pids[@]}"; do
        kill -TERM "$pid" 2>/dev/null || true
    done
    wait || true
    echo "A tesztelés megszakítva." >&2
    exit 130
}
trap stop_workers INT TERM HUP
for part in 1 2 3 4; do
    run="$tmp/run-$part"
    echo "[INDUL] pytest $part/4"
    (
        cd "$run/src/Kapocs-$v" || exit 1
        export HOME="$run/home" TMPDIR="$run/tmp" KAPOCS_RESZ="$part/4"
        export XDG_CONFIG_HOME="$run/config" XDG_CACHE_HOME="$run/cache"
        export XDG_DATA_HOME="$run/data" XDG_RUNTIME_DIR="$run/runtime"
        export QT_QPA_PLATFORM=offscreen QTWEBENGINE_CHROMIUM_FLAGS="--no-sandbox --disable-gpu"
        unset PYTEST_ADDOPTS PYTEST_CURRENT_TEST
        exec timeout --kill-after=15s 20m "$py" -u -m pytest -q tests -rfEs --tb=short --junitxml="$tmp/resz-$part.xml"
    ) > >(sed -u "s|^|[$part/4] |") 2>&1 &
    pids[$part]=$!
done

# Egy hibás rész sem állítja le a többit.
codes=()
for part in 1 2 3 4; do
    code=0
    wait "${pids[$part]}" || code=$?
    unset 'pids[part]'
    codes+=("$code")
done
trap - INT TERM HUP
echo "Ellenőrzött commit: ${sha:0:12} · Kapocs $v"
report_code=0
python3 - "$tmp" "${codes[@]}" <<'PYTEST_REPORT' || report_code=$?
import sys, pathlib, xml.etree.ElementTree as ET
totals = [0] * 4
bad = []
problems = []
graphics_skips = 0
for part, code in enumerate(map(int, sys.argv[2:]), 1):
    try:
        cases = ET.parse(pathlib.Path(sys.argv[1]) / f"resz-{part}.xml").findall(".//testcase")
    except (OSError, ET.ParseError):
        cases = []
    counts = [0] * 4
    for case in cases:
        kind = next((i for i, tag in enumerate(("failure", "error", "skipped"), 1)
                     if case.find(tag) is not None), 0)
        counts[kind] += 1
        if kind in (1, 2):
            label = "FAILED" if kind == 1 else "ERROR"
            name = case.get("classname", "") + "::" + case.get("name", "")
            problems.append(f"[{part}/4] {label} {name!s}")
        elif kind == 3:
            reason = case.find("skipped").get("message", "").lower()
            if any(word in reason for word in ("opengl", "videokártya", "gpu")):
                graphics_skips += 1
    passed, failed, errors, skipped = counts
    totals = [a + b for a, b in zip(totals, counts)]
    if code or failed or errors or not passed:
        bad.append(str(part))
    state = "időkorlát" if code == 124 else f"kilépési kód {code}"
    if not cases:
        state += ", hiányzó vagy üres jelentés"
    print(f"{part}/4 ({state}): {passed} sikeres, {failed} sikertelen, {errors} hiba, {skipped} kihagyott")
print("Jelentések összesen: {} sikeres, {} sikertelen, {} hiba, {} kihagyott".format(*totals))
if graphics_skips:
    print(f"A kihagyott próbák közül {graphics_skips} említ OpenGL-t vagy videokártyát.")
if problems:
    print("Sikertelen próbák és teszthibák")
    print(*problems, sep="\n")
if bad:
    print("[HIBA] Sikertelen vagy hiányos részek: " + ", ".join(bad))
    sys.exit(10)
PYTEST_REPORT
case "$report_code" in
    0) ;;
    10) exit 1 ;;
    *) hiba "A tesztjelentés összesítése nem sikerült." ;;
esac
echo "Nem vizsgáltam az írási jogosultságot, a privát aláírást és a GitHub Actions tesztjeit."
if [[ -n "$status" || "$(git rev-parse HEAD)" != "$sha" || -n "$(git status --porcelain)" ]]; then
    echo "Commit után ismételd meg az ellenőrzést."; exit 2
fi
ok "Az ellenőrzések sikerültek. Feltöltés nem történt."
