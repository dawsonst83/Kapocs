"""Homokvihar. A három animált maszk a kártyák láthatóságát, a port és a fényt adja."""
from pathlib import Path
import random
import struct
import zlib

from PyQt6.QtCore import QPoint, Qt
from PyQt6.QtGui import QImage, QPainter, QPixmap, qRgba

LENGTH = 7200
W, H = 365, 300
MASK = [qRgba(0, 0, 0, min(255, i*4)) for i in range(65)]
DUST = [qRgba(140, 80, 31, min(255, i*4)) for i in range(65)]
LIGHT = [qRgba(255, 207, 131, min(255, i*4)) for i in range(65)]
GRAINS = [qRgba(255, 232, 175, min(255, i*10)) for i in range(65)]


def plane(data, palette):
    image = QImage(data, W, H, W, QImage.Format.Format_Indexed8)
    image.setColorTable(palette)
    return image.convertToFormat(QImage.Format.Format_ARGB32_Premultiplied)


class Storm:
    def __init__(self):
        self.frames = []
        try:
            with Path(__file__).with_suffix(".dat").open("rb") as stream:
                for _ in range(216):
                    size, = struct.unpack("<I", stream.read(4))
                    self.frames.append(stream.read(size))
        except (OSError, struct.error):
            self.frames.clear()
        rng = random.Random(721)
        tile = QImage(512, 512, QImage.Format.Format_ARGB32_Premultiplied)
        tile.fill(0)
        for _ in range(23500):
            x, y = rng.randrange(511), rng.randrange(512)
            a = rng.randrange(45, 245)
            tile.setPixel(x, y, qRgba(a, a*9//10, a*2//3, a))
            if a > 215:
                tile.setPixel(x+1, y, qRgba(100, 89, 61, 100))
        self.tile = QPixmap.fromImage(tile)

    def haze(self, painter, t):
        """A Homokfúvás saját szemcséi fölött csak a porfelhők látszanak."""
        if not self.frames or not 0 < t < 1:
            return
        # A két szomszédos kép keverése kis méretben történik, csak egyszer nagyítunk.
        position = t * (len(self.frames) - 1)
        index = int(position)
        fraction = position - index
        cache = getattr(self, "_haze_cache", {})
        pair = {}
        for i in (index, index + 1):
            if i in cache:
                pair[i] = cache[i]
                continue
            try:
                raw = zlib.decompress(self.frames[i])
                n = W * H
                if len(raw) != 3*n:
                    raise ValueError
            except (zlib.error, ValueError):
                self.frames.clear()
                return
            image = plane(raw[n:2*n], DUST)
            layer = QPainter(image)
            layer.setOpacity(.52)
            layer.drawImage(0, 0, plane(raw[2*n:], LIGHT))
            layer.end()
            pair[i] = image
        self._haze_cache = pair
        mixed = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
        mixed.fill(0)
        layer = QPainter(mixed)
        layer.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
        for i, weight in ((index, 1-fraction), (index+1, fraction)):
            layer.setOpacity(weight)
            layer.drawImage(0, 0, pair[i])
        layer.end()
        painter.save()
        painter.setOpacity(.52)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.drawImage(painter.device().rect(), mixed)
        painter.restore()

    def paint(self, painter, parts, t):
        device = painter.device()
        rect = device.rect()
        if t >= 1 or not self.frames:
            for area, picture in parts:
                painter.drawPixmap(area.topLeft(), picture)
            return
        try:
            data = zlib.decompress(self.frames[max(0, int(t*216))])
            if len(data) != 3*W*H:
                raise ValueError
        except (zlib.error, ValueError):
            self.frames.clear()
            return self.paint(painter, parts, 1)
        n = W*H
        density = data[n:2*n]
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        # Csak a kártyákat maszkoljuk, a háttér a helyén marad.
        if t < .76:
            canvas = QPixmap(device.size()*device.devicePixelRatioF())
            canvas.setDevicePixelRatio(device.devicePixelRatioF())
            canvas.fill(Qt.GlobalColor.transparent)
            layer = QPainter(canvas)
            for area, picture in parts:
                layer.drawPixmap(area.topLeft(), picture)
            layer.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
            layer.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
            layer.drawImage(rect, plane(data[:n], MASK))
            layer.end()
            painter.drawPixmap(0, 0, canvas)
        else:
            for area, picture in parts:
                painter.drawPixmap(area.topLeft(), picture)
        painter.drawImage(rect, plane(density, DUST))
        painter.drawImage(rect, plane(data[2*n:], LIGHT))
        # A két szemcseréteg a porral együtt ritkul, eltérő sebességgel sodródik.
        grains = QPixmap(device.size())
        grains.fill(Qt.GlobalColor.transparent)
        layer = QPainter(grains)
        for speed, rise in ((2.65, 110), (1.55, -78)):
            layer.drawTiledPixmap(rect, self.tile, QPoint(round(-t*rect.width()*speed), round(t*rise)))
            layer.setOpacity(.55)
        layer.setOpacity(1)
        layer.setCompositionMode(QPainter.CompositionMode.CompositionMode_DestinationIn)
        layer.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        layer.drawImage(rect, plane(density, GRAINS))
        layer.end()
        painter.drawPixmap(0, 0, grains)
        painter.restore()
