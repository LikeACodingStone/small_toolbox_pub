"""Make Cython-compiled methods usable as Qt slots.

PyQt drops surplus signal arguments (e.g. the bool of toggled/clicked) only when
the slot raises TypeError *without* a traceback, as a Python function does.
Cython records a traceback for argument errors, so PyQt aborts instead. Remove
that record from the argument-parsing wrappers; function bodies keep theirs.
"""
from pathlib import Path
import re

# A __pyx_pw_* definition, from its signature to the closing brace in column 0.
WRAPPER = re.compile(r'^static [^\n;]*\b__pyx_pw_\w+\([^;{]*\{.*?^\}', re.MULTILINE | re.DOTALL)
TRACEBACK = re.compile(r'^[ \t]*__Pyx_AddTraceback\(.*\);\n', re.MULTILINE)


def hide_argument_errors(c_file) -> int:
    """Rewrite one generated C file; return the number of records removed."""
    path = Path(c_file)
    removed = 0

    def strip(match):
        nonlocal removed
        body, count = TRACEBACK.subn('', match.group(0))
        removed += count
        return body

    path.write_text(WRAPPER.sub(strip, path.read_text(encoding='utf-8')), encoding='utf-8')
    return removed
