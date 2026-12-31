# Kapocs 3.5.7 – Összetevők

## Már fut a Kapocs

A teljes kijelölés és a **Minden elérhető telepítése** a Tolmács hiányzó és frissítendő részeit is kéri. A teljes AI-katalógus letöltése kb. 10,5 GB, NVIDIA-gyorsítással további kb. 0,6 GB. A letöltési becslés a folytatható fájlokat figyelembe veszi. A szabad helyet a program külön mutatja a rendszer és a Tolmács tárolóján.

A **Tolmács eltávolítása** megerősítés után törli a motort, a modelleket, a hangokat és a részletöltéseket. A beállítások, az előzmények és a közös rendszercsomagok megmaradnak.

1. Nyisd meg a **Beállítások → Összetevők** lapot. Az ellenőrzés a háttérben fut. A hiányzó csomagok kerülnek előre.
2. Válassz profilt, majd szükség szerint módosítsd a pipákat. Csak a hiányzó és a helyi tárolólistában szereplő csomagokat lehet kijelölni.
3. Kattints a **Kijelöltek telepítése** gombra. A megerősítésben nézd át a csomagneveket. A rendszergazdai jelszót csak a megnyíló terminálban add meg, ha a sudo kéri. A pacman a szükséges további függőségeket is felsorolhatja.
4. A terminál bezárása után az oldal újra ellenőriz. Ha közben bezártad az oldalt, nyisd meg újra. A Beállítások Mégse gombja a végrehajtott rendszertelepítést nem vonja vissza.

A **Kötelezők és vírusvédelem javítása** csak az elérhető alapcsomagokat pótolja. Ha szükséges, külön jelzi a ClamAV adatbázis letöltését és a napi FreshClam-frissítés engedélyezését. A **Minden elérhető telepítése** az összes elérhető hiányzó csomagot kéri, a profil pipáitól függetlenül.

Torrent, videóletöltés, FTP/SFTP és internetes fájlküldés kezdeményezésekor a hiányzó programokhoz szűrt ablak nyílik. Telepítés után a Kapocs újra ellenőrzi a funkciót. Ha működik, továbblép az eredeti művelethez. Ha a csomag fent van, de a funkció továbbra sem használható, indítsd újra a Kapocsot, majd futtasd a Névjegy lap diagnosztikáját.

## Profilok a felhasználói telepítőben

| Profil | Parancs | Tartalom |
|---|---|---|
| Minimális | `bash install.sh --minimal --window` | Python, PyQt6, WebEngine, SVG, OpenSSL és ClamAV |
| Normál | `bash install.sh --normal --desktop` | Alapcsomagok, asztali illesztő, torrent, videó, KDE Connect, távoli mappák és általános segédprogramok |
| Teljes | `bash install.sh --full` | Minden felsorolt összetevő, beleértve a VPN, RGB, hűtés, mentés és ütemezés eszközeit |

Profil nélkül a telepítő a Normál készletet választja. A Minimális profil nem használható a --desktop kapcsolóval. A profilváltás nem távolít el már telepített csomagokat. A grafikus oldal és a telepítő ugyanazt a csomaglistát használja.

## Élő tolmács

A `pipewire-audio`, a `wireplumber` és (helyi videókhoz) az `mpv` rendszercsomag, a hiányzót a Kapocs az első használatkor ajánlja fel. A beszédfelismerő, a fordító és a magyar hangok nem rendszercsomagok: a Kapocs a saját mappájába (`~/.local/share/kapocs/tolmacs`) tölti le őket az **Élő tolmács → AI-modellek** ablakból, vagy a felhasználói telepítővel: `bash install.sh --tolmacs`. A gép többi Python-csomagjához nem nyúl. A Python nagyobb frissítése után a motorját újra le kell tölteni, ezt az ablak jelzi, a modellek megmaradnak.

## Arch-csomag

A kész x86_64 csomag telepítése a letöltés mappájában a `sudo pacman -U ./kapocs-3.5.7-1-x86_64.pkg.tar.zst` paranccsal lehetséges. A pacman a kötelező függőségeket is ellenőrzi. Az opcionális kiegészítőkhöz használd az Összetevők lapot. A csomagkiadás száma 1, az alkalmazás verziója 3.5.2.

A projekt gyökeréből a `makepkg -f` ellenőrzéssel épít. A `makepkg -sif` a hiányzó kötelező függőségek pótlását és a kész csomag telepítését is kéri. A makepkg parancsot normál felhasználóként futtasd. Válassz a rendszerpéldány és a felhasználói telepítés között, mert külön indítót hoznak létre.

## Ha valami hiányzik

- **Nincs a tárolólistán** – az adott csomag nem szerepel a gépen elérhető pacman-listában. Ellenőrizd a tárolókat, majd válaszd az Újraellenőrzés gombot. A program nem indít AUR-segédet.
- **Nem nyílik meg terminál** – a támogatott programok a Konsole, xterm, Alacritty és GNOME Terminal. Ha egyik sem érhető el, a felület kiírja a kézi parancsot.
- **Nem indul a Kapocs** – ha maga a Python vagy a grafikus környezet hiányzik, előbb az Arch-csomaggal vagy a felhasználói telepítővel pótold az alapokat.
- A grafikus telepítés nem futtat teljes rendszerfrissítést. Az install.sh sikertelen telepítés után erre külön rákérdezhet. Elutasításkor nem indul frissítés.
