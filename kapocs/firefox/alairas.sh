#!/bin/bash
# A Kapocs letöltő Firefox-bővítmény aláírása a Mozillánál – nem nyilvános („unlisted”):
# nem kerül be a boltba, csak te kapod meg az aláírt .xpi fájlt.
#
# Kell hozzá: Firefox-fiók és API-kulcs innen:
#   https://addons.mozilla.org/developers/addon/api/key/
# Új verzió aláírásakor előbb emeld a "version" számot a bovitmeny/manifest.json fájlban.
set -euo pipefail
cd "$(dirname "$0")"

if ! command -v npx >/dev/null; then
    echo "Kell a Node.js:  sudo pacman -S nodejs npm" >&2
    exit 1
fi
if [[ -z "${AMO_JWT_ISSUER:-}" || -z "${AMO_JWT_SECRET:-}" ]]; then
    echo "Az API-kulcsot itt találod: https://addons.mozilla.org/developers/addon/api/key/"
    read -rp "JWT kibocsátó (user:…): " AMO_JWT_ISSUER
    read -rsp "JWT titok (nem látszik, amíg írod): " AMO_JWT_SECRET
    echo
fi

# A kibocsátó „user:12345:67” alakú; ha a „user:” lemaradt a másolásból, pótoljuk.
AMO_JWT_ISSUER="${AMO_JWT_ISSUER//[[:space:]]/}"
AMO_JWT_SECRET="${AMO_JWT_SECRET//[[:space:]]/}"          # bemásoláskor becsúszott szóköz / sortörés
[[ "$AMO_JWT_ISSUER" == user:* ]] || AMO_JWT_ISSUER="user:$AMO_JWT_ISSUER"
echo "Kibocsátó: $AMO_JWT_ISSUER   (titok: ${#AMO_JWT_SECRET} karakter – a Mozilla titka 64 karakteres)"

# A kulcs környezeti változóban megy át, NEM a parancssorban: így az npm/npx
# nem írja ki a képernyőre (és nem kerül a folyamatlistába sem).
export WEB_EXT_API_KEY="$AMO_JWT_ISSUER"
export WEB_EXT_API_SECRET="$AMO_JWT_SECRET"
unset AMO_JWT_SECRET
npx --yes --loglevel=error web-ext@latest sign \
    --source-dir bovitmeny \
    --artifacts-dir . \
    --channel unlisted

xpi=$(ls -t ./*.xpi 2>/dev/null | head -1)
if [[ -z "$xpi" ]]; then
    echo "Nem készült .xpi – nézd meg a fenti hibaüzenetet." >&2
    exit 1
fi
echo "Kész: $(realpath "$xpi")"
echo "Telepítés: a Firefox most megkérdezi, hozzáadja-e."
firefox "$(realpath "$xpi")" >/dev/null 2>&1 &
