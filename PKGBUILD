# Helyi csomag építése: makepkg -f. Függőségek pótlásával és telepítéssel: makepkg -sif.
pkgname=kapocs
pkgver=3.6.0
pkgrel=1
pkgdesc='KDE Plasma – fájlok, üzenetek, webkártyák és telefonos kapcsolatok'
arch=('x86_64')
url='https://github.com/dawsonst83/Kapocs'
license=('MIT' 'ISC')
depends=(python python-pyqt6 python-pyqt6-webengine qt6-svg openssl clamav)
optdepends=(
    'magic-wormhole: Internetes fájlküldés'
    'pacman-contrib: Frissítéskeresés'
    '7zip: Archívumok'
    'python-qrcode: QR-kódok'
    'iw: Wi-Fi adatok'
    'ffmpegthumbnailer: Videó-előnézet'
    'libtorrent-rasterbar: Torrent'
    'yt-dlp: Videóletöltés'
    'ffmpeg: Médiaátalakítás'
    'rclone: FTP és SFTP'
    'avahi: Helyi NAS és router keresése'
    'fuse3: Távoli csatolás'
    'python-pynacl: Fájlszéf'
    'udisks2: Meghajtók'
    'konsole: Terminál és csomagtelepítés'
    'clamui: Víruskereső felület'
    'kdeconnect: Telefonkapcsolat'
    'scrcpy: Android-képernyő'
    'android-tools: Android-eszközök'
    'kio-gdrive: Google Drive'
    'kio-fuse: KIO csatolás'
    'kwallet: Jelszótárca'
    'kio: KDE fájlkezelés'
    'polkit: Jogosultságok'
    'spectacle: Képernyőkép'
    'xdg-utils: Alapértelmezett alkalmazások'
    'libnotify: Értesítések'
    'libarchive: Archívumkezelés'
    'pciutils: PCI-eszközök'
    'bubblewrap: Elkülönített futtatás'
    'curl: Hálózati átvitel'
    'openssh: SSH'
    'unrar: RAR'
    'flatpak: Flatpak'
    'firefox: Külső böngésző'
    'tailscale: Tailscale'
    'wireproxy: VPN-proxy'
    'wireguard-tools: WireGuard'
    'restic: Restic mentés'
    'borg: Borg mentés'
    'solaar: Perifériák'
    'openrgb: RGB'
    'coolercontrol: Hűtés'
    'scx-scheds: CPU-ütemezők'
    'scx-tools: Ütemezővezérlés'
    'python-twisted: Hálózati szolgáltatások'
    'poppler: PDF-előnézet és tartalomkeresés'
    'tesseract: Szövegfelismerés'
    'tesseract-data-hun: Magyar szövegfelismerés'
    'tesseract-data-eng: Angol szövegfelismerés'
    'tesseract-data-deu: Német szövegfelismerés'
    'pipewire-audio: Élő tolmács: hang'
    'wireplumber: Élő tolmács: hangútvonal'
    'mpv: Élő tolmács: videók'
    'fd: Gyors fájlkeresés'
    'kde-cli-tools: Programok indítása'
    'pipewire: Élő tolmács: PipeWire parancsok'
    'libpulse: Hangeszközök (pactl)'
    'networkmanager: Hálózatkezelés (nmcli)'
    'grim: Wayland képernyőkép'
    'slurp: Képernyőterület kijelölése'
    'gtk3: Alkalmazásindítás (gtk-launch)'
    'glib2: Fájlműveletek (gio)'
    'systemsettings: Plasma rendszerbeállítások'
    'util-linux: Meghajtók és jogosultságok'
    'coreutils: Rendszerparancsok'
    'systemd: Rendszerszolgáltatások és napló'
    'gcc: Asztali illesztő fordítása'
    'pkgconf: Fordítási beállítások'
    'qt6-base: Qt alapkönyvtár'
    'qt6-wayland: Wayland'
    'layer-shell-qt: Plasma asztali réteg'
)
options=('!strip' '!debug')

check() {
    cd "$startdir"
    bash -n install.sh
    python -I -c 'import runpy, sys
catalog = runpy.run_path("kapocs/fuggosegek.py")
if tuple(sys.argv[1:]) != catalog["ALL"]:
    sys.exit("A csomaglista eltér a Kapocs összetevőitől.")' "${depends[@]}" "${optdepends[@]%%:*}"
    grep -Fxq "APP_VERSION = \"$pkgver\"" kapocs/common.py
    python -I -c 'from pathlib import Path
for p in Path("kapocs").rglob("*.py"):
    compile(p.read_bytes(), str(p), "exec")'
}

package() {
    cd "$startdir"
    local dest="$pkgdir/usr" bin=/usr/bin/kapocs
    install -d "$dest/lib/kapocs" "$dest/bin" "$dest/share/applications" "$dest/share/kio/servicemenus"
    cp -r kapocs "$dest/lib/kapocs/"
    find "$dest/lib/kapocs/kapocs" -mindepth 1 \( -name __pycache__ -o -name '.*' \) -prune -exec rm -rf {} +
    install -Dm644 LICENSE "$dest/share/licenses/kapocs/LICENSE"
    install -Dm644 kapocs.svg "$dest/share/icons/hicolor/scalable/apps/kapocs.svg"
    install -Dm644 kapocs.png "$dest/share/icons/hicolor/256x256/apps/kapocs.png"
    printf '%s\n' '#!/usr/bin/python3 -I' 'import sys' 'sys.path.insert(0, "/usr/lib/kapocs")' 'from kapocs.main import main' 'sys.exit(main())' > "$pkgdir$bin"
    chmod 755 "$pkgdir$bin"
    sed -n '/^cat > "\$DESKTOP" <<EOF$/,/^EOF$/{ /^cat >/d; /^EOF$/d; s|\$BIN|/usr/bin/kapocs|g; s/\$desktop_arg//g; p; }' install.sh > "$dest/share/applications/kapocs.desktop"
    sed -n '/^cat > "\$SERVICEMENU" <<EOF$/,/^EOF$/{ /^cat >/d; /^EOF$/d; s|\$BIN|/usr/bin/kapocs|g; p; }' install.sh > "$dest/share/kio/servicemenus/kapocs-kuldes.desktop"
    grep -q '^Exec=' "$dest/share/applications/kapocs.desktop"
    grep -q '^Exec=' "$dest/share/kio/servicemenus/kapocs-kuldes.desktop"
}
