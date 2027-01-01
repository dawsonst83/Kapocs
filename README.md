<div align="center">

<img src="kapocs.png" width="92" alt="Kapocs">

# Kapocs

**A fájljaid, a weboldalaid és a telefonod egy helyen a KDE asztalán.**

![Kapocs 3.6.0](https://img.shields.io/badge/Kapocs-3.6.0-0969da) ![Arch Linux](https://img.shields.io/badge/Linux-Arch%20based-167ca5) ![KDE Plasma 6](https://img.shields.io/badge/KDE-Plasma%206-6554c0) [![MIT](https://img.shields.io/badge/License-MIT-21875b)](LICENSE)

[Magyar](README.md) · [English](docs/README-en.md) · [Deutsch](docs/README-de.md)

**[Letöltés](https://github.com/dawsonst83/Kapocs/releases) · [Telepítés](#telepítés) · [Verziótörténet](docs/versions.md#magyar) · [Részletes útmutató](#részletes-útmutató)**

</div>

![Kapocs 3.5.4 · Kezdőlap](docs/kapocs-3.5.4.png)

*A 3.5.4-es fejlesztői változat Kezdőlapja kitalált adatokkal.*

## Keresés a webkártyán · 3.6.0

A webkártyán a Ctrl+F megnyitja az oldalon belüli keresést. Az Enter a következő, a Shift+Enter az előző találatra ugrik. Az Esc bezárja a keresőt.

## Újdonságok a 3.5.9-ben

- **Nagyított előnézet** – Ikonnézetben tartsd az egeret egy mappa ikonján, görgess, majd nyomd meg a Szóközt. A nyilakkal vagy a görgővel lapozhatsz. Az Enter megnyitja a fájlt, az F11 teljes képernyőre vált, az Esc visszavisz a legyezőhöz.
- **Fájlkezelés** – A polc típus szerint csoportosítja az elemeket. Mindkét panel útvonalsora a saját meghajtója foglaltságát mutatja. Az Új és a Fájlműhely menü megjegyzi, melyik részt csuktad össze.
- **Öt külön kapcsoló** – A Beállítások → Fájlkezelés lapon külön állítható a kép színeit tükröző keret, a térbeli lapozás, a néma videóelőnézet, a tárhelycsík és a polc csoportosítása.
- **Teljesítmény** – Az Általános lapon választhatsz profilt. A videóelőnézet célértéke Ecóban 15, Normál módban 30 kép/mp. Az Ultra nem korlátozza a képütemet. Az Automatikus mód akkumulátoron Ecóra, hálózati táplálásnál Normálra vált.
- **Fájlműveletek** – A másolás ellenőrzi a fájlméretet és a forrás változásait. Meghajtók közötti áthelyezéskor a Kapocs a forrás eltávolítása előtt ellenőrzi a másolt elemeket.
- **Bal oldali sáv** – Az ikonok feliratai folyamatos hullámmozgással követik az egér fel-le mozgását. A feliratok gyors irányváltáskor és az ikonok közötti réseken áthaladva sem csukódnak vissza hirtelen.

## Fájlműhely · 3.5.8

A Fájlok oldalon kattints jobb gombbal egy mappára vagy az üres területre, majd válaszd a **Fájlműhely** menüt. Középső kattintással megnyílik a **Kitekintő**. A fájlokat innen is áthúzhatod egy másik ablakba.

- **Mappaműszerfal és tárhelytérkép** – a látható fájlok logikai méretét összesítik. A térképen a 300 legnagyobb közvetlen elem kap helyet. Dupla kattintással beléphetsz egy almappába.
- **Galériafal és mágneses csoportok** – legfeljebb 150 média-, szöveg- és PDF-előnézet, illetve külön csoportnézet típus, méret, hónap vagy címke szerint. A színes címke az ikonnézetben is látszik.
- **Intelligens mappák** – fájlnév, címke, méret és tartalom alapján kereshetsz. Név megadásával mentheted a feltételeket. Megnyitáskor újra lefut a keresés. A tartalmi keresés szövegfájlonként az első 8 MiB-ot, PDF-enként az első 100 oldalt vizsgálja. A PDF-ekhez a Poppler szükséges.
- **Időgép** – megnyitáskor kézi felvétel készül. Mappánként 12 állapot és állapotonként legfeljebb 20 000 fájl metaadata marad meg. Ez összehasonlításra használható, fájlokat nem tud visszaállítani.
- **Mappák összehasonlítása** – válaszd ki a célt, majd nézd át az eltéréseket. A mappapárt megjegyezheted. Kézzel indítható az egyirányú másolás, kizárólag a célból hiányzó fájlokra. A rendszerezés az aktuális mappa fájljairól kategóriánként új másolatokat készít. A bejárás kihagyja a rejtett fájlokat és a szimbolikus hivatkozásokat.
- **Műveletsorok** – jelölj ki fájlokat, adj meg névelőtagot, és válassz opcionális PNG-átméretezést és ZIP-csomagolást. A névvel mentett beállításokat újra használhatod.
- **Kapcsolatok** – a névvel mentett polcok útvonalakat őriznek. A mappajegyzet emlékeztetője futó fájlkezelő mellett jelez. A Telefon oldalon már csatolt KDE Connect-tárhelyek megnyithatók. A Kapocs letöltési listájából az időpontot és a forrás gépnevét láthatod.
- **Adatok** – a mentett keresések, útvonalak, címkék, jegyzetek és állapotok a Kapocs helyi beállításaiba kerülnek. Átnevezéskor az útvonalhoz kötött adatok nem költöznek automatikusan.

A **Beállítások → Üvegeffektek** lapon külön kapcsolható a **Fájlműhely animációi** és az **Élő üvegmappák**. Alapból mindkettő ki van kapcsolva. A színes rétegek az első 1000 közvetlen bejegyzésből becsülik a típusok arányát. A kék dokumentumot, a lila videót, a zöld képet, a narancs archívumot, a szürke egyéb fájlt jelöl.

## Élő tolmács · 3.5.2

Egy kiválasztott alkalmazás beszédét magyar feliratként, felolvasva vagy mindkét módon követheted. Indíts el például egy angol videót a Firefoxban, nyisd meg a tolmácsot a bal sávból, majd válaszd ki a Firefoxot hangforrásként.

## Webkártyák és programok külön füleken

A weboldalt és a megnyitott programot egymástól függetlenül válthatod. A képen a Google webkártyája és a Firefox látható.

![Webkártyák és programok külön füleken](docs/kapocs-fulek.png)

| Funkció | Mire használhatod? |
| --- | --- |
| Kezdőlap | Rendezd el a weboldalakat és a rendszermérőket saját kártyákon. |
| Fájlok | Böngéssz a mappák között, csatolj és válassz le meghajtókat. |
| Telefon | Nézd meg az értesítéseket, vagy küldj fájlokat a telefonod böngészőjéből. |
| Letöltések | Szüneteltesd és folytasd a letöltéseket. |
| Megjelenés | Állítsd be az üveghatást és a színeket. |

## Telepítés

Csak Arch-alapú Linuxra telepíthető. Ajánlott környezet a CachyOS, KDE Plasma 6 és Wayland. Asztali módhoz futtasd az alábbi parancsokat.

```bash
git clone https://github.com/dawsonst83/Kapocs.git
cd Kapocs
bash install.sh --desktop
```

Ablakos módhoz az utolsó sor helyett ezt futtasd `bash install.sh --window --autostart`.

## Részletes útmutató

[Összetevők és telepítési profilok](docs/osszetevok.md) · [Verziótörténet 3.5](docs/versions.md#magyar)

**Csevegés, fájlküldés és fájlkezelés egy ablakban – CachyOS-re és KDE Plasmára.**

A Kapocs egy kis asztali program KDE Plasma 6-ra: egy helyen van benne az Üzenetküldés, a fájlküldés neten és wifin, egy egyszerű fájlkezelő, és egy Kezdőlap a gép állapotával.

![A Kapocs 3.4.9 asztali módja: balra a Kezdőlap, középen három kis mérő, jobbra a Google egy webkártyán](docs/kapocs-3-asztal.png)

*A 3.4.9 asztali módja teljes képernyőn, kis mérőkkel. A webkártyán a Google kezdőlapja van nyitva. A gép adatai kitaláltak.*

A Kapocs magyar, angol és német felülettel elérhető Linux-alkalmazás KDE Plasmához. Egy helyen kezelheted a fájlokat, a letöltéseket és a telefonos kapcsolatokat, a Kezdőlapon pedig weboldalakat és rendszeradatokat jeleníthetsz meg kártyákon.

### 3.5.2 – Élő tolmács

Az **Élő tolmács** magyar felirattal és felolvasással fordítja a videók beszédét. Élő hangfordításhoz kiindulásként hatmagos processzort, 16 GB memóriát és SSD-t ajánlunk. Külön videókártya nem szükséges. [Becsült gépigény és kezdő beállítások](docs/3.5.2.md#gépigény)

[Részletes, képes leírás kitalált adatokkal](docs/Kapocs-3.3.6-leiras.html) – letöltés után böngészőben nyisd meg.

A Letöltések oldalon 1 és 10 között választhatsz párhuzamos letöltési helyet. Egyszerre legfeljebb 30 kész torrent oszt vissza. A torrentkártyákon a csatlakozott és az ismert partnerek száma, valamint a le- és feltöltött mennyiség látható. A gyűrű a letöltések darabszámát mutatja négy színnel: HTTP folyamatban, HTTP kész, torrent folyamatban, torrent seed. Egy torrent egynek számít, akárhány fájl van benne.

A külső meghajtók felismeréséhez az lsblk, csatolásukhoz és leválasztásukhoz az udisksctl szükséges. A fájlkezelő helyi menüjében a Konsole a kijelölt mappában vagy az aktuális könyvtárban indul. A Shift+Delete megerősítésekor az Enter végleg töröl, az Esc megszakítja a műveletet.

A Kezdőlap rácsikonjára kattintva bármelyik kártyát áthúzhatod, a webkártyákat is. A Shift nyomva tartásával kikapcsolhatod az automatikus igazítást. Az ablakos és az asztali nézet külön menti a kártyák helyét.

## Nyelvválasztás

A megszólítás melletti HU, EN vagy DE gombbal választhatsz nyelvet. Mentsd a megnyitott weboldalakon végzett munkádat, majd erősítsd meg az újraindítást. A Kapocs megjegyzi a választást. Az angol és a német fordítás kísérleti, egyes szövegek magyarul maradhatnak.

## Letöltések folytatása

Újraindítás vagy frissítés után a Kapocs megpróbálja folytatni a futó HTTP-letöltéseket. A kézzel szüneteltetett feladatok szünetelnek. A privát linkekhez és sütikhez titkosított mentés készül, ha a KWallet és a PyNaCl elérhető. A kulcsot a KWallet őrzi. Korábban eltávolított, lejárt vagy egyszer használatos címnél az Új link gombbal vagy a helyi menü Folytatás új linkkel parancsával add meg ugyanannak a fájlnak az új közvetlen címét. A szervernek támogatnia kell a részleges letöltést. Ne töröld a .part fájlt.

## Webkártyák a 3.3.6-os verzióban

A **Kezdőlap → Szerkesztés → ＋ Weblap kártya** ablakban az alapcím `www.google.hu`, a név `google`. Az új kártya alapból a jobb fél teljes elérhető magasságát kitölti. A szélességét már létrehozáskor megadhatod.

A felső sávban a webkártyák halványbarnák, az aktív kártya karamellbarna. A külső program aktív füle türkiz. A webkártya fülén a **×** elrejti a kártyát. A **Szerkesztés → Rejtett kártyák** menüből visszahozhatod.

## Üveg, fülek és munkaterületek

A **Beállítások → Üveghatás** lapon külön állítható a gombok, a kártyák és a sávok áttetszősége. A kártyák és sávok 50%-os állása a téma eredeti fedését tartja meg. Az animációsebesség 25–200% között állítható. A saját üvegtémák ezeket az értékeket is megjegyzik.

Az aktív ablak fülét türkiz csík jelöli. Tartsd az egeret egy fülön az előnézethez. A beépített böngésző a már betöltött lapot mutatja, a külső programokhoz a KWin miniatűrnézete szükséges. Privát lapokhoz nincs kép. Osztott nézetben a jobb oldali webkártya bal szélén lévő fogantyút húzd. Az új arányt a Kapocs elengedéskor menti.

A **Ctrl+Alt+Shift+M** billentyűkkel nevet adhatsz a kártyák elrendezésének, majd később visszatöltheted. A munkaterület tartalmazza a webkártyák osztási arányait és a programablakok szélességét is. A mentés a meglévő kártyákra vonatkozik. A **Beállítások → Extrák** lapon kapcsolhatod be a munkaterületeket, ha korábban kikapcsoltad őket.

Az üveg letöltéskártyákon a zöld jelzi a folyamatban lévő letöltést, a narancs a szünetet és a várakozást, a piros a hibát. A kész és visszaosztott fájlok áttetsző kártyát és zöld pipát kapnak.

## Polc, médiaeszközök, kereső és jegyzetek

A **Kapocs polc** ideiglenes fájlgyűjtő a képernyő szélén. Húzz rá fájlokat több mappából, akár a Dolphinból is, majd másold, helyezd át, küldd el vagy csomagold be őket együtt. A polc csak megjegyzi az elemeket, az eredetik a helyükön maradnak. Gyorsbillentyű: **Ctrl+Alt+Shift+P**.

A **Médiaeszközök** a fájlkezelő jobb gombos menüjében vannak: videó tömörítése, hang kinyerése, GIF készítése, videók összefűzése, képek átméretezése és átalakítása, PDF készítése képekből, metaadatok eltávolítása. Mindig új fájl készül. A videós eszközökhöz az `ffmpeg` csomag kell.

A **Gyorskereső** (**Ctrl+Alt+Shift+K**) fájlokat, mappákat, programokat, könyvjelzőket, letöltéseket, jegyzeteket és beállításokat keres, parancsokat futtat és számol. A fájlokat csak a **Beállítások → Extrák** lapon engedélyezett helyeken keresi, tárolt lista nélkül. Az `fd` csomaggal gyorsabb, de nélküle is működik.

A **lebegő jegyzetek** áttetsző kártyák az asztalon vagy az ablakok fölött: szöveg, tennivalók, bevásárlólista. A Kapocs felső sávjába is felcsukhatók, onnan kattintásra lenyílnak. A bevásárlólista közös lehet a Wi-Fi-n összekapcsolt másik géppel is. Emlékeztető és csatolt fájl is lehet rajtuk, és QR-kóddal külön alkalmazás nélkül átvihetők a telefonra. Gyorsbillentyű: **Ctrl+Alt+Shift+N**.

Rendszerszintű gyorsbillentyűhöz ezek a parancsok használhatók: `kapocs --polc`, `kapocs --kereses`, `kapocs --jegyzet`.

## Extrák és gyorsbillentyűk

A **Beállítások → Extrák** lapon jelöld be a kívánt funkciókat, majd mentsd a beállításokat. [A 12 extra részletes útmutatója](docs/Kapocs-3.3.6-leiras.html#extrak) bemutatja a használatukat, a gyorsbillentyűket és a korlátozásokat. A letöltött HTML-fájlt böngészőben nyisd meg, majd a tartalomjegyzékben válaszd az **Extrák és gyorsbillentyűk** pontot.

A **Lebegő gombok** a műveletgombokat és az ikonokat emeli meg. A kártyák a helyükön maradnak. A fénykövető perem külön kapcsolható. Energiatakarékos módban mindkét hatás szünetel.

## Diagnosztika

A **Beállítások → Névjegy** lapon kattints a Kapocs logójára. A gyors ellenőrzés automatikusan elindul. A teljes vizsgálat a programfájlokat és a helyi adatátvitelt is ellenőrzi. Az egyperces teljesítménymérés a főfolyamatot figyeli. A jelentést szövegfájlba mentheted.

## Mit tud?

- **🏠 Kezdőlap** – időjárás 7 napra, processzor-, videókártya-, memória- és hálózati terhelés élő grafikonokkal, a meghajtók foglaltsága és hőfoka, elérhető rendszerfrissítések, átvitelek és letöltések (a folyamatban lévők is). A processzor, a videókártya, a memória, a hálózat és a meghajtók 2,5 × 2,5 cm-es kis mérőként is kitehetők, minden ablak fölé.
- **💬 Üzenetküldés** – Messenger, WhatsApp, Telegram, Google Üzenetek (SMS), Discord, Instagram, Teams, Slack: amelyiket kiválasztod, saját ikont kap, tartós bejelentkezéssel, asztali értesítésekkel és olvasatlan-számlálóval. A Viber gombja a telepített Vibert indítja.
- **🗄 FTP / NAS** – kétpaneles, FileZilla-szerű nézet: bal oldalt a gép, jobb oldalt a szerver (SFTP, FTP, FTPS – [rclone](https://rclone.org/)), vagy két meghajtó egymás mellett. Két szerver (pl. a NAS és a router) egyszerre is látszhat, és közvetlenül lehet köztük másolni. Másolás áthúzással vagy gombokkal. Gyors elérés, bélyegképes lista, előnézet, és a telefon új fotóinak mentése a NAS-ra (KDE Connect). Kijelölés szóközzel, átnevezés másolás közben, a meghajtók szabad helye a fejlécben.
- **✉ Gmail** – a leveleid a bal sávban, saját ikonnal: olvasás, írás, válasz, olvasatlan-számláló, tartós bejelentkezés.
- **Webkártyák** – a Kezdőlapra felvett webkártyán címet írhatsz be vagy kereshetsz. Van Vissza és Előre gomb, és több lapot is megnyithatsz ugyanabban a kártyában. Felül a lapfülek és a könyvjelzők, alattuk a gombok és a címsor. A webkártyáról indított HTTP- és HTTPS-letöltések a Kapocs Letöltések listájába kerülnek. Beépített hirdetésszűrő, kártyánként kikapcsolható.
- **Gyorsműveletek** – a Beállítások Kezdőlap fülén felvett mappák, alkalmazások és OpenRGB-profilok saját ikont kapnak a bal oldali sávban.
- **Fájlküldés** – a bal oldali sávból egy helyen érhető el mindkét mód. Az Internet részen kóddal indítható élő beszélgetés és fájlküldés is. Az üzenetek az első megtekintés után 5–60 percig láthatók, alapból 5 percig. Az üzeneteken látszik, mennyi idő múlva tűnnek el. A beszélgetés magától nem zárul be, és a futó fájlküldést sem szakítja meg. A küldendő fájl pendrive-ról, NAS-ról és FTP-szerverről is kiválasztható.
  - **Wi-Fi** – küldés és fogadás a közös wifin lévő telefonokkal és gépekkel, kód nélkül. Kompatibilis a [LocalSend](https://localsend.org/) appal (Android, iPhone, Windows, Mac). A saját eszközeidtől kérdés nélkül is fogadhat – a felismerés a titkosító tanúsítványuk alapján történik, így nem hamisítható.
  - **Internet** – fájl vagy mappa bárhová egy rövid kóddal, titkosítva és méretkorlát nélkül. [Magic Wormhole](https://magic-wormhole.readthedocs.io/)
- **🔔 Értesítések** – minden esemény eljut a rendszer értesítései közé; a felső sáv harangja a legutóbbiak listáját és a Ne zavarjanak módot adja.
- **🟦 Fájlkezelő** – a bal sáv Meghajtók gombja minden meghajtót egymás alatt mutat (pendrive is), a lemez modelljével, állapotával, hőmérsékletével és szabad helyével; a külön ikonjuk a Beállításokban kapcsolható be; ikon- és listanézet, küldés jobb klikkel, vágólap közösen a Dolphinnal. A másolás kis ablakban követhető, több művelet sorba áll. A külső meghajtók a kártyájukról leválaszthatók és leállíthatók.
- **📅 Naptár** – a Kezdőlapon a hónap a hetek számával és a közelgő emlékeztetők; a Google Naptár olvasható a titkos iCal-címével, saját emlékeztetők és értesítések.
- **🧹 Tisztítás** – megmutatja, mennyi hely szabadítható fel (gyorsítótár, Kuka, régi csomagverziók, árva csomagok, régi naplók), és egy kattintással takarít. A rendszerhez egyszer kér jelszót. A duplikált képeket és videókat is megkeresi, egyszerre több mappában és meghajtón, a más elejű vagy végű (újratömörítés nélkül vágott) példányokat is; a törlés lehet Kukába helyezés vagy végleges.
- **✨ Üveghatás** – állítható átlátszóság, árnyalat és színek. A teljesen átlátszó üveg pereme halványan csillog, világos témában a betűk színe a háttérképhez igazodik. A másolás, az áthelyezés és a törlés is üvegablakban látszik.
- **🌙 Sötét mód** – követi a KDE témáját, vagy állandóan világos/sötét.
- **⚡ Túrbó** – a felső sáv villám gombja játékhoz az scx_bpfland vagy az scx_lavd processzorütemezőre vált (`scx-scheds` és `scx-tools` csomag, sched-ext támogatású kernel szükséges).
- **📋 Vágólap megosztása** – egy kattintással a telefonra; a saját eszközödről érkező szöveg egyenesen a vágólapra kerül.
- **🐬 Dolphin** – jobb klikk → „Küldés Kapoccsal”.
- **📱 Telefon és tablet** – KDE Connect (akku, értesítések, csörgetés), és a Kapocs a telefon böngészőjében is: Kezdőlap, pipálható listák (bevásárlólista, tennivalók), letöltés indítása linkről, a gép fájljai (le- és feltöltés), távirányító – QR-kóddal és egyszer használatos, 10 percig érvényes PIN-nel párosítva, a házi wifin, házon kívül pedig Tailscale-lel (hogy ott mihez fér hozzá: Telefon és tablet oldal → Tailscale). Az Androidos telefon képernyője a gépen is látszik és vezérelhető ([scrcpy](https://github.com/Genymobile/scrcpy)). Az oldal alján a Xiaomi robotporszívó vezérlése található.
- **⬇ Letöltések** – a Firefox letöltései a Kapocs letöltő bővítménnyel a Kapocsba kerülnek: szünet, folytatás, és a szerver támogatásával újraindítás után is folytatható. A letöltési sebesség diagramon követhető, az állapotok szerint szűrhető statisztika pedig darabszámot és fájlméreteket mutat. A kész archívum egy gombbal kibontható, és a videóknak, archívumoknak, torrenteknek külön mappa adható.
- **🔗 Fájltárhelyek** – Rapidgator, Nitroflare, 1fichier és társai: a link a Kapocs saját kis ablakában nyílik meg, ott megoldod a captchát, és a letöltés a Kapocsban fut tovább; a hirdetéseket és a felugró ablakokat kiszűri.
- **🧲 Torrent** – magnet link és .torrent fájl a Letöltések között ([libtorrent](https://libtorrent.org/)): előbb megkérdezi, hova töltse le, több fájlnál kiválaszthatod, mi kell; seedek, peerek, le- és feltöltési sebesség, és beállítható, meddig töltsön fel.
- **▶ Videó letöltése** – a Letöltések oldal videómezőjébe a YouTube, a Vimeo, a TikTok vagy más támogatott oldal videólinkje illeszthető. A videó MP4 videóként vagy MP3 hangként töltődik le ([yt-dlp](https://github.com/yt-dlp/yt-dlp) és ffmpeg), szünettel és folytatással.
- **☁ Google Drive** – választhatóan a bal sávban és az FTP / NAS oldalon is (KDE Online fiókok vagy rclone).
- **🔄 Frissítés** – a Kapocs induláskor egyszer megnézi, van-e új verzió, és ha van, felajánlja a telepítését. Magától nem telepít semmit. A telepítés később a Kezdőlapról vagy a Beállításokból is indítható. A frissítéshez sikeres GitHub Actions-próbák kellenek. Az előző verzió visszaállítható.

## Telepítés és pótlás CachyOS-en

A Kapocs kizárólag Arch alapú Linuxra telepíthető (CachyOS, Arch, EndeavourOS, Manjaro). Ajánlott környezete a CachyOS, KDE Plasma 6 és Wayland. A letöltött csomag mappájában futtasd a bash install.sh --desktop parancsot. A telepítő először a szükséges programokat ellenőrzi, és csak ezután másolja a Kapocsot a saját mappádba.

Ha már használod a Kapocsot, telepítsd az aláírt frissítést. Az új verzió első megnyitásakor minden gép külön ellenőrzi, mi hiányzik. Az Igen választásával megnyílik a terminál. Nézd át a pacman csomaglistáját, majd hagyd jóvá a telepítést. A sudo jelszavát csak a saját gépeden add meg.

A csomaglista kiterjed a vírusvédelemre, a KDE asztali módra, a telefonkapcsolatra, a videókra, a fájlátvitelre, a mentésre és a hardverkezelésre. A már meglévő csomagokat a telepítő kihagyja. A fiókok bejelentkezése és az eszközök párosítása külön lépés.

Ha elhalasztod a pótlást, vagy nem érhető el egy csomag, nyisd meg a Beállítások → Biztonság → Összetevők ellenőrzése és pótlása menüpontot. A művelet után indítsd újra a Kapocsot, és itt ellenőrizd az eredményt.

Ha a gép csomaglistája régi vagy üres, a telepítő rákérdez, frissítheti-e az egész rendszert (`sudo pacman -Syu`), és utána újrapróbálja. Ha a vírusadatbázis letöltése nem sikerül, a Kapocs akkor is települ, csak figyelmeztet. A víruskeresés az adatbázis pótlása után működik.

## Víruskeresés és nagy videók

A fájlkezelőben kattints jobb gombbal egy fájlra vagy mappára. A Víruskeresés a Kapocsban fut. Az Ellenőrzés ClamUI-val a külön telepített ClamUI-nak adja át a kijelölést. Mindkét felület a ClamAV motorját használja.

A Kapocs a letöltött és fogadott fájlokat a Beállítások → Biztonság oldalon megadottak szerint vizsgálja. Itt érhető el a karantén mappája, az utolsó vizsgálat és az eseménynapló is. A pótlás szükség esetén letölti a vírusadatbázist, és beállítja a napi FreshClam-frissítést.

A Kapocs fájlonként 2047 MiB-ig vizsgál. Egy 10 GB-os videó ellenőrizetlen marad. A hiányos vizsgálat önmagában nem vírustalálat. A Kapocs letiltja az ilyen letöltés közvetlen megnyitását a letöltési listában.

## Asztali mód KDE Plasma Wayland alatt

A Kapocs a többi ablak mögötti asztali rétegen fut, működő bal oldali menüvel és fejlécgombokkal. A Plasma panel és az alkalmazásindító továbbra is használható. A **szabad** nézetben a KDE háttérképe látszik a Kezdőlap kártyái között. A felső fejléc és a bal oldalsáv oldalváltáskor is látható marad. Ultraszéles kijelzőn a teljes szélességű asztali módból megnyitott oldalak a bal félben jelennek meg (3440 pixelen 1720 px). A Hálózat kártya a grafikon fölött megjeleníti az aktív Wi-Fi nevét, jelerősségét és frekvenciáját, ha az `iw` elérhető és a kártya elég széles.

CachyOS-en így az asztali mód lesz a Kapocs menüindítójának alapértelmezése:

```bash
git clone https://github.com/dawsonst83/Kapocs.git
cd Kapocs
bash install.sh --desktop
```

A `--autostart` kapcsolóval a Kapocs bejelentkezéskor is indul. Az asztali illesztőhöz KDE Plasma 6 és Wayland szükséges. A telepítő a fordításhoz szükséges csomagokat is ellenőrzi.

- **Kezdőlap szerkesztése.** A jobb felső rácsikonnal bekapcsolható. A kártyákat szabadon helyezheted, a jobb és alsó szélükkel átméretezheted. Közel egymáshoz igazodnak. A Shift az adott húzásra kikapcsolja az igazítást.
- **Területváltás.** Indítás: `kapocs --desktop=szabad`. Választható még: `teljes`, `bal`, `jobb`, `alul`. Mindegyik nézethez külön elrendezést ment. A meglévő elrendezéseket átveszi. Új szabad nézetben a képen látható elrendezés adja a kiindulópontot, kisebb kijelzőn a kártyák rácsba rendeződnek.
- **Szünet / Folytatás.** A rácsikon melletti gomb megállítja vagy folytatja a Kezdőlap gyakori adatfrissítését.
- **Vissza az ablakba.** A tálcaikon menüjében lépj ki a Kapocsból, majd az alkalmazásindítón válaszd az **Indítás ablakban** műveletet, vagy futtasd a `kapocs --window` parancsot.

A telepítő a már beállított asztali elrendezést automatikusan átveszi KDE Plasma Wayland alatt. A `--window` kapcsolóval kifejezetten ablakos indítást állíthatsz be.

## Telepítés ablakos módhoz

CachyOS-en, KDE Plasma alatt

```bash
git clone https://github.com/dawsonst83/Kapocs.git
cd Kapocs
bash install.sh --window --autostart
```

Az `--autostart` kapcsolóval a Kapocs bejelentkezéskor a tálcán indul.

Ezután a menüben **Kapocs** néven találod. Az új verziókról értesítést kapsz.

Kipróbálás telepítés nélkül: `python3 inditas.py`

Eltávolítás: `bash install.sh --uninstall`

## Jó tudni

- A **wifis fájlküldéshez** a tűzfalon az 53317-es TCP/UDP portnak nyitva kell lennie (a telepítő ufw/firewalld esetén elvégzi). Ha ugyanazon a gépen a külön LocalSend program is fut, zárd be – ugyanazt a portot használják.
- Az **időjárás** az [Open-Meteo](https://open-meteo.com/) ingyenes szolgáltatásból jön; a várost a Beállítások → Kezdőlap fülön adod meg.
- A **beállítások** a bal sáv alján lévő fogaskeréknél (vagy Ctrl+,) vannak.
- Részletes magyar leírás: [Telepités.txt](Telepités.txt)

## Felépítés

A program a `kapocs/` mappában van, részenként külön fájlban (`messenger.py`, `tavoli.py`, `kozeli.py` + `localsend.py`, `fajlkezelo.py`, `kezdolap.py`, `beallitasok.py`, `ablak.py`, `main.py` …). Python és PyQt6 az alapja. Az egyes funkciókhoz külső programok is kellenek (például ffmpeg, rclone, ClamAV), a teljes lista a `kapocs/fuggosegek.py` fájlban van. CachyOS-en és Archon a telepítő mindet felteszi.

## Fejlesztés

Próbák: `pip install pytest PyQt6 PyQt6-WebEngine`, majd `python -m pytest -q tests`. Ugyanezek futnak a GitHubon minden feltöltésnél.

## Licenc

[MIT](LICENSE) – szabadon használható, módosítható és terjeszthető.
Az ikonok a [Lucide](https://lucide.dev) készletből valók (ISC licenc).

Készítette **Pezo**.

### Aláírt frissítések

A 3.0.4 telepíti a Kapocs nyilvános ellenőrzőkulcsát. Ettől a verziótól a program a GitHub-kiadáshoz csatolt `Kapocs-<verzió>.tar.gz` és `.tar.gz.sig` fájlokat használja. Az OpenSSL ellenőrzi a csomag Ed25519-aláírását, mielőtt a Kapocs kicsomagolja. A régebbi Kapocs a korábbi eljárással éri el a 3.0.4-et. Az ellenőrzőkulcs közvetlen telepítéséhez a 3.0.4-es csomagból is lehet frissíteni.

**Pezo** · [MIT](LICENSE) · [Lucide](https://lucide.dev)
