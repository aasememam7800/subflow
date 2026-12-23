# -*- coding: utf-8 -*-
"""الترتيب اللي بيمشي عليه الحفظ: ملف مؤقت بيتفرّغ، بيتحط مكان الهدف، وبعدين المجلد.

القاعدة دي كانت ملاحظة في كود: مفيش اختبار بيمسكها، فمسح الـfsync مكانش بيفشّل
حاجة. الاختبار بيسجّل النداءات نفسها من `os.fsync` و`os.replace` وبيتحقق من
الترتيب، فاللي يشيل خطوة يقع هنا.
"""
import os
import stat
import sys
import tempfile
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "tools"))

import atomic_write  # noqa: E402


class TheOrderTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "out.txt")
        self.events = []
        self._fsync = atomic_write.os.fsync
        self._replace = atomic_write.os.replace

    def tearDown(self):
        atomic_write.os.fsync = self._fsync
        atomic_write.os.replace = self._replace

    def record(self):
        def fsync(descriptor):
            mode = os.fstat(descriptor).st_mode
            self.events.append("dir" if stat.S_ISDIR(mode) else "file")
            return self._fsync(descriptor)

        def replace(source, destination):
            self.events.append("replace")
            return self._replace(source, destination)

        atomic_write.os.fsync = fsync
        atomic_write.os.replace = replace

    # ويندوز ما بيفتحش مجلد عشان يفلشه، فمزامنة المجلد there أفضل جهد. الاختبار
    # بيقول الترتيب اللي المنصة بتضمنه فعلًا، بدل ما يفشل على فرق موثّق.
    ORDER = ["file", "replace"] if os.name == "nt" else ["file", "replace", "dir"]

    def test_the_file_is_flushed_before_the_replace_and_the_folder_after(self):
        self.record()
        with atomic_write.atomic_write(self.path) as handle:
            handle.write("hello\n")
        self.assertEqual(self.events, self.ORDER,
                         "the write, the replace and the directory sync are not in "
                         "the order the guarantee needs: %r" % (self.events,))
        with open(self.path, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "hello\n")

    def test_the_path_variant_flushes_its_temp_before_the_replace(self):
        self.record()
        target = os.path.join(self.folder, "doc.docx")
        with atomic_write.atomic_path(target) as temp:
            with open(temp, "w", encoding="utf-8") as handle:
                handle.write("zip bytes")
        self.assertEqual(self.events, self.ORDER,
                         "the path variant does not flush its temp before replacing: %r"
                         % (self.events,))
        with open(target, encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "zip bytes")

    def test_a_failure_inside_the_block_writes_nothing_and_flushes_nothing(self):
        self.record()
        with self.assertRaises(RuntimeError):
            with atomic_write.atomic_write(self.path) as handle:
                handle.write("half")
                raise RuntimeError("stopped")
        self.assertNotIn("replace", self.events,
                         "a failed block still replaced the destination")
        self.assertFalse(os.path.exists(self.path))


if __name__ == "__main__":
    unittest.main(verbosity=2)
