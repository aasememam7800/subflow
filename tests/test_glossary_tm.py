import sys, types, unittest
# The real module, not an empty stub: a stub left in sys.modules becomes the
# diag every later module in the same run imports, and subtitles.read_subs
# calls diag.swallowed().
import diag  # noqa: F401
import glossary_tm as g

class GlossaryTmTests(unittest.TestCase):
    def test_human_approval_required(self):
        with self.assertRaises(ValueError):
            g.make_entry("Ahmed","أحمد",origin="engine",approved_by="x")
        with self.assertRaises(ValueError):
            g.make_entry("Ahmed","أحمد")
    def test_scope_precedence_and_limit(self):
        entries=[g.make_entry("Cairo","القاهرة",scope="global",approved_by="a"),
                 g.make_entry("Cairo","القاهره",scope="film",approved_by="a")]
        matched=g.matching_entries("in Cairo today",entries)
        self.assertEqual(matched[0]["target"],"القاهره")
    def test_untouched_byte_identical(self):
        target="نص  كما هو\n"
        out,issues=g.apply_glossary("hello world",target,[])
        self.assertIs(out,target); self.assertEqual(issues,[])
    def test_mandatory_missing_quarantine_preferred_warning(self):
        entries=[g.make_entry("Cairo University","جامعة القاهرة",approved_by="a"),
                 g.make_entry("report","تقرير",kind="preferred",approved_by="a")]
        out,issues=g.apply_glossary("Cairo University report","مكان ما",entries)
        self.assertTrue(any(i["quarantine"] for i in issues))
        self.assertTrue(any(i["severity"]=="warning" for i in issues))
    def test_dnt_and_placeholder_names_only(self):
        entries=[g.make_entry("SubFlow","SubFlow",kind="dnt",approved_by="a"),
                 g.make_entry("Ahmed","أحمد",approved_by="a",name=True),
                 g.make_entry("report","تقرير",approved_by="a")]
        value,mapping=g.placeholder_names("Ahmed report SubFlow",entries)
        self.assertIn("report",value); self.assertNotIn("Ahmed",value)
        out,issues=g.apply_glossary("SubFlow","ساب فلو",entries)
        self.assertTrue(any(i["code"]=="glossary_dnt" for i in issues))
    def test_tm_human_only_cache_separate(self):
        tm=g.TranslationMemory()
        self.assertFalse(tm.store("hi","مرحبًا","en","ar",origin="engine",approved_by="a"))
        tm.cache_engine("hi","أهلًا","en","ar")
        self.assertIsNone(tm.lookup("hi","en","ar"))
        self.assertEqual(tm.lookup_cache("hi","en","ar"),"أهلًا")
        self.assertTrue(tm.store("hi","مرحبًا","en","ar",approved_by="a"))
        self.assertEqual(tm.lookup("hi","en","ar"),"مرحبًا")
        self.assertFalse(tm.store("yo","يو","en","ar",approved_by="a",qa_safe=False))
if __name__=="__main__": unittest.main()
