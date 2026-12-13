# Kapocs 3.1.4

## Helyi frissítés

Várd meg a letöltések befejezését, majd a tálcaikon menüjében lépj ki a Kapocsból. A csomag, a .sig fájl és a telepítő legyen egy mappában. Ebben a mappában futtasd a `bash Kapocs-3.1.4-frissites.sh` parancsot. A `--check` kapcsolóval csak az aláírást ellenőrzi. Az előző telepített verzió lesz a visszaállítási példány, a korábbi tartalékot lecseréli.

## Kaspersky Premium

1. A [My Kaspersky](https://my.kaspersky.com/) VPN lapján keresd az otthoni hálózat védelmét. Ha az előfizetésed engedi, hozz létre WireGuard-konfigurációt. Válassz helyszínt, majd kulcsgenerálást és CONF-letöltést.
2. A fájl privát kulcsot tartalmaz. Tartsd saját, csak számodra olvasható mappában, a projekt és a megosztások mappáján kívül. Ne küldd el senkinek.
3. Kapocs → Beállítások → VPN → Fájl kiválasztása → Ellenőrzés → Mentés. Az ellenőrzés a formátumot vizsgálja. A Kapocs csak az útvonalat jegyzi meg, ezt a beállítások exportja kihagyja.
4. A webkártyán kattints a VPN gombra, majd add meg a külön ablakban megnyitandó címet. Ha egy címet kizárólag VPN-en keresztül szeretnél felkeresni, közvetlenül itt írd be. A normál kártyán korábban betöltött oldal közvetlen kapcsolata megmarad.

A [Kaspersky tájékoztatója](https://support.kaspersky.com/my-kaspersky/227551) szerint a fájlt 24 órán belül használatba kell venni, és 24 óra inaktivitás után lejár. Ilyenkor készíts újat és válaszd ki újra.

A VPN-ablak külön hálózati névtérben fut. A normál lapok, a csevegők, a letöltéskezelő és a gép többi programja az eredeti kapcsolatot használja. A VPN-kiszolgáló nevének első feloldása a gépen történik. Az elkülönített ablaknak nincs közvetlen internetes útvonala. A profil egy IPv4-es címet, DNS-t és teljes IPv4-es útvonalat igényel. Egyszerre egy VPN-ablak nyitható, több lappal.

Az elkülönített ablak letöltéseihez válassz mentési helyet. Hagyd nyitva az ablakot, amíg befejeződnek. A normál letöltéskezelő ezeket nem folytatja. A külön ablak sütijei ideiglenesek, a kézzel mentett könyvjelzők közösek.

## Könyvjelzők

A címsor melletti csillag vagy a Ctrl+D megnyitja a mentést, illetve a meglévő könyvjelző szerkesztését. Új mappához írj nevet a mappamezőbe, például Munka/Hírek. A hárompontos menü Könyvjelzők almenüjében a Ctrl+kattintás új lapot nyit. A Ctrl+Shift+O billentyűkkel kereshetsz, szerkeszthetsz vagy törölhetsz. A gyorsbillentyűkhöz kattints előbb a webkártyára. A könyvjelzőket a Kapocs tárolja, nincs Firefox-fiókszinkron.

## Összetevők

Linux x86_64, bubblewrap és engedélyezett felhasználói névterek szükségesek. A csomagban szerepel az Arch Linux extra/wireproxy 1.1.3-1 program és ISC-licence. Ha a rendszerben elérhető a wireproxy parancs, a Kapocs azt használja. Az eredeti Arch-csomag SHA-256 értéke a97c6a13217b936d503f97c8a0dc1f54dbfe2ff250919096bc627e726a7a30d7.
