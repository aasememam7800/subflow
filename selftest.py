# -*- coding: utf-8 -*-
"""SubFlow self-test - runs the real pipeline on generated files, no Windows needed.

    py -3.11 selftest.py

It never touches your own videos or your real output folder: everything happens
in a temporary folder, and the app is pointed at it before it is imported.
"""
import brand
import importlib.machinery
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)
SANDBOX = os.path.join(tempfile.gettempdir(), "subflow-selftest")
os.environ["LOCALAPPDATA"] = SANDBOX

# ---- a fake transcriber: the tests must not download a model or wait for one
class _Segment:
    def __init__(self, start, end, text):
        self.start, self.end, self.text = start, end, text
class _Info:
    duration = 6.0
    language = "ar"
    language_probability = 0.97
class _Model:
    mode = "ok"
    def __init__(self, size, **kwargs):
        pass
    def transcribe(self, path, **kwargs):
        if _Model.mode == "crash":
            raise RuntimeError("selftest: simulated crash")
        return iter([_Segment(0.4, 2.2, "السلام عليكم ورحمة الله"),
                     _Segment(2.4, 4.0, "this is the second line of the test"),
                     _Segment(4.1, 5.8, "and a third one here")]), _Info()
_fake = type(sys)("faster_whisper")
_fake.WhisperModel = _Model
_fake.__spec__ = importlib.machinery.ModuleSpec("faster_whisper", None)
sys.modules["faster_whisper"] = _fake

import video_clean as vc
import subtitles
import translate

RESULTS = []
MEDIA = os.path.join(SANDBOX, "media")


def check(name, function):
    try:
        detail = function()
        RESULTS.append((True, name, "" if detail is None else str(detail)[:70]))
    except Exception as error:
        RESULTS.append((False, name, "%s: %s" % (type(error).__name__, str(error)[:160])))


def settings(**over):
    base = dict(quality="small", device="cpu", language="auto", demucs=False,
                timing="fast", word_times=True, clean_video=False, audio_only=False,
                denoise=False, ui_language="ar", position="Bottom", font_color="White",
                translate_engine="google", auto_translate_to="off",
                open_output_after=False, auto_burn=False)
    base.update(over)
    return base


def job():
    return {"cancel": threading.Event(), "proc": None}


def run(command):
    return subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)


def ffmpeg(args):
    exe = vc.tool_path("ffmpeg") or "ffmpeg"
    return run([exe] + args)


def build_media():
    shutil.rmtree(SANDBOX, ignore_errors=True)
    os.makedirs(MEDIA, exist_ok=True)
    ffmpeg(["-y", "-v", "error", "-f", "lavfi", "-i", "color=c=black:size=640x360:rate=25:duration=6",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", os.path.join(MEDIA, "black.mp4")])
    ffmpeg(["-y", "-v", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=6",
            "-f", "lavfi", "-i", "sine=frequency=440:duration=6",
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest",
            os.path.join(MEDIA, "talk.mp4")])
    ffmpeg(["-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=5.4",
            "-c:a", "aac", os.path.join(MEDIA, "a.m4a")])
    ffmpeg(["-y", "-v", "error", "-i", os.path.join(MEDIA, "talk.mp4"),
            "-itsoffset", "0.6", "-i", os.path.join(MEDIA, "a.m4a"),
            "-map", "0:v", "-map", "1:a", "-c:v", "copy", "-c:a", "aac",
            os.path.join(MEDIA, "late.mp4")])
    ffmpeg(["-y", "-v", "error", "-f", "lavfi", "-i", "sine=frequency=440:duration=5",
            "-c:a", "libmp3lame", os.path.join(MEDIA, "song.mp3")])


def band(path, at=3.0):
    """Rows of bright pixels in one frame: where the burned text sits."""
    png = os.path.join(SANDBOX, "_frame.png")
    raw = os.path.join(SANDBOX, "_frame.raw")
    ffmpeg(["-y", "-v", "error", "-ss", str(at), "-i", path, "-frames:v", "1", png])
    ffmpeg(["-y", "-v", "error", "-i", png, "-f", "rawvideo", "-pix_fmt", "rgb24", raw])
    data = open(raw, "rb").read()
    width, height = 640, 360
    rows = []
    for y in range(height):
        base = y * width * 3
        bright = 0
        for x in range(width):
            i = base + x * 3
            if max(data[i], data[i + 1], data[i + 2]) > 90:
                bright += 1
        if bright > 3:
            rows.append(y)
    return (min(rows), max(rows)) if rows else None


# ------------------------------------------------------------------ tests
def t_times():
    assert vc.srt_time(3661.999) == "01:01:01,999", vc.srt_time(3661.999)
    assert vc.parse_time("01:02:03,500") == 3723.5
    srt = vc.build_srt([(0, 1.5, "a"), (2, 3.25, "b")])
    assert "00:00:00,000 --> 00:00:01,500" in srt
    return "ok"


def t_lines():
    ar = ("السلام عليكم ورحمة الله وبركاته اهلا وسهلا بكم في هذا الفيديو الجديد "
          "الذي نتحدث فيه عن كل شيء مهم جدا")[:108]
    en = ("this is a very long english line that keeps going and going with many "
          "words to fill the whole card and more")[:135]
    out = {}
    for family, text, length in (("arabic", ar, 4.0), ("latin", en, 5.0)):
        cues = subtitles.reflow([[0.0, length, text]], family)
        lines = max(cue[2].count("\n") + 1 for cue in cues)
        assert lines <= 2, "%s: %d lines" % (family, lines)
        words_in = len(text.split())
        words_out = sum(len(cue[2].replace("\n", " ").split()) for cue in cues)
        assert words_in == words_out, "%s lost words" % family
        out[family] = lines
    return out


def t_timings():
    got = subtitles.fix_timings([[0, 5, "a"], [2, 3, "b"], [3.5, 4, "c"]])
    assert abs(got[1][0] - 2.0) < 0.05, "cue at 2s moved to %.2f" % got[1][0]
    assert abs(got[2][0] - 3.5) < 0.05, "cue at 3.5s moved to %.2f" % got[2][0]
    return got


def t_srt_parse():
    text = "1\n00:00:01,000 --> 00:00:02,000\nfirst\n2\n00:00:03,000 --> 00:00:04,000\nsecond\n"
    rows = subtitles.parse_srt_text(text)
    assert len(rows) == 2, rows
    assert rows[0][2] == "first" and rows[1][2] == "second", rows
    return rows


def t_export_size():
    rows = [[0.0, 6.0, "Placed here"]]
    ass = os.path.join(SANDBOX, "x.ass")
    subtitles.write_ass(ass, rows, font="Arial", size=28, literal=True)
    srt = os.path.join(SANDBOX, "x.srt")
    subtitles.write_srt(srt, rows)
    burned = os.path.join(SANDBOX, "size_burn.mp4")
    ffmpeg(["-y", "-v", "error", "-i", os.path.join(MEDIA, "black.mp4"),
            "-vf", "subtitles=%s:force_style='FontName=Arial,FontSize=28'" % srt,
            "-frames:v", "1", os.path.join(SANDBOX, "size_burn.png")])
    ffmpeg(["-y", "-v", "error", "-i", os.path.join(MEDIA, "black.mp4"),
            "-vf", "subtitles=%s" % ass, "-frames:v", "1", os.path.join(SANDBOX, "size_ass.png")])
    def height(png):
        found = band(png, 0)
        return (found[1] - found[0]) if found else 0
    exported = height(os.path.join(SANDBOX, "size_ass.png"))
    rendered = height(os.path.join(SANDBOX, "size_burn.png"))
    assert exported and rendered and abs(exported - rendered) <= 3, \
        "export %dpx vs burn %dpx" % (exported, rendered)
    return (exported, rendered)


def t_media():
    assert vc.has_video_stream(os.path.join(MEDIA, "song.mp3")) is False
    assert vc.has_video_stream(os.path.join(MEDIA, "late.mp4")) is True
    offset, why = vc.probe_audio_offset(os.path.join(MEDIA, "late.mp4"))
    assert 0.4 < offset < 0.8, (offset, why)
    return round(offset, 3)


def t_transcribe():
    _Model.mode = "ok"
    result = vc.process_one(os.path.join(MEDIA, "talk.mp4"), settings(), job(),
                            lambda text: None, lambda *a, **k: None)
    srt = open(result[0], encoding="utf-8").read()
    assert "-->" in srt and "00:00:00,400" in srt, srt[:80]
    return os.path.basename(result[0])


def t_resume():
    _Model.mode = "crash"
    try:
        vc.process_one(os.path.join(MEDIA, "talk.mp4"), settings(), job(),
                       lambda text: None, lambda *a, **k: None)
    except Exception:
        pass
    _Model.mode = "ok"
    saved = os.path.join(vc.WORK_DIR, "audio.wav")
    assert os.path.exists(saved), "the audio was not kept for the next attempt"
    vc.process_one(os.path.join(MEDIA, "talk.mp4"), settings(), job(),
                   lambda text: None, lambda *a, **k: None)
    log = open(vc.RUN_LOG, encoding="utf-8").read() if vc.RUN_LOG else ""
    assert "Saved stages from an earlier attempt: True" in log, "the saved audio was not reused"
    return "reused"


def t_placement():
    srt = os.path.join(SANDBOX, "place.srt")
    open(srt, "w", encoding="utf-8").write("1\n00:00:01,000 --> 00:00:05,500\nPlaced here\n")
    found = {}
    for position in ("Bottom", "Top"):
        style = vc.burn_style(28, "#FFE066", position, 2, font="Arial")
        out = vc.burn_subs(os.path.join(MEDIA, "black.mp4"), srt, job(),
                           lambda text: None, style=style, top=(position == "Top"))
        found[position] = band(out)
    assert found["Bottom"] and found["Bottom"][0] > 200, found
    assert found["Top"] and found["Top"][1] < 110, found
    return found


def t_google_stop():
    calls = {"n": 0}
    def dead(url, params, timeout=30):
        calls["n"] += 1
        raise OSError("selftest: no network")
    old_fetch, old_sleep, old_delays = translate._fetch, translate._sleep, translate.RETRY_DELAYS
    translate._fetch = dead
    translate._sleep = lambda seconds, cancel=None: None
    translate.RETRY_DELAYS = (0,)
    try:
        try:
            translate.google_translate(["line %d" % i for i in range(40)], "en", "ar")
            raise AssertionError("it did not stop")
        except translate.EngineError:
            pass
        assert calls["n"] <= 12, "%d requests before stopping" % calls["n"]
        return calls["n"]
    finally:
        translate._fetch, translate._sleep, translate.RETRY_DELAYS = old_fetch, old_sleep, old_delays


def t_work_folder():
    burn = os.path.join(vc.WORK_DIR, "burn")
    os.makedirs(burn, exist_ok=True)
    open(os.path.join(burn, "subs.srt"), "w", encoding="utf-8").write("keep")
    _Model.mode = "ok"
    vc.process_one(os.path.join(MEDIA, "talk.mp4"), settings(), job(),
                   lambda text: None, lambda *a, **k: None)
    assert os.path.exists(os.path.join(burn, "subs.srt")), "another job's files were deleted"
    assert not os.path.exists(os.path.join(vc.WORK_DIR, "audio.wav")), "the audio was left behind"
    return "kept"


def t_audio_refused():
    srt = os.path.join(SANDBOX, "place.srt")
    before = set(os.listdir(vc.OUT_DIR)) if os.path.isdir(vc.OUT_DIR) else set()
    try:
        vc.burn_subs(os.path.join(MEDIA, "song.mp3"), srt, job(), lambda text: None)
        raise AssertionError("it burned an audio file")
    except RuntimeError:
        pass
    after = set(os.listdir(vc.OUT_DIR)) if os.path.isdir(vc.OUT_DIR) else set()
    assert before == after, "it left %s behind" % (after - before)
    return "refused"


def t_language():
    data = json.loads(open(os.path.join(HERE, "lang.json"), encoding="utf-8").read())
    assert set(data["ar"]) == set(data["en"]), "ar/en keys differ"
    return len(data["ar"])


def t_tool_mode():
    import runpy
    calls = []
    original = runpy.run_module
    runpy.run_module = lambda name, **k: calls.append(name)
    try:
        assert vc.run_tool_mode(["--pip", "install", "x"]) is True
        assert vc.run_tool_mode([]) is False
        assert calls == ["pip"], calls
    finally:
        runpy.run_module = original
    return calls


def main():
    print(brand.say("{product} self-test"))
    print("=" * 60)
    try:
        build_media()
    except Exception:
        print("Cannot make the test files - ffmpeg is needed for this test.")
        print(traceback.format_exc())
        return 2
    vc.start_log()
    checks = [("srt times and text", t_times),
              ("subtitle line limit", t_lines),
              ("subtitle timings", t_timings),
              ("reading an srt", t_srt_parse),
              ("export size matches the burn", t_export_size),
              ("audio and offset detection", t_media),
              ("transcription", t_transcribe),
              ("continuing after a crash", t_resume),
              ("burn placement (top and bottom)", t_placement),
              ("translation stops when offline", t_google_stop),
              ("work folder is not wiped", t_work_folder),
              ("audio is not burned", t_audio_refused),
              ("arabic and english strings", t_language),
              ("frozen tool mode", t_tool_mode)]
    for name, function in checks:
        check(name, function)
    for passed, name, detail in RESULTS:
        print("  %s  %-38s %s" % ("OK  " if passed else "FAIL", name, detail))
    failed = [item for item in RESULTS if not item[0]]
    print("=" * 60)
    print("%d tests, %d failed" % (len(RESULTS), len(failed)))
    return 1 if failed else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Exception:
        print(traceback.format_exc())
        sys.exit(3)
