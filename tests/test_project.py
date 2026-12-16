# -*- coding: utf-8 -*-
"""اختبارات ملف المشروع: الحفظ والفتح والحفظ التلقائي والاسترجاع بعد انهيار."""

import json
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

import project  # noqa: E402

ARABIC = "مرحبا بالعالم، ده سطر ترجمة"


class ProjectFile(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "drama" + project.EXTENSION)
        self.addCleanup(shutil.rmtree, self.folder, True)

    def sample(self):
        data = project.new(settings={"translate_engine": "hymt"}, output_dir=self.folder)
        project.add_file(data, "/videos/ep1.mp4", "/videos/ep1.srt",
                         lines=[[0.0, 1.5, ARABIC], [1.5, 3.25, "second line"]])
        project.add_file(data, "/videos/ep2.mp4", lines=[])
        return data

    def test_a_saved_project_opens_the_same(self):
        data = self.sample()
        project.save(data, self.path)
        loaded = project.load(self.path)
        self.assertEqual(loaded["format"], project.FORMAT)
        self.assertEqual(loaded["version"], project.VERSION)
        self.assertEqual(len(loaded["files"]), 2)
        self.assertEqual(loaded["files"][0]["lines"][0][2], ARABIC)
        self.assertEqual(loaded["files"][0]["lines"][1][1], 3.25)
        self.assertEqual(loaded["settings"]["translate_engine"], "hymt")
        self.assertEqual(loaded["output_dir"], self.folder)

    def test_saving_leaves_no_temp_file(self):
        project.save(self.sample(), self.path)
        leftovers = [name for name in os.listdir(self.folder) if name.endswith(".tmp")]
        self.assertEqual(leftovers, [])

    def test_a_failed_replace_keeps_the_old_file(self):
        project.save(self.sample(), self.path)
        before = open(self.path, encoding="utf-8").read()
        changed = project.load(self.path)
        project.add_file(changed, "/videos/ep3.mp4")
        with mock.patch.object(project, "_retry", side_effect=OSError("locked")):
            with self.assertRaises(project.ProjectError):
                project.save(changed, self.path)
        self.assertEqual(open(self.path, encoding="utf-8").read(), before)
        self.assertEqual([n for n in os.listdir(self.folder) if n.endswith(".tmp")], [])

    def test_a_corrupt_file_says_so_plainly(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        with self.assertRaises(project.ProjectError) as caught:
            project.load(self.path)
        self.assertIn("not valid JSON", str(caught.exception))

    def test_a_missing_file_says_so_plainly(self):
        with self.assertRaises(project.ProjectError) as caught:
            project.load(os.path.join(self.folder, "nope" + project.EXTENSION))
        self.assertIn("not there", str(caught.exception))

    def test_a_newer_project_version_is_refused_by_name(self):
        data = self.sample()
        data["version"] = project.VERSION + 5
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        with self.assertRaises(project.ProjectError) as caught:
            project.load(self.path)
        message = str(caught.exception)
        self.assertIn(str(project.VERSION + 5), message)
        self.assertIn(str(project.VERSION), message)

    def test_a_foreign_json_file_is_refused(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump({"hello": "world"}, handle)
        with self.assertRaises(project.ProjectError) as caught:
            project.load(self.path)
        self.assertIn("not a SubFlow project", str(caught.exception))

    def test_a_broken_line_is_refused(self):
        data = self.sample()
        data["files"][0]["lines"].append(["not a time", 2, "x"])
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump(data, handle)
        with self.assertRaises(project.ProjectError) as caught:
            project.load(self.path)
        self.assertIn("non-numeric", str(caught.exception))

    def test_the_extension_is_recognised(self):
        self.assertTrue(project.is_project_file("a" + project.EXTENSION))
        self.assertTrue(project.is_project_file("A.SUBFLOW"))
        self.assertFalse(project.is_project_file("a.srt"))

    def test_summary_counts_files_and_lines(self):
        self.assertEqual(project.summary(self.sample()), "2 file(s), 2 line(s)")


class Autosave(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.mkdtemp()
        self.path = os.path.join(self.folder, "show" + project.EXTENSION)
        self.addCleanup(shutil.rmtree, self.folder, True)

    def sample(self, lines=1):
        data = project.new()
        project.add_file(data, "/v/ep1.mp4",
                         lines=[[0.0, 1.0, "line %d" % index] for index in range(lines)])
        return data

    def test_autosave_sits_next_to_the_project(self):
        self.assertEqual(project.autosave_path(self.path), self.path + ".autosave")

    def test_an_autosave_without_a_project_is_offered(self):
        project.save_autosave(self.sample(), self.path)
        self.assertEqual(project.newer_autosave(self.path),
                         project.autosave_path(self.path))

    def test_a_newer_autosave_is_offered_and_an_older_one_is_not(self):
        project.save(self.sample(1), self.path)
        autosave = project.autosave_path(self.path)
        project.save_autosave(self.sample(2), self.path)
        self.assertEqual(project.newer_autosave(self.path), autosave)
        # بعدين المشروع نفسه بيتحفظ بعد الحفظ التلقائي: مبقاش فيه شغل أحدث
        older = os.path.getmtime(autosave)
        os.utime(self.path, (older + 10, older + 10))
        self.assertEqual(project.newer_autosave(self.path), "")

    def test_an_autosave_written_in_the_same_instant_is_still_offered(self):
        # ويندوز ممكن يسجّل نفس اللحظة للمشروع والحفظ التلقائي: اللي اتكتب
        # آخر لازم يتعرض، وإلا شغل المستخدم بيضيع بعد انهيار
        project.save(self.sample(1), self.path)
        autosave = project.autosave_path(self.path)
        project.save_autosave(self.sample(1), self.path)
        stamp = os.path.getmtime(self.path)
        os.utime(autosave, (stamp, stamp))          # الملفين بقوا بنفس اللحظة
        self.assertEqual(project.newer_autosave(self.path), "")
        project.save_autosave(self.sample(2), self.path)   # نسخة أحدث اتكتبت
        self.assertEqual(project.newer_autosave(self.path), autosave)
        self.assertGreater(os.path.getmtime(autosave), stamp)

    def test_discarding_removes_the_autosave(self):
        project.save_autosave(self.sample(), self.path)
        self.assertTrue(project.discard_autosave(self.path))
        self.assertFalse(os.path.exists(project.autosave_path(self.path)))
        self.assertFalse(project.discard_autosave(self.path))

    def test_autosave_content_is_a_full_project(self):
        project.save_autosave(self.sample(3), self.path)
        recovered = project.load(project.autosave_path(self.path))
        self.assertEqual(project.line_count(recovered), 3)

    def test_no_autosave_means_nothing_to_offer(self):
        self.assertEqual(project.newer_autosave(self.path), "")


class LinesEditing(unittest.TestCase):
    def test_set_lines_replaces_one_file(self):
        data = project.new()
        project.add_file(data, "/v/a.mp4", lines=[[0, 1, "one"]])
        project.set_lines(data, 0, [[0, 2, "changed"], [2, 3, "second"]])
        self.assertEqual(project.line_count(data), 2)
        self.assertEqual(data["files"][0]["lines"][0][2], "changed")

    def test_set_lines_on_a_missing_file_says_which_position(self):
        data = project.new()
        with self.assertRaises(project.ProjectError) as caught:
            project.set_lines(data, 4, [])
        self.assertIn("4", str(caught.exception))

    def test_a_line_must_have_three_parts(self):
        with self.assertRaises(project.ProjectError):
            project._clean_line([0, 1])


if __name__ == "__main__":
    unittest.main()
