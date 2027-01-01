#!/usr/bin/env bash
# Helyi Kapocs-mentés Konsole-ból. Nincs hálózati lépés.
set -euo pipefail
export GIT_OPTIONAL_LOCKS=0 GIT_LITERAL_PATHSPECS=1
hiba() { echo "[HIBA] $*" >&2; exit 1; }
case "${1:-}" in
    --help|-h)
        echo 'Használat: bash docs/commit.sh [--proba | "Commit üzenete"]'
        echo 'Ha már van git add-dal kijelölt változás, csak az kerül a commitba.'
        echo 'Egyébként a követett fájlok és a kapocs, tests, docs, .github új fájljai kerülnek bele.'
        exit 0 ;;
    --proba) proba=1 ;;
    -*) hiba "Ismeretlen kapcsoló. Súgó: --help" ;;
    *) proba=0 ;;
esac
(( $# <= 1 )) || hiba "Az üzenetet tedd idézőjelek közé."
cd "$(dirname "$(realpath "$0")")/.."
[[ "$(git rev-parse --show-toplevel)" == "$(pwd -P)" ]] || hiba "Hibás projektmappa."
branch=$(git symbolic-ref --short HEAD) || hiba "Nincs aktív ág."
head=$(git rev-parse --verify HEAD)
for op in MERGE_HEAD CHERRY_PICK_HEAD REVERT_HEAD rebase-apply rebase-merge sequencer; do
    [[ ! -e "$(git rev-parse --git-path "$op")" ]] || hiba "Félbemaradt Git-művelet: $op"
done
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
echo "Aktív ág: $branch"
staged=1
if git diff --cached --quiet --; then
    staged=0
    echo "A követett változások és a projektmappák új fájljai:"
    git diff --no-renames --name-only -z HEAD -- > "$tmp/files"
    git ls-files --others --exclude-standard -z -- kapocs tests docs .github PKGBUILD >> "$tmp/files"
else
    [[ $? == 1 ]] || hiba "Az index nem ellenőrizhető."
    echo "Csak a már kijelölt változások (git add):"
    git diff --cached --no-renames --name-only -z -- > "$tmp/files"
fi
[[ -s "$tmp/files" ]] || { echo "Nincs mentendő változás a kijelölt körben."; exit 0; }
while IFS= read -r -d '' file; do
    case "/${file,,}" in
        */.env|*/.env.*|*/kapocs\ kulcsok/*|*/.ssh/*|*/id_rsa*|*/id_ed25519*|*.key|*.pfx|*.p12|*.pem|*.kdbx)
            hiba "Védett fájlnév a változások között. Jelöld ki külön a menthető fájlokat git add-dal." ;;
    esac
done < "$tmp/files"

# Az előnézet saját indexet használ, a visszalépés nem változtatja meg a kijelölést.
paths=(--pathspec-from-file="$tmp/files" --pathspec-file-nul)
preview() (
    if (( ! staged )); then
        export GIT_INDEX_FILE="$tmp/index"
        git read-tree "$head" || exit 1
        git add -A "${paths[@]}" || exit 1
    fi
    git diff --cached --check -- >/dev/null || hiba "Formázási hiba. Ellenőrizd a módosításokat a git diff --check paranccsal."
    if git grep --cached -q -aE -- '-----BEGIN ([A-Z0-9]+ )*PRIVATE KEY-----'; then
        hiba "Privát kulcsra utaló fejlécet találtam. A mentés leállt."
    else
        [[ $? == 1 ]] || hiba "A kulcsellenőrzés sikertelen."
    fi
    git -c core.quotePath=false --no-pager diff --cached --stat=120,100 -- >&2
    git write-tree
)
tree=$(preview)
if (( proba )); then echo "Próba kész. Nem készült commit."; exit 0; fi
msg=${1:-}
if [[ -z "$msg" ]]; then
    read -r -p "Mit változtattál? " msg || exit 1
fi
[[ $msg =~ [^[:space:]] ]] || hiba "Üres commitüzenet."
echo "Üzenet: $msg"
read -r -p "Elkészítsem a helyi commitot? [i/N] " answer || answer=
case "${answer,,}" in i|igen) ;; *) echo "Megszakítva."; exit 0 ;; esac
[[ $(git rev-parse HEAD) == "$head" && $(git symbolic-ref --short HEAD) == "$branch" ]] || hiba "Közben változott az ág."
if (( ! staged )); then
    git diff --cached --quiet -- || hiba "Közben megváltozott a kijelölés."
fi
again=$(preview 2>/dev/null) || hiba "A második ellenőrzés sikertelen."
[[ $again == "$tree" ]] || hiba "Közben változtak a fájlok. Indítsd újra az ellenőrzést."
if (( staged )); then
    git commit -m "$msg"
else
    git add -A "${paths[@]}"
    [[ $(git write-tree) == "$tree" ]] || hiba "Az index változott. Ellenőrizd a kijelölést."
    git commit -m "$msg"
fi
echo "A helyi commit elkészült. GitHub-feltöltés nem történt."
git -c core.quotePath=false --no-pager status --short --branch
