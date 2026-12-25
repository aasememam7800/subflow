import json, sys, types, unittest
# The real module, not an empty stub: a stub left in sys.modules becomes the
# diag every later module in the same run imports, and subtitles.read_subs
# calls diag.swallowed().
import diag  # noqa: F401
import hymt3

class FakeServer:
    base_url="http://127.0.0.1:9"; api_key="k"; port=9
    def _port_belongs_to_us(self):
        # العميل بيسأل قبل كل سطر مين ماسك البورت؛ الخادم الوهمي ده بتاعنا.
        return True
class Resp:
    def __init__(self, content): self.content=content
    def read(self): return json.dumps({"choices":[{"message":{"content":self.content}}]}).encode()
    def __enter__(self): return self
    def __exit__(self,*a): pass

class ContextTests(unittest.TestCase):
    def client(self, replies, prompts):
        def opener(req, timeout=None):
            prompts.append(json.loads(req.data.decode())["messages"][0]["content"])
            return Resp(replies.pop(0))
        return hymt3.HyMT3Client(FakeServer(), opener=opener)
    def test_context_included_and_count_kept(self):
        prompts=[]
        c=self.client(["أ","ب","ج"],prompts)
        out=c.translate_texts(["one","two","three"],"en","ar",context=True)
        self.assertEqual(out,["أ","ب","ج"])
        self.assertIn('"previous": "one"',prompts[1]); self.assertIn('"next": "three"',prompts[1])
    def test_context_off(self):
        prompts=[]; c=self.client(["أ"],prompts)
        c.translate_texts(["one"],"en","ar",context=False)
        self.assertNotIn("previous",prompts[0])
    def test_structure_break_retries_without_context(self):
        prompts=[]; c=self.client(["سطر\nسطر تاني","سليم","تمام"],prompts)
        out=c.translate_texts(["one","two"],"en","ar",context=True)
        self.assertEqual(out,["سليم","تمام"])
        self.assertNotIn("previous",prompts[1])
if __name__=="__main__": unittest.main()
