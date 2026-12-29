#!/usr/bin/env bash
# Kapocs: a napi munka mentése és feltöltése a GitHub "napi" ágára.
#
# A projekt mappájában állva:
#   bash docs/napi-feltoltes.sh                 most ment és feltölt
#   bash docs/napi-feltoltes.sh --proba         csak megmutatja, mi kerülne fel
#   bash docs/napi-feltoltes.sh --telepit 22:30 minden nap ekkor fusson magától (a mappa neve ne változzon)
#   bash docs/napi-feltoltes.sh --leszed        az automatikus futás kikapcsolása
#
# A main ághoz nem nyúl: oda csak kiadáskor, kézzel kerüljön a munka.
# A "Kapocs kulcsok" mappát és a titkos kulcsokat nem engedi feltölteni.
set -uo pipefail
export GIT_PAGER=cat

# a projekt az a mappa, amelynek a docs mappájában ez a fájl van: átnevezés, új verzió után is jó
PROJEKT="${KAPOCS_PROJEKT:-$(dirname "$(dirname "$(realpath "$0")")")}"
AG="napi"
TAVOLI="origin"
HELY="$HOME/.local/bin/kapocs-napi-feltoltes"
UNITOK="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
NEV="kapocs-napi-feltoltes"

szol() {
    printf '%s\n' "$1"
    if [[ ! -t 1 ]] && command -v notify-send >/dev/null; then
        notify-send -a Kapocs "Napi feltöltés" "$1" || true
    fi
}
hiba() { szol "HIBA: $1"; exit 1; }

telepit() {
    local ido="${1:-22:30}"
    [[ "$ido" =~ ^([01][0-9]|2[0-3]):[0-5][0-9]$ ]] || hiba "Az időt így add meg: 22:30"
    mkdir -p "$(dirname "$HELY")" "$UNITOK"
    [[ "$(realpath "$0")" == "$(realpath -m "$HELY")" ]] || install -m 755 "$0" "$HELY"
    cat > "$UNITOK/$NEV.service" <<UNIT
[Unit]
Description=Kapocs napi feltöltés

[Service]
Type=oneshot
Environment="KAPOCS_PROJEKT=$PROJEKT"
ExecStart="$HELY"
UNIT
    cat > "$UNITOK/$NEV.timer" <<UNIT
[Unit]
Description=Kapocs napi feltöltés minden nap $ido-kor

[Timer]
OnCalendar=*-*-* $ido:00
Persistent=true

[Install]
WantedBy=timers.target
UNIT
    systemctl --user daemon-reload && systemctl --user enable --now "$NEV.timer" \
        || hiba "Az időzítő nem kapcsolható be."
    szol "Kész: minden nap $ido-kor fut. Ha a gép akkor ki van kapcsolva, a következő bejelentkezés után."
}

leszed() {
    systemctl --user disable --now "$NEV.timer" 2>/dev/null
    rm -f "$UNITOK/$NEV.timer" "$UNITOK/$NEV.service" "$HELY"
    systemctl --user daemon-reload
    szol "Az automatikus napi feltöltés kikapcsolva."
}

# a következő mentésben (index) és a még fel nem töltött mentésekben se legyen titkos kulcs
titok_keres() {
    local talalt
    talalt=$(git ls-files -- 'Kapocs kulcsok' '*.key' '*.p12' '*.pfx' '*id_rsa' '*id_ed25519' | head -5)
    [[ -z "$talalt" ]] || { printf '%s\n' "$talalt"; return 0; }
    talalt=$(git grep --cached -lIE '^-----BEGIN ([A-Z0-9]+ )*PRIVATE KEY-----' | head -5)
    [[ -z "$talalt" ]] || { printf '%s\n' "$talalt"; return 0; }
    git rev-parse -q --verify HEAD >/dev/null || return 1
    talalt=$(git log HEAD --not --remotes="$TAVOLI" --name-only --format= -- \
        'Kapocs kulcsok' '*.key' '*.p12' '*.pfx' '*id_rsa' '*id_ed25519' | head -5)
    [[ -z "$talalt" ]] || { printf 'korábbi mentésben: %s\n' "$talalt"; return 0; }
    return 1
}

feltolt() {
    local proba="$1" mappak=() mappa titok kimarad
    cd "$PROJEKT" 2>/dev/null || hiba "Nincs meg a projekt mappája: $PROJEKT"
    [[ "$(git rev-parse --show-toplevel 2>/dev/null)" == "$(pwd -P)" ]] || hiba "Ez nem Git-tároló: $PROJEKT"
    local git_dir; git_dir=$(git rev-parse --git-dir)
    [[ ! -e "$git_dir/MERGE_HEAD" && ! -d "$git_dir/rebase-merge" && ! -d "$git_dir/rebase-apply" ]] \
        || hiba "Félbemaradt Git-művelet van folyamatban, előbb azt fejezd be."
    echo "Mappa: $PROJEKT"
    echo "Verzió: $(sed -n 's/^APP_VERSION *= *"\([^"]*\)".*/\1/p' kapocs/common.py 2>/dev/null)"
    git remote get-url "$TAVOLI" >/dev/null 2>&1 || hiba "Nincs beállítva a GitHub ($TAVOLI)."

    # külön indexben készül, így hiba vagy próba esetén a sajátod érintetlen marad
    local index; index=$(mktemp) || hiba "Nem hozható létre ideiglenes fájl."
    trap 'rm -f "${index:-}"' EXIT
    if [[ -f "$git_dir/index" ]]; then cp "$git_dir/index" "$index"; else rm -f "$index"; fi
    export GIT_INDEX_FILE="$index"
    git add -u || hiba "A változások nem vehetők fel."
    for mappa in kapocs tests docs .github PKGBUILD; do [[ -e "$mappa" ]] && mappak+=("$mappa"); done
    git add -- "${mappak[@]}" ':(exclude,glob)**/__pycache__/**' || hiba "A változások nem vehetők fel."
    # máshol lévő új fájl nem kerül fel magától (lehet véletlen is), de látszódjon, hogy kimaradt
    kimarad=$(git -c core.quotePath=false ls-files --others --exclude-standard | head -20)
    [[ -z "$kimarad" ]] || printf 'Új fájlok, amelyek NEM kerülnek fel (ha kellenek: git add "fájl"):\n%s\n' "$kimarad"

    if titok=$(titok_keres); then
        hiba "Titkos kulcs kerülne fel, ezért nem töltök fel semmit:
$titok"
    fi
    if [[ "$proba" == 1 ]]; then
        echo "Ide kerülne: $(git remote get-url "$TAVOLI"), $AG ág"
        echo "Változott fájlok:"
        git diff --cached --stat
        echo "Korábbi, még fel nem töltött mentések:"
        git log --oneline HEAD --not --remotes="$TAVOLI" | head -20
        return
    fi
    if ! git diff --cached --quiet; then
        local verzio
        verzio=$(sed -n 's/^APP_VERSION *= *"\([^"]*\)".*/\1/p' kapocs/common.py 2>/dev/null)
        git commit -q -m "Napi mentés $(date +%Y-%m-%d)${verzio:+ ($verzio)}" || hiba "A mentés nem sikerült."
        cp "$index" "$git_dir/index"
    fi
    unset GIT_INDEX_FILE
    git fetch -q "$TAVOLI" "+refs/heads/$AG:refs/remotes/$TAVOLI/$AG" 2>/dev/null
    if [[ "$(git rev-parse HEAD)" == "$(git rev-parse -q --verify "refs/remotes/$TAVOLI/$AG")" ]]; then
        echo "Ma nem volt új változás, nincs mit feltölteni."
        return
    fi
    git push -q "$TAVOLI" "HEAD:refs/heads/$AG" \
        || hiba "A munka a gépeden el van mentve, de a feltöltés nem sikerült. Nézd meg az internetet és a GitHub-bejelentkezést."
    szol "Feltöltve a GitHub $AG ágára: $(git log -1 --format='%s')"
}

# időzítve ne várjon jelszóra
[[ -t 0 ]] || export GIT_TERMINAL_PROMPT=0 GIT_SSH_COMMAND="${GIT_SSH_COMMAND:-ssh -o BatchMode=yes}"
case "${1:-}" in
    "") feltolt 0 ;;
    --proba) feltolt 1 ;;
    --telepit) telepit "${2:-}" ;;
    --leszed) leszed ;;
    *) hiba "Ismeretlen kapcsoló: $1 (lehet: --proba, --telepit 22:30, --leszed)" ;;
esac
