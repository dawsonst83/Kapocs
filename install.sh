#!/usr/bin/env bash
# Kapocs telepítő, kizárólag Arch alapú Linuxra (CachyOS, Arch, EndeavourOS, Manjaro).
# Csak a hivatalos tárolóból telepít csomagot, AUR-t nem használ.
#
# Használat:   bash install.sh               telepítés vagy frissítés
#              bash install.sh --desktop     asztali mód legyen az alapértelmezett indítás
#              bash install.sh --autostart   indulás bejelentkezéskor
#              bash install.sh --tolmacs     az Élő tolmács letölthető részei is (kb. 1,6 GB; később a programból is letölthetők)
#              bash install.sh --uninstall   eltávolítás
set -euo pipefail
cd "$(dirname "$0")"

BIN="$HOME/.local/bin/kapocs"
APPDIR="$HOME/.local/lib/kapocs-app"      # ide kerülnek a program fájljai (kapocs/ mappa)
DESKTOP="$HOME/.local/share/applications/kapocs.desktop"
AUTOSTART="$HOME/.config/autostart/kapocs.desktop"
ICONDIR="$HOME/.local/share/icons/hicolor"
LS_PORT=53317     # a „Fájlküldés wifin” (LocalSend-kompatibilis) portja
WEB_PORT=53318    # „Kapocs a telefon böngészőjében” (csak ha bekapcsolod)

profile=normal
desktop_mode=0
force_window=0
autostart=0
interpreter=0
uninstall=0
for option in "$@"; do
    case "$option" in
        --minimal|--normal|--full) profile="${option#--}" ;;
        --desktop) desktop_mode=1; force_window=0 ;;
        --window) desktop_mode=0; force_window=1 ;;
        --autostart) autostart=1 ;;
        --tolmacs) interpreter=1 ;;
        --uninstall) uninstall=1 ;;
        -h|--help)
            echo "Használat: bash install.sh [--minimal|--normal|--full] [--desktop|--window] [--autostart] [--tolmacs] | --uninstall"
            exit 0 ;;
        *) echo "Ismeretlen kapcsoló: $option" >&2; exit 2 ;;
    esac
done
desktop_arg=""
if (( desktop_mode )); then
    desktop_arg=" --desktop=szabad"
elif (( force_window )); then
    desktop_arg=" --window"
fi

if (( uninstall )); then
    rm -rf "$APPDIR"
    rm -f "$HOME/.local/share/kio/servicemenus/kapocs-kuldes.desktop"
    rm -f "$BIN" "$DESKTOP" "$AUTOSTART" "$ICONDIR/256x256/apps/kapocs.png" "$ICONDIR/scalable/apps/kapocs.svg"
    echo "Eltávolítva. A bejelentkezések és beállítások törléséhez:"
    echo "  rm -rf ~/.local/share/kapocs ~/.cache/kapocs ~/.config/kapocs"
    echo "Csak az Élő tolmács letöltött modelljeinek törléséhez:"
    echo "  rm -rf ~/.local/share/kapocs/tolmacs"
    echo "A tűzfalszabály törléséhez (ha a telepítő nyitotta meg):"
    echo "  sudo ufw delete allow $LS_PORT/tcp; sudo ufw delete allow $LS_PORT/udp"
    exit 0
fi

# Az eltávolítás más rendszeren is működjön. A pacman önmagában nem azonosítja a rendszert.
arch_system() (
    local release=/etc/os-release ID="" ID_LIKE="" family
    [[ -f "$release" ]] || release=/usr/lib/os-release
    [[ -r "$release" ]] || return 1
    source "$release" || return 1
    for family in "$ID" $ID_LIKE; do
        case "$family" in
            arch|cachyos|endeavouros|manjaro) return 0 ;;
        esac
    done
    return 1
)

if ! command -v pacman >/dev/null || [[ ! -x /usr/bin/pacman ]] || ! arch_system; then
    echo "A Kapocs csak Arch alapú Linuxra telepíthető (CachyOS, Arch, EndeavourOS, Manjaro)." >&2
    echo "Arch alapú rendszer és a /usr/bin/pacman szükséges. Semmi nem változott." >&2
    exit 1
fi

if [[ "$profile" == minimal && "$desktop_mode" == 1 ]]; then
    echo "Az asztali módhoz válaszd a --normal vagy --full profilt." >&2
    exit 2
fi
echo "==> Profil: $profile"
echo "==> Függőségek telepítése a rendszer hivatalos tárolójából (sudo jelszót kérhet)"
[[ -x /usr/bin/python3 ]] || sudo /usr/bin/pacman -S --needed python
/usr/bin/python3 -I kapocs/fuggosegek.py --repair --profile "$profile"

if [[ "$profile" != minimal ]] && (( ! desktop_mode && ! force_window )) && [[ "${XDG_SESSION_TYPE:-}" == "wayland" && "${XDG_CURRENT_DESKTOP:-}" == *KDE* ]]; then
    saved_area=$(PYTHONDONTWRITEBYTECODE=1 python3 -c 'from kapocs.desktop import saved_desktop_area; print(saved_desktop_area() or "")')
    if [[ -n "$saved_area" ]]; then
        desktop_mode=1
        desktop_arg=" --desktop=$saved_area"
    fi
fi

if (( desktop_mode )); then
    echo "==> Wayland asztali illesztő fordítása"
    if ! PYTHONDONTWRITEBYTECODE=1 python3 -c         'from kapocs.desktop import build_desktop_layer, runtime_directory; build_desktop_layer(runtime_directory())'; then
        echo "Az asztali módhoz a Qt 6 és a LayerShellQt 6 fejlesztői fájljai, pkg-config és C++ fordító szükséges." >&2
        exit 1
    fi
fi

echo "==> Program másolása: $APPDIR"
[[ -f kapocs/main.py ]] || { echo "Hiba: nem találom a kapocs/ mappát (rossz helyről futtatod?)" >&2; exit 1; }
rm -rf "$APPDIR/kapocs"                   # tiszta másolat: ne maradjon régi, törölt modul
mkdir -p "$APPDIR"
cp -r kapocs "$APPDIR/"
find "$APPDIR/kapocs" -mindepth 1 \( -name __pycache__ -o -name '.*' \) -prune -exec rm -rf {} +

echo "==> Indító létrehozása: $BIN"
mkdir -p "$(dirname "$BIN")"
cat > "$BIN" <<EOF
#!/usr/bin/env python3
# Kapocs indító – a program a $APPDIR/kapocs mappában van.
import sys
sys.path.insert(0, "$APPDIR")
from kapocs.main import main
sys.exit(main())
EOF
chmod 755 "$BIN"

echo "==> Ikon telepítése"
[[ -f kapocs.png ]] && install -Dm644 kapocs.png "$ICONDIR/256x256/apps/kapocs.png"
[[ -f kapocs.svg ]] && install -Dm644 kapocs.svg "$ICONDIR/scalable/apps/kapocs.svg"
command -v gtk-update-icon-cache >/dev/null && \
    gtk-update-icon-cache -f -t "$ICONDIR" >/dev/null 2>&1 || true

echo "==> Menübejegyzés létrehozása"
mkdir -p "$(dirname "$DESKTOP")"
cat > "$DESKTOP" <<EOF
[Desktop Entry]
Type=Application
Name=Kapocs
GenericName=Csevegés és fájlküldés
Comment=Messenger, fájlküldés neten és wifin egy ablakban
Exec="$BIN"$desktop_arg %U
Icon=kapocs
Terminal=false
Categories=Network;InstantMessaging;Chat;FileTransfer;P2P;
MimeType=x-scheme-handler/magnet;application/x-bittorrent;
StartupWMClass=kapocs
Actions=ablak;asztal;kereses;jegyzet;polc;kepernyokep;kepernyokep-terulet;

[Desktop Action ablak]
Name=Indítás ablakban
Exec="$BIN" --window

[Desktop Action asztal]
Name=Indítás az asztalon
Exec="$BIN" --desktop=szabad

[Desktop Action kereses]
Name=Keresés a Kapocsban
Exec=$BIN --kereses

[Desktop Action jegyzet]
Name=Új jegyzet
Exec=$BIN --jegyzet

[Desktop Action polc]
Name=Kapocs polc
Exec=$BIN --polc

[Desktop Action kepernyokep]
Name=Képernyőkép a telefonra
Exec=$BIN --kepernyokep

[Desktop Action kepernyokep-terulet]
Name=Képernyőkép a telefonra (terület)
Exec=$BIN --kepernyokep-terulet
EOF

# Magnet link és .torrent: a Kapocs csak akkor lesz az alapértelmezett, ha még nincs más beállítva
# (pl. a qBittorrent marad, ha az már az). A Firefox így a magnet linkeket a Kapocsnak adja.
update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true
if command -v xdg-mime >/dev/null; then
    for mt in x-scheme-handler/magnet application/x-bittorrent; do
        if [[ -z "$(xdg-mime query default "$mt" 2>/dev/null)" ]]; then
            xdg-mime default kapocs.desktop "$mt" || true
        fi
    done
fi

echo "==> Dolphin: jobb klikk → Küldés Kapoccsal"
SERVICEMENU="$HOME/.local/share/kio/servicemenus/kapocs-kuldes.desktop"
mkdir -p "$(dirname "$SERVICEMENU")"
cat > "$SERVICEMENU" <<EOF
[Desktop Entry]
Type=Service
MimeType=all/all;inode/directory;
Actions=polc;jegyzet;kozeli;tavoli;
X-KDE-Submenu=Küldés Kapoccsal
Icon=kapocs

[Desktop Action polc]
Name=Kapocs polcra
Icon=package-x-generic
Exec=$BIN --polc %F

[Desktop Action jegyzet]
Name=Új jegyzet ehhez
Icon=knotes
Exec=$BIN --jegyzet %F

[Desktop Action kozeli]
Name=Közeli eszközre (wifin)…
Icon=network-wireless
Exec=$BIN --send-nearby %F

[Desktop Action tavoli]
Name=Távolra (kóddal)
Icon=globe
Exec=$BIN --send-remote %F
EOF
chmod 755 "$SERVICEMENU"          # a Plasma 6 csak futtathatóként fogadja el

if (( autostart )) || { (( desktop_mode || force_window )) && [[ -f "$AUTOSTART" ]]; }; then
    echo "==> Automatikus indítás beállítása"
    mkdir -p "$(dirname "$AUTOSTART")"
    start_arg="$desktop_arg"
    if (( ! desktop_mode )); then
        start_arg+=" --hidden"
    fi
    cat > "$AUTOSTART" <<EOF
[Desktop Entry]
Type=Application
Name=Kapocs
Exec="$BIN"$start_arg
Icon=kapocs
Terminal=false
StartupWMClass=kapocs
EOF
fi

# A „Fájlküldés wifin” fogadásához a tűzfalon át kell engedni az 53317-es portot
# (csak ha be van kapcsolva tűzfal; a szabály a helyi hálózatra vonatkozik).
if command -v ufw >/dev/null && sudo ufw status 2>/dev/null | grep -q "Status: active"; then
    echo "==> Tűzfal (ufw): az $LS_PORT-es port megnyitása a wifis fájlküldéshez"
    sudo ufw allow "$LS_PORT/tcp" comment 'Kapocs - kozeli eszkozok' >/dev/null || true
    sudo ufw allow "$LS_PORT/udp" comment 'Kapocs - kozeli eszkozok' >/dev/null || true
    sudo ufw allow from 192.168.0.0/16 to any port "$WEB_PORT" proto tcp comment 'Kapocs - telefon bongeszo' >/dev/null || true
    sudo ufw allow from 10.0.0.0/8 to any port "$WEB_PORT" proto tcp comment 'Kapocs - telefon bongeszo' >/dev/null || true
    sudo ufw allow in on tailscale0 to any port "$WEB_PORT" proto tcp comment 'Kapocs - telefon Tailscale' >/dev/null || true
elif command -v firewall-cmd >/dev/null && sudo firewall-cmd --state >/dev/null 2>&1; then
    echo "==> Tűzfal (firewalld): az $LS_PORT-es port megnyitása a wifis fájlküldéshez"
    sudo firewall-cmd --permanent --add-port="$LS_PORT/tcp" --add-port="$LS_PORT/udp" --add-port="$WEB_PORT/tcp" >/dev/null || true
    sudo firewall-cmd --reload >/dev/null || true
fi

command -v update-desktop-database >/dev/null && \
    update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
# A KDE menüjének frissítése, hogy az új ikon azonnal látszódjon
for k in kbuildsycoca6 kbuildsycoca5; do
    command -v "$k" >/dev/null && { "$k" >/dev/null 2>&1 || true; break; }
done

if (( interpreter )); then
    echo "==> Élő tolmács: letölthető részek"
    # nem a pacman csomagjai: külön mappába kerülnek (~/.local/share/kapocs/tolmacs), a hibájuk a Kapocsot nem érinti
    (cd "$APPDIR" && PYTHONDONTWRITEBYTECODE=1 /usr/bin/python3 -m kapocs.tolmacs.modellek --telepit ajanlott) ||
        echo "Az Élő tolmács részei nem települtek. A Kapocsban később is letölthetők: Élő tolmács → AI-modellek." >&2
fi

echo
echo "Kész! Indítsd a menüből (Kapocs), vagy terminálból:  $BIN"
echo "Ha a Kapocs már fut, lépj ki belőle (tálcaikon → Kilépés), és indítsd újra."
