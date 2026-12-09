"""Draw the RingPlayer Android UI as editable SVG. Standard library only.

Geometry follows MainActivity.buildUi() in dp at a 412 dp logical width.
Icons come from icons.py, the same paths as res/drawable/ic_*.xml.

Outputs (next to this script):
  android12-full.svg         genres shown: tap a genre to move the song (or the whole singer)
  android12-compact.svg      genres hidden (eye-off): synced lyrics scroll in their place
  android12-ui-overview.svg  both screens side by side, plus the recent-folders dropdown
"""
from pathlib import Path
from xml.sax.saxutils import escape
from icons import ICONS

OUT = Path(__file__).resolve().parent

# Palette from MainActivity.
BG = '#F2F6FA'; INK = '#182D42'; MUTED = '#62758A'; BLUE = '#007FAD'; RED = '#C63D47'
TEAL = '#0F8C7E'; AMBER = '#B7791F'; LINE = '#DCE5EE'; WHITE = '#FFFFFF'
LOG_BG = '#E2F2E9'; LOG_INK = '#276648'
FONT = "Roboto, 'Noto Sans', 'Noto Sans CJK SC', 'DejaVu Sans', Arial, sans-serif"
GENRES = ['other', 'rockPOP', 'blues', 'country', 'chinese', 'punk', 'hardrock', 'jPop', 'solo', 'metal']
GENRE_COLORS = [('#546474', '#ECEFF3'), ('#D63A73', '#FCE6EE'), ('#2563C9', '#E2EBFB'), ('#A86A12', '#FAEFD9'),
                ('#C8411E', '#FBE6DF'), ('#7B3FE4', '#EEE6FC'), ('#A3202B', '#F8E1E3'), ('#0F8C7E', '#DDF3EF'),
                ('#4F46B8', '#E7E6F8'), ('#2F3B48', '#DDE2E8')]
LYRICS = [(0, 'Headlights on the empty road'), (1, 'Counting mile signs as they go'),
          (2, 'Radio hums a song I know'), (3, 'Midnight drive, we’re taking it slow'),
          (4, 'City lights fade out behind'), (5, 'Leave the noise and the rush in time'),
          (6, 'Only stars and the white guide line'), (7, 'Midnight drive, you’re still on my mind')]

W = 412; PAD = 12; M = 3


class Svg:
    def __init__(self):
        self.parts = []

    def add(self, s):
        self.parts.append(s)

    def rect(self, x, y, w, h, fill, r=14, extra=''):
        self.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{r}" fill="{fill}"{extra}/>')

    def text(self, x, y, s, size=14, color=INK, weight=400, anchor='start', spacing=None):
        ls = f' letter-spacing="{spacing}"' if spacing is not None else ''
        # y is the visual centre; an explicit baseline keeps text centred in every SVG viewer
        # (dominant-baseline is ignored by many renderers, which then draw labels too high).
        base = y + size * 0.35
        self.add(f'<text x="{x:.1f}" y="{base:.1f}" font-size="{size}" font-weight="{weight}"{ls} '
                 f'fill="{color}" text-anchor="{anchor}">{escape(s)}</text>')

    def caption(self, x, y, s, color=MUTED, anchor='start'):
        self.text(x, y, s, 10, color, 600, anchor, 1.2)

    def icon(self, name, cx, cy, color, size=24):
        k = size / 24
        paths = ''.join(f'<path d="{d}"/>' for d in ICONS[name])
        self.add(f'<g transform="translate({cx - 12 * k:.1f} {cy - 12 * k:.1f}) scale({k:.3f})" fill="none" '
                 f'stroke="{color}" stroke-width="2" stroke-linecap="round" stroke-linejoin="round">{paths}</g>')

    def button(self, x, y, w, h, label, fill, ink, size=13, weight=600, spacing=0.6):
        """x/y/w/h describe the weighted slot; 3 dp margins are applied here."""
        bx, by, bw, bh = x + M, y + M, w - 2 * M, h - 2 * M
        self.rect(bx, by, bw, bh, fill, 14, ' filter="url(#lift)"')
        # letter-spacing also trails the last glyph; shift by half of it to stay centred
        self.text(bx + bw / 2 + (spacing or 0) / 2, by + bh / 2, label, size, ink, weight, 'middle', spacing)

    def icon_button(self, x, y, w, h, name, fill, ink):
        self.rect(x + M, y + M, w - 2 * M, h - 2 * M, fill, 14, ' filter="url(#lift)"')
        self.icon(name, x + w / 2, y + h / 2, ink)


DEFS = ('<defs>'
        '<filter id="lift" x="-10%" y="-10%" width="120%" height="140%">'
        '<feDropShadow dx="0" dy="1" stdDeviation="0.8" flood-color="#182D42" flood-opacity="0.10"/></filter>'
        '<filter id="card" x="-5%" y="-5%" width="110%" height="120%">'
        '<feDropShadow dx="0" dy="2" stdDeviation="3" flood-color="#182D42" flood-opacity="0.06"/></filter>'
        '<filter id="pop" x="-10%" y="-10%" width="120%" height="130%">'
        '<feDropShadow dx="0" dy="6" stdDeviation="10" flood-color="#182D42" flood-opacity="0.22"/></filter>'
        '<linearGradient id="fadeTop" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff"/>'
        '<stop offset="1" stop-color="#fff" stop-opacity="0"/></linearGradient>'
        '<linearGradient id="fadeBottom" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#fff" stop-opacity="0"/>'
        '<stop offset="1" stop-color="#fff"/></linearGradient>'
        '</defs>')


def screen(compact, H, dropdown=False):
    s = Svg()
    inner = W - 2 * PAD
    s.rect(0, 0, W, H, BG, 0)

    # Status bar
    s.text(20, 13, '9:41', 12, INK, 700)
    s.add(f'<g fill="{INK}"><path d="M342 18 L352 8 L352 18 Z"/><path d="M360 11 a10 10 0 0 1 14 0 l-7 7 z"/>'
          '<rect x="380" y="8" width="16" height="10" rx="2" fill="none" stroke="#182D42" stroke-width="1.4"/>'
          '<rect x="382" y="10" width="11" height="6" rx="1"/><rect x="396.5" y="11" width="1.6" height="4" rx="0.8"/></g>')

    # Header: two-tone brand + CLASSIFY (stores the classify folder; path not shown)
    y = 32
    s.text(PAD + 54, y + 28, 'Ring', 24, INK, 700, 'end', -0.2)
    s.text(PAD + 54, y + 28, 'Player', 24, BLUE, 700, 'start', -0.2)
    bw = 132; bx = PAD + inner - bw - M
    s.rect(bx, y + 4, bw, 48, BLUE, 14, ' filter="url(#lift)"')
    s.icon('folder', bx + 26, y + 28, WHITE, 18)
    s.text(bx + 42, y + 28, 'CLASSIFY', 13, WHITE, 600, 'start', 1.0)
    y += 56 + 8

    # Source folder: tap to open, chevron for the five recent folders
    s.rect(PAD, y, inner, 64, WHITE, 14, ' filter="url(#card)"')
    s.caption(PAD + 16, y + 21, 'SOURCE FOLDER · TAP TO OPEN')
    s.text(PAD + 16, y + 42, 'Music/Unsorted', 15, INK, 700)
    s.add(f'<rect x="{PAD + inner - 57}" y="{y + 16}" width="1" height="32" fill="{LINE}"/>')
    s.icon('chevron_down', PAD + inner - 28, y + 32, BLUE)
    source_y = y
    y += 64 + 12

    # Now playing
    now_h = 14 + 16 + 10 + 30 + 18 + 19 + 12 + 56 + 14
    s.rect(PAD, y, inner, now_h, WHITE, 14, ' filter="url(#card)"')
    cx, cw, cy = PAD + 16, inner - 32, y + 14
    for i, bh in enumerate((6, 10, 4)):
        s.rect(cx + i * 4, cy + 13 - bh, 2.4, bh, BLUE, 1)
    s.caption(cx + 16, cy + 8, 'NOW PLAYING', BLUE)
    s.text(cx + cw, cy + 8, '37 / 500', 12, MUTED, 400, 'end')
    cy += 26
    s.text(cx, cy + 15, 'The Northbound - Midnight Drive', 19, INK, 700, spacing=-0.2)
    cy += 48
    s.text(cx, cy + 9, '01:48', 14, INK, 700)
    s.text(cx + cw, cy + 9, '03:40', 14, MUTED, 400, 'end')
    cy += 31
    t = cw / 3
    s.button(cx, cy, t, 56, 'PREV', BG, BLUE)
    s.button(cx + t, cy, t, 56, 'PAUSE', BLUE, WHITE, 14, 700)
    s.button(cx + 2 * t, cy, t, 56, 'NEXT', BG, BLUE)
    y += now_h + 10

    # Volume
    t = inner / 3
    s.button(PAD, y, t, 56, 'VOL −', WHITE, INK)
    s.text(PAD + 1.5 * t, y + 28, '60%', 14, MUTED, 700, 'middle')
    s.button(PAD + 2 * t, y, t, 56, 'VOL +', WHITE, INK)
    y += 56 + 6

    # Icon toggles: genres/lyrics · sequence/random · one song/whole singer
    if compact:
        s.icon_button(PAD, y, t, 56, 'eye_off', BLUE, WHITE)
        s.icon_button(PAD + t, y, t, 56, 'shuffle', RED, WHITE)
        s.icon_button(PAD + 2 * t, y, t, 56, 'person', WHITE, TEAL)
    else:
        s.icon_button(PAD, y, t, 56, 'eye', WHITE, INK)
        s.icon_button(PAD + t, y, t, 56, 'repeat', WHITE, BLUE)
        s.icon_button(PAD + 2 * t, y, t, 56, 'people', TEAL, WHITE)
    y += 56 + 12

    # Bottom bar geometry (fixed above the gesture area)
    nav = 24
    bar_y = H - nav - 8 - 46
    log_h = 36
    log_y = bar_y - 4 - log_h

    if not compact:
        s.caption(PAD, y + 8, 'MOVE TO GENRE')
        s.caption(PAD + inner, y + 8, 'PLAYBACK CONTINUES', BLUE, 'end')
        y += 22
        half = inner / 2
        for i, g in enumerate(GENRES):
            ink, fill = GENRE_COLORS[i]
            s.button(PAD + (i % 2) * half, y + (i // 2) * 52, half, 52, g, fill, ink, 15, 700, 0.3)
        y += 5 * 52
    else:
        # Lyrics panel fills the space between the toggles and the log
        top, bottom = y - 4, log_y - 8
        s.rect(PAD, top, inner, bottom - top, WHITE, 14, ' filter="url(#card)"')
        s.caption(PAD + 16, top + 20, 'LYRICS', BLUE)
        s.caption(PAD + inner - 16, top + 20, 'LRC · SYNCED', MUTED, 'end')
        mid = (top + 34 + bottom) / 2
        current = 3
        for i, line in LYRICS:
            ly = mid + (i - current) * 31
            if ly < top + 40 or ly > bottom - 10:
                continue
            if i == current:
                s.text(W / 2, ly, line, 18, BLUE, 700, 'middle')
            else:
                s.text(W / 2, ly, line, 16, MUTED, 400, 'middle')
        s.rect(PAD + 1, top + 32, inner - 2, 28, 'url(#fadeTop)', 0)
        s.rect(PAD + 1, bottom - 30, inner - 2, 28, 'url(#fadeBottom)', 0)

    log = ('Moved back 3 tracks from metal' if compact else 'Moved 3 tracks by The Northbound to metal · Still playing')
    footer(s, H, log)

    if dropdown:
        # Recent-folders popup anchored to the chevron
        items = ['✓  Music/Unsorted', '     Music/Downloads/Albums', '     1A2B-3C4D:Music/Car',
                 '     Music/Live 2026', '     Music/Old phone']
        px, pw, py = PAD + inner - 236, 236, source_y + 58
        ph = 20 + 44 * (len(items) + 1)
        s.rect(px, py, pw, ph, WHITE, 10, ' filter="url(#pop)"')
        s.caption(px + 16, py + 18, 'RECENT FOLDERS')
        for i, it in enumerate(items):
            iy = py + 20 + 44 * i
            if i == 0:
                s.rect(px + 6, iy + 4, pw - 12, 36, '#E6F3F8', 8)
            s.text(px + 16, iy + 22, it, 14, BLUE if i == 0 else INK, 700 if i == 0 else 400)
        iy = py + 20 + 44 * len(items)
        s.add(f'<rect x="{px + 12}" y="{iy}" width="{pw - 24}" height="1" fill="{LINE}"/>')
        s.text(px + 16, iy + 22, 'Choose another folder…', 14, BLUE, 600)
    return '\n'.join(s.parts)


def footer(s, H, log, bar_h=46, log_h=36, size=12):
    """Log line + smaller bottom bar: DEL · RESTORE MOVE · RESTORE, fixed above the gesture area."""
    inner = W - 2 * PAD
    bar_y = H - 24 - 8 - bar_h
    log_y = bar_y - 4 - log_h
    c = log_y + log_h / 2
    s.rect(PAD, log_y, inner, log_h, LOG_BG, 14)
    s.add(f'<circle cx="{PAD + 18}" cy="{c}" r="7" fill="{LOG_INK}"/>'
          f'<path d="M{PAD + 14.5} {c:g} l2.5 2.5 l4.5 -5" fill="none" stroke="{LOG_BG}" '
          'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round"/>')
    s.text(PAD + 32, c, log, size, LOG_INK)
    t = inner / 3
    s.button(PAD, bar_y, t, bar_h, 'DEL', '#FCE8E9', '#AC3540', 12)
    s.button(PAD + t, bar_y, t, bar_h, 'RESTORE MOVE', '#EEE6FC', '#6B36C9', 12, 600, 0.4)
    s.button(PAD + 2 * t, bar_y, t, bar_h, 'RESTORE (3)', '#DDF3EF', TEAL, 12)
    s.rect(W / 2 - 54, H - 12, 108, 4, INK, 2)
    return log_y


LYRICS_LONG = LYRICS + [(8, 'Engine low and the window down'), (9, 'Every exit a sleeping town'),
                        (10, 'Turn it up when the chorus comes'), (11, 'Tapping time on the steering drum'),
                        (12, 'Morning waits at the end of the line'), (13, 'Midnight drive, and the night is mine')]


def screen_lyrics_expanded(H):
    """Proposal: in lyrics mode every control row shrinks so the lyrics panel takes the freed height.

    Header 56→44, source card 64→44 (one line), now-playing 189→114 (times sit beside the transport),
    volume + toggles merge into one 48 dp row, log 36→30, bottom bar 46→44. Touch targets stay ≥ 44 dp.
    """
    s = Svg()
    inner = W - 2 * PAD
    s.rect(0, 0, W, H, BG, 0)
    s.text(20, 13, '9:41', 12, INK, 700)
    s.add(f'<g fill="{INK}"><path d="M342 18 L352 8 L352 18 Z"/><path d="M360 11 a10 10 0 0 1 14 0 l-7 7 z"/>'
          '<rect x="380" y="8" width="16" height="10" rx="2" fill="none" stroke="#182D42" stroke-width="1.4"/>'
          '<rect x="382" y="10" width="11" height="6" rx="1"/><rect x="396.5" y="11" width="1.6" height="4" rx="0.8"/></g>')

    # Header, 44 dp: smaller brand and CLASSIFY
    y = 32
    s.text(PAD + 45, y + 22, 'Ring', 20, INK, 700, 'end', -0.2)
    s.text(PAD + 45, y + 22, 'Player', 20, BLUE, 700, 'start', -0.2)
    bw = 116; bx = PAD + inner - bw - M
    s.rect(bx, y + 2, bw, 40, BLUE, 12, ' filter="url(#lift)"')
    s.icon('folder', bx + 22, y + 22, WHITE, 16)
    s.text(bx + 36, y + 22, 'CLASSIFY', 12, WHITE, 600, 'start', 1.0)
    y += 44 + 6

    # Source folder, 44 dp single line: folder icon replaces the caption
    s.rect(PAD, y, inner, 44, WHITE, 12, ' filter="url(#card)"')
    s.icon('folder', PAD + 24, y + 22, BLUE, 18)
    s.text(PAD + 42, y + 22, 'Music/Unsorted', 14, INK, 700)
    s.add(f'<rect x="{PAD + inner - 49}" y="{y + 10}" width="1" height="24" fill="{LINE}"/>')
    s.icon('chevron_down', PAD + inner - 24, y + 22, BLUE, 20)
    y += 44 + 8

    # Now playing, 114 dp: caption, title, then times either side of the transport
    now_h = 114
    s.rect(PAD, y, inner, now_h, WHITE, 14, ' filter="url(#card)"')
    cx, cw, cy = PAD + 14, inner - 28, y + 10
    for i, bh in enumerate((5, 8, 3)):
        s.rect(cx + i * 4, cy + 11 - bh, 2.4, bh, BLUE, 1)
    s.caption(cx + 16, cy + 7, 'NOW PLAYING', BLUE)
    s.text(cx + cw, cy + 7, '37 / 500', 11, MUTED, 400, 'end')
    cy += 20
    s.text(cx, cy + 11, 'The Northbound - Midnight Drive', 16, INK, 700, spacing=-0.2)
    cy += 28
    s.text(cx, cy + 24, '01:48', 12, INK, 700)
    s.text(cx + cw, cy + 24, '03:40', 12, MUTED, 400, 'end')
    tx, tw = cx + 44, (cw - 88) / 3
    s.button(tx, cy, tw, 48, 'PREV', BG, BLUE, 12)
    s.button(tx + tw, cy, tw, 48, 'PAUSE', BLUE, WHITE, 13, 700)
    s.button(tx + 2 * tw, cy, tw, 48, 'NEXT', BG, BLUE, 12)
    y += now_h + 8

    # One 48 dp row: VOL− · 60% · VOL+ | lyrics · random · one song
    gap = 8
    t = (inner - gap) / 6
    s.button(PAD, y, t, 48, 'VOL −', WHITE, INK, 12)
    s.text(PAD + 1.5 * t, y + 24, '60%', 12, MUTED, 700, 'middle')
    s.button(PAD + 2 * t, y, t, 48, 'VOL +', WHITE, INK, 12)
    g = PAD + 3 * t + gap
    s.icon_button(g, y, t, 48, 'eye_off', BLUE, WHITE)
    s.icon_button(g + t, y, t, 48, 'shuffle', RED, WHITE)
    s.icon_button(g + 2 * t, y, t, 48, 'person', WHITE, TEAL)
    y += 48 + 8

    log_y = footer(s, H, 'Moved back 3 tracks from metal', bar_h=44, log_h=30, size=11)

    # Lyrics panel takes everything in between
    top, bottom = y, log_y - 8
    s.rect(PAD, top, inner, bottom - top, WHITE, 14, ' filter="url(#card)"')
    s.caption(PAD + 16, top + 20, 'LYRICS', BLUE)
    s.caption(PAD + inner - 16, top + 20, 'LRC · SYNCED', MUTED, 'end')
    mid = (top + 34 + bottom) / 2
    current = 6
    for i, line in LYRICS_LONG:
        ly = mid + (i - current) * 34
        if ly < top + 44 or ly > bottom - 44:
            continue
        if i == current:
            s.text(W / 2, ly, line, 19, BLUE, 700, 'middle')
        else:
            near = abs(i - current) == 1
            s.text(W / 2, ly, line, 17, INK if near else MUTED, 400, 'middle')
    s.rect(PAD + 1, top + 32, inner - 2, 32, 'url(#fadeTop)', 0)
    s.rect(PAD + 1, bottom - 56, inner - 2, 42, 'url(#fadeBottom)', 0)
    s.rect(PAD, bottom - 28, inner, 28, WHITE, 14)
    return '\n'.join(s.parts), top, bottom


def document(width, height, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" '
            f'viewBox="0 0 {width} {height}" font-family="{FONT}">\n{DEFS}\n{body}\n</svg>\n')


def framed(x, y, H, label, note, key, body):
    b = 10
    return (f'<text x="{x}" y="{y - 40}" font-size="20" font-weight="700" fill="{INK}" letter-spacing="1">{label}</text>'
            f'<text x="{x}" y="{y - 16}" font-size="13" fill="{MUTED}">{escape(note)}</text>'
            f'<rect x="{x - b}" y="{y - b}" width="{W + 2 * b}" height="{H + 2 * b}" rx="44" fill="#0F1C2A"/>'
            f'<svg x="{x}" y="{y}" width="{W}" height="{H}" viewBox="0 0 {W} {H}">'
            f'<clipPath id="clip{key}"><rect width="{W}" height="{H}" rx="34"/></clipPath>'
            f'<g clip-path="url(#clip{key})">{body}</g></svg>')


def main():
    H = 940
    (OUT / 'android12-full.svg').write_text(document(W, H, screen(False, H)), encoding='utf-8')
    (OUT / 'android12-compact.svg').write_text(document(W, H, screen(True, H)), encoding='utf-8')
    gap = 80
    bw, bh = 3 * W + 4 * gap, H + 200
    board = [f'<rect width="{bw}" height="{bh}" fill="#E0E8F0"/>',
             framed(gap, 120, H, 'CLASSIFY', 'Genres shown · whole-singer moves · sequential', 'a', screen(False, H)),
             framed(2 * gap + W, 120, H, 'LISTEN', 'Genres hidden · synced lyrics · random · one song', 'b', screen(True, H)),
             framed(3 * gap + 2 * W, 120, H, 'RECENT FOLDERS', 'Chevron beside SOURCE FOLDER · last five', 'c', screen(False, H, True))]
    (OUT / 'android12-ui-overview.svg').write_text(document(bw, bh, '\n'.join(board)), encoding='utf-8')

    # Proposal: lyrics mode expands the lyrics panel, current vs proposed
    lyr, top, bottom = screen_lyrics_expanded(H)
    (OUT / 'android12-lyrics-expanded.svg').write_text(document(W, H, lyr), encoding='utf-8')
    old_h = (940 - 24 - 8 - 46 - 4 - 36 - 8) - 497
    board = [f'<rect width="{bw}" height="{bh}" fill="#E0E8F0"/>',
             framed(gap, 120, H, 'CLASSIFY (UNCHANGED)', 'Eye open · genres shown · full-size controls', 'a', screen(False, H)),
             framed(2 * gap + W, 120, H, 'LYRICS · CURRENT', f'Eye closed · lyrics panel {old_h} dp tall', 'b', screen(True, H)),
             framed(3 * gap + 2 * W, 120, H, 'LYRICS · PROPOSED', f'Controls narrowed · lyrics panel {bottom - top:.0f} dp tall', 'c', lyr)]
    (OUT / 'android12-lyrics-proposal.svg').write_text(document(bw, bh, '\n'.join(board)), encoding='utf-8')
    print('Saved android12-full.svg, android12-compact.svg, android12-ui-overview.svg,'
          ' android12-lyrics-expanded.svg, android12-lyrics-proposal.svg')


if __name__ == '__main__':
    main()
