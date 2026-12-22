from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from cython_fixups import hide_argument_errors

C = '''static PyObject *__pyx_pw_1m_1f(PyObject *__pyx_self, PyObject *a); /*proto*/
static PyObject *__pyx_pw_1m_1f(PyObject *__pyx_self, 
PyObject *__pyx_args
) {
  __pyx_L3_error:;
  __Pyx_AddTraceback("m.f", __pyx_clineno, __pyx_lineno, __pyx_filename);
  return NULL;
}
static PyObject *__pyx_pf_1m_f(PyObject *__pyx_self) {
  __Pyx_AddTraceback("m.f", __pyx_clineno, __pyx_lineno, __pyx_filename);
}
'''


class FixupTests(unittest.TestCase):
    def test_only_argument_wrapper_loses_traceback(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'm.c'
            path.write_text(C)
            self.assertEqual(hide_argument_errors(path), 1)
            wrapper, body = path.read_text().split('static PyObject *__pyx_pf_')
            self.assertNotIn('AddTraceback', wrapper)
            self.assertIn('AddTraceback', body)


if __name__ == '__main__':
    unittest.main()
