#!/usr/bin/env bash
# Kapocs telepítő CachyOS / Arch Linuxra (és más elterjedt rendszerekre).
# Csak a hivatalos tárolóból telepít csomagot, AUR-t nem használ.
#
# Használat:   bash install.sh               telepítés vagy frissítés
#              bash install.sh --desktop     asztali mód legyen az alapértelmezett indítás
#              bash install.sh --autostart   indulás bejelentkezéskor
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

desktop_mode=0
force_window=0
autostart=0
uninstall=0
for option in "$@"; do
    case "$option" in
        --desktop) desktop_mode=1; force_window=0 ;;
        --window) desktop_mode=0; force_window=1 ;;
        --autostart) autostart=1 ;;
        --uninstall) uninstall=1 ;;
        -h|--help)
            echo "Használat: bash install.sh [--desktop|--window] [--autostart] | --uninstall"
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
    echo "A tűzfalszabály törléséhez (ha a telepítő nyitotta meg):"
    echo "  sudo ufw delete allow $LS_PORT/tcp; sudo ufw delete allow $LS_PORT/udp"
    exit 0
fi

echo "==> Függőségek telepítése a rendszer hivatalos tárolójából (sudo jelszót kérhet)"
# A magic-wormhole a fájlküldéshez neten kell. Ha egy rendszeren nem települne,
# a Kapocs akkor is működik, csak a fájlküldés neten nem.
warn_wormhole() {
    echo "FIGYELEM: a magic-wormhole nem települt, a fájlküldés neten nem lesz elérhető." >&2
}
# A libtorrent a torrent letöltéshez kell (magnet link, .torrent). Nélküle minden más működik.
warn_torrent() {
    echo "FIGYELEM: a libtorrent nem települt, torrentet nem tud letölteni a Kapocs." >&2
}
# A yt-dlp és az ffmpeg a YouTube-videók letöltéséhez kell (MP4 / MP3). Nélkülük minden más működik.
# Az rclone és a fuse3 az FTP / SFTP szerverekhez (pl. NAS) kell. Nélkülük minden más működik.
warn_ftp() {
    echo "FIGYELEM: az rclone / fuse3 nem települt, FTP / SFTP szerverhez nem tud csatlakozni a Kapocs." >&2
}
warn_video() {
    echo "FIGYELEM: a yt-dlp / ffmpeg nem települt, YouTube-videót nem tud letölteni a Kapocs." >&2
}
if command -v pacman >/dev/null; then          # CachyOS, Arch, Manjaro, EndeavourOS
    sudo pacman -S --needed python-pyqt6 python-pyqt6-webengine qt6-svg magic-wormhole openssl pacman-contrib 7zip python-qrcode iw
    sudo pacman -S --needed ffmpegthumbnailer || true      # videók előnézete a duplikátumkeresőben
    sudo pacman -S --needed libtorrent-rasterbar || warn_torrent
    sudo pacman -S --needed yt-dlp ffmpeg || warn_video
    sudo pacman -S --needed rclone fuse3 || warn_ftp
    sudo pacman -S --needed python-pynacl || echo "A fájlszéfhez PyNaCl szükséges." >&2
elif command -v apt-get >/dev/null; then       # Ubuntu, Linux Mint, Debian, Pop!_OS
    sudo apt-get update
    sudo apt-get install -y python3-pyqt6 python3-pyqt6.qtwebengine python3-pyqt6.qtsvg openssl iw
    sudo apt-get install -y magic-wormhole || warn_wormhole
    sudo apt-get install -y 7zip python3-qrcode || sudo apt-get install -y p7zip-full python3-qrcode || true
    sudo apt-get install -y ffmpegthumbnailer || true      # videók előnézete a duplikátumkeresőben
    sudo apt-get install -y python3-libtorrent || warn_torrent
    sudo apt-get install -y yt-dlp ffmpeg || warn_video
    sudo apt-get install -y rclone fuse3 || warn_ftp
    sudo apt-get install -y python3-nacl || echo "A fájlszéfhez PyNaCl szükséges." >&2
elif command -v dnf >/dev/null; then           # Fedora
    sudo dnf install -y python3-pyqt6 python3-pyqt6-webengine qt6-qtsvg openssl iw
    sudo dnf install -y magic-wormhole || warn_wormhole
    sudo dnf install -y rb_libtorrent-python3 || warn_torrent
    sudo dnf install -y yt-dlp ffmpeg || warn_video
    sudo dnf install -y rclone fuse3 || warn_ftp
    sudo dnf install -y python3-pynacl || echo "A fájlszéfhez PyNaCl szükséges." >&2
elif command -v zypper >/dev/null; then        # openSUSE
    sudo zypper install -y python3-PyQt6 python3-PyQt6-WebEngine qt6-svg openssl iw
    sudo zypper install -y python3-magic-wormhole || warn_wormhole
    sudo zypper install -y python3-libtorrent-rasterbar || warn_torrent
    sudo zypper install -y yt-dlp ffmpeg || warn_video
    sudo zypper install -y rclone fuse3 || warn_ftp
    sudo zypper install -y python3-PyNaCl || echo "A fájlszéfhez PyNaCl szükséges." >&2
else
    echo "Ismeretlen csomagkezelő. Telepítsd kézzel a PyQt6 és a PyQt6 WebEngine csomagot." >&2
    exit 1
fi

if (( ! desktop_mode && ! force_window )) && [[ "${XDG_SESSION_TYPE:-}" == "wayland" && "${XDG_CURRENT_DESKTOP:-}" == *KDE* ]]; then
    saved_area=$(PYTHONDONTWRITEBYTECODE=1 python3 -c 'from kapocs.desktop import saved_desktop_area; print(saved_desktop_area() or "")')
    if [[ -n "$saved_area" ]]; then
        desktop_mode=1
        desktop_arg=" --desktop=$saved_area"
    fi
fi

if (( desktop_mode )); then
    if command -v pacman >/dev/null; then
        sudo pacman -S --needed gcc pkgconf qt6-base qt6-wayland layer-shell-qt
    fi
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
find "$APPDIR/kapocs" -type d -name __pycache__ -prune -exec rm -rf {} +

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
Actions=ablak;asztal;kepernyokep;kepernyokep-terulet;

[Desktop Action ablak]
Name=Indítás ablakban
Exec="$BIN" --window

[Desktop Action asztal]
Name=Indítás az asztalon
Exec="$BIN" --desktop=szabad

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
Actions=kozeli;tavoli;
X-KDE-Submenu=Küldés Kapoccsal
Icon=kapocs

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

echo
echo "Kész! Indítsd a menüből (Kapocs), vagy terminálból:  $BIN"
echo "Ha a Kapocs már fut, lépj ki belőle (tálcaikon → Kilépés), és indítsd újra."
