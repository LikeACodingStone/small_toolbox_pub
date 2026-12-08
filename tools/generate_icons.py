"""Rebuild crisp 4x button artwork with Qt (no extra dependency: PyQt5 is already required).

Run:  QT_QPA_PLATFORM=offscreen python tools/generate_icons.py
Palette and icon shapes match the Android RingPlayer design (branch Audio05_Android_Player).
"""
import sys
from pathlib import Path

from PyQt5.QtCore import QByteArray, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QFontDatabase, QGuiApplication, QImage, QPainter, QPainterPath, QPen
from PyQt5.QtSvg import QSvgRenderer

ROOT = Path(__file__).resolve().parents[1]
ICONS = ROOT / 'Icons'
SCALE = 4
FONT = 'DejaVu Sans'

INK, BLUE, RED, TEAL, AMBER, WHITE = '#182D42', '#007FAD', '#C63D47', '#0F8C7E', '#B7791F', '#FFFFFF'
GENRES = [('other', '#546474', '#ECEFF3'), ('rockPOP', '#D63A73', '#FCE6EE'), ('blues', '#2563C9', '#E2EBFB'),
          ('country', '#A86A12', '#FAEFD9'), ('chinese', '#C8411E', '#FBE6DF'), ('punk', '#7B3FE4', '#EEE6FC'),
          ('hardrock', '#A3202B', '#F8E1E3'), ('jPop', '#0F8C7E', '#DDF3EF'), ('solo', '#4F46B8', '#E7E6F8'),
          ('metal', '#2F3B48', '#DDE2E8')]
# 24x24 stroked paths, identical to design/icons.py on the Android branch.
PATHS = {
    'eye': ['M2,12 C5,6.5 19,6.5 22,12 C19,17.5 5,17.5 2,12 Z', 'M9,12 a3,3 0 1,0 6,0 a3,3 0 1,0 -6,0'],
    'eye_off': ['M2,12 C5,6.5 19,6.5 22,12 C19,17.5 5,17.5 2,12 Z', 'M9,12 a3,3 0 1,0 6,0 a3,3 0 1,0 -6,0', 'M4,4 L20,20'],
    'repeat': ['M17,2 L21,6 L17,10', 'M3,11 V9 a3,3 0 0,1 3,-3 H21', 'M7,22 L3,18 L7,14', 'M21,13 V15 a3,3 0 0,1 -3,3 H3'],
    'shuffle': ['M16,3 H21 V8', 'M4,20 L21,3', 'M21,16 V21 H16', 'M15,15 L21,21', 'M4,4 L9,9'],
    'person': ['M9,7 a3,3 0 1,0 6,0 a3,3 0 1,0 -6,0', 'M5,21 a7,7 0 0,1 14,0'],
    'people': ['M5,7 a3,3 0 1,0 6,0 a3,3 0 1,0 -6,0', 'M1,21 a7,7 0 0,1 14,0', 'M16,4 a3,3 0 0,1 0,6', 'M18,14 a6,6 0 0,1 5,7'],
    'chevron_down': ['M6,9 L12,15 L18,9'],
    'folder': ['M3,7 a2,2 0 0,1 2,-2 H9 L11,7 H19 a2,2 0 0,1 2,2 V17 a2,2 0 0,1 -2,2 H5 a2,2 0 0,1 -2,-2 Z'],
}


def canvas(width, height, fill, radius=6, circle=False):
    image = QImage(width * SCALE, height * SCALE, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.TextAntialiasing)
    p.scale(SCALE, SCALE)
    box = QRectF(0.75, 0.75, width - 1.5, height - 1.5)
    p.setPen(QPen(QColor(0, 0, 0, 40), 0.75))
    p.setBrush(QColor(fill))
    if circle:
        p.drawEllipse(box)
    else:
        p.drawRoundedRect(box, radius, radius)
    return image, p


def text(p, width, height, label, color, size, weight=QFont.DemiBold, spacing=102):
    """Centred label; drawn in device pixels so fractional sizes stay exact."""
    p.save()
    p.resetTransform()
    font = QFont(FONT)
    font.setPixelSize(round(size * SCALE))
    font.setWeight(weight)
    font.setLetterSpacing(QFont.PercentageSpacing, spacing)
    p.setFont(font)
    p.setPen(QColor(color))
    p.drawText(QRectF(0, 0, width * SCALE, height * SCALE), Qt.AlignCenter, label)
    p.restore()


def icon(p, name, cx, cy, color, size=18):
    paths = ''.join(f'<path d="{d}"/>' for d in PATHS[name])
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{paths}</svg>')
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(cx - size / 2, cy - size / 2, size, size))


def triangle(p, x, y, w, h, color, left=False):
    path = QPainterPath()
    if left:
        path.moveTo(x + w, y); path.lineTo(x, y + h / 2); path.lineTo(x + w, y + h)
    else:
        path.moveTo(x, y); path.lineTo(x + w, y + h / 2); path.lineTo(x, y + h)
    path.closeSubpath()
    p.fillPath(path, QColor(color))


def save(image, p, name):
    p.end()
    image.save(str(ICONS / (name + '.png')))


def text_button(name, label, width, fill, color, size=12, height=29, weight=QFont.DemiBold, spacing=104):
    image, p = canvas(width, height, fill)
    text(p, width, height, label, color, size, weight, spacing)
    save(image, p, name)


def icon_button(name, glyph, width, fill, color, height=29, size=19):
    image, p = canvas(width, height, fill)
    icon(p, glyph, width / 2, height / 2, color, size)
    save(image, p, name)


def glyph_only(name, glyph, size, color):
    """Transparent glyph for buttons whose text Qt draws (e.g. the folder before SET CLASSIFY)."""
    image = QImage(size * SCALE, size * SCALE, QImage.Format_ARGB32_Premultiplied)
    image.fill(Qt.transparent)
    p = QPainter(image)
    p.setRenderHint(QPainter.Antialiasing)
    p.scale(SCALE, SCALE)
    icon(p, glyph, size / 2, size / 2, color, size)
    save(image, p, name)


def main():
    global FONT
    app = QGuiApplication.instance() or QGuiApplication(sys.argv)
    families = set(QFontDatabase().families())
    FONT = next((f for f in ('Segoe UI', 'Noto Sans', 'Ubuntu', 'DejaVu Sans') if f in families), FONT)
    for label, color, fill in GENRES:
        text_button(label.upper(), label, 95, fill, color, 13, weight=QFont.Bold, spacing=100)
    text_button('VOL-', 'VOL −', 55, WHITE, INK, 11)
    text_button('VOL+', 'VOL +', 55, WHITE, INK, 11)
    # DEL, RESTORE, RESTORE MOVE and (SET) CLASSIFY are text buttons drawn by Qt in player.py,
    # so their labels stay sharp and follow system scaling.
    # Transport: drawn glyphs instead of characters, so they centre exactly with any font.
    for name, left, width in (('PlayPre', True, 78), ('PlayNext', False, 79)):
        image, p = canvas(width, 29, '#F2F6FA')
        cx = width / 2
        triangle(p, cx - 9, 9, 9, 11, BLUE, left)
        triangle(p, cx, 9, 9, 11, BLUE, left)
        save(image, p, name)
    image, p = canvas(60, 29, BLUE)
    triangle(p, 25.5, 8, 11, 13, WHITE)
    save(image, p, 'Play')
    image, p = canvas(60, 29, BLUE)
    p.fillRect(QRectF(24, 8.5, 4, 12), QColor(WHITE))
    p.fillRect(QRectF(32, 8.5, 4, 12), QColor(WHITE))
    save(image, p, 'Pause')
    # One-button toggles: genres/lyrics, sequential/random, one song/whole singer.
    # Widths match the buttons in player.py (aligned under PREV / PLAY / NEXT), so nothing is stretched.
    icon_button('EYE', 'eye', 78, WHITE, INK)
    icon_button('EYE_OFF', 'eye_off', 78, BLUE, WHITE)
    icon_button('SEQ', 'repeat', 60, WHITE, BLUE)
    icon_button('RANDOM', 'shuffle', 60, RED, WHITE)
    icon_button('ONE', 'person', 79, WHITE, TEAL)
    icon_button('SINGER', 'people', 79, TEAL, WHITE)
    icon_button('RECENT', 'chevron_down', 29, WHITE, BLUE, size=16)
    glyph_only('FOLDER', 'folder', 13, WHITE)
    image, p = canvas(30, 30, '#D52C2C', circle=True)
    text(p, 30, 30, '✕', WHITE, 15, QFont.Bold, 100)
    save(image, p, 'EXIT')
    print('Icons written to', ICONS, 'using', FONT)


if __name__ == '__main__':
    main()
