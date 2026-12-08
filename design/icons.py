"""Shared 24x24 stroked icon paths, used by draw_svg.py and to write app/src/main/res/drawable/ic_*.xml."""
from pathlib import Path

ICONS = {
    'eye':      ['M2,12 C5,6.5 19,6.5 22,12 C19,17.5 5,17.5 2,12 Z', 'M9,12 a3,3 0 1,0 6,0 a3,3 0 1,0 -6,0'],
    'eye_off':  ['M2,12 C5,6.5 19,6.5 22,12 C19,17.5 5,17.5 2,12 Z', 'M9,12 a3,3 0 1,0 6,0 a3,3 0 1,0 -6,0', 'M4,4 L20,20'],
    'repeat':   ['M17,2 L21,6 L17,10', 'M3,11 V9 a3,3 0 0,1 3,-3 H21', 'M7,22 L3,18 L7,14', 'M21,13 V15 a3,3 0 0,1 -3,3 H3'],
    'shuffle':  ['M16,3 H21 V8', 'M4,20 L21,3', 'M21,16 V21 H16', 'M15,15 L21,21', 'M4,4 L9,9'],
    'person':   ['M9,7 a3,3 0 1,0 6,0 a3,3 0 1,0 -6,0', 'M5,21 a7,7 0 0,1 14,0'],
    'people':   ['M5,7 a3,3 0 1,0 6,0 a3,3 0 1,0 -6,0', 'M1,21 a7,7 0 0,1 14,0', 'M16,4 a3,3 0 0,1 0,6', 'M18,14 a6,6 0 0,1 5,7'],
    'folder':   ['M3,7 a2,2 0 0,1 2,-2 H9 L11,7 H19 a2,2 0 0,1 2,2 V17 a2,2 0 0,1 -2,2 H5 a2,2 0 0,1 -2,-2 Z'],
    'chevron_down': ['M6,9 L12,15 L18,9'],
}

def vector(paths):
    body = ''.join(
        f'\n    <path android:pathData="{d}" android:fillColor="#00000000" android:strokeColor="#FF000000"'
        ' android:strokeWidth="2" android:strokeLineCap="round" android:strokeLineJoin="round" />' for d in paths)
    return ('<vector xmlns:android="http://schemas.android.com/apk/res/android"\n'
            '    android:width="24dp" android:height="24dp" android:viewportWidth="24" android:viewportHeight="24">'
            f'{body}\n</vector>\n')

if __name__ == '__main__':
    res = Path(__file__).resolve().parent.parent / 'app/src/main/res/drawable'
    for name, paths in ICONS.items():
        (res / f'ic_{name}.xml').write_text(vector(paths), encoding='utf-8')
    print('Wrote', ', '.join(f'ic_{n}.xml' for n in ICONS))
