"""Draw the QMediaPlayer desktop UI as SVG: the current layout and a proposed fix. Standard library only.

Coordinates are the real widget geometry from player.py (layout_controls), in pixels.
Colours and button artwork follow tools/generate_icons.py.

Outputs (next to this script):
  qmediaplayer-current.svg   current full + compact layouts, as rendered today
  qmediaplayer-proposed.svg  proposed full + compact layouts
  qmediaplayer-review.svg    both, with numbered issues and the matching changes

Run: python3 design/draw_ui_svg.py
"""
from pathlib import Path
from xml.sax.saxutils import escape

OUT = Path(__file__).resolve().parent
FONT = "'Segoe UI', 'DejaVu Sans', 'Noto Sans', Arial, sans-serif"

INK, BLUE, RED, TEAL, AMBER, WHITE = '#182D42', '#007FAD', '#C63D47', '#0F8C7E', '#B7791F', '#FFFFFF'
FRAME, EDGE, FIELD, FIELD_INK = '#00b7ed', '#657d85', '#b0e0e6', '#303030'
CLOCK, CLOCK_INK, MUTED = '#ffe0a9', '#903a18', '#62758A'
ISSUE = '#E5303B'
GENRES = [('other', '#546474', '#ECEFF3'), ('rockPOP', '#D63A73', '#FCE6EE'), ('blues', '#2563C9', '#E2EBFB'),
          ('country', '#A86A12', '#FAEFD9'), ('chinese', '#C8411E', '#FBE6DF'), ('punk', '#7B3FE4', '#EEE6FC'),
          ('hardrock', '#A3202B', '#F8E1E3'), ('jPop', '#0F8C7E', '#DDF3EF'), ('solo', '#4F46B8', '#E7E6F8'),
          ('metal', '#2F3B48', '#DDE2E8')]
PATHS = {
    'eye': ['M2,12 C5,6.5 19,6.5 22,12 C19,17.5 5,17.5 2,12 Z', 'M9,12 a3,3 0 1,0 6,0 a3,3 0 1,0 -6,0'],
    'eye_off': ['M2,12 C5,6.5 19,6.5 22,12 C19,17.5 5,17.5 2,12 Z', 'M9,12 a3,3 0 1,0 6,0 a3,3 0 1,0 -6,0', 'M4,4 L20,20'],
    'repeat': ['M17,2 L21,6 L17,10', 'M3,11 V9 a3,3 0 0,1 3,-3 H21', 'M7,22 L3,18 L7,14', 'M21,13 V15 a3,3 0 0,1 -3,3 H3'],
    'shuffle': ['M16,3 H21 V8', 'M4,20 L21,3', 'M21,16 V21 H16', 'M15,15 L21,21', 'M4,4 L9,9'],
    'people': ['M5,7 a3,3 0 1,0 6,0 a3,3 0 1,0 -6,0', 'M1,21 a7,7 0 0,1 14,0', 'M16,4 a3,3 0 0,1 0,6', 'M18,14 a6,6 0 0,1 5,7'],
    'chevron_down': ['M6,9 L12,15 L18,9'],
    'folder': ['M3,7 a2,2 0 0,1 2,-2 H9 L11,7 H19 a2,2 0 0,1 2,2 V17 a2,2 0 0,1 -2,2 H5 a2,2 0 0,1 -2,-2 Z'],
}
NAME = 'The Northbound - Midnight Drive on the Long Empty Highway (Live).mp3'
LOG = 'Moved 3 tracks by The Northbound to metal'
PATH = 'Unsorted Collection 2026/Albums'
LYRICS = ['Headlights on the empty road', 'Counting mile signs as they go', 'Radio hums a song I know',
          'Midnight drive, we’re taking it slow', 'City lights fade out behind', 'Leave the noise and the rush in time',
          'Only stars and the white guide line']


class Svg:
    def __init__(self):
        self.parts = []

    def add(self, s):
        self.parts.append(s)

    def rect(self, x, y, w, h, fill, r=6, stroke=None, sw=1, extra=''):
        st = f' stroke="{stroke}" stroke-width="{sw}"' if stroke else ''
        self.add(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{r}" fill="{fill}"{st}{extra}/>')

    def text(self, x, y, s, size, color, weight=400, anchor='middle', spacing=None, base=None):
        """y is the visual centre of the line; the baseline is placed explicitly (works in every viewer)."""
        ls = f' letter-spacing="{spacing}"' if spacing is not None else ''
        b = y + size * 0.36 if base is None else base
        self.add(f'<text x="{x:.2f}" y="{b:.2f}" font-size="{size}" font-weight="{weight}"{ls} fill="{color}" '
                 f'text-anchor="{anchor}">{escape(s)}</text>')

    def glyph(self, name, cx, cy, color, size=19):
        k = size / 24
        paths = ''.join(f'<path d="{d}"/>' for d in PATHS[name])
        self.add(f'<g transform="translate({cx - 12 * k:.2f} {cy - 12 * k:.2f}) scale({k:.4f})" fill="none" stroke="{color}" '
                 f'stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{paths}</g>')

    # --- widgets -----------------------------------------------------------------------------
    def button(self, x, y, w, h, fill):
        self.rect(x + .75, y + .75, w - 1.5, h - 1.5, fill, 6, 'rgba(0,0,0,0.16)', .75)

    def text_button(self, x, y, w, label, fill, ink, size=11, weight=600, h=29):
        self.button(x, y, w, h, fill)
        self.text(x + w / 2, y + h / 2, label, size, ink, weight)

    def icon_button(self, x, y, w, glyph, fill, ink, size=19, h=29):
        self.button(x, y, w, h, fill)
        self.glyph(glyph, x + w / 2, y + h / 2, ink, size)

    def transport(self, x, y, w, kind, h=29):
        if kind == 'pause':
            self.button(x, y, w, h, BLUE)
            self.rect(x + w / 2 - 6, y + 8.5, 4, 12, WHITE, 0)
            self.rect(x + w / 2 + 2, y + 8.5, 4, 12, WHITE, 0)
            return
        self.button(x, y, w, h, '#F2F6FA')
        cx = x + w / 2
        if kind == 'prev':
            pts = [(cx, y + 9, cx - 9, y + 14.5, cx, y + 20), (cx + 9, y + 9, cx, y + 14.5, cx + 9, y + 20)]
        else:
            pts = [(cx - 9, y + 9, cx, y + 14.5, cx - 9, y + 20), (cx, y + 9, cx + 9, y + 14.5, cx, y + 20)]
        for a, b, c, d, e, f in pts:
            self.add(f'<path d="M{a:.1f},{b:.1f} L{c:.1f},{d:.1f} L{e:.1f},{f:.1f} Z" fill="{BLUE}"/>')

    def clock(self, x, y, w, label, h=29):
        self.rect(x + .5, y + .5, w - 1, h - 1, CLOCK, 4, EDGE)
        self.text(x + w / 2, y + h / 2, label, 12, CLOCK_INK, 700)

    def field(self, x, y, w, label, size=12, spacing=None, top=False, h=29, anchor='start'):
        """Read-only text field. top=True reproduces today's QTextEdit (text hugs the top edge)."""
        self.rect(x + .5, y + .5, w - 1, h - 1, FIELD, 4, EDGE)
        cy = y + 4 + size * 0.62 if top else y + h / 2
        tx = x + 6 if anchor == 'start' else x + w / 2
        self.text(tx, cy, label, size, FIELD_INK, 400, anchor, spacing)

    def exit(self, x, y):
        self.add(f'<circle cx="{x + 15}" cy="{y + 15}" r="14.25" fill="#D52C2C" stroke="rgba(0,0,0,0.16)" stroke-width=".75"/>')
        self.add(f'<path d="M{x + 10},{y + 10} L{x + 20},{y + 20} M{x + 20},{y + 10} L{x + 10},{y + 20}" '
                 f'stroke="{WHITE}" stroke-width="2.4" stroke-linecap="round"/>')

    def lyrics(self, x, y, w, h, title=False):
        self.rect(x + .5, y + .5, w - 1, h - 1, WHITE, 8, EDGE)
        top = y + (22 if title else 10)
        if title:
            self.text(x + 12, y + 12, 'LYRICS', 8.5, BLUE, 700, 'start', 1.2)
            self.text(x + w - 12, y + 12, 'LRC · SYNCED', 8.5, MUTED, 700, 'end', 1.2)
        line_h = 19
        rows = int((h - (top - y) - 6) // line_h)
        current = min(3, rows // 2)
        for i in range(rows):
            line = LYRICS[i % len(LYRICS)]
            cy = top + line_h * i + line_h / 2
            if i == current:
                self.text(x + w / 2, cy, line, 14, BLUE, 700)
            else:
                self.text(x + w / 2, cy, line, 12.5, MUTED)

    def marker(self, n, x, y):
        self.add(f'<circle cx="{x}" cy="{y}" r="9" fill="{ISSUE}" stroke="{WHITE}" stroke-width="1.5"/>')
        self.text(x, y, str(n), 10.5, WHITE, 700)

    def outline(self, x, y, w, h):
        self.rect(x - 2, y - 2, w + 4, h + 4, 'none', 6, ISSUE, 1.6, ' stroke-dasharray="4 2.5"')

    def svg(self, w, h):
        return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}" '
                f'font-family="{FONT}">\n' + '\n'.join(self.parts) + '\n</svg>\n')


def genres(s, dx=0, dy=0):
    for i, (label, ink, fill) in enumerate(GENRES):
        s.text_button(26 + (i % 2) * 105 + dx, 32 + (i // 2) * 35 + dy, 95, label, fill, ink, 13, 700)


# ---------------------------------------------------------------------------------------------
# Current UI (player.py today). Full window 598 x 228, compact 360 x 262.
# ---------------------------------------------------------------------------------------------
def current_full(s, issues=False):
    s.rect(15, 22, 572, 192, FRAME, 12, EDGE)
    genres(s)
    s.clock(233, 31, 55, '01:48'); s.clock(288, 31, 55, '03:40')
    # Long names are squeezed to 7 pt at 80 % letter spacing: glyphs collide.
    s.field(350, 31, 164, 'The Northbound - Midnight Drive on th…', 8.2, -0.75, top=True)
    s.clock(519, 31, 58, '12/500')
    s.text_button(233, 67, 55, 'VOL −', WHITE, INK); s.text_button(288, 67, 55, 'VOL +', WHITE, INK)
    s.transport(350, 67, 78, 'prev'); s.transport(433, 67, 60, 'pause'); s.transport(498, 67, 79, 'next')
    s.icon_button(233, 103, 55, 'eye', WHITE, INK); s.icon_button(288, 103, 55, 'repeat', WHITE, BLUE)
    s.icon_button(350, 103, 78, 'people', TEAL, WHITE)
    s.text_button(433, 103, 60, 'RESTORE', '#DDF3EF', TEAL, 9.5)
    s.text_button(498, 103, 79, 'RESTORE MOVE', '#EEE6FC', '#6B36C9', 8.5)
    s.text_button(233, 138, 110, 'DEL', '#FCE8E9', '#AC3540')
    s.field(350, 138, 227, 'Cannot play; skipped: an unusually long error mess…', 8.2, -0.75, top=True)
    # SET CLASSIFY: two lines of 8.5 px text in a 55 x 29 button.
    s.button(233, 172, 55, 29, AMBER)
    s.text(260.5, 180.5, 'SET', 8.5, WHITE, 700); s.text(260.5, 191.5, 'CLASSIFY', 8.5, WHITE, 700)
    s.field(288, 172, 231, PATH, 12, top=True)
    s.icon_button(521, 172, 26, 'chevron_down', WHITE, BLUE, 16)
    s.exit(548, 171)
    if issues:
        s.outline(350, 31, 164, 29); s.marker(1, 350, 31)
        s.outline(350, 138, 227, 29); s.marker(2, 350, 138)
        s.marker(3, 519, 186)
        s.outline(233, 172, 55, 29); s.marker(4, 233, 172)
        s.outline(433, 103, 144, 29); s.marker(5, 433, 103)


def current_compact(s, issues=False):
    s.rect(.5, .5, 359, 261, FRAME, 12, EDGE)
    dx, dy = -227, -23
    s.clock(233 + dx, 31 + dy, 55, '01:48'); s.clock(288 + dx, 31 + dy, 55, '03:40')
    s.field(350 + dx, 31 + dy, 164, 'The Northbound - Midnight Drive on th…', 8.2, -0.75, top=True)
    s.clock(519 + dx, 31 + dy, 58, '12/500')
    s.text_button(233 + dx, 67 + dy, 55, 'VOL −', WHITE, INK); s.text_button(288 + dx, 67 + dy, 55, 'VOL +', WHITE, INK)
    s.transport(350 + dx, 67 + dy, 78, 'prev'); s.transport(433 + dx, 67 + dy, 60, 'pause'); s.transport(498 + dx, 67 + dy, 79, 'next')
    s.icon_button(233 + dx, 103 + dy, 55, 'eye_off', BLUE, WHITE); s.icon_button(288 + dx, 103 + dy, 55, 'repeat', WHITE, BLUE)
    s.icon_button(350 + dx, 103 + dy, 78, 'people', TEAL, WHITE)
    s.text_button(433 + dx, 103 + dy, 60, 'RESTORE', '#DDF3EF', TEAL, 9.5)
    s.text_button(498 + dx, 103 + dy, 79, 'RESTORE MOVE', '#EEE6FC', '#6B36C9', 8.5)
    s.lyrics(8, 116, 344, 138)
    if issues:
        s.outline(123, 8, 164, 29); s.marker(1, 123, 8)
        s.marker(6, 346, 248)


# ---------------------------------------------------------------------------------------------
# Proposed UI. Full window 598 x 262, compact 360 x 330.
#   Row 1  track name 281 px (was 164) + counter
#   Row 2  one clock "01:48 / 03:40" + transport (unchanged positions)
#   Row 3  VOL − / VOL + and the three toggles aligned under the transport
#   Row 4  DEL · RESTORE · RESTORE MOVE · CLASSIFY, labels drawn by Qt in one line
#   Row 5  folder path + recent + exit
#   Row 6  status line across the whole window (was 227 px beside DEL)
# ---------------------------------------------------------------------------------------------
def proposed_full(s, notes=False):
    s.rect(15, 22, 572, 226, FRAME, 12, EDGE)
    genres(s)
    s.field(233, 31, 281, 'The Northbound - Midnight Drive on the Lo…', 12)
    s.clock(519, 31, 58, '12/500')
    s.clock(233, 67, 110, '01:48 / 03:40')
    s.transport(350, 67, 78, 'prev'); s.transport(433, 67, 60, 'pause'); s.transport(498, 67, 79, 'next')
    s.text_button(233, 103, 55, 'VOL −', WHITE, INK); s.text_button(288, 103, 55, 'VOL +', WHITE, INK)
    s.icon_button(350, 103, 78, 'eye', WHITE, INK); s.icon_button(433, 103, 60, 'repeat', WHITE, BLUE)
    s.icon_button(498, 103, 79, 'people', TEAL, WHITE)
    # Widths from Qt metrics (DejaVu Sans Bold 10 px): every label keeps >= 7 px each side.
    s.text_button(233, 138, 40, 'DEL', '#FCE8E9', '#AC3540', 10, 700)
    s.text_button(278, 138, 66, 'RESTORE', '#DDF3EF', TEAL, 10, 700)
    s.text_button(349, 138, 104, 'RESTORE MOVE', '#EEE6FC', '#6B36C9', 10, 700)
    s.button(458, 138, 119, 29, AMBER)          # icon 13 + gap 5 + text 77 = 95, centred
    s.glyph('folder', 458 + 12 + 6.5, 152.5, WHITE, 13)
    s.text(458 + 12 + 18, 152.5, 'SET CLASSIFY', 10, WHITE, 700, 'start')
    s.field(233, 172, 276, PATH, 12)
    s.icon_button(513, 172, 29, 'chevron_down', WHITE, BLUE, 16)
    s.exit(547, 171.5)
    s.field(26, 208, 551, '✓  ' + LOG + ' · Still playing', 12)
    if notes:
        s.marker(1, 233, 31); s.marker(2, 26, 208); s.marker(3, 509, 186)
        s.marker(4, 458, 138); s.marker(5, 278, 138)


def proposed_compact(s, notes=False):
    s.rect(.5, .5, 359, 329, FRAME, 12, EDGE)
    s.field(8, 8, 281, 'The Northbound - Midnight Drive on the Lo…', 12)
    s.clock(294, 8, 58, '12/500')
    s.clock(8, 44, 110, '01:48 / 03:40')
    s.transport(125, 44, 78, 'prev'); s.transport(208, 44, 60, 'pause'); s.transport(273, 44, 79, 'next')
    s.text_button(8, 80, 55, 'VOL −', WHITE, INK); s.text_button(63, 80, 55, 'VOL +', WHITE, INK)
    s.icon_button(125, 80, 78, 'eye_off', BLUE, WHITE); s.icon_button(208, 80, 60, 'repeat', WHITE, BLUE)
    s.icon_button(273, 80, 79, 'people', TEAL, WHITE)
    s.text_button(8, 116, 110, 'RESTORE', '#DDF3EF', TEAL, 10, 700)
    s.text_button(125, 116, 227, 'RESTORE MOVE', '#EEE6FC', '#6B36C9', 10, 700)
    s.lyrics(8, 152, 344, 136, title=True)
    s.field(8, 293, 344, '✓  ' + LOG, 12)
    if notes:
        s.marker(1, 8, 8); s.marker(6, 8, 293)


# ---------------------------------------------------------------------------------------------
ISSUES = [
    ('Track name squeezed until letters collide',
     'Long names shrink to 7 pt and 80 % letter spacing in a 164 px box, so glyphs overlap and cover each other.'),
    ('Status message squeezed the same way',
     'The log shares the row with DEL (227 px); longer messages and errors become unreadable.'),
    ('Text sits on the top edge of every field',
     'QTextEdit is top-aligned. With Windows 125–150 % scaling Qt 5 enlarges the font but not the 29 px box, '
     'so the bottom of the text is cut off.'),
    ('SET CLASSIFY squeezed onto two 8.5 px lines',
     'Two lines of 8.5 px text in a 55 × 29 button; hard to read and almost touching the edges.'),
    ('RESTORE / RESTORE MOVE labels are tiny pictures',
     'The text is baked into PNGs at 8.5–9.5 px; it does not follow system scaling and blurs when scaled.'),
    ('Compact mode hides all messages',
     'No status line: results of RESTORE, errors and volume changes only appear as a hover tooltip.'),
]
CHANGES = [
    ('Track name gets 281 px, one clock', 'Elapsed and total share one “01:48 / 03:40” label, freeing the row. Letter spacing never goes below 95 %; then the font shrinks to 8 pt, then “…”.'),
    ('Full-width status line', 'The log moves to its own row across the window (551 px).'),
    ('Text vertically centred', 'Fields become single-line labels centred in the box. Qt high-DPI rounding set to pass-through so boxes scale with fonts.'),
    ('SET CLASSIFY on one line', '119 px button with a folder icon; CLASSIFY (blue) once a folder is set.'),
    ('Real text on buttons', 'DEL, RESTORE, RESTORE MOVE and CLASSIFY drawn by Qt at 10 px bold (sized from measured text widths), so they follow system scaling.'),
    ('Status line in compact mode', 'Compact keeps RESTORE / RESTORE MOVE on their own row and shows the latest message under the lyrics.'),
]


def wrap(text, width):
    words, lines, line = text.split(), [], ''
    for w in words:
        if len(line) + len(w) + 1 > width:
            lines.append(line); line = w
        else:
            line = (line + ' ' + w).strip()
    return lines + [line]


def legend(s, x, y, items, colour, width=60, first=1):
    for i, (title, body) in enumerate(items, first):
        s.add(f'<circle cx="{x + 9}" cy="{y + 9}" r="9" fill="{colour}"/>')
        s.text(x + 9, y + 9, str(i), 10.5, WHITE, 700)
        s.text(x + 26, y + 9, title, 13, INK, 700, 'start')
        for j, line in enumerate(wrap(body, width)):
            s.text(x + 26, y + 28 + j * 16, line, 11.5, MUTED, 400, 'start')
        y += 34 + 16 * len(wrap(body, width))
    return y


def nest(board, x, y, w, h, scale, body):
    # A transformed group, not a nested <svg>: some renderers ignore a nested svg's x/y.
    board.add(f'<g transform="translate({x} {y}) scale({scale})">{body}</g>')


def piece(fn, **kw):
    s = Svg(); fn(s, **kw); return '\n'.join(s.parts)


def main():
    # Clean files: full and compact side by side at 1x.
    for name, full, compact, fh, ch in (('current', current_full, current_compact, 228, 262),
                                        ('proposed', proposed_full, proposed_compact, 262, 330)):
        s = Svg()
        s.rect(0, 0, 1010, max(fh, ch) + 40, '#E9EEF3', 0)
        nest(s, 0, 20, 598, fh, 1, piece(full))
        nest(s, 630, 20, 360, ch, 1, piece(compact))
        (OUT / f'qmediaplayer-{name}.svg').write_text(s.svg(1010, max(fh, ch) + 40), encoding='utf-8')

    # Review board: current with issues, proposed with matching numbers.
    k = 1.5
    s = Svg()
    W, H = 1560, 2050
    s.rect(0, 0, W, H, '#E9EEF3', 0)
    s.text(40, 46, 'QMediaPlayer (Audio04) · UI review', 26, INK, 700, 'start')
    s.text(40, 76, 'Rendered from player.py geometry. Red numbers mark problems today; the proposal below fixes the same numbers.', 13, MUTED, 400, 'start')

    y0 = 110
    s.text(40, y0 + 10, 'CURRENT', 15, ISSUE, 700, 'start', 1.5)
    s.text(40 + 598 * k + 40, y0 + 10, 'CURRENT · COMPACT (eye closed)', 15, ISSUE, 700, 'start', 1.5)
    nest(s, 40, y0 + 30, 598, 228, k, piece(current_full, issues=True))
    nest(s, 40 + 598 * k + 40, y0 + 30, 360, 262, k, piece(current_compact, issues=True))
    s.text(40, y0 + 30 + 262 * k + 34, 'Problems found', 17, INK, 700, 'start')
    yl = max(legend(s, 40, y0 + 30 + 262 * k + 56, ISSUES[:3], ISSUE, 92),
             legend(s, 40 + 760, y0 + 30 + 262 * k + 56, ISSUES[3:], ISSUE, 92, 4))
    # Zoom of issues 1 and 3 at 3x: squeezed, top-aligned text.
    y1 = yl + 20
    s.text(40, y1, 'Close-up (3×) of problems 1 and 3: today’s track name field (left) vs. proposed (right)', 13, INK, 700, 'start')
    z = Svg(); z.field(0, 0, 164, 'The Northbound - Midnight Drive on th…', 8.2, -0.75, top=True)
    nest(s, 40, y1 + 14, 164, 29, 3, '\n'.join(z.parts))
    z = Svg(); z.field(0, 0, 281, 'The Northbound - Midnight Drive on the Lo…', 12)
    nest(s, 40 + 164 * 3 + 40, y1 + 14, 281, 29, 3, '\n'.join(z.parts))

    y2 = y1 + 14 + 29 * 3 + 50
    s.add(f'<rect x="40" y="{y2 - 24}" width="{W - 80}" height="1.5" fill="#C9D4DE"/>')
    s.text(40, y2 + 10, 'PROPOSED', 15, TEAL, 700, 'start', 1.5)
    s.text(40 + 598 * k + 40, y2 + 10, 'PROPOSED · COMPACT', 15, TEAL, 700, 'start', 1.5)
    nest(s, 40, y2 + 30, 598, 262, k, piece(proposed_full))
    nest(s, 40 + 598 * k + 40, y2 + 30, 360, 330, k, piece(proposed_compact))
    s.text(40, y2 + 30 + 330 * k + 34, 'Changes (same numbers as the problems)', 17, INK, 700, 'start')
    yc = max(legend(s, 40, y2 + 30 + 330 * k + 56, CHANGES[:3], TEAL, 92),
             legend(s, 40 + 760, y2 + 30 + 330 * k + 56, CHANGES[3:], TEAL, 92, 4))
    H = int(yc + 30)
    s.parts[0] = f'<rect x="0" y="0" width="{W}" height="{H}" rx="0" fill="#E9EEF3"/>'
    (OUT / 'qmediaplayer-review.svg').write_text(s.svg(W, H), encoding='utf-8')
    print('Saved qmediaplayer-current.svg, qmediaplayer-proposed.svg, qmediaplayer-review.svg')


if __name__ == '__main__':
    main()
