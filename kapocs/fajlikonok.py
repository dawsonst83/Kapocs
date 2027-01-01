"""Üvegmappák és a fájlkezelő közös, típusonként gyorsítótárazott ikonjai."""
from functools import lru_cache

from PyQt6.QtCore import Qt, QRectF, QPointF
from PyQt6.QtGui import QIcon, QPainter, QPen, QColor, QFont, QPainterPath, QLinearGradient

from .folyekony_uveg import file_icon

FOLDER_KEY = "glass/folder_color"
COLORS = (("Égkék", "#3bb9fa"), ("Türkiz", "#10c7ba"), ("Zöld", "#45bb68"),
          ("Arany", "#efa822"), ("Narancs", "#fa782a"), ("Piros", "#eb4053"),
          ("Rózsaszín", "#ec63ae"), ("Ibolya", "#926af2"), ("Kék", "#4675eb"),
          ("Ezüst", "#a9bacc"), ("Grafit", "#43566f"))
_color = COLORS[0][1]


def folder_color():
    return _color


def set_folder_color(value):
    global _color
    color = QColor(str(value))
    _color = color.name() if color.isValid() else COLORS[0][1]


_FOLDER_TINTS = {"": "#acbac9", "music": "#77bbef", "lock": "#e6b15b",
                 "code": "#60c8c0", "download": "#bd92de", "image": "#cf77ab"}
_FOLDERS = {"lakat": "lock", "lock": "lock", "zene": "music", "music": "music", "letöltések": "download", "downloads": "download",
            "képek": "image", "pictures": "image", "kód": "code", "code": "code", "src": "code"}


def folder_icon(color=None, *, name=""):
    from .common import PASTEL_STYLES, icon_style
    if icon_style() in PASTEL_STYLES:
        from . import pasztell_uveg
        symbol = _FOLDERS.get(name.casefold(), "")
        tint = color or (_FOLDER_TINTS[symbol] if _color == COLORS[0][1] else _color)
        style = "porcelain" if icon_style() == "porcelain" else "pastel"
        return pasztell_uveg.file_icon("folder", symbol, tint, style=style)
    return file_icon("folder", tint=color or _color)


# Rajz, szín, rövid felirat, fájlkiterjesztések
KINDS = (
    ("word", "#225ca9", "W", "doc docx docm dot dotx"),
    ("word", "#187cb8", "ODT", "odt ott rtf pages"),
    ("sheet", "#11784a", "X", "xls xlsx xlsm xlt xlsb"),
    ("sheet", "#198460", "ODS", "ods ots numbers"),
    ("sheet", "#227f77", "CSV", "csv tsv"),
    ("slides", "#cd5021", "P", "ppt pptx pps ppsx pptm potx"),
    ("slides", "#d27a25", "ODP", "odp otp key"),
    ("pdf", "#c4282e", "PDF", "pdf"),
    ("music", "#325987", "", "mp3 flac aac m4a m4b ogg oga opus wav wma aiff alac mid midi ape ac3 aif"),
    ("zip", "#345171", "", "zip zipx 7z rar tar gz tgz bz2 tbz2 txz xz zst lz lzma cab arj lzh"),
    ("film", "#6155b9", "VID", "mp4 mov avi webm mkv m4v mpeg mpg wmv flv ts mts m2ts ogv 3gp vob"),
    ("image", "#188569", "IMG", "png jpg jpeg gif bmp webp avif heic heif ico tiff tif raw cr2 cr3 dng nef arw jxl"),
    ("image", "#9553b4", "SVG", "svg svgz eps ai"),
    ("image", "#2468aa", "PSD", "psd psb"),
    ("image", "#bb5682", "KRA", "kra"),
    ("image", "#545775", "XCF", "xcf"),
    ("disc", "#375598", "ISO", "iso img bin cue nrg dmg vhd vdi qcow2"),
    ("package", "#974785", "DEB", "deb"),
    ("package", "#b34043", "RPM", "rpm"),
    ("package", "#408532", "APK", "apk aab"),
    ("package", "#6546b2", "APP", "appimage flatpak flatpakref snap app"),
    ("settings", "#266ac0", "EXE", "exe msi com dll"),
    ("settings", "#51677a", "CFG", "cfg conf ini toml env properties reg service"),
    ("settings", "#385777", "APP", "desktop"),
    ("globe", "#cc5729", "HTML", "html htm xhtml"),
    ("link", "#18778b", "URL", "url webloc lnk"),
    ("code", "#137874", "SH", "sh bash zsh fish bat cmd ps1"),
    ("code", "#376ba5", "PY", "py pyw pyx ipynb"),
    ("code", "#ac7616", "JS", "js jsx mjs cjs"),
    ("code", "#3263a9", "TS", "tsx cts"),
    ("code", "#7659b1", "CSS", "css scss sass less"),
    ("code", "#217764", "JSON", "json jsonl jsonc"),
    ("code", "#bd6032", "XML", "xml xsl xsd rss"),
    ("code", "#a54452", "YML", "yaml yml"),
    ("code", "#34557f", "</>", "c cpp cc h hpp cs java class php rb go rs lua swift kt dart vue sql pl r"),
    ("server", "#366f88", "DB", "db db3 sqlite sqlite3 mdb accdb"),
    ("file-text", "#344d77", "MD", "md markdown rst tex"),
    ("file-text", "#9d5622", "LOG", "log"),
    ("file-text", "#665e81", "SUB", "srt sub ass vtt ssa"),
    ("file-text", "#77512c", "EPUB", "epub mobi azw azw3 fb2 djvu"),
    ("download", "#177950", "TOR", "torrent"),
    ("download", "#336488", "…", "part crdownload tmp download"),
    ("lock", "#886337", "KEY", "pem crt cer pfx gpg asc kdbx p12"),
    ("calendar", "#b54344", "ICS", "ics ical"),
    ("mail", "#2072b3", "MAIL", "eml msg mbox"),
    ("type", "#414361", "Aa", "ttf otf woff woff2"),
    ("usb", "#555081", "3D", "stl obj blend glb gltf fbx step"),
)
TYPES = {ext: (shape, color, label) for shape, color, label, extensions in KINDS
         for ext in extensions.split()}


def document_icon(extension):
    key = TYPES.get(extension.lower())
    from .common import PASTEL_STYLES, icon_style
    if icon_style() in PASTEL_STYLES:
        from . import pasztell_uveg
        return pasztell_uveg.file_icon("document", *(key or ("file-text", "#daab72", "")), style=icon_style())
    return _paint(*key) if key else file_icon("document")


@lru_cache(maxsize=64)
def _paint(shape, color, label):
    from .common import lucide_pixmap
    from PyQt6.QtGui import QPixmap
    blank = QPixmap(1, 1)
    blank.fill(Qt.GlobalColor.transparent)
    base = file_icon("document", blank).pixmap(384, 384)
    p = QPainter(base)
    p.setRenderHint(QPainter.RenderHint.Antialiasing)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
    p.scale(3.84, 3.84)
    ink = QColor(color)
    white = QColor("#f4fcff")
    p.setPen(QPen(ink, 1.1))
    if shape == "zip":
        p.fillRect(QRectF(45, 6, 9, 54), QColor("#596e82"))
        for j in range(22):
            p.fillRect(QRectF(45+(j%2)*3.6, 7+j*2.35, 5.4, 1.6), white)
        for width, shade in ((4, "#526477"), (2.5, "#e1eff9")):
            p.setPen(QPen(QColor(shade), width))
            p.drawRoundedRect(QRectF(45, 56, 9, 17), 3, 3)
    elif shape == "music":
        p.setPen(Qt.PenStyle.NoPen)
        for off, shade in ((1, "#586f8b"), (0, "#f5fbff")):
            p.save()
            p.translate(0, off)
            p.setBrush(QColor(shade))
            for x, y in ((39, 57), (64, 51)):
                p.drawEllipse(QPointF(x-5, y), 6.7, 4.9)
                p.drawRect(QRectF(x-1.6, y-24, 3.3, 24))
            p.drawPolygon(QPointF(37.4, 33), QPointF(65.7, 27), QPointF(65.7, 34), QPointF(37.4, 40))
            p.restore()
        p.setPen(QPen(white, 1.3))
        for n in range(21):
            h = (1, 3, 2, 6, 4, 2, 5)[n % 7]
            p.drawLine(30+2*n, 72-h, 30+2*n, 72+h)
    elif shape == "pdf":
        path = QPainterPath(QPointF(32, 63))
        path.cubicTo(64, 18, 42, 18, 51, 40)
        path.cubicTo(70, 65, 81, 45, 54, 51)
        path.cubicTo(39, 54, 23, 60, 32, 63)
        p.setPen(QPen(ink, 2))
        p.drawPath(path)
    elif shape == "sheet":
        p.setBrush(QColor("#defff2"))
        p.drawRoundedRect(QRectF(30, 30, 40, 35), 2, 2)
        p.fillRect(QRectF(30, 30, 40, 7), ink)
        for y in range(37, 65, 7):
            p.drawLine(30, y, 70, y)
        for x in (43, 56):
            p.drawLine(x, 30, x, 65)
    elif shape == "word":
        p.setPen(QPen(QColor("#526d8a"), 1.4))
        for i in range(7):
            p.drawLine(30, 32+5*i, 56 if i in (0, 3, 6) else 69, 32+5*i)
        p.fillRect(QRectF(29, 30, 13, 12), ink)
        p.setFont(QFont("Sans Serif", 6, QFont.Weight.Bold))
        p.setPen(white)
        p.drawText(QRectF(29, 30, 13, 12), Qt.AlignmentFlag.AlignCenter, "W" if label == "W" else "T")
    elif shape in ("type", "code"):
        font = QFont("Sans Serif")
        font.setPixelSize(18)
        font.setBold(True)
        p.setFont(font)
        p.drawText(QRectF(20, 29, 60, 32), Qt.AlignmentFlag.AlignCenter, "Aa" if shape == "type" else "</>")
    elif shape == "slides":
        p.setBrush(QColor("#fff0de"))
        p.drawRoundedRect(QRectF(30, 30, 40, 30), 2, 2)
        p.setBrush(ink)
        p.drawPie(QRectF(38, 34, 22, 22), 90*16, 275*16)
    else:
        mark = lucide_pixmap(shape, 132, color, 1.8, raw=True)
        if mark:
            p.drawPixmap(33, 28, 34, 34, mark)
    if label:
        width = max(20, 7*len(label)+8)
        r = QRectF(86-width, 64, width, 16)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(10, 30, 44, 80))
        p.drawRoundedRect(r.translated(0, 1.4), 3, 3)
        brush = QLinearGradient(r.topLeft(), r.bottomLeft())
        brush.setColorAt(0, ink.lighter(145))
        brush.setColorAt(.42, ink)
        brush.setColorAt(1, ink.darker(125))
        p.setBrush(brush)
        p.setPen(QPen(QColor("#c1ffffff"), .5))
        p.drawRoundedRect(r, 3, 3)
        font = QFont("Sans Serif")
        font.setPixelSize(12 if len(label) < 3 else 10)
        font.setBold(True)
        p.setFont(font)
        p.setPen(white)
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, label)
    p.end()
    return QIcon(base)
