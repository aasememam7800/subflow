# -*- coding: utf-8 -*-
"""The benchmark fetches what a run needs, identifies itself, and says how it ran.

Three defects, each with its own test so a revert takes out one and not three:

1. `fetch.py` asked for packages with urllib's default user agent. argos-net
   answers that with 403 (measured: 403 for `Python-urllib/3.11`, 206 for a
   named agent), so the documented route died at the first package on a clean
   machine and the packages had to be fetched by hand.
2. It fetched every pinned pair whatever the run needed, and one failure aborted
   the whole fetch: an ar/en run pulled 162 MB of Korean and Japanese it never
   used, and a 403 on any one package lost the others.
3. `quality.py` left the thread count to CTranslate2 and recorded nothing, so
   the score depended on the machine that ran it. Measured on a reproduction:
   29.28 / 55.40 at the library default against 29.35 / 55.54 recorded, and
   29.35 / 55.53 at `--threads 1`. A score whose thread count is unstated has
   the same problem as a BLEU without its tokenizer.
"""
import importlib.util
import io
import os
import shutil
import sys
import tempfile
import unittest
import zipfile
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
BENCH = os.path.join(ROOT, "bench", "mt")
# the bench scripts import each other by bare name (`import runrecord`), which
# works when they are run from their own directory
if BENCH not in sys.path:
    sys.path.insert(0, BENCH)


def load(name):
    """Load a bench module by path: the directory is a set of scripts, not a package."""
    spec = importlib.util.spec_from_file_location("bench_" + name,
                                                  os.path.join(BENCH, name + ".py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


fetch = load("fetch")
table = load("table")
runrecord = load("runrecord")


class AFetchThatWorks(unittest.TestCase):
    def test_the_request_says_who_is_asking(self):
        """argos-net returns 403 to urllib's default agent; a named agent is served."""
        seen = {}

        class Response(object):
            def __init__(self):
                self.sent = False

            def read(self, size=-1):
                if self.sent:
                    return b""
                self.sent = True
                return b"package-bytes"

            def __enter__(self):
                return self

            def __exit__(self, *exc):
                return False

        def fake_urlopen(request, timeout=None):
            seen["request"] = request
            return Response()

        home = tempfile.mkdtemp(prefix="subflow-fetch-")
        self.addCleanup(shutil.rmtree, home, True)
        target = os.path.join(home, "pkg.argosmodel")
        with mock.patch("urllib.request.urlopen", fake_urlopen):
            fetch.download("https://argos-net.com/v1/translate-ar_en-1_0.argosmodel", target)
        request = seen["request"]
        if not hasattr(request, "get_header"):
            self.fail("the download asks for a bare URL with no headers, so it goes out "
                      "with urllib's default agent - the one argos-net answers with 403")
        agent = request.get_header("User-agent") or request.get_header("User-Agent")
        self.assertTrue(agent, "the request carries no user agent at all")
        self.assertNotIn("python-urllib", str(agent).lower(),
                         "urllib's default agent is the one argos-net refuses")
        self.assertEqual(agent, fetch.USER_AGENT)
        self.assertTrue(os.path.exists(target), "the package was not written")

    def test_only_the_pairs_the_run_needs_are_fetched(self):
        """An ar/en run must not download Korean and Japanese packages it never uses."""
        def fake_download(url, path, expected_sha256=""):
            asked.append(url.rsplit("/", 1)[-1])
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with zipfile.ZipFile(path, "w") as bundle:
                bundle.writestr("model/model.bin", b"weights")
            return path

        asked = []

        def attempt(pairs):
            """A fresh models folder each time, so "already there" cannot hide a fetch."""
            home = tempfile.mkdtemp(prefix="subflow-fetch-")
            self.addCleanup(shutil.rmtree, home, True)
            del asked[:]
            try:
                with mock.patch.object(fetch, "download", fake_download):
                    fetch.fetch_argos(home, pairs=pairs)
            except Exception:
                pass
            return list(asked)

        self.assertEqual(attempt({"ar_en"}), ["translate-ar_en-1_0.argosmodel"],
                         "the filter let other pairs through")
        self.assertEqual(attempt({"en_ko"}), ["translate-en_ko-1_1.argosmodel"])
        self.assertEqual(len(attempt(None)), 4,
                         "with no filter every pinned package is fetched")

    def test_one_failed_package_does_not_lose_the_others(self):
        """A 403 on one package used to abort the whole fetch."""
        home = tempfile.mkdtemp(prefix="subflow-fetch-")
        self.addCleanup(shutil.rmtree, home, True)

        def fake_download(url, path, expected_sha256=""):
            name = url.rsplit("/", 1)[-1]
            if "en_ko" in name:
                raise OSError("403")
            os.makedirs(os.path.dirname(path), exist_ok=True)
            with zipfile.ZipFile(path, "w") as bundle:
                bundle.writestr("model/model.bin", b"weights")
            return path

        try:
            with mock.patch.object(fetch, "download", fake_download):
                failed = fetch.fetch_argos(home, pairs={"ar_en", "en_ko"})
        except OSError as error:
            self.fail("one failed package aborted the whole fetch: %s" % error)
        self.assertEqual([name for name, _error in failed], ["en_ko"],
                         "the failure was not named")
        self.assertTrue(os.path.isdir(os.path.join(home, "argos-ar_en")),
                        "the package that worked was lost with the one that failed")


class TheRunSaysHowItRan(unittest.TestCase):
    def test_the_settings_travel_beside_the_hypotheses(self):
        """quality.py writes what it ran with; score.py reads it back."""
        home = tempfile.mkdtemp(prefix="subflow-run-")
        self.addCleanup(shutil.rmtree, home, True)
        out = os.path.join(home, "argos.ar-en.jsonl")
        io.open(out, "w", encoding="utf-8").write("")
        self.assertEqual(runrecord.run_settings(out), {},
                         "a run that recorded nothing must read as nothing, not as a default")
        runrecord.write_run_settings(out, {"engine": "argos", "pair": "ar-en", "threads": 1})
        self.assertEqual(runrecord.run_settings(out)["threads"], 1)

    def test_a_real_run_writes_the_settings_it_ran_with(self):
        """The wiring, not the helper: quality.py's own main, with the engine stubbed."""
        import types

        home = tempfile.mkdtemp(prefix="subflow-quality-")
        self.addCleanup(shutil.rmtree, home, True)
        data = os.path.join(home, "data")
        os.makedirs(data)
        io.open(os.path.join(data, "arb_Arab.devtest"), "w", encoding="utf-8").write(
            "\n".join(["جملة أولى", "جملة تانية"]))
        io.open(os.path.join(data, "eng_Latn.devtest"), "w", encoding="utf-8").write(
            "\n".join(["first", "second"]))
        out = os.path.join(home, "argos.ar-en.jsonl")

        class Engine(object):
            def translate(self, texts):
                return ["translated " + text for text in texts]

        stub = types.ModuleType("engines")
        stub.build = lambda *args, **kwargs: Engine()
        with mock.patch.dict(sys.modules, {"engines": stub}):
            quality = load("quality")
        argv = ["quality.py", "--models", os.path.join(home, "models"), "--data", data,
                "--engine", "argos", "--pair", "ar-en", "--threads", "1", "--out", out]
        with mock.patch.object(sys, "argv", argv):
            quality.main()
        settings = runrecord.run_settings(out)
        self.assertEqual(settings.get("threads"), 1,
                         "the run did not record the thread count it was given")
        self.assertEqual(settings.get("pair"), "ar-en")

    def test_the_table_states_the_thread_count_with_the_score(self):
        """The number and the setting it was measured at belong together."""
        stated = table.method_line({"argos.ar-en": {"threads": 1}})
        self.assertIn("Intra-op threads: 1", stated)
        self.assertIn("sacrebleu", stated)
        silent = table.method_line({"argos.ar-en": {"bleu": 29.35}})
        self.assertIn("do not record their intra-op thread count", silent)
        self.assertNotIn("Intra-op threads", silent)
        mixed = table.method_line({"argos.ar-en": {"threads": 1},
                                   "opus.ar-en": {"bleu": 7.11}})
        self.assertIn("Intra-op threads: 1", mixed)
        self.assertIn("opus.ar-en", mixed)


if __name__ == "__main__":
    unittest.main()
