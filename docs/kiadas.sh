#!/usr/bin/env bash
# Kapocs: új verzió kiadása. Ezt kapja meg frissítésként a többi gép.
#
# A projekt mappájában állva:
#   bash docs/kiadas.sh --proba                  elkészíti, aláírja és ellenőrzi a csomagot, de semmit nem tölt fel
#   bash docs/kiadas.sh                          kiadja az új verziót; ha nem találja a titkos kulcsot, bekéri a helyét
#   bash docs/kiadas.sh --kulcs "/út/a/kulcs"    a kulcs helye előre megadva
#
# Sorrend: napi mentés → a GitHub próbái → csomag → aláírás → ellenőrzés → GitHub-kiadás → visszaolvasás → main ág.
# A main a legvégén változik, így a többi gép soha nem lát olyan verziót, amelyhez nincs jó csomag.
# A titkos kulcsot csak az openssl olvassa, ezen a gépen; nem másolja és nem tölti fel.
set -uo pipefail
export GIT_PAGER=cat GH_PAGER=cat

ITT="$(dirname "$(realpath "$0")")"
PROJEKT="$(dirname "$ITT")"
TAVOLI="origin"
PROBA=0
KULCS=""

hiba() { printf '\nHIBA: %s\n' "$1" >&2; exit 1; }
lepes() { printf '\n== %s\n' "$1"; }
fo_valtozott='A GitHub main ágán olyan módosítás van, ami itt nincs meg. Nem írom felül. Másold ide ezt az üzenetet Claude-nak.'

while (($#)); do
    case "$1" in
        --proba) PROBA=1 ;;
        --kulcs) [[ $# -ge 2 ]] || hiba "A --kulcs után a kulcsfájl helye kell."; KULCS="$2"; shift ;;
        *) hiba "Ismeretlen kapcsoló: $1 (lehet: --proba, --kulcs FÁJL)" ;;
    esac
    shift
done

for p in git openssl curl python3; do command -v "$p" >/dev/null || hiba "Hiányzik ez a program: $p"; done
[[ -z "$KULCS" ]] || KULCS="$(realpath -e -- "$KULCS" 2>/dev/null)" || hiba "Nincs ilyen kulcsfájl."
cd "$PROJEKT" || hiba "Nincs meg a projekt mappája."
[[ "$(git rev-parse --show-toplevel 2>/dev/null)" == "$(pwd -P)" ]] || hiba "Ez nem Git-tároló: $PROJEKT"

VERZIO=$(sed -n 's/^APP_VERSION *= *"\([^"]*\)".*/\1/p' kapocs/common.py)
[[ "$VERZIO" =~ ^[0-9]+\.[0-9]+\.[0-9]+$ ]] || hiba "A verziószám nem jó a kapocs/common.py-ban: „$VERZIO”"
TAROLO=$(sed -n 's/^UPDATE_REPO *= *"\([^"]*\)".*/\1/p' kapocs/frissites.py)
[[ "$TAROLO" == */* ]] || hiba "Nem találom a GitHub-tároló nevét."
NYILVANOS="kapocs/update-public.pem"
[[ -f "$NYILVANOS" ]] || hiba "Hiányzik a nyilvános kulcs: $NYILVANOS"
CIMKE="v$VERZIO"
KIADAS_CIME="$CIMKE"
CSOMAG="Kapocs-$VERZIO.tar.gz"
LETOLTES="${KAPOCS_LETOLTES:-https://github.com/$TAROLO/releases/download}/$CIMKE"
API="${KAPOCS_API:-https://api.github.com}"
echo "Mappa:  $PROJEKT"
echo "Verzió: $VERZIO"

TMP=$(mktemp -d) || hiba "Nem hozható létre ideiglenes mappa."
trap 'rm -rf "$TMP"' EXIT

ellenoriz() {                                    # csomag, aláírás – ugyanúgy, ahogy a többi Kapocs teszi
    [[ "$(stat -c %s "$2" 2>/dev/null)" == 64 ]] &&
        openssl pkeyutl -verify -pubin -inkey "$NYILVANOS" -rawin -in "$1" -sigfile "$2" >/dev/null 2>&1
}
letolt_ellenoriz() {
    rm -f "$TMP/le" "$TMP/le.sig"
    curl -fsSL --retry 2 -o "$TMP/le" "$LETOLTES/$CSOMAG" 2>/dev/null &&
        curl -fsSL --retry 2 -o "$TMP/le.sig" "$LETOLTES/$CSOMAG.sig" 2>/dev/null &&
        ellenoriz "$TMP/le" "$TMP/le.sig"
}

GH=0                                             # 1: a gh be van jelentkezve, a kérdések a saját fiók nagyobb keretéből mennek
kerdez() {                                       # a GitHub válasza egy kérdésre; hibánál semmi
    if [[ $GH == 1 ]]; then gh api "$1" 2>/dev/null; else curl -fsSL "$API/$1" 2>/dev/null; fi
}
betelt() {                                       # ha elfogyott az óránkénti keret: mikor indul újra (ez a kérdés nem fogyaszt)
    kerdez rate_limit | python3 -c '
import json, sys
try: core = json.load(sys.stdin)["resources"]["core"]
except (ValueError, KeyError): sys.exit()
if core["remaining"] == 0: print(int(core["reset"]))'
}

probak() {                                       # megvárja a GitHub automatikus próbáit; 0: mind sikeres
    local all i valasz mikor var szunet=0
    if [[ -z "${KAPOCS_API:-}" ]] && command -v gh >/dev/null && gh auth status >/dev/null 2>&1; then GH=1; fi
    for ((i = 0; i < ${KAPOCS_KOROK:-55}; i++)); do
        valasz=$(kerdez "repos/$TAROLO/commits/$1/check-runs") || valasz=""
        if [[ -z "$valasz" && $szunet -lt 3 ]] && mikor=$(betelt) && [[ -n "$mikor" ]]; then
            var=$((mikor - $(date +%s) + 5))
            ((var < 5)) && var=5
            ((var > 3700)) && var=3700
            printf '\nA GitHub óránkénti kerete betelt. %s-kor magától folytatom, addig hagyd nyitva a terminált.\n' \
                "$(date -d "+$var seconds" +%H:%M)"
            sleep "$var"
            szunet=$((szunet + 1)) i=$((i - 1))
            continue
        fi
        all=$(python3 -c '
import json, sys
try: r = json.load(sys.stdin).get("check_runs") or []
except ValueError: r = []
print("var" if not r or any(x["status"] != "completed" for x in r) else
      "jo" if all(x["conclusion"] in ("success", "neutral", "skipped") for x in r) else "rossz")' <<<"$valasz")
        case "$all" in
            jo) printf '\nMinden próba sikeres.\n'; return 0 ;;
            rossz) hiba "A GitHub próbái között van sikertelen, ezért nem adok ki semmit. A többi gépen marad a mostani változat.
Nézd meg: https://github.com/$TAROLO/actions, és javítás után futtasd újra ezt a parancsot." ;;
        esac
        printf '.'
        sleep "${KAPOCS_VAR:-45}"
    done
    hiba "A GitHub próbái még nem fejeződtek be, ezért még nem adtam ki semmit. Futtasd újra pár perc múlva, innen folytatja.
Itt nézheted: https://github.com/$TAROLO/actions"
}

lepes "Mi van most kiadva?"
git fetch -q "$TAVOLI" "+refs/heads/main:refs/remotes/$TAVOLI/main" || hiba "A GitHub nem érhető el."
CIMKEK=$(git ls-remote --tags --refs "$TAVOLI") || hiba "A GitHub nem érhető el."
UTOLSO=$(sed -nE 's#.*refs/tags/v([0-9]+\.[0-9]+\.[0-9]+)$#\1#p' <<<"$CIMKEK" | sort -V | tail -1)
CIMKE_SHA=$(awk -v r="refs/tags/$CIMKE" '$2==r{print $1}' <<<"$CIMKEK")
echo "Utolsó kiadás: ${UTOLSO:-nincs}"
# A GitHub a kiadás elfogadásakor saját összefűző bejegyzést tesz a main ágra. Ha annak a tartalma egyezik
# valamelyik itteni mentéssel, nincs benne semmi új: összefűzhető. Minden más esetben megáll.
OSSZEFUZ=0
if ! git merge-base --is-ancestor "$TAVOLI/main" HEAD; then
    MAIN_FA=$(git rev-parse "$TAVOLI/main^{tree}")
    git log --format=%T HEAD | grep -x "$MAIN_FA" >/dev/null || hiba "$fo_valtozott"
    OSSZEFUZ=1
    echo "A main ág tartalma megvan itt is, csak a GitHub összefűző bejegyzése hiányzik: kiadáskor pótolom."
fi
KESZ=0
if [[ -n "$CIMKE_SHA" ]]; then
    # félbemaradt kiadás folytatása: a csomag már kint van, csak a main ág hiányzik
    if [[ "$(git rev-parse HEAD)" == "$CIMKE_SHA" && -z "$(git status --porcelain -- kapocs)" \
          && "$(git rev-parse "$TAVOLI/main")" != "$CIMKE_SHA" ]]; then
        KESZ=1
    else
        hiba "A $VERZIO már ki van adva. Új kiadáshoz emeld a verziószámot a kapocs/common.py-ban (APP_VERSION)."
    fi
elif [[ -n "$UTOLSO" && "$(printf '%s\n%s\n' "$UTOLSO" "$VERZIO" | sort -V | tail -1)" != "$VERZIO" ]]; then
    hiba "A $VERZIO kisebb, mint az utolsó kiadás ($UTOLSO). A többi gép nem venné észre."
fi

if [[ $KESZ == 0 ]]; then
    grep -q "^## $VERZIO\$" kapocs/valtozasok.txt || hiba "A kapocs/valtozasok.txt-ben nincs „## $VERZIO” rész."
    awk -v v="## $VERZIO" '$0==v{be=1;next} /^## /{be=0} be' kapocs/valtozasok.txt > "$TMP/ujdonsagok.md"
    if [[ "$(head -n 1 "$TMP/ujdonsagok.md")" == "Javítás" ]]; then KIADAS_CIME="$CIMKE – Javítás"; fi

    lepes "Aláíró kulcs"
    JO=$(openssl pkey -pubin -in "$NYILVANOS" -pubout 2>/dev/null)
    [[ -n "$JO" ]] || hiba "A nyilvános kulcs nem olvasható: $NYILVANOS"
    JELSZO=""                                    # csak az openssl kapja meg, a parancssorában nem látszik
    illik() { [[ "$(KAPOCS_KJ="$JELSZO" openssl pkey -in "$1" -passin env:KAPOCS_KJ -pubout 2>/dev/null)" == "$JO" ]]; }
    jelszavas() { grep -qa 'ENCRYPTED' "$1"; }
    megnyit() {                                  # jelszavas kulcsnál itt kéri a jelszót, legfeljebb háromszor
        local i
        jelszavas "$1" || { JELSZO=""; illik "$1"; return; }
        [[ -t 0 ]] || hiba "Ez a kulcs jelszavas, a jelszót terminálban lehet beírni: $1"
        echo "Jelszavas kulcs: $1"
        for i in 1 2 3; do
            IFS= read -rsp "A kulcs jelszava (gépelés közben nem látszik): " JELSZO || JELSZO=""
            echo
            illik "$1" && return
            echo "Rossz a jelszó, vagy ez a kulcs nem a Kapocs nyilvános kulcsának a párja."
        done
        JELSZO=""
        return 1
    }
    kulcsot_ker() {                              # a terminálba húzott fájl idézőjelben vagy file:// címként is jöhet
        local ut i
        [[ -t 0 ]] || hiba "Nem találtam a „Kapocs kulcsok” mappában a hozzá illő titkos kulcsot.
Add meg a helyét így: bash docs/kiadas.sh --kulcs \"/út/a/kulcsfájl\""
        echo "A „Kapocs kulcsok” mappában nincs hozzá illő titkos kulcs."
        for i in 1 2 3; do
            read -rep "Húzd ide a kulcsfájlt, vagy írd be a helyét (üresen: kilépés): " ut || ut=""
            ut=$(python3 -I -c '
import os, shlex, sys, urllib.parse
text = sys.argv[1].strip()
try: parts = shlex.split(text)
except ValueError: parts = []
if len(parts) == 1 and not os.path.exists(text): text = parts[0]
if text.startswith("file://"): text = urllib.parse.unquote(text[7:])
print(os.path.expanduser(text))' "$ut")
            [[ -n "$ut" ]] || { echo "Nem adtam ki semmit."; exit 0; }
            if [[ ! -f "$ut" ]]; then echo "Nincs ilyen fájl: $ut"
            elif megnyit "$ut"; then KULCS=$(realpath -e -- "$ut"); return
            else echo "Ez a kulcs nem a Kapocs nyilvános kulcsának a párja (vagy rossz a jelszava)."; fi
        done
        hiba "Háromszor sem sikerült, ezért nem adok ki semmit."
    }
    if [[ -n "$KULCS" ]]; then
        megnyit "$KULCS" || hiba "Ez a kulcs nem a Kapocs nyilvános kulcsának a párja (vagy rossz a jelszava)."
    else
        ZART=()
        while IFS= read -r -d '' f; do
            if illik "$f"; then KULCS="$f"; break; fi
            if grep -qaE '^-----BEGIN ENCRYPTED PRIVATE KEY|^Proc-Type:.*ENCRYPTED' "$f"; then ZART+=("$f"); fi
        done < <(find "$PROJEKT/Kapocs kulcsok" -maxdepth 3 -type f -size -16k -print0 2>/dev/null)
        if [[ -z "$KULCS" ]]; then
            for f in ${ZART[@]+"${ZART[@]}"}; do
                if megnyit "$f"; then KULCS="$f"; break; fi
            done
        fi
        [[ -n "$KULCS" ]] || kulcsot_ker
    fi
    echo "Megvan, és a nyilvános kulcs párja."

    if [[ $PROBA == 0 ]]; then
        printf '\nA %s kiadása után a többi gép frissítésként megkapja. Mehet? Írd be, hogy igen: ' "$VERZIO"
        read -r valasz || valasz=""
        [[ "${valasz,,}" == igen ]] || { echo "Nem adtam ki semmit."; exit 0; }
        lepes "Napi mentés és feltöltés"
        KAPOCS_PROJEKT="$PROJEKT" bash "$ITT/napi-feltoltes.sh" || hiba "A napi mentés nem sikerült, ezért nem adok ki semmit."
        if [[ $OSSZEFUZ == 1 ]]; then
            git merge -q -s ours -m "A main ág összefűzése ($VERZIO kiadása)" "$TAVOLI/main" || hiba "Az összefűzés nem sikerült."
            git push -q "$TAVOLI" HEAD:refs/heads/napi || hiba "A napi ág feltöltése nem sikerült."
        fi
        [[ "$(git ls-remote "$TAVOLI" refs/heads/napi | cut -f1)" == "$(git rev-parse HEAD)" ]] \
            || hiba "A napi ágon nem ez a változat van."
    fi
    SHA=$(git rev-parse HEAD)

    if [[ $PROBA == 0 ]]; then
        lepes "A GitHub próbái (néhány perc, hagyd nyitva a terminált)"
        probak "$SHA"
    fi

    lepes "Csomag és aláírás"
    if [[ $PROBA == 1 && -n "$(git status --porcelain)" ]]; then
        echo "(Próba: a csomag a legutóbbi mentésből készül, az azóta történt változások nincsenek benne.)"
    fi
    git archive --format=tar.gz --prefix="Kapocs-$VERZIO/" -o "$TMP/$CSOMAG" "$SHA" || hiba "A csomag nem készült el."
    BENNE=$(git show "$SHA:kapocs/common.py" | sed -n 's/^APP_VERSION *= *"\([^"]*\)".*/\1/p')
    [[ $PROBA == 1 || "$BENNE" == "$VERZIO" ]] || hiba "A csomagban más verzió van ($BENNE)."
    mkdir "$TMP/ki" && tar -xzf "$TMP/$CSOMAG" -C "$TMP/ki" || hiba "A csomag nem bontható ki."
    PYTHONPYCACHEPREFIX="$TMP/pyc" python3 -m compileall -q "$TMP/ki/Kapocs-$VERZIO/kapocs" || hiba "Hibás Python-fájl van a csomagban."
    KAPOCS_KJ="$JELSZO" openssl pkeyutl -sign -inkey "$KULCS" -passin env:KAPOCS_KJ -rawin -in "$TMP/$CSOMAG" -out "$TMP/$CSOMAG.sig" || hiba "Az aláírás nem sikerült."
    ellenoriz "$TMP/$CSOMAG" "$TMP/$CSOMAG.sig" || hiba "Az aláírás ellenőrzése nem sikerült."
    echo "$CSOMAG ($(du -h "$TMP/$CSOMAG" | cut -f1)), az aláírás érvényes."
    if [[ $PROBA == 1 ]]; then
        printf '\nA próba sikerült, semmi nem került fel.\n'
        exit 0
    fi

    lepes "Kiadás a GitHubon"
    if command -v gh >/dev/null && gh auth status >/dev/null 2>&1; then
        gh release create "$CIMKE" "$TMP/$CSOMAG" "$TMP/$CSOMAG.sig" --repo "$TAROLO" --target "$SHA" \
            --title "$KIADAS_CIME" --notes-file "$TMP/ujdonsagok.md" --latest \
            || hiba "A kiadás nem jött létre. A main ág nem változott, a többi gép nem lát semmit."
    else
        KI="$HOME/Kapocs-kiadas-$VERZIO"
        mkdir -p "$KI" && cp "$TMP/$CSOMAG" "$TMP/$CSOMAG.sig" "$TMP/ujdonsagok.md" "$KI/" || hiba "Nem menthető ide: $KI"
        echo "A gh program nincs bejelentkezve, ezért a kiadást a böngészőben kell létrehoznod:"
        echo "  1. Nyisd meg: https://github.com/$TAROLO/releases/new?tag=$CIMKE&target=napi&title=$CIMKE"
        echo "  2. Húzd be mindkét Kapocs-… fájlt innen: $KI"
        echo "  3. Publish release"
        read -rp "Ha kész, nyomj Entert: " _ || true
    fi
else
    lepes "A $VERZIO csomagja már fent van, a kiadás innen folytatódik"
    [[ $PROBA == 0 ]] || { echo "Próba: csak a main ág frissítése hiányzik. Semmi nem került fel."; exit 0; }
    SHA="$CIMKE_SHA"
fi

lepes "Visszaolvasás: letöltöm és ellenőrzöm, ahogy a többi gép fogja"
for i in 1 2 3 4 5; do letolt_ellenoriz && break; [[ $i == 5 ]] || sleep "${KAPOCS_VAR:-5}"; done
ellenoriz "$TMP/le" "$TMP/le.sig" || hiba "A feltöltött csomag nem tölthető le vagy hibás az aláírása.
A main ág nem változott, a többi gép nem lát semmit."
echo "Rendben."

lepes "A main ág frissítése"
git push -q "$TAVOLI" "$SHA:refs/heads/main" || hiba "A main ág nem frissült. Ha a hiba elhárult, futtasd újra ezt a parancsot: innen folytatja."
printf '\nKész, a %s kint van. A többi gép a Kapocs következő indulásakor ajánlja fel, legkorábban nagyjából 10 perc múlva: a GitHub előbb még egyszer lefuttatja a próbákat.\n' "$VERZIO"
