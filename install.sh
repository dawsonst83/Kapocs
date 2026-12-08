#!/usr/bin/env bash
# Kapocs (Messenger) telepítő CachyOS / Arch Linuxra.
# Csak a hivatalos tárolóból telepít csomagot, AUR-t nem használ.
#
# Használat:   bash install.sh               telepítés
#              bash install.sh --autostart   telepítés + indulás bejelentkezéskor (a tálcán)
#              bash install.sh --uninstall   eltávolítás
set -euo pipefail
cd "$(dirname "$0")"

BIN="$HOME/.local/bin/kapocs"
DESKTOP="$HOME/.local/share/applications/kapocs.desktop"
AUTOSTART="$HOME/.config/autostart/kapocs.desktop"
ICONDIR="$HOME/.local/share/icons/hicolor"

if [[ "${1:-}" == "--uninstall" ]]; then
    rm -f "$BIN" "$DESKTOP" "$AUTOSTART" "$ICONDIR/256x256/apps/kapocs.png" "$ICONDIR/scalable/apps/kapocs.svg"
    echo "Eltávolítva. A bejelentkezések és beállítások törléséhez:"
    echo "  rm -rf ~/.local/share/kapocs ~/.cache/kapocs ~/.config/kapocs"
    exit 0
fi

echo "==> Függőségek telepítése a rendszer hivatalos tárolójából (sudo jelszót kérhet)"
# A magic-wormhole a fájlátvitelhez kell. Ha egy rendszeren nem települne,
# a Kapocs akkor is működik, csak a fájlküldés nem.
warn_wormhole() {
    echo "FIGYELEM: a magic-wormhole nem települt, a fájlátvitel nem lesz elérhető." >&2
}
if command -v pacman >/dev/null; then          # CachyOS, Arch, Manjaro, EndeavourOS
    sudo pacman -S --needed python-pyqt6 python-pyqt6-webengine magic-wormhole
elif command -v apt-get >/dev/null; then       # Ubuntu, Linux Mint, Debian, Pop!_OS
    sudo apt-get update
    sudo apt-get install -y python3-pyqt6 python3-pyqt6.qtwebengine
    sudo apt-get install -y magic-wormhole || warn_wormhole
elif command -v dnf >/dev/null; then           # Fedora
    sudo dnf install -y python3-pyqt6 python3-pyqt6-webengine
    sudo dnf install -y magic-wormhole || warn_wormhole
elif command -v zypper >/dev/null; then        # openSUSE
    sudo zypper install -y python3-PyQt6 python3-PyQt6-WebEngine
    sudo zypper install -y python3-magic-wormhole || warn_wormhole
else
    echo "Ismeretlen csomagkezelő. Telepítsd kézzel a PyQt6 és a PyQt6 WebEngine csomagot." >&2
    exit 1
fi

echo "==> Program másolása: $BIN"
install -Dm755 kapocs.py "$BIN"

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
GenericName=Messenger
Comment=Facebook Messenger saját ablakban
Exec=$BIN
Icon=kapocs
Terminal=false
Categories=Network;InstantMessaging;Chat;
StartupWMClass=kapocs
EOF

if [[ "${1:-}" == "--autostart" ]]; then
    echo "==> Automatikus indítás bekapcsolása (a tálcán indul)"
    mkdir -p "$(dirname "$AUTOSTART")"
    sed "s|^Exec=.*|Exec=$BIN --hidden|" "$DESKTOP" > "$AUTOSTART"
fi

command -v update-desktop-database >/dev/null && \
    update-desktop-database "$HOME/.local/share/applications" 2>/dev/null || true
# A KDE menüjének frissítése, hogy az új ikon azonnal látszódjon
for k in kbuildsycoca6 kbuildsycoca5; do
    command -v "$k" >/dev/null && { "$k" >/dev/null 2>&1 || true; break; }
done

echo
echo "Kész! Indítsd a menüből (Kapocs), vagy terminálból:  $BIN"
