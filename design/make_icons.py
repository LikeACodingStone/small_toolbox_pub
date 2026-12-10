#!/usr/bin/env python3
"""Generate the ten launcher icons (Lord of the Rings motifs, original vector art).

Each icon is a list of shapes drawn on the 108x108 adaptive-icon canvas; the
important part stays inside the central 66-unit safe circle. From that single
description this script writes:

  app/src/main/res/drawable/lotr_NN_bg.xml       background layer (vector)
  app/src/main/res/drawable/lotr_NN_fg.xml       foreground layer (vector)
  app/src/main/res/mipmap-anydpi/ic_lotr_NN.xml  adaptive icon using both
  design/icons_preview.svg                       all ten side by side

Run from anywhere:  python3 design/make_icons.py
The build picks one icon per APK (build.sh -i N, or random by default).
"""
from pathlib import Path
from xml.sax.saxutils import escape

ROOT = Path(__file__).resolve().parent.parent
RES = ROOT / 'app/src/main/res'


# ---------------------------------------------------------------- helpers
def ellipse(cx, cy, rx, ry):
    return (f'M{cx - rx:g},{cy:g} a{rx:g},{ry:g} 0 1,0 {2 * rx:g},0 '
            f'a{rx:g},{ry:g} 0 1,0 {-2 * rx:g},0 Z')


def circle(cx, cy, r):
    return ellipse(cx, cy, r, r)


def star4(cx, cy, r, waist=0.22):
    """Four-pointed sparkle."""
    w = r * waist
    return (f'M{cx:g},{cy - r:g} L{cx + w:g},{cy - w:g} L{cx + r:g},{cy:g} L{cx + w:g},{cy + w:g} '
            f'L{cx:g},{cy + r:g} L{cx - w:g},{cy + w:g} L{cx - r:g},{cy:g} L{cx - w:g},{cy - w:g} Z')


def lin(x1, y1, x2, y2, *stops):
    return {'type': 'linear', 'x1': x1, 'y1': y1, 'x2': x2, 'y2': y2, 'stops': stops}


def rad(cx, cy, r, *stops):
    return {'type': 'radial', 'cx': cx, 'cy': cy, 'r': r, 'stops': stops}


def shape(d, fill=None, stroke=None, width=0, alpha=1.0, evenodd=False):
    return {'d': d, 'fill': fill, 'stroke': stroke, 'width': width, 'alpha': alpha, 'evenodd': evenodd}


FULL = 'M0,0 H108 V108 H0 Z'

# Colours are '#RRGGBB' or '#RRGGBB@alpha'.

# ---------------------------------------------------------------- icons
ICONS = []

# 1  The One Ring: a gold band with a faint fiery inscription.
ICONS.append(('The One Ring',
    rad(54, 50, 70, (0, '#3A2610'), (0.6, '#160E06'), (1, '#070402')),
    [
        shape(circle(54, 56, 34), rad(54, 56, 34, (0, '#FFB347@0.35'), (1, '#FFB347@0'))),
        shape(ellipse(54, 57, 31, 20.5) + ' ' + ellipse(54, 54.5, 22.5, 13),
              lin(26, 38, 82, 76, (0, '#FFF1B0'), (0.35, '#F2C14E'), (0.7, '#B9822A'), (1, '#6E4410')),
              evenodd=True),
        shape(ellipse(54, 56.2, 26.8, 16.8), stroke='#FF6A1A@0.75', width=1.3),
        shape(ellipse(54, 57, 31, 20.5), stroke='#5A3608', width=0.8),
        shape('M29,50 Q37,39 54,38', stroke='#FFFBE6@0.85', width=1.6),
    ]))

# 2  The Eye: a flaming lidless eye with a slit pupil.
ICONS.append(('The Eye',
    lin(54, 0, 54, 108, (0, '#050202'), (0.65, '#2A0603'), (1, '#5C1206')),
    [
        shape('M18,54 Q54,14 90,54 Q54,94 18,54 Z', rad(54, 54, 40, (0, '#FF8A1F@0.55'), (1, '#B3170A@0'))),
        shape('M24,54 Q54,24 84,54 Q54,84 24,54 Z',
              rad(54, 54, 30, (0, '#FFF3A0'), (0.3, '#FFB02E'), (0.7, '#E2420F'), (1, '#6A0A03'))),
        shape('M54,33 Q61,54 54,75 Q47,54 54,33 Z', '#0A0000'),
        shape('M24,54 Q54,24 84,54 Q54,84 24,54 Z', stroke='#FFD27A@0.6', width=1),
    ]))

# 3  The Mountain of Fire: a volcano with lava runs under a red sky.
ICONS.append(('Mountain of Fire',
    lin(54, 0, 54, 108, (0, '#7A1C07'), (0.45, '#3A0C04'), (1, '#120403')),
    [
        shape(circle(52, 30, 26), rad(52, 30, 26, (0, '#FF7B1C@0.55'), (1, '#FF7B1C@0'))),
        shape(circle(44, 24, 6), '#4A3A36@0.55'),
        shape(circle(52, 18, 7), '#4A3A36@0.45'),
        shape(circle(62, 14, 6), '#4A3A36@0.35'),
        shape('M8,92 L36,50 L44,46 L49,38 L58,38 L63,45 L72,50 L100,92 Z',
              lin(54, 38, 54, 92, (0, '#2B1A14'), (1, '#0C0605'))),
        shape(ellipse(53.5, 38.5, 5, 1.8), '#FFD050'),
        shape('M51,40 Q47,52 42,60 Q38,68 33,80', stroke='#FF7A1A', width=2.2),
        shape('M56,40 Q60,50 58,58 Q57,66 64,76', stroke='#FFB02E', width=1.8),
        shape('M53,40 L52,50', stroke='#FFE08A', width=1.4),
    ]))

# 4  The White Tree under seven stars.
_tree = [
    'M54,84 L54,40',
    'M54,66 Q44,60 36,48', 'M54,66 Q64,60 72,48',
    'M54,58 Q47,50 44,40', 'M54,58 Q61,50 64,40',
    'M54,72 Q42,68 32,62', 'M54,72 Q66,68 76,62',
    'M54,84 Q46,85 39,88', 'M54,84 Q62,85 69,88',
]
_stars = [(36, 30), (42, 25.5), (48, 23), (54, 22), (60, 23), (66, 25.5), (72, 30)]
ICONS.append(('The White Tree',
    rad(54, 46, 72, (0, '#24304A'), (0.7, '#0C111D'), (1, '#05070C')),
    [shape(circle(54, 54, 30), rad(54, 54, 30, (0, '#DDE8FF@0.18'), (1, '#DDE8FF@0')))]
    + [shape(d, stroke='#F5F7FA', width=3 if d.startswith('M54,84 L') else 2) for d in _tree]
    + [shape(star4(x, y, 2.8), '#FFFFFF') for x, y in _stars]
    + [shape(circle(x, y, 1.2), '#F5F7FA') for x, y in
       [(36, 48), (72, 48), (44, 40), (64, 40), (32, 62), (76, 62), (54, 40)]]))

# 5  The Reforged Sword: a bright blade over a cold blue field.
ICONS.append(('The Reforged Sword',
    lin(0, 0, 108, 108, (0, '#2E4258'), (1, '#0A1018')),
    [
        shape(circle(54, 66, 28), rad(54, 66, 28, (0, '#9FD3FF@0.30'), (1, '#9FD3FF@0'))),
        shape('M54,20 L58.5,28 L58.5,66 L49.5,66 L49.5,28 Z',
              lin(49.5, 0, 58.5, 0, (0, '#8C9AA8'), (0.5, '#FFFFFF'), (1, '#7D8A97'))),
        shape('M54,24 L54,64', stroke='#B9C6D3', width=0.8),
        shape('M36,66 Q54,62 72,66 L72,71 Q54,67 36,71 Z',
              lin(36, 0, 72, 0, (0, '#8A6420'), (0.5, '#F1CF6E'), (1, '#8A6420'))),
        shape('M51,71 L57,71 L57,83 L51,83 Z', '#5A3A22'),
        shape('M51,74 L57,76 M51,78 L57,80', stroke='#C9A35A', width=1),
        shape(circle(54, 86.5, 4), rad(54, 85, 4, (0, '#FFF1B0'), (1, '#B08A2E'))),
        shape(star4(54, 68.5, 3.4), '#DFF3FF'),
    ]))

# 6  The Elven Leaf: a green leaf brooch with a silver vein and stem.
ICONS.append(('The Elven Leaf',
    rad(54, 40, 76, (0, '#2F5A3A'), (0.7, '#12261A'), (1, '#07120B')),
    [
        shape('M56,18 C78,34 78,66 56,82 C34,66 34,34 56,18 Z',
              lin(40, 20, 72, 80, (0, '#C5EC8E'), (0.5, '#6DB653'), (1, '#2F7A3B'))),
        shape('M56,18 C78,34 78,66 56,82 C34,66 34,34 56,18 Z', stroke='#E6ECEF', width=2.2),
        shape('M56,24 L56,80', stroke='#E6ECEF', width=1.6),
        shape('M56,36 L66,30 M56,46 L69,39 M56,56 L69,50 M56,66 L66,62 '
              'M56,36 L46,30 M56,46 L43,39 M56,56 L43,50 M56,66 L46,62', stroke='#E6ECEF@0.75', width=1),
        shape('M56,82 Q55,90 47,90 Q40,90 41,84 Q42,79 47,81', stroke='#E6ECEF', width=2.2),
    ]))

# 7  The Wizard's Staff: a white light on a grey stormy field.
ICONS.append(("The Wizard's Staff",
    lin(54, 0, 54, 108, (0, '#4A515C'), (1, '#15181D')),
    [
        shape(circle(64, 32, 30), rad(64, 32, 30, (0, '#FFFFFF@0.75'), (0.35, '#CFE9FF@0.35'), (1, '#CFE9FF@0'))),
        shape('M64,32 L64,10 M64,32 L86,32 M64,32 L48,16 M64,32 L80,16 M64,32 L80,48',
              stroke='#FFFFFF@0.45', width=1.2),
        shape('M38,90 L61,38', stroke='#E9E4D8', width=4.2),
        shape('M61,38 Q57,30 60,24 Q64,30 68,28 Q66,34 61,38 Z', '#E9E4D8'),
        shape(star4(64, 31, 7.5, 0.3), '#FFFFFF'),
        shape(circle(64, 31, 3), '#FFFFFF'),
    ]))

# 8  The Dark Tower: a horned black spire with a burning light.
ICONS.append(('The Dark Tower',
    lin(54, 0, 54, 108, (0, '#5A2410'), (0.5, '#2A0F07'), (1, '#0A0403')),
    [
        shape(circle(54, 28, 18), rad(54, 28, 18, (0, '#FF8A1F@0.6'), (1, '#FF8A1F@0'))),
        shape('M40,92 L46,44 L49,44 L45,22 L53,38 L55,38 L63,22 L59,44 L62,44 L68,92 Z',
              lin(40, 0, 68, 0, (0, '#1E1210'), (0.5, '#050303'), (1, '#140B09'))),
        shape('M40,92 L46,44 L49,44 L45,22 L53,38 L55,38 L63,22 L59,44 L62,44 L68,92 Z',
              stroke='#8A2A10@0.8', width=0.8),
        shape(ellipse(54, 30, 4.2, 2.2), rad(54, 30, 4.2, (0, '#FFF1A0'), (0.5, '#FF9A2A'), (1, '#C2300C'))),
        shape('M53.6,28.4 L54.4,28.4 L54.4,31.6 L53.6,31.6 Z', '#200000'),
        shape('M52,56 L56,56 M51,68 L57,68 M50,80 L58,80', stroke='#FF7A1A@0.8', width=1.2),
        shape('M20,96 L34,84 L44,90 L54,84 L64,90 L74,84 L88,96 Z', '#050303'),
    ]))

# 9  The Round Door: a green round door in a grassy hill.
ICONS.append(('The Round Door',
    rad(54, 36, 80, (0, '#A6D37A'), (0.6, '#5E9440'), (1, '#2F5A22')),
    [
        shape(circle(54, 60, 25), '#7A5230'),
        shape(circle(54, 60, 21.5), lin(54, 38, 54, 82, (0, '#3C9A63'), (1, '#1F6B40'))),
        shape('M44,40 L44,80 M49,38.6 L49,81.5 M54,38.5 L54,81.5 M59,38.6 L59,81.5 M64,40 L64,80',
              stroke='#185434@0.6', width=1),
        shape(circle(54, 60, 3.4), rad(53, 59, 3.4, (0, '#FFF2A8'), (1, '#C9971E'))),
        shape('M14,82 Q54,74 94,82 L94,100 L14,100 Z', lin(54, 74, 54, 100, (0, '#7DB54E'), (1, '#3E7A2A'))),
        shape('M30,80 L31,75 M36,79 L38,74 M72,79 L71,74 M78,80 L80,75', stroke='#2F6A20', width=1.2),
        shape(circle(80, 34, 5), '#FFF3B0@0.9'),
    ]))

# 10  The Star-Glass: a small phial holding a star's light.
ICONS.append(('The Star-Glass',
    rad(54, 54, 76, (0, '#1E2A62'), (0.6, '#0B1030'), (1, '#04050E')),
    [
        shape(circle(54, 58, 34), rad(54, 58, 34, (0, '#CFEFFF@0.7'), (0.4, '#7FC8FF@0.25'), (1, '#7FC8FF@0'))),
        shape('M54,58 L54,20 M54,58 L54,96 M54,58 L16,58 M54,58 L92,58', stroke='#E6F6FF@0.35', width=1),
        shape('M50,32 L58,32 L58,44 Q68,48 68,60 Q68,74 54,74 Q40,74 40,60 Q40,48 50,44 Z',
              rad(54, 60, 16, (0, '#FFFFFF'), (0.5, '#D6F0FF'), (1, '#8CC8F0@0.85'))),
        shape('M50,32 L58,32 L58,44 Q68,48 68,60 Q68,74 54,74 Q40,74 40,60 Q40,48 50,44 Z',
              stroke='#FFFFFF', width=1.4),
        shape('M48.5,30 L59.5,30 L59.5,33 L48.5,33 Z', '#E8EEF5'),
        shape(star4(54, 60, 9, 0.18), '#FFFFFF'),
        shape(star4(30, 30, 2.4), '#FFFFFF'), shape(star4(80, 26, 2), '#FFFFFF'),
        shape(star4(82, 80, 1.8), '#FFFFFF@0.8'),
    ]))

assert len(ICONS) == 10


# ---------------------------------------------------------------- colour parsing
def split(color):
    hexpart, _, a = color.partition('@')
    return hexpart.upper(), float(a) if a else 1.0


def argb(color):
    hexpart, a = split(color)
    return f'#{round(a * 255):02X}{hexpart[1:]}'


# ---------------------------------------------------------------- Android vectors
def vector_paint(attr, paint):
    if isinstance(paint, str):
        return f' android:{attr}="{argb(paint)}"', ''
    g = paint
    if g['type'] == 'linear':
        geo = (f'android:type="linear" android:startX="{g["x1"]}" android:startY="{g["y1"]}" '
               f'android:endX="{g["x2"]}" android:endY="{g["y2"]}"')
    else:
        geo = (f'android:type="radial" android:centerX="{g["cx"]}" android:centerY="{g["cy"]}" '
               f'android:gradientRadius="{g["r"]}"')
    items = ''.join(f'\n                <item android:offset="{o}" android:color="{argb(c)}"/>' for o, c in g['stops'])
    child = (f'\n        <aapt:attr name="android:{attr}">\n            <gradient {geo}>{items}'
             f'\n            </gradient>\n        </aapt:attr>')
    return '', child


def vector_path(s):
    attrs, children = f' android:pathData="{s["d"]}"', ''
    if s['fill']:
        a, c = vector_paint('fillColor', s['fill']); attrs += a; children += c
        if s['evenodd']:
            attrs += ' android:fillType="evenOdd"'
    if s['stroke']:
        a, c = vector_paint('strokeColor', s['stroke']); attrs += a; children += c
        attrs += f' android:strokeWidth="{s["width"]}" android:strokeLineCap="round" android:strokeLineJoin="round"'
    if s['alpha'] != 1:
        attrs += f' android:fillAlpha="{s["alpha"]}" android:strokeAlpha="{s["alpha"]}"'
    return f'    <path{attrs}>{children}\n    </path>' if children else f'    <path{attrs}/>'


def vector(shapes, name):
    body = '\n'.join(vector_path(s) for s in shapes)
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            f'<!-- Generated by design/make_icons.py ({escape(name)}). Do not edit by hand. -->\n'
            '<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
            '    xmlns:aapt="http://schemas.android.com/aapt"\n'
            '    android:width="108dp" android:height="108dp"\n'
            '    android:viewportWidth="108" android:viewportHeight="108">\n'
            f'{body}\n</vector>\n')


def adaptive(n):
    return ('<?xml version="1.0" encoding="utf-8"?>\n'
            '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
            f'    <background android:drawable="@drawable/lotr_{n:02d}_bg"/>\n'
            f'    <foreground android:drawable="@drawable/lotr_{n:02d}_fg"/>\n'
            '</adaptive-icon>\n')


# ---------------------------------------------------------------- SVG preview
def svg_paint(paint, defs, gid):
    if isinstance(paint, str):
        hexpart, a = split(paint)
        return hexpart, a
    g = paint
    stops = ''.join(f'<stop offset="{o}" stop-color="{split(c)[0]}" stop-opacity="{split(c)[1]}"/>' for o, c in g['stops'])
    if g['type'] == 'linear':
        defs.append(f'<linearGradient id="{gid}" gradientUnits="userSpaceOnUse" x1="{g["x1"]}" y1="{g["y1"]}" '
                    f'x2="{g["x2"]}" y2="{g["y2"]}">{stops}</linearGradient>')
    else:
        defs.append(f'<radialGradient id="{gid}" gradientUnits="userSpaceOnUse" cx="{g["cx"]}" cy="{g["cy"]}" '
                    f'r="{g["r"]}">{stops}</radialGradient>')
    return f'url(#{gid})', 1.0


def svg_shapes(shapes, defs, prefix):
    out = []
    for i, s in enumerate(shapes):
        attrs = f'd="{s["d"]}"'
        if s['fill']:
            p, a = svg_paint(s['fill'], defs, f'{prefix}f{i}')
            attrs += f' fill="{p}" fill-opacity="{a * s["alpha"]:g}"'
            if s['evenodd']:
                attrs += ' fill-rule="evenodd"'
        else:
            attrs += ' fill="none"'
        if s['stroke']:
            p, a = svg_paint(s['stroke'], defs, f'{prefix}s{i}')
            attrs += (f' stroke="{p}" stroke-opacity="{a * s["alpha"]:g}" stroke-width="{s["width"]}"'
                      ' stroke-linecap="round" stroke-linejoin="round"')
        out.append(f'<path {attrs}/>')
    return ''.join(out)


def preview(path):
    cell, gap, cols = 108, 24, 5
    rows = (len(ICONS) + cols - 1) // cols
    width, height = cols * (cell + gap) + gap, rows * (cell + gap + 22) + gap
    defs, body = ['<clipPath id="mask"><circle cx="54" cy="54" r="48"/></clipPath>'], []
    for n, (name, bg, fg) in enumerate(ICONS, 1):
        x = gap + ((n - 1) % cols) * (cell + gap)
        y = gap + ((n - 1) // cols) * (cell + gap + 22)
        layers = svg_shapes([shape(FULL, bg)], defs, f'i{n}b') + svg_shapes(fg, defs, f'i{n}')
        body.append(f'<g transform="translate({x},{y})"><g clip-path="url(#mask)">{layers}</g>'
                    f'<text x="54" y="{cell + 16}" text-anchor="middle" font-family="sans-serif" font-size="11" '
                    f'fill="#3A3226">{n}. {escape(name)}</text></g>')
    path.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
                    f'viewBox="0 0 {width} {height}"><rect width="100%" height="100%" fill="#F4EEDF"/>'
                    f'<defs>{"".join(defs)}</defs>{"".join(body)}</svg>\n')


def main():
    (RES / 'drawable').mkdir(parents=True, exist_ok=True)
    (RES / 'mipmap-anydpi').mkdir(parents=True, exist_ok=True)
    for n, (name, bg, fg) in enumerate(ICONS, 1):
        (RES / f'drawable/lotr_{n:02d}_bg.xml').write_text(vector([shape(FULL, bg)], name))
        (RES / f'drawable/lotr_{n:02d}_fg.xml').write_text(vector(fg, name))
        (RES / f'mipmap-anydpi/ic_lotr_{n:02d}.xml').write_text(adaptive(n))
    preview(ROOT / 'design/icons_preview.svg')
    print(f'Wrote {len(ICONS)} icons and design/icons_preview.svg')


if __name__ == '__main__':
    main()
