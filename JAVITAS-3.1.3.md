# Kapocs 3.1.3 – helyi javítócsomag

A kiinduló verzió a 3.1.1. A csomag tartalmazza a teljes programot, a teszteket és a memóriamérőt. Kiadói aláírás nélkül az automatikus frissítő nem fogadja el.

## Kipróbálás

Lépj ki a futó Kapocsból a tálcaikon menüjében. A kicsomagolt mappában futtasd a `python3 inditas.py --desktop=szabad` parancsot. A normál ablakhoz a `python3 inditas.py --window` parancs használható. A próba a meglévő felhasználói beállításokat használja. A `bash install.sh --desktop` a telepített programot is lecseréli.

## Használat

- A webkártyán a címre kattintva rögtön gépelhetsz. Az Esc visszaállítja a címet. A már beírt szövegben kattintással mozgathatod a kurzort.
- A FileJoker oldalát a webkártyán nyisd meg. A webhely saját várakozási és ellenőrzési lépései megmaradnak. A letöltés a Letöltések oldalon követhető.
- A Fájlküldés Internet részén indíts beszélgetést. Aktív kapcsolatnál a kiválasztott vagy a küldőmezőre húzott fájl csatolmányként jelenik meg. A Küldés indítja el az átvitelt. Mappáknál és élő kapcsolat nélkül a külön kódos küldés marad.
- A Kezdőlapon a szerkesztés bekapcsolása után válaszd a Rejtett kártyák → Visszahozás → Üzenetek lehetőséget. Ugyanazt a beszélgetést látod mindkét helyen.
- A fogaskerék vagy a Ctrl+, a főablakon belül nyitja meg a beállításokat.

## Memóriamérés

A Kapocs futása közben a kicsomagolt mappából indítsd a `python3 memoria_meres.py | tee kapocs-memoria.txt` parancsot. Öt percig tíz másodpercenként mér. Az első percben hagyd a Kezdőlapot nyitva, utána nyisd meg a problémás lapot, majd zárd be a lapot, és figyeld a változást. A mérés csak a helyi gépen fut.

Az RSS összeadásakor a közösen használt lapok többször szerepelhetnek. A PSS arányosan osztja el őket. A kötőjel hiányzó adat. A tartósan növekvő PSS-t folyamatonként érdemes összehasonlítani. A rövid teszt önmagában nem zárja ki a hosszabb használat során fellépő hibát.
