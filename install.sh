#!/usr/bin/env bash
# Kapocs telepítő CachyOS / Arch Linuxra (és más elterjedt rendszerekre).
# Csak a hivatalos tárolóból telepít csomagot, AUR-t nem használ.
#
# Használat:   bash install.sh               telepítés vagy frissítés
#              bash install.sh --autostart   ugyanez + indulás bejelentkezéskor (a tálcán)
#              bash install.sh --uninstall   eltávolítás
set -euo pipefail
cd "$(dirname "$0")"

BIN="$HOME/.local/bin/kapocs"
APPDIR="$HOME/.local/lib/kapocs-app"      # ide kerülnek a program fájljai (kapocs/ mappa)
DESKTOP="$HOME/.local/share/applications/kapocs.desktop"
AUTOSTART="$HOME/.config/autostart/kapocs.desktop"
ICONDIR="$HOME/.local/share/icons/hicolor"
LS_PORT=53317     # a „Közeli eszközök” (LocalSend-kompatibilis) portja
WEB_PORT=53318    # „Kapocs a telefon böngészőjében” (csak ha bekapcsolod)

if [[ "${1:-}" == "--uninstall" ]]; then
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
# A magic-wormhole a távoli küldéshez kell. Ha egy rendszeren nem települne,
# a Kapocs akkor is működik, csak a távoli küldés nem.
warn_wormhole() {
    echo "FIGYELEM: a magic-wormhole nem települt, a távoli küldés nem lesz elérhető." >&2
}
if command -v pacman >/dev/null; then          # CachyOS, Arch, Manjaro, EndeavourOS
    sudo pacman -S --needed python-pyqt6 python-pyqt6-webengine qt6-svg magic-wormhole openssl pacman-contrib 7zip python-qrcode
    sudo pacman -S --needed ffmpegthumbnailer || true      # videók előnézete a duplikátumkeresőben
elif command -v apt-get >/dev/null; then       # Ubuntu, Linux Mint, Debian, Pop!_OS
    sudo apt-get update
    sudo apt-get install -y python3-pyqt6 python3-pyqt6.qtwebengine python3-pyqt6.qtsvg openssl
    sudo apt-get install -y magic-wormhole || warn_wormhole
    sudo apt-get install -y 7zip python3-qrcode || sudo apt-get install -y p7zip-full python3-qrcode || true
    sudo apt-get install -y ffmpegthumbnailer || true      # videók előnézete a duplikátumkeresőben
elif command -v dnf >/dev/null; then           # Fedora
    sudo dnf install -y python3-pyqt6 python3-pyqt6-webengine qt6-qtsvg openssl
    sudo dnf install -y magic-wormhole || warn_wormhole
elif command -v zypper >/dev/null; then        # openSUSE
    sudo zypper install -y python3-PyQt6 python3-PyQt6-WebEngine qt6-svg openssl
    sudo zypper install -y python3-magic-wormhole || warn_wormhole
else
    echo "Ismeretlen csomagkezelő. Telepítsd kézzel a PyQt6 és a PyQt6 WebEngine csomagot." >&2
    exit 1
fi

echo "==> Program másolása: $APPDIR"
[[ -f kapocs/main.py ]] || { echo "Hiba: nem találom a kapocs/ mappát (rossz helyről futtatod?)" >&2; exit 1; }
rm -rf "$APPDIR/kapocs"                   # tiszta másolat: ne maradjon régi, törölt modul
mkdir -p "$APPDIR"
cp -r kapocs "$APPDIR/"
rm -rf "$APPDIR/kapocs/__pycache__"

echo "==> Indító létrehozása: $BIN"
mkdir -p "$(dirname "$BIN")"
cat > "$BIN" <<EOF
#!/usr/bin/env python3
# Kapocs indító – a program a $APPDIR/kapocs mappában van.
import sys
sys.path.insert(0, "$APPDIR")
from kapocs.main import main
main()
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
Comment=Messenger, távoli és közeli fájlküldés egy ablakban
Exec=$BIN
Icon=kapocs
Terminal=false
Categories=Network;InstantMessaging;Chat;FileTransfer;
StartupWMClass=kapocs
Actions=kepernyokep;kepernyokep-terulet;

[Desktop Action kepernyokep]
Name=Képernyőkép a telefonra
Exec=$BIN --kepernyokep

[Desktop Action kepernyokep-terulet]
Name=Képernyőkép a telefonra (terület)
Exec=$BIN --kepernyokep-terulet
EOF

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

if [[ "${1:-}" == "--autostart" ]]; then
    echo "==> Automatikus indítás bekapcsolása (a tálcán indul)"
    mkdir -p "$(dirname "$AUTOSTART")"
    sed "s|^Exec=.*|Exec=$BIN --hidden|" "$DESKTOP" > "$AUTOSTART"
fi

# A „Közeli eszközök” fogadásához a tűzfalon át kell engedni az 53317-es portot
# (csak ha be van kapcsolva tűzfal; a szabály a helyi hálózatra vonatkozik).
if command -v ufw >/dev/null && sudo ufw status 2>/dev/null | grep -q "Status: active"; then
    echo "==> Tűzfal (ufw): az $LS_PORT-es port megnyitása a közeli eszközöknek"
    sudo ufw allow "$LS_PORT/tcp" comment 'Kapocs - kozeli eszkozok' >/dev/null || true
    sudo ufw allow "$LS_PORT/udp" comment 'Kapocs - kozeli eszkozok' >/dev/null || true
    sudo ufw allow from 192.168.0.0/16 to any port "$WEB_PORT" proto tcp comment 'Kapocs - telefon bongeszo' >/dev/null || true
    sudo ufw allow from 10.0.0.0/8 to any port "$WEB_PORT" proto tcp comment 'Kapocs - telefon bongeszo' >/dev/null || true
elif command -v firewall-cmd >/dev/null && sudo firewall-cmd --state >/dev/null 2>&1; then
    echo "==> Tűzfal (firewalld): az $LS_PORT-es port megnyitása a közeli eszközöknek"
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
