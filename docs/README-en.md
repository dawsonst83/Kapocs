<div align="center">

<img src="../kapocs.png" width="92" alt="Kapocs">

# Kapocs

**Your files, websites and phone together on the KDE desktop.**

![Kapocs 3.6.0](https://img.shields.io/badge/Kapocs-3.6.0-0969da) ![Arch Linux](https://img.shields.io/badge/Linux-Arch%20based-167ca5) ![KDE Plasma 6](https://img.shields.io/badge/KDE-Plasma%206-6554c0) [![MIT](https://img.shields.io/badge/License-MIT-21875b)](../LICENSE)

[Magyar](../README.md) · [English](README-en.md) · [Deutsch](README-de.md)

**[Download](https://github.com/dawsonst83/Kapocs/releases) · [Installation](#installation) · [Version history](versions.md#english) · [Full guide](#full-guide)**

</div>

![Kapocs 3.5.4 · Home](kapocs-3.5.4.png)

*Home screen in the 3.5.4 development build with fictional data.*

## Find on page · 3.6.0

Press Ctrl+F in a web card to search. Enter moves to the next match, Shift+Enter to the previous one. Esc closes the search bar.

## What’s new in 3.5.9

Hover over a folder icon, scroll and press Space to enlarge the preview. Use the arrow keys to browse, Enter to open and Esc to return. Each pane shows drive usage beside the path. File management settings let you toggle frame reflections, perspective transitions, silent video previews, the storage bar and shelf grouping independently.

Eco and Normal target 15 and 30 frames per second for video previews. Ultra adds no frame rate limit. Cross-drive moves check the copied items before removing the originals.

## Live interpreter · 3.5.2

Follow speech from one app with Hungarian subtitles, spoken translation or both. Play an English video in Firefox, open the interpreter from the sidebar and select Firefox as the audio source.

## Web cards and apps in separate tabs

Switch web cards and app tabs independently. The examples show Google and Firefox selected in turn.

![Web cards and apps in separate tabs](kapocs-fulek.png)

| Feature | What you can do |
| --- | --- |
| Home | Arrange web pages and system monitors on cards. |
| Files | Browse folders and mount or eject drives. |
| Phone | Read notifications or transfer files from your phone’s browser. |
| Downloads | Pause and resume downloads. |
| Appearance | Adjust glass effects and colours. |

## Installation

Requires an Arch-based Linux distribution. We recommend CachyOS with KDE Plasma 6 and Wayland. For desktop mode, run the following commands.

```bash
git clone https://github.com/dawsonst83/Kapocs.git
cd Kapocs
bash install.sh --desktop
```

For window mode, replace the last command with `bash install.sh --window --autostart`.

## Full guide

[Components and installation profiles (Hungarian)](osszetevok.md) · [Version history 3.5](versions.md#english)

<details>
<summary><strong>Usage, settings and technical documentation</strong></summary>

Kapocs is a Linux desktop app for KDE Plasma. Manage files and downloads, connect your phone, and arrange websites and system monitors on your home screen.

[Illustrated user guide](Kapocs-3.3.6-en.html) – Download the file and open it in a browser.

## Choose your language

Select HU, EN or DE next to the greeting. Save your work on open web pages before confirming the restart. Kapocs remembers your language. Dates follow the chosen language too. File type names come from the system. The screenshots are in Hungarian.

## New in 3.5.2

**Live interpreter:** open it from the sidebar, the tray menu or the search. It translates the speech of one chosen program, such as a video in Firefox, into Hungarian and gives it back as floating subtitles, a Hungarian voice or both. It understands English, German, French, Spanish and Italian. Local videos can be opened too; they are processed ahead, and existing subtitles can be used.

Everything runs on your computer. Audio is never saved, and the microphone is disabled by default. The models are not part of Kapocs: download them from **AI models…** in its window (the suggested set is about 1.6 GB). Switch it off under **Settings → General → Live interpreter**.

## New in 3.5.1

**Text from the screen:** right-click the tray icon, choose **Recognize text on the screen…** and select an area. The text is copied to the clipboard. It works offline with tesseract and reads Hungarian, English and German.

**Translate selected text:** select text on a web card, right-click it and choose **Translate selected text**. The text goes to Google Translate, only when you click. Switch it off under **Settings → General → Translation**.

## Resume downloads

After a restart or update, Kapocs tries to resume active HTTP downloads. Manually paused jobs stay paused. Private links and cookies are saved in encrypted form when KWallet and PyNaCl are available. KWallet holds the key. If a link was removed by an earlier version, has expired or was single-use, choose New link or Resume with a new link in the context menu. Enter a direct link to the same file. The server must support range requests. Keep the .part file.

## Web cards

Choose **Home → Edit → ＋ Web card**. The address and name default to `www.google.hu` and `google`. The new card fills the available height on the right and starts at half the width. You can change this percentage before adding it. Pinned cards take priority.

Web cards have light brown tabs. The active web card has a caramel background and a dark border. An active external app has a turquoise tab. Click **×** to hide a web card. Restore it from **Edit → Hidden cards**.

## Shelf, media tools, search and notes

The **Kapocs shelf** collects files temporarily at the edge of the screen. Drag files onto it from several folders, including from Dolphin, then copy, move, send or pack them together. The shelf only remembers the items; the originals stay where they are. Shortcut: **Ctrl+Alt+Shift+P**.

The **Media tools** are in the file manager's context menu: compress video, extract audio, create GIF, join videos, resize and convert images, create PDF from images, remove metadata. A new file is always created. The video tools need the `ffmpeg` package.

**Quick search** (**Ctrl+Alt+Shift+K**) finds files, folders, programs, bookmarks, downloads, notes and settings, runs commands and calculates. Files are searched only in the places allowed under **Settings → Extras**, without a stored index. It is faster with the `fd` package but works without it.

**Floating notes** are translucent cards on the desktop or above the windows: text, to-dos, shopping list. They can have a reminder and attached files, and a QR code transfers them to a phone without any extra app. Shortcut: **Ctrl+Alt+Shift+N**.

For system-wide shortcuts use these commands: `kapocs --polc`, `kapocs --kereses`, `kapocs --jegyzet`.

## Features

- **Home** shows a seven-day forecast, calendar, reminders, storage, CPU, GPU, memory and network activity. Drag cards in edit mode. Hold Shift to suspend snapping. Desktop and window layouts are saved separately. CPU, GPU, memory, network and drives can also float above every window as 2.5 × 2.5 cm mini meters.
- **Messaging** brings Messenger, WhatsApp, Telegram, Google Messages, Discord and Gmail together. Check notifications with the bell icon or turn on Do Not Disturb.
- **Files** provides a Drives page listing every drive with its model, health, temperature and free space, Dolphin integration, a dual-pane FTP/NAS view (two servers side by side as well) and optional Google Drive access, also from the FTP/NAS view. External drives use `lsblk` and `udisksctl`. Shift+Delete permanently removes files after confirmation.
- **Transfers** supports LocalSend on Wi-Fi and Magic Wormhole over the Internet. Connect phones through KDE Connect or the local web interface to share files and clipboard content. You can also pick files from USB sticks, NAS and FTP servers. Live chat messages show how long until they disappear, and a running file transfer is never cut off by the timer.
- **Downloads** accepts links from Firefox, file hosts, video sites, magnet links and torrent files. Choose 1–10 concurrent downloads. Up to 30 completed torrents can seed at once. Check transfer rates, filter statistics or extract archives.
- **Personalization** includes light and dark themes, transparent panels, quick actions and Turbo mode. Open **Settings → Extras** to enable the [12 optional features](Kapocs-3.3.6-en.html#extrak). Power saving mode suspends hover effects.

## Installation on CachyOS

Kapocs can only be installed on Arch-based Linux (CachyOS, Arch, EndeavourOS, Manjaro). Use KDE Plasma 6 with Wayland. Run these commands for desktop mode. For window mode, replace the last line with `bash install.sh --window --autostart`.

```bash
git clone https://github.com/dawsonst83/Kapocs.git
cd Kapocs
bash install.sh --desktop
```

Select the grid icon to edit the desktop. Launch with `kapocs --desktop=szabad` or exit from the tray and use `kapocs --window`. Try without installing with `python3 inditas.py`. Uninstall with `bash install.sh --uninstall`.

The installer checks dependencies. You can repeat this check under **Settings → Security**. Wi-Fi transfers use TCP/UDP port 53317. Set your weather location under Home in Settings. Weather data comes from [Open-Meteo](https://open-meteo.com/).

## Scanning and updates

Right-click files to scan with ClamAV or the separately installed ClamUI. Files over 2047 MiB are not fully scanned. Kapocs blocks opening incomplete scans directly. An incomplete scan alone does not mean an infection.

Kapocs checks signed GitHub updates with the public key shipped since 3.0.4. OpenSSL checks the Ed25519 signature before unpacking. The archive and its signature are listed under [Releases](https://github.com/dawsonst83/Kapocs/releases).

## Development and license

The application lives in `kapocs/`. Install test dependencies with `pip install pytest PyQt6 PyQt6-WebEngine PyNaCl`, then run `python -m pytest -q tests`. See the [Hungarian installation notes](../Telepités.txt).

Created by **Pezo**. [MIT license](../LICENSE). [Lucide icons](https://lucide.dev) under the ISC license.

</details>

**Pezo** · [MIT](../LICENSE) · [Lucide](https://lucide.dev)
