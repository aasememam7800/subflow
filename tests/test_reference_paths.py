# -*- coding: utf-8 -*-
'''البوّابة: أي مسار اختبار في ملف مرجعي لازم يكون موجود.

تلات ملفات النهاردة كانت بتشاور على اختبارات اتنقلت، والـCI فضل أخضر في
التلاتة. الملف ده بيثبت إن البوّابة بتمسك الحالة دي، وإنها ما بتلمسش الحالات
اللي ليها معنى تاني: اسم اختبار بعد المسار، وسطر module: في allowlist بيسمّي
الوحدة اللي اتشالت.
'''
import os
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, 'tools'))

import check_reference_paths as gate  # noqa: E402


class ReferencePathTests(unittest.TestCase):
    def make(self, files):
        root = tempfile.mkdtemp()
        for name, text in files.items():
            path = os.path.join(root, name)
            folder = os.path.dirname(path)
            if folder and not os.path.isdir(folder):
                os.makedirs(folder)
            with open(path, 'w', encoding='utf-8') as handle:
                handle.write(text)
        return root

    def test_a_path_that_exists_passes(self):
        root = self.make({'tests/test_a.py': '',
                          'docs/parity-mapping.md': 'the behaviour is named by tests/test_a.py\n'})
        self.assertEqual(gate.check(root, ('docs/parity-mapping.md',)), [])

    def test_a_path_that_moved_fails_with_the_file_and_the_line(self):
        root = self.make({'docs/parity-mapping.md': 'first line\nsecond names tests/test_gone.py\n'})
        problems = gate.check(root, ('docs/parity-mapping.md',))
        self.assertEqual(problems, [('docs/parity-mapping.md', 2, 'tests/test_gone.py')])

    def test_a_test_name_after_the_path_is_ignored(self):
        root = self.make({'tests/test_a.py': '',
                          'tools/x.txt': 'named by tests/test_a.py::test_one and tests/test_a.py:12\n'})
        self.assertEqual(gate.check(root, ('tools/x.txt',)), [])

    def test_a_module_line_names_the_module_that_is_gone(self):
        root = self.make({'tools/merge_symbols_allowlist.txt':
                          'module: tests/test_deleted.py\nname: X\ndecision: dropped\nreason: gone\n'})
        self.assertEqual(gate.check(root, ('tools/merge_symbols_allowlist.txt',)), [])

    def test_a_reference_file_that_is_missing_is_reported(self):
        root = self.make({})
        self.assertEqual(gate.check(root, ('docs/nope.md',)),
                         [('docs/nope.md', 0, 'the reference file itself is missing')])

    def test_the_repository_reference_files_all_resolve(self):
        '''البوّابة نفسها على الشجرة دي: الملفات التلاتة وكل مسار فيها.'''
        self.assertEqual(gate.check(ROOT), [])


if __name__ == '__main__':
    unittest.main(verbosity=2)
