# Kapocs 3.5.2

[Magyar](../README.md) · [English](README-en.md) · [Deutsch](README-de.md)

Kapocs ist eine Linux-Anwendung für KDE Plasma. Verwalte Dateien und Downloads, verbinde dein Smartphone und ordne Webseiten und Systemanzeigen auf der Startseite an.

[Bebildertes Handbuch](Kapocs-3.3.6-de.html) – Lade die Datei herunter und öffne sie im Browser.

## Sprache auswählen

Wähle neben der Begrüßung HU, EN oder DE. Speichere deine Arbeit auf offenen Webseiten, bevor du den Neustart bestätigst. Kapocs merkt sich die Sprache. Auch Datumsangaben folgen der gewählten Sprache. Die Namen der Dateitypen kommen vom System. Die Bildschirmfotos sind auf Ungarisch.

## Vorschau auf die Änderungen in 3.5.4 und 3.5.3

**3.5.4 – Schmale linke Leiste.** Wenn du den Mauszeiger über ein Symbol bewegst, erscheint dessen Name. Die Namen direkt darüber und darunter erscheinen halbtransparent. So bleibt die Leiste schmal. Die Namen sind auch über geöffneten Fenstern lesbar. Bei Laufwerken erscheint nur der Name ohne Pfad.

Wenn du alle Namen gleichzeitig sehen möchtest, kannst du unter **Einstellungen → Allgemein → Fenster → Namen in der linken Leiste** die ausfahrbare Leiste wieder aktivieren. Wenn du die Namen zuvor ausgeblendet hast, bleiben sie ausgeblendet.

**3.5.3 – Zwei Korrekturen bei der Fensteranzeige.** Programme, die du über die Schnellaktionen in der linken Leiste startest, öffnen sich auch nach einem Neustart von Kapocs rechts in einem eigenen Tab. Die ausführliche Anleitung zum Live-Dolmetscher erscheint in einem einzigen Glasrahmen ohne zusätzliche Titelleiste des Systems.

## Neu in 3.5.2

**Live-Dolmetscher:** Er öffnet sich über die Seitenleiste, das Menü im Infobereich oder die Suche. Er übersetzt die Sprache eines gewählten Programms, etwa eines Videos in Firefox, ins Ungarische und gibt sie als schwebende Untertitel, als ungarische Stimme oder beides wieder. Er versteht Englisch, Deutsch, Französisch, Spanisch und Italienisch. Auch lokale Videos lassen sich öffnen; sie werden vorab verarbeitet, vorhandene Untertitel sind nutzbar.

Alles läuft auf dem eigenen Rechner. Der Ton wird nie gespeichert, das Mikrofon ist standardmäßig deaktiviert. Die Modelle gehören nicht zu Kapocs: Lade sie in seinem Fenster unter **KI-Modelle…** herunter (die empfohlene Auswahl hat etwa 1,6 GB). Abschalten: **Einstellungen → Allgemein → Live-Dolmetscher**.

## Neu in 3.5.1

**Text vom Bildschirm:** Klicke mit der rechten Maustaste auf das Symbol im Infobereich, wähle **Text vom Bildschirm erkennen…** und markiere einen Bereich. Der Text landet in der Zwischenablage. Das funktioniert mit tesseract ohne Internet und liest Ungarisch, Englisch und Deutsch.

**Markierten Text übersetzen:** Markiere Text auf einer Webkarte, klicke mit der rechten Maustaste und wähle **Markierten Text übersetzen**. Der Text geht nur beim Klicken an Google Übersetzer. Abschalten: **Einstellungen → Allgemein → Übersetzung**.

## Downloads fortsetzen

Nach einem Neustart oder Update versucht Kapocs, laufende HTTP-Downloads fortzusetzen. Manuell pausierte Downloads bleiben angehalten. Wenn KWallet und PyNaCl verfügbar sind, speichert Kapocs private Links und Cookies verschlüsselt. Der Schlüssel liegt in KWallet. Bei entfernten, abgelaufenen oder einmalig gültigen Links wählst du Neuer Link oder im Kontextmenü Mit neuem Link fortsetzen. Gib einen direkten Link zu derselben Datei ein. Der Server muss Teilabrufe unterstützen. Behalte die .part-Datei.

## Webkarten

Öffne **Startseite → Bearbeiten → ＋ Webkarte**. Adresse und Name sind mit `www.google.hu` und `google` vorbelegt. Die neue Karte nutzt rechts die verfügbare Höhe und zunächst die halbe Breite. Den Prozentsatz kannst du beim Erstellen ändern. Angeheftete Karten haben Vorrang.

Webkarten haben hellbraune Tabs. Der aktive Tab ist karamellbraun und dunkel umrandet. Aktive externe Programme sind türkis markiert. Mit **×** blendest du eine Webkarte aus. Unter **Bearbeiten → Ausgeblendete Karten** kannst du sie wieder einblenden.

![Oben ist Google aktiv, unten Firefox](kapocs-fulek.png)

## Ablage, Medienwerkzeuge, Suche und Notizen

Die **Kapocs-Ablage** sammelt Dateien vorübergehend am Bildschirmrand. Ziehe Dateien aus mehreren Ordnern darauf, auch aus Dolphin, und kopiere, verschiebe, sende oder packe sie dann gemeinsam. Die Ablage merkt sich nur die Elemente; die Originale bleiben an ihrem Ort. Tastenkürzel: **Ctrl+Alt+Shift+P**.

Die **Medienwerkzeuge** stehen im Kontextmenü des Dateimanagers: Video komprimieren, Ton extrahieren, GIF erstellen, Videos zusammenfügen, Bilder verkleinern und umwandeln, PDF aus Bildern erstellen, Metadaten entfernen. Es entsteht immer eine neue Datei. Die Videowerkzeuge benötigen das Paket `ffmpeg`.

Die **Schnellsuche** (**Ctrl+Alt+Shift+K**) findet Dateien, Ordner, Programme, Lesezeichen, Downloads, Notizen und Einstellungen, führt Befehle aus und rechnet. Dateien werden nur an den unter **Einstellungen → Extras** erlaubten Orten gesucht, ohne gespeicherten Index. Mit dem Paket `fd` ist sie schneller, funktioniert aber auch ohne.

**Schwebende Notizen** sind durchscheinende Karten auf dem Desktop oder über den Fenstern: Text, Aufgaben, Einkaufsliste. Sie können eine Erinnerung und angehängte Dateien haben und lassen sich per QR-Code ohne zusätzliche App aufs Telefon übertragen. Tastenkürzel: **Ctrl+Alt+Shift+N**.

Für systemweite Tastenkürzel gibt es diese Befehle: `kapocs --polc`, `kapocs --kereses`, `kapocs --jegyzet`.

## Funktionen

- **Startseite** mit Wettervorhersage für sieben Tage, Kalender, Erinnerungen, Speicherplatz, CPU, GPU, Arbeitsspeicher und Netzwerk. Verschiebe Karten im Bearbeitungsmodus. Mit der Umschalttaste setzt du das Einrasten aus. Desktop und Fenster haben getrennte Layouts. CPU, GPU, Arbeitsspeicher, Netzwerk und Laufwerke gibt es auch als Mini-Anzeigen (2,5 × 2,5 cm), die über allen Fenstern bleiben.
- **Nachrichten** bündelt Messenger, WhatsApp, Telegram, Google Messages, Discord und Gmail. Über die Glocke liest du Benachrichtigungen oder aktivierst „Nicht stören“.
- **Dateien** bietet eine Seite mit allen Laufwerken samt Modell, Zustand, Temperatur und freiem Platz, Dolphin-Integration, zwei Ansichten für FTP/NAS (auch zwei Server nebeneinander) und optional Google Drive, auch in der FTP/NAS-Ansicht. Externe Laufwerke benötigen `lsblk` und `udisksctl`. Umschalt+Entf löscht Dateien nach Bestätigung endgültig.
- **Übertragungen** nutzt LocalSend im WLAN und Magic Wormhole über das Internet. Über KDE Connect oder die lokale Weboberfläche kannst du Dateien und die Zwischenablage mit dem Smartphone teilen. Dateien lassen sich auch von USB-Sticks, NAS- und FTP-Servern auswählen. Nachrichten im Live-Chat zeigen, wann sie verschwinden; eine laufende Dateiübertragung wird davon nie unterbrochen.
- **Downloads** übernimmt Links aus Firefox, von Dateihostern und Videoportalen sowie Magnetlinks und Torrent-Dateien. Du kannst 1–10 Downloads parallel ausführen und bis zu 30 fertige Torrents gleichzeitig verteilen. Überprüfe die Geschwindigkeit, filtere Statistiken oder entpacke Archive.
- **Anpassung** umfasst helle und dunkle Designs, transparente Flächen, Schnellaktionen und den Turbo-Modus. Unter **Einstellungen → Extras** stehen [zwölf Zusatzfunktionen](Kapocs-3.3.6-de.html#extrak) zur Auswahl. Der Energiesparmodus pausiert die Mauseffekte.

## Installation unter CachyOS

Kapocs lässt sich nur auf Arch-basiertem Linux installieren (CachyOS, Arch, EndeavourOS, Manjaro). Verwende KDE Plasma 6 mit Wayland. Diese Befehle installieren den Desktop-Modus. Für den Fenstermodus ersetze die letzte Zeile durch `bash install.sh --autostart`.

```bash
git clone https://github.com/dawsonst83/Kapocs.git
cd Kapocs
bash install.sh --desktop
```

Klicke zum Bearbeiten auf das Rastersymbol. Starte mit `kapocs --desktop=szabad` oder beende Kapocs im Systembereich und verwende `kapocs --window`. Ohne Installation testen mit `python3 inditas.py`. Deinstallieren mit `bash install.sh --uninstall`.

Das Installationsprogramm prüft die benötigten Pakete. Unter **Einstellungen → Sicherheit** kannst du die Prüfung wiederholen. WLAN-Übertragungen nutzen TCP/UDP-Port 53317. Den Wetterort legst du in den Einstellungen unter Startseite fest. Die Wetterdaten kommen von [Open-Meteo](https://open-meteo.com/).

## Virensuche und Updates

Über das Kontextmenü prüfst du Dateien mit ClamAV oder dem separat installierten ClamUI. Dateien über 2047 MiB werden nicht vollständig geprüft. Kapocs blockiert das direkte Öffnen bei unvollständiger Prüfung. Das allein bedeutet keinen Virenfund.

Kapocs prüft signierte GitHub-Updates mit dem seit 3.0.4 enthaltenen öffentlichen Schlüssel. OpenSSL prüft die Ed25519-Signatur vor dem Entpacken. Archiv und Signatur findest du unter [Releases](https://github.com/dawsonst83/Kapocs/releases).

## Entwicklung und Lizenz

Die Anwendung liegt in `kapocs/`. Installiere die Testpakete mit `pip install pytest PyQt6 PyQt6-WebEngine PyNaCl` und führe `python -m pytest -q tests` aus. Siehe auch die [ungarische Installationsanleitung](../Telepités.txt).

Entwickelt von **Pezo**. [MIT-Lizenz](../LICENSE). [Lucide-Symbole](https://lucide.dev) unter der ISC-Lizenz.
