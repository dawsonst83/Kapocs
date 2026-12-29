"""
Kapocs – csevegés, fájlküldés és fájlkezelés egy ablakban, CachyOS-re és KDE Plasmára.
Created by Pezo

Amire szükség van: CachyOS, KDE Plasma 6, Wayland munkamenet. Csak Arch alapú Linuxra telepíthető (CachyOS, Arch, EndeavourOS, Manjaro).

Csak hivatalos Arch/CachyOS csomagokat használ:
    sudo pacman -S --needed python-pyqt6 python-pyqt6-webengine magic-wormhole openssl

A bal oldali sáv:
  🏠 Kezdőlap        – idő, gépterhelés, tárolók, frissítések      → kezdolap.py
                       (+ kezdolap_elemek.py: stílus, kártyák, grafikonok;
                          kezdolap_naptar.py: havi nézet, emlékeztetők;
                          naptar.py: a Google Naptár olvasása, naptar_iras.py: írása;
                          kezdolap_lemezek.py: meghajtókártyák;
                          rendszer.py, idojaras.py, lemezallapot.py: NVMe-egészség)
  💬 Messenger       – a Facebook Messenger saját ablakban, tartós bejelentkezéssel,
                       értesítésekkel, olvasatlan-számlálóval      → messenger.py
  🌍 Fájlküldés neten   – Magic Wormhole: fájl/mappa bárhová, kóddal  → tavoli.py
  📡 Fájlküldés wifin – LocalSend-kompatibilis küldés/fogadás a közös wifin
                                                    → kozeli.py (+ localsend.py)
  🟦 Meghajtók       – betűs ikonok (S, K…), fájlkezelő              → fajlkezelo.py
                       (+ meghajtok.py: felismerés, Google Drive;
                          archivum.py: tömörítés, kibontás)
  ⬇  Letöltések      – Firefox-bővítmény, szünet/folytatás, SHA256  → letoltes.py
                       (+ firefox_host.py, firefox/: a bővítmény)
  ⚙  Beállítások     – fülekkel                                     → beallitasok.py

A többi fájl:
  common.py   – importok, konstansok (APP_VERSION is), segédfüggvények, ikonok
  elemek.py   – közös felületi elemek (kártyák, oldalsáv-gomb, megerősítés)
  ablak.py    – a főablak és a bal oldali sáv
  main.py     – a vezérlő (tálca, értesítések) és az indítás

A modulok sorrendben épülnek egymásra (common → elemek → messenger → localsend →
tavoli → kozeli → meghajtok/archivum → fajlkezelo → beallitasok → letoltes →
kezdolap_* → kezdolap → ablak → main): mindegyik csak a nála korábbiakat használja.

Indítás a háttérben (pl. automatikus indításhoz):  kapocs --hidden
"""
