"""
Kapocs – csevegés, fájlküldés és fájlkezelés egy ablakban, Linuxra.
Created by Pezo & Claude

Csak hivatalos Arch/CachyOS csomagokat használ:
    sudo pacman -S --needed python-pyqt6 python-pyqt6-webengine magic-wormhole openssl

A bal oldali sáv:
  🏠 Kezdőlap        – idő, gépterhelés, tárolók, frissítések      → kezdolap.py
                       (+ rendszer.py, idojaras.py)
  💬 Messenger       – a Facebook Messenger saját ablakban, tartós bejelentkezéssel,
                       értesítésekkel, olvasatlan-számlálóval      → messenger.py
  🌍 Távoli küldés   – Magic Wormhole: fájl/mappa bárhová, kóddal  → tavoli.py
  📡 Közeli eszközök – LocalSend-kompatibilis küldés/fogadás a közös wifin
                                                    → kozeli.py (+ localsend.py)
  🟦 Meghajtók       – betűs ikonok (S, K…), fájlkezelő              → fajlkezelo.py
  ⚙  Beállítások     – fülekkel                                     → beallitasok.py

A többi fájl:
  common.py   – importok, konstansok (APP_VERSION is), segédfüggvények, ikonok
  elemek.py   – közös felületi elemek (kártyák, oldalsáv-gomb, megerősítés)
  ablak.py    – a főablak és a bal oldali sáv
  main.py     – a vezérlő (tálca, értesítések) és az indítás

A modulok sorrendben épülnek egymásra (common → elemek → messenger → localsend →
tavoli → kozeli → fajlkezelo → beallitasok → ablak → main): mindegyik csak a
nála korábbiakat használja.

Indítás a háttérben (pl. automatikus indításhoz):  kapocs --hidden
"""
