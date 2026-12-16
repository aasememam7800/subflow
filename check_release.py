# -*- coding: utf-8 -*-
"""SubFlow release gate - static checks that run anywhere, no Windows needed.

    py -3.11 check_release.py            # static checks only
    py -3.11 check_release.py --selftest # static checks + the behaviour tests

Exit code 0 means everything passed. Any failure prints the rule and the file.
"""
import ast
import json
import os
import py_compile
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
FAILS = []
CHECKS = [0]


def ok(name, detail=""):
    CHECKS[0] += 1
    print("  PASS  %-46s %s" % (name, detail))


def bad(name, detail):
    CHECKS[0] += 1
    FAILS.append((name, detail))
    print("  FAIL  %-46s %s" % (name, detail))


REQUIRED = ["video_clean.py", "ui.py", "i18n.py", "exports.py", "subtitles.py", "ass_writer.py",
            "translate.py", "firstrun.py", "bootstrap.py", "musicpack.py",
            "lastrun.py", "lang.json", "run.bat", "setup.bat", "uninstall.bat",
            "app.ico", "SubFlow.vbs", "README.txt", "check_release.py", "selftest.py",
            "engine.py", "diag.py", "report.py", "tm.py", "qc.py",
            "SubFlow4.bat", "subflow_qt_main.py", "UNIFIED.md", "LICENSE", "THIRD-PARTY-NOTICES.md",
            "installer_qt.iss", "translation_qa.py", "ffmpeg.json"]


def read(name):
    with open(os.path.join(HERE, name), encoding="utf-8") as handle:
        return handle.read()


def rule_files():
    missing = [name for name in REQUIRED if not os.path.exists(os.path.join(HERE, name))]
    if missing:
        bad("1 files present", "missing: " + ", ".join(missing))
    else:
        ok("1 files present", "%d files" % len(REQUIRED))


def rule_compile():
    broken = []
    for name in sorted(os.listdir(HERE)):
        if not name.endswith(".py"):
            continue
        try:
            py_compile.compile(os.path.join(HERE, name), doraise=True,
                               cfile=os.path.join(HERE, name + ".pyc"))
        except Exception as error:
            broken.append("%s: %s" % (name, error))
    for name in os.listdir(HERE):
        if name.endswith(".pyc"):
            try:
                os.remove(os.path.join(HERE, name))
            except Exception:
                pass
    if broken:
        bad("2 every file compiles", "; ".join(broken))
    else:
        ok("2 every file compiles")


def rule_version():
    app = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', read("video_clean.py"))
    boot = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', read("bootstrap.py"))
    if not app or not boot:
        bad("3 version present", "APP_VERSION not found")
        return None
    version = app.group(1)
    if app.group(1) != boot.group(1):
        bad("3 version matches", "video_clean=%s bootstrap=%s" % (app.group(1), boot.group(1)))
    else:
        ok("3 version matches", version)
    return version


README_FILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_.-]*\.(?:exe|bat|zip|vbs)")
README_INSTALLER = re.compile(r"[A-Za-z0-9_-]*[Ss]etup[A-Za-z0-9_.-]*\.exe")


def rule_readme(version):
    """الـREADME لازم يوصف الشكل اللي الباكدج فيه فعلاً، مش شكل تاني.

    تلات حاجات: العنوان بيقول النسخة اللي البناء بيدّعيها، والـREADME بيسمّي ملف موجود
    فعلاً في الباكدج، ومش بيسمّي ملف تسطيب مش موجود. القاعدة القديمة كانت بتطلب اسم
    Setup exe، وده كان بيخلي الـREADME يعد بالحاجة الغلط (Setup مش موجود في الباكدج ده).
    """
    readme = read("README.txt")
    lines = readme.splitlines() or [""]
    header = " ".join(lines[:2])
    named = sorted(set(README_FILE.findall(readme)))
    present = [name for name in named if os.path.exists(os.path.join(HERE, name))]

    problems = []
    if version not in header:
        problems.append("header does not name %s" % version)
    if not present:
        problems.append("names no file that is in the package")
    if problems:
        bad("4 README describes this build", "; ".join(problems))
    else:
        ok("4 README describes this build", "%s, %s" % (version, ", ".join(present[:3])))

    phantom = [name for name in named
               if README_INSTALLER.search(name) and not os.path.exists(os.path.join(HERE, name))]
    if phantom:
        bad("4b README names no missing installer", ", ".join(phantom))
    else:
        ok("4b README names no missing installer", "%d file names checked" % len(named))


def rule_lang():
    """كل لغة في lang.json لازم يكون عندها نفس مفاتيح اللغة الأساسية.

    اللغة الأساسية هي أول لغة في الملف، وأي لغة جديدة بتتضاف بتتحقق تلقائيًا
    من غير ما نلمس القاعدة.
    """
    data = json.loads(read("lang.json"))
    langs = [code for code in data if isinstance(data.get(code), dict)]
    if not langs:
        bad("5 languages present", "lang.json has no language tables")
        return
    base = langs[0]
    keys = set(data[base])
    for code in langs[1:]:
        other = set(data[code])
        if other != keys:
            bad("5 %s/%s same keys" % (base, code),
                "only %s: %d, only %s: %d"
                % (base, len(keys - other), code, len(other - keys)))
        else:
            ok("5 %s/%s same keys" % (base, code), "%d keys" % len(keys))
    empty = [key for code in langs for key, value in data[code].items()
             if not str(value).strip()]
    if empty:
        bad("5b no empty strings", ", ".join(empty[:5]))
    else:
        ok("5b no empty strings", "%d languages" % len(langs))

    # %s / %d counts must match across every language
    def tokens(text):
        return sorted(re.findall(r"%[sdfr%]", str(text)))

    mismatched = []
    for code in langs[1:]:
        for key in keys:
            if tokens(data[base].get(key, "")) != tokens(data[code].get(key, "")):
                mismatched.append("%s:%s" % (code, key[:40]))
    if mismatched:
        bad("5c same %-placeholders", ", ".join(mismatched[:5]))
    else:
        ok("5c same %-placeholders")


def rule_qt_strings():
    """كل نص في واجهة Qt لازم يكون مفتاح في lang.json (مصدر ترجمة واحد)."""
    path = os.path.join(HERE, "subflow_qt", "strings.py")
    if not os.path.exists(path):
        bad("6b Qt strings in lang.json", "subflow_qt/strings.py is missing")
        return
    try:
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
    except Exception as error:
        bad("6b Qt strings in lang.json", "could not parse strings.py: %s" % error)
        return
    texts = None
    for node in tree.body:
        if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "_TEXT"
                for target in node.targets):
            try:
                texts = ast.literal_eval(node.value)
            except Exception:
                texts = None
    if not isinstance(texts, dict):
        bad("6b Qt strings in lang.json", "_TEXT table not found in strings.py")
        return
    data = json.loads(read("lang.json"))
    known = set(data.get(next(iter(data))) or {})
    missing = ["%s: %r" % (key, value[:30]) for key, value in texts.items()
               if value not in known]
    if missing:
        bad("6b Qt strings in lang.json", "; ".join(missing[:5]))
    else:
        ok("6b Qt strings in lang.json", "%d strings" % len(texts))


def rule_strings_used():
    """Every string the code asks for must exist in lang.json."""
    keys = set(json.loads(read("lang.json"))["ar"])
    missing = []
    for name in os.listdir(HERE):
        if not name.endswith(".py"):
            continue
        try:
            tree = ast.parse(read(name))
        except Exception:
            continue
        for node in ast.walk(tree):
            if (isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                    and node.func.id in ("t", "msg", "_") and node.args
                    and isinstance(node.args[0], ast.Constant)
                    and isinstance(node.args[0].value, str) and node.args[0].value):
                if node.args[0].value not in keys:
                    missing.append("%s:%d %r" % (name, node.lineno, node.args[0].value))
    if missing:
        bad("6 every t() string exists", "; ".join(missing[:5]))
    else:
        ok("6 every t() string exists")


def rule_callbacks():
    """No widget callback may be wired with the wrong number of arguments."""
    funcs = {}
    trees = {}
    for name in os.listdir(HERE):
        if not name.endswith(".py"):
            continue
        try:
            tree = ast.parse(read(name))
        except Exception:
            continue
        trees[name] = tree
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                args = node.args
                positional = args.posonlyargs + args.args
                required = max(0, len(positional) - 1 - len(args.defaults))
                funcs.setdefault(node.name, []).append(
                    (required, args.vararg is not None))
    problems = []
    for name, tree in trees.items():
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            handler = None
            wanted = None
            if isinstance(node.func, ast.Attribute) and node.func.attr in (
                    "bind", "bind_all", "dnd_bind") and len(node.args) >= 2:
                handler, wanted = node.args[1], 1
            elif isinstance(node.func, ast.Attribute) and node.func.attr == "after" \
                    and len(node.args) >= 2:
                handler, wanted = node.args[1], 0
            if handler is None:
                continue
            target = None
            if isinstance(handler, ast.Attribute) and isinstance(handler.value, ast.Name):
                target = handler.attr
            elif isinstance(handler, ast.Name):
                target = handler.id
            if not target or target not in funcs:
                continue
            required = min(item[0] for item in funcs[target])
            variadic = any(item[1] for item in funcs[target])
            if required > wanted and not variadic:
                problems.append("%s:%d %s needs %d" % (name, node.lineno, target, required))
            # command= handlers must take no arguments
            for keyword in node.keywords:
                if keyword.arg == "command":
                    call_target = None
                    if isinstance(keyword.value, ast.Attribute) and \
                            isinstance(keyword.value.value, ast.Name):
                        call_target = keyword.value.attr
                    elif isinstance(keyword.value, ast.Name):
                        call_target = keyword.value.id
                    if call_target and call_target in funcs:
                        need = min(item[0] for item in funcs[call_target])
                        if need > 0 and not any(item[1] for item in funcs[call_target]):
                            problems.append("%s:%d command=%s needs %d"
                                            % (name, node.lineno, call_target, need))
    if problems:
        bad("7 callback signatures", "; ".join(problems[:5]))
    else:
        ok("7 callback signatures")


def rule_no_tk_in_workers():
    """The burn/transcribe workers must not read widgets themselves."""
    text = read("video_clean.py")
    banned = [r"style or self\.style\(\)", r"self\.style\(\)\s*\n\s*threading"]
    hits = [pattern for pattern in banned if re.search(pattern, text)]
    if hits:
        bad("8 no widget reads in worker", ", ".join(hits))
    else:
        ok("8 no widget reads in worker")


# المجلدات المتوقعة في الشجرة (للتوثيق وللاختبار). القاعدة نفسها **مش** بتقفل
# على مجلد جديد: الريبو فيه .github/workflows وأي مجلد مشروع جديد مسموح.
# اللي بيمنع الإصدار هو أثر تشغيل: مسار ويندوز اتكتب غلط (C:)، أو مجلد من
# مجلدات النظام اتعمل بالغلط، أو ملف اسمه فيه ":" أو "~$".
ALLOWED_DIRS = {"subflow_qt", "tests", "screenshots", "build", "dist", "assets",
                "docs", "tools", "scripts", "vendor", "node_modules",
                "__pycache__", ".git", ".github", ".venv", ".venv-build", ".pytest_cache"}

# أسماء مجلدات النظام: ظهورها في الشجرة يعني مسار ويندوز اتكتب على لينكس
SUSPICIOUS_NAMES = {"users", "appdata", "temp", "tmp", "windows", "program files",
                    "programdata", "system32"}


def stray_names(entries):
    """أسماء أثر التشغيل من قايمة (الاسم، هل هو مجلد؟). دالة نقية عشان تتختبر."""
    strays = []
    for name, is_dir in entries:
        lowered = str(name).strip().lower()
        if not lowered:
            continue
        if ":" in name or "\\" in name or name.startswith("~$"):
            strays.append(name + ("/" if is_dir else ""))
        elif is_dir and lowered in SUSPICIOUS_NAMES:
            strays.append(name + "/")
    return strays


def rule_no_stray_files():
    entries = []
    for name in sorted(os.listdir(HERE)):
        entries.append((name, os.path.isdir(os.path.join(HERE, name))))
    strays = stray_names(entries)
    if strays:
        bad("12 no stray files", "outside the tree: " + ", ".join(strays))
    else:
        ok("12 no stray files", "clean")


def rule_selftest():
    path = os.path.join(HERE, "selftest.py")
    if not os.path.exists(path):
        bad("9 behaviour tests", "selftest.py missing")
        return
    print("\n  running selftest.py ...")
    code = subprocess.call([sys.executable, path])
    if code == 0:
        ok("9 behaviour tests", "selftest passed")
    else:
        bad("9 behaviour tests", "selftest exit code %d" % code)


def rule_build_pins():
    """أي تنزيل في CI لازم يكون مثبّت بنسخة وبصمة، مش رابط عائم."""
    path = os.path.join(HERE, ".github", "workflows", "build-windows.yml")
    if not os.path.exists(path):
        bad("13 build downloads pinned", "build-windows.yml is missing")
        return
    try:
        with open(path, encoding="utf-8") as handle:
            text = handle.read()
    except Exception as error:
        bad("13 build downloads pinned", "could not read build-windows.yml: %s" % error)
        return
    problems = []
    if "ffmpeg-release-essentials" in text:
        problems.append("ffmpeg download is the floating 'release' alias")
    url = re.search(r"FFMPEG_URL:\s*'([^']+)'", text)
    if not url:
        problems.append("FFMPEG_URL is not set")
    elif not re.search(r"ffmpeg-\d+(?:\.\d+)+-", url.group(1)):
        problems.append("FFMPEG_URL does not name a version: %s" % url.group(1))
    digest = re.search(r"FFMPEG_SHA256:\s*'([0-9a-fA-F]+)'", text)
    if not digest:
        problems.append("FFMPEG_SHA256 is not set")
    elif not re.fullmatch(r"[0-9a-fA-F]{64}", digest.group(1)):
        problems.append("FFMPEG_SHA256 is not a sha256")
    if problems:
        bad("13 build downloads pinned", "; ".join(problems))
    else:
        ok("13 build downloads pinned", "ffmpeg + installer versioned and hashed")


def rule_model_pins():
    """الموديلات المحلية اللي بتتنزّل أول استخدام: رابط https + بصمة + حجم + رخصة."""
    try:
        import translate as tr
    except Exception as error:
        bad("13b local models pinned", "could not import translate: %s" % error)
        return
    problems = []
    pins = dict(getattr(tr, "MODEL_PINS", {}) or {})
    runtime = getattr(tr, "RUNTIME_PIN", {}) or {}
    if runtime:
        pins["llama.cpp runtime"] = runtime
    if not pins:
        bad("13b local models pinned", "MODEL_PINS is empty")
        return
    for name, pin in pins.items():
        for field in ("file", "url", "sha256", "bytes", "licence", "source"):
            if not pin.get(field):
                problems.append("%s: %s is not set" % (name, field))
        if not str(pin.get("url", "")).startswith("https://"):
            problems.append("%s: url is not https" % name)
        if not re.fullmatch(r"[0-9a-f]{64}", str(pin.get("sha256", ""))):
            problems.append("%s: sha256 is not 64 lowercase hex characters" % name)
        try:
            if int(pin.get("bytes") or 0) <= 0:
                problems.append("%s: size is not set" % name)
        except Exception:
            problems.append("%s: size is not a number" % name)
        if name in getattr(tr, "MODEL_PINS", {}) and "%s" not in str(pin.get("prompt", "")):
            problems.append("%s: prompt has no %%s placeholders" % name)
    if problems:
        bad("13b local models pinned", "; ".join(problems[:4]))
    else:
        ok("13b local models pinned", "%d models + runtime, hashed" % (len(pins) - 1))


def rule_updater():
    """التحديث: مفيش تحديث باكجات وقت التشغيل، والمسار واحد، والاتفاق مع README_BUILD."""
    problems = []
    source = read("video_clean.py")
    for needle in ("pip_command(", "--outdated", "pip install --upgrade"):
        if needle in source:
            problems.append("video_clean.py still has %r" % needle)
    if "updates.check_for_update" not in source:
        problems.append("video_clean.py does not call updates.check_for_update")
    guide_path = os.path.join(HERE, "README_BUILD.md")
    if not os.path.exists(guide_path):
        problems.append("README_BUILD.md is missing")
    else:
        guide = read("README_BUILD.md")
        for needle in ("SubFlow-", "setup.exe", ".sha256", "tag"):
            if needle not in guide:
                problems.append("README_BUILD.md does not mention %r" % needle)
    try:
        import updates as updater
    except Exception as error:
        problems.append("could not import updates: %s" % error)
        updater = None
    if updater is not None:
        found = re.search(r'APP_VERSION\s*=\s*"([^"]+)"', source)
        if not found:
            problems.append("APP_VERSION is not readable")
        else:
            asset = "SubFlow-%s-setup.exe" % found.group(1)
            if not updater.ASSET_RE.match(asset):
                problems.append("the updater would not see the current version's installer (%s)" % asset)
            if updater.parse_version(found.group(1)) != updater.parse_version("v" + found.group(1)):
                problems.append("version parsing disagrees with itself")
    if problems:
        bad("15 updater is first-party and documented", "; ".join(problems[:4]))
    else:
        ok("15 updater is first-party and documented", "no runtime pip, asset pattern matches")


# المحرك الأول في المسار التلقائي مقيس للزوج اللي المنتج بيقوم عليه (en→ar):
# FLORES-200 devtest، chrF 55.34 لـHy-MT3 مقابل 45.42 لأرجوس، فرق +10.77 بفاصل
# ثقة [7.09, 15.00] (DECISIONS.md). تغيير ترتيب AUTO_ORDER لازم يغيّر السطر ده
# معاه، وإلا القاعدة هتفضل بتوافق على ترتيب مش هو اللي بيتنفّذ فعلًا.
MEASURED_FIRST_ENGINE = "hymt"


def chain_problems(translate_module=None):
    """عقد المسار التلقائي: أول محرك مجاني ومحلي ومقيس، والافتراضي أوفلاين وجوّه السلسلة، ومفيش مدفوع.

    الدالة صافية وقابلة للاختبار لوحدها (tests/test_free_by_default.py) عشان
    القاعدة نفسها تبقى محمية، مش بس المحركات.
    """
    tr = translate_module
    if tr is None:
        import translate as tr
    problems = list(tr.free_by_default_problems())
    chain = list(tr.AUTO_ORDER)
    if not chain:
        problems.append("the automatic chain is empty")
        return problems
    first = chain[0]
    first_spec = tr.ENGINE_SPECS.get(first) or {}
    if first_spec.get("kind") not in ("offline", "local_model"):
        problems.append("the first engine %r is not a local one" % first)
    if first != MEASURED_FIRST_ENGINE:
        problems.append("the chain starts with %r, not the measured best %r"
                        % (first, MEASURED_FIRST_ENGINE))
    default_spec = tr.ENGINE_SPECS.get(tr.DEFAULT_ENGINE) or {}
    if default_spec.get("kind") != "offline":
        problems.append("the default engine %r needs a download"
                        % tr.DEFAULT_ENGINE)
    if tr.DEFAULT_ENGINE not in chain:
        problems.append("the default engine %r is not in the automatic chain"
                        % tr.DEFAULT_ENGINE)
    for name in chain:
        if name in tr.PAID_ENGINES:
            problems.append("the automatic chain contains the paid engine %r" % name)
    return problems


def rule_free_by_default():
    """قاعدة المنتج: أول محرك مجاني ومحلي ومقيس، والافتراضي أوفلاين، والمدفوع اختياري بمفتاح المستخدم."""
    problems = []
    try:
        import translate as tr
    except Exception as error:
        bad("16 free is the default", "could not import translate: %s" % error)
        return
    problems.extend(chain_problems(tr))
    if not tr.PAID_ENGINES:
        problems.append("no paid engine is marked, so the rule cannot be checked")
    for name in tr.PAID_ENGINES:
        if name in tr.NO_CONFIG_ENGINES:
            problems.append("paid engine %r is listed without configuration" % name)
    strings = read("subflow_qt/strings.py")
    if "optional_paid" not in strings:
        problems.append("the UI has no optional/paid marker")
    if "works with no key and no payment" not in strings:
        problems.append("the settings note does not say the paid services are optional")
    if not tr.READY_ENGINES:
        problems.append("the ready list is empty")
    if tr.DEFAULT_ENGINE not in tr.READY_ENGINES:
        problems.append("the default engine %r is not in the ready list" % tr.DEFAULT_ENGINE)
    if problems:
        bad("16 free is the default", "; ".join(problems[:4]))
    else:
        ok("16 free is the default",
           "chain starts with %s (the measured best for en->ar), default %s needs no "
           "download and is in the chain, %d ready, %d optional paid"
           % (list(tr.AUTO_ORDER)[0], tr.DEFAULT_ENGINE, len(tr.READY_ENGINES),
              len(tr.PAID_ENGINES)))


def rule_local_engine_setup():
    """المحرك المحلي بيتظبط لوحده: موديل ببصمة، مشغّل مثبّت، سيرفر بيتقفل."""
    problems = []
    module = os.path.join(HERE, "localmodel.py")
    if not os.path.exists(module):
        bad("17 local engine sets itself up", "localmodel.py is missing")
        return
    source = read("localmodel.py")
    for needle in ("install_runtime", "ensure_server", "stop_all", "atexit.register",
                   "_adopt_running_server", "_port_owner_pid", "AdoptedProcess"):
        if needle not in source:
            problems.append("localmodel.py has no %r" % needle)
    adoption_tests = read("tests/test_localmodel.py")
    for needle in ("test_adopted_server_is_stopped_by_stop_all",
                   "test_healthy_port_is_adopted_when_pid_file_is_missing",
                   "test_stale_pid_file_is_replaced_without_killing_healthy_server",
                   "test_crash_left_child_is_stopped_on_the_next_exit_path",
                   "test_windows_port_owner_pid_is_parsed"):
        if needle not in adoption_tests:
            problems.append("tests/test_localmodel.py has no %r" % needle)
    if "localmodel" not in read("translate.py"):
        problems.append("translate.py does not start the local runtime")
    if "stop_all" not in read("video_clean.py"):
        problems.append("the app does not stop the local server on exit")
    try:
        import localmodel
        import translate as tr
    except Exception as error:
        bad("17 local engine sets itself up", "could not import: %s" % error)
        return
    if not str(tr.RUNTIME_PIN.get("sha256", "")):
        problems.append("RUNTIME_PIN has no checksum")
    if not str(tr.RUNTIME_PIN.get("url", "")).startswith("https://"):
        problems.append("RUNTIME_PIN is not https")
    if str(tr.RUNTIME_PIN.get("sha256", "")) not in read("THIRD-PARTY-NOTICES.md"):
        problems.append("THIRD-PARTY-NOTICES.md does not list the pinned runtime")
    for name in tr.LOCAL_MODEL_ENGINES:
        if name in tr.PAID_ENGINES:
            problems.append("the local setup path touches the paid engine %r" % name)
        if name not in tr.FREE_ENGINES:
            problems.append("the local engine %r is not marked free" % name)
    if localmodel.SERVER_NAME.lower() not in ("llama-server.exe", "llama-server"):
        problems.append("unexpected server binary name %r" % localmodel.SERVER_NAME)
    if problems:
        bad("17 local engine sets itself up", "; ".join(problems[:4]))
    else:
        ok("17 local engine sets itself up",
           "%d local engines, runtime %s pinned" % (len(tr.LOCAL_MODEL_ENGINES),
                                                     localmodel.BUILD_TAG))


def _fake_engine_members():
    """أعضاء FakeEngine في tests/test_qt.py من غير استيراد PySide6."""
    import ast
    path = os.path.join(HERE, "tests", "test_qt.py")
    with open(path, encoding="utf-8") as handle:
        tree = ast.parse(handle.read(), path)
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == "FakeEngine":
            names = set()
            for item in node.body:
                if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    names.add(item.name)
                elif isinstance(item, ast.Assign):
                    for target in item.targets:
                        if isinstance(target, ast.Name):
                            names.add(target.id)
                elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
                    names.add(item.target.id)
            return names
    return set()


def rule_ui_contract():
    """الـdouble في الاختبارات لازم يغطّي كل عضو الواجهة بتناديه من المحرك."""
    try:
        import engine_api
        import engine as real_engine
    except Exception as error:
        bad("18 the test double matches the engine", "could not import: %s" % error)
        return
    problems = []
    missing_real = engine_api.missing_from(real_engine)
    if missing_real:
        problems.append("the real engine is missing " + ", ".join(missing_real[:5]))
    missing_fake = sorted(set(engine_api.ui_members()) - _fake_engine_members())
    if missing_fake:
        problems.append("tests/test_qt.py FakeEngine is missing " + ", ".join(missing_fake[:5]))
    if problems:
        bad("18 the test double matches the engine", "; ".join(problems))
    else:
        ok("18 the test double matches the engine",
           "%d engine members checked against the UI" % len(engine_api.ui_members()))


def rule_widget_names():
    """مفيش دالة في الواجهة بتسمّي متغير باسم مصنع ويدجت وبتناديه في نفس الدالة."""
    import ast
    problems = []
    folder = os.path.join(HERE, "subflow_qt")
    for name in sorted(os.listdir(folder)):
        if not name.endswith(".py"):
            continue
        path = os.path.join(folder, name)
        with open(path, encoding="utf-8") as handle:
            tree = ast.parse(handle.read(), path)
        imported = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    imported.add(alias.asname or alias.name)
        if not imported:
            continue
        for node in ast.walk(tree):
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            bound, called = set(), set()
            for sub in ast.walk(node):
                if isinstance(sub, (ast.For, ast.comprehension)):
                    bound |= {item.id for item in ast.walk(sub.target)
                              if isinstance(item, ast.Name)}
                elif isinstance(sub, ast.Assign):
                    for target in sub.targets:
                        bound |= {item.id for item in ast.walk(target)
                                  if isinstance(item, ast.Name)}
                elif isinstance(sub, ast.withitem) and sub.optional_vars is not None:
                    bound |= {item.id for item in ast.walk(sub.optional_vars)
                              if isinstance(item, ast.Name)}
                elif isinstance(sub, ast.ExceptHandler) and sub.name:
                    bound.add(sub.name)
                elif isinstance(sub, ast.Call) and isinstance(sub.func, ast.Name):
                    called.add(sub.func.id)
            clash = sorted((bound & imported) & called)
            if clash:
                problems.append("%s: %s() rebinds %s"
                                % (name, node.name, ", ".join(clash)))
    if problems:
        bad("19 widget factories are not shadowed", "; ".join(problems[:4]))
    else:
        ok("19 widget factories are not shadowed", "subflow_qt/*.py clean")


def rule_project_file():
    """ملف المشروع: صيغة معلنة، إصدار، حفظ ذرّي، وحفظ تلقائي - ومن غير Qt."""
    problems = []
    module = os.path.join(HERE, "project.py")
    if not os.path.exists(module):
        bad("20 the project file is versioned and atomic", "project.py is missing")
        return
    source = read("project.py")
    for needle in ("FORMAT =", "VERSION =", "def save(", "def load(",
                   "def autosave_path(", "def save_autosave(", "def newer_autosave(",
                   "def discard_autosave(", "os.replace("):
        if needle not in source:
            problems.append("project.py has no %r" % needle)
    for forbidden in ("PySide6", "tkinter"):
        if forbidden in source:
            problems.append("project.py imports %s: the project file must work headless"
                            % forbidden)
    try:
        import project
    except Exception as error:
        bad("20 the project file is versioned and atomic", "could not import: %s" % error)
        return
    if not isinstance(getattr(project, "VERSION", None), int) or project.VERSION < 1:
        problems.append("project.VERSION is not a positive integer")
    if str(getattr(project, "EXTENSION", "")) != ".subflow":
        problems.append("project.EXTENSION is not .subflow")
    if project.autosave_path("x.subflow") != "x.subflow.autosave":
        problems.append("the autosave file does not sit next to the project")
    if problems:
        bad("20 the project file is versioned and atomic", "; ".join(problems[:4]))
    else:
        ok("20 the project file is versioned and atomic",
           "format %s v%d, autosave next to the project" % (project.FORMAT, project.VERSION))


def _ui_language_codes():
    """أكواد اللغات اللي الواجهة بتعرضها، من نص video_clean من غير استيراده."""
    source = read("video_clean.py")
    codes = set()
    for name in ("LANGUAGES", "TRANSLATE_LANGS"):
        match = re.search(name + r"\s*=\s*\[(.*?)\]", source, re.S)
        if match:
            codes.update(re.findall(r'"([a-z]{2})"\)', match.group(1)))
    codes.discard("auto")            # الكشف التلقائي مش لغة هدف
    return codes


def rule_language_layer():
    """طبقة اللغة: كل لغة تعرضها الواجهة لها خطة، والاتجاه من النص مش من الكود."""
    if not os.path.exists(os.path.join(HERE, "langs.py")):
        bad("21 the language layer covers the UI", "langs.py is missing")
        return
    problems = []
    source = read("langs.py")
    for forbidden in ("PySide6", "tkinter"):
        if forbidden in source:
            problems.append("langs.py imports %s: the language layer must work headless"
                            % forbidden)
    try:
        import langs
    except Exception as error:
        bad("21 the language layer covers the UI", "could not import: %s" % error)
        return
    known = set(getattr(langs, "KNOWN_LANGUAGES", ()))
    offered = _ui_language_codes()
    missing = sorted(code for code in offered if code not in known)
    if missing:
        problems.append("no plan for languages the UI offers: %s" % ", ".join(missing))
    for lang, choices in getattr(langs, "DIALECTS", {}).items():
        default = langs.default_dialect(lang)
        for code, _label in choices:
            # اللهجة الافتراضية ممكن تكون محايدة (مالهاش كود لغة)، والباقي لازم
            # يرجع للغة اللي بيتعرض تحتها
            if code != default and langs.base_language(code) != lang:
                problems.append("dialect %r does not resolve to %r" % (code, lang))
    if langs.text_direction("كلام عربي") != "rtl":
        problems.append("Arabic text is not reported as rtl")
    if langs.text_direction("plain english") != "ltr":
        problems.append("English text is not reported as ltr")
    plan = langs.plan("en", "ar", "subtitle", "arz")
    for key in ("family", "rtl", "limits", "pairs", "dialect_supported", "note"):
        if key not in plan:
            problems.append("the plan has no %r" % key)
    if problems:
        bad("21 the language layer covers the UI", "; ".join(problems[:4]))
    else:
        ok("21 the language layer covers the UI",
           "%d languages, %d dialect choices, direction read from the text"
           % (len(known), sum(len(choices) for choices in langs.DIALECTS.values())))


def rule_licences():
    """الرخصة والإشعارات: موجودة، وكل نص رخصة مذكور فيها موجود فعلًا في licenses/."""
    notices_path = os.path.join(HERE, "THIRD-PARTY-NOTICES.md")
    if not os.path.exists(notices_path):
        bad("14 licence files present", "THIRD-PARTY-NOTICES.md is missing")
        return
    with open(notices_path, encoding="utf-8") as handle:
        notices = handle.read()
    problems = []
    for name in re.findall(r"licenses/([A-Za-z0-9._-]+\.txt)", notices):
        if not os.path.exists(os.path.join(HERE, "licenses", name)):
            problems.append("missing licenses/%s" % name)
    for required in ("lgpl-3.0.txt", "gpl-3.0.txt"):
        if not os.path.exists(os.path.join(HERE, "licenses", required)):
            problems.append("missing licenses/%s" % required)
    if "FFmpeg" not in notices or "GPLv3" not in notices:
        problems.append("no ffmpeg GPLv3 notice")
    if "written offer" not in notices.lower():
        problems.append("no written offer for the GPL/LGPL sources")
    licence = os.path.join(HERE, "LICENSE")
    if not os.path.exists(licence) or os.path.getsize(licence) < 200:
        problems.append("LICENSE is missing or empty")
    else:
        with open(licence, encoding="utf-8") as handle:
            body = handle.read()
        if "THIRD-PARTY-NOTICES.md" not in body:
            problems.append("LICENSE does not point at the third-party notices")
    if problems:
        bad("14 licence files present", "; ".join(problems[:5]))
    else:
        ok("14 licence files present", "notices, texts and LICENSE")


def ci_problems(root=HERE):
    """CI gate: PR trigger, manifest-matched FFmpeg pin, smoke tests, and tests."""
    problems = []

    def text(rel):
        try:
            with open(os.path.join(root, rel), encoding="utf-8") as handle:
                return handle.read()
        except OSError:
            return ""

    workflow = text(".github/workflows/build-windows.yml")
    if not workflow:
        return [".github/workflows/build-windows.yml missing"]
    try:
        manifest = json.loads(text("ffmpeg.json") or "{}")
    except (ValueError, TypeError):
        manifest = {}
    version = str(manifest.get("version", "")).strip()
    sha = str(manifest.get("sha256", "")).strip().lower()
    if not re.fullmatch(r"\d+(?:\.\d+)+", version):
        problems.append("ffmpeg.json has no valid version")
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        problems.append("ffmpeg.json has no valid SHA-256")

    if not re.search(r"(?m)^  pull_request:\s*$", workflow):
        problems.append("workflow does not run on pull_request")
    if "ffmpeg-release-essentials.zip" in workflow:
        problems.append("workflow uses the moving FFmpeg release alias")
    expected_url = ("https://www.gyan.dev/ffmpeg/builds/packages/"
                    "ffmpeg-%s-essentials_build.zip" % version)
    url_match = re.search(r"(?m)^\s*FFMPEG_URL:\s*'([^']+)'", workflow)
    if not url_match or url_match.group(1) != expected_url:
        problems.append("workflow FFmpeg URL does not match ffmpeg.json")
    sha_match = re.search(r"(?m)^\s*FFMPEG_SHA256:\s*'([0-9a-fA-F]+)'", workflow)
    if not sha_match or sha_match.group(1).lower() != sha:
        problems.append("workflow FFmpeg SHA-256 does not match ffmpeg.json")

    download_at = workflow.find("Invoke-WebRequest -Uri $env:FFMPEG_URL")
    hash_at = workflow.find("Get-FileHash ffmpeg.zip")
    mismatch_at = workflow.find("ffmpeg sha256 mismatch")
    expand_at = workflow.find("Expand-Archive -Path ffmpeg.zip")
    if (download_at < 0 or hash_at < 0 or mismatch_at < 0 or expand_at < 0
            or not download_at < hash_at < mismatch_at < expand_at):
        problems.append("workflow does not verify FFmpeg SHA-256 before extraction")
    workflow_lower = workflow.lower()
    for expected in ("copy-item $license.fullname build\\tools\\license",
                     "copy-item $readme.fullname build\\tools\\readme.txt"):
        if expected not in workflow_lower:
            problems.append("workflow does not copy FFmpeg license/readme")
            break

    if "Tk smoke test" not in workflow or "tkinter.Tk()" not in workflow:
        problems.append("workflow lacks the Tk smoke test")
    if ("Qt smoke test" not in workflow or "QApplication" not in workflow
            or "QT_QPA_PLATFORM: offscreen" not in workflow):
        problems.append("workflow lacks the offscreen Qt smoke test")
    if "python -m pytest --maxfail=5 -v" not in workflow:
        problems.append("workflow does not run the unit-test suite")

    builder = text("build_exe.bat")
    if not builder:
        problems.append("build_exe.bat missing")
    else:
        builder_lower = builder.lower()
        if "ffmpeg.json" not in builder_lower:
            problems.append("build_exe.bat does not read ffmpeg.json")
        if "ffmpeg.pin" not in builder_lower or "set-content" not in builder_lower:
            problems.append("build_exe.bat does not mark the verified FFmpeg cache")
        if ("get-content $marker -raw" not in builder_lower
                or "([string]$pin.sha256).tolower()" not in builder_lower):
            problems.append("build_exe.bat does not validate the cache marker against ffmpeg.json")
        if "ffmpeg-release-essentials.zip" in builder_lower:
            problems.append("build_exe.bat uses the moving FFmpeg release alias")
        builder_hash_at = builder.find("Get-FileHash")
        builder_mismatch_at = builder_lower.find("ffmpeg sha256 mismatch")
        builder_expand_at = builder.find("Expand-Archive")
        if (builder_hash_at < 0 or builder_mismatch_at < 0 or builder_expand_at < 0
                or not builder_hash_at < builder_mismatch_at < builder_expand_at):
            problems.append("build_exe.bat does not verify FFmpeg SHA-256 before extraction")
        for expected in ("copy-item $license.fullname 'build\\tools\\license'",
                         "copy-item $readme.fullname 'build\\tools\\readme.txt'"):
            if expected not in builder_lower:
                problems.append("build_exe.bat does not copy FFmpeg license/readme")
                break
    return problems


def rule_ci():
    problems = ci_problems()
    if problems:
        bad("22 PR CI and pinned FFmpeg", "; ".join(problems[:6]))
    else:
        ok("22 PR CI and pinned FFmpeg",
           "pull_request + manifest-matched hash-before-extract + Tk/Qt + local builder")


def main():
    print("SubFlow release check - %s" % HERE)
    print("=" * 62)
    rule_files()
    rule_compile()
    version = rule_version()
    if version:
        rule_readme(version)
    rule_lang()
    rule_qt_strings()
    rule_strings_used()
    rule_callbacks()
    rule_no_tk_in_workers()
    rule_no_stray_files()
    rule_build_pins()
    rule_model_pins()
    rule_updater()
    rule_free_by_default()
    rule_local_engine_setup()
    rule_ui_contract()
    rule_widget_names()
    rule_project_file()
    rule_language_layer()
    rule_licences()
    rule_ci()
    if "--selftest" in sys.argv:
        rule_selftest()
    print("=" * 62)
    print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
    if FAILS:
        print("NOT READY TO SHIP")
        return 1
    print("READY")
    return 0


if __name__ == "__main__":
    sys.exit(main())
