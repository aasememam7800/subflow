# -*- coding: utf-8 -*-
"""Sardoon release gate - static checks that run anywhere, no Windows needed.

    py -3.11 check_release.py            # static checks only
    py -3.11 check_release.py --selftest # static checks + the behaviour tests

Exit code 0 means everything passed. Any failure prints the rule and the file.
"""
import brand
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


REQUIRED = ["video_clean.py", "ui.py", "i18n.py", "exports.py", "subtitles.py",
            "translate.py", "firstrun.py", "bootstrap.py", "musicpack.py",
            "lastrun.py", "lang.json", "run.bat", "setup.bat", "uninstall.bat",
            "app.ico", "SubFlow.vbs", "README.txt", "check_release.py", "selftest.py",
            "engine.py", "diag.py", "events.py", "explorer_menu.py", "report.py", "tm.py", "qc.py", "translation_qa.py", "delivery_qa.py", "vertical_output.py", "glossary_tm.py", "memory_io.py", "engine_resilience.py", "hymt3.py", "hymt3.json", "filestate.py", "THIRD_PARTY_LICENSES.md", "ffmpeg.json",
            "licenses/README.md", "licenses/GPL-3.0.txt", "licenses/LGPL-3.0.txt",
            "licenses/Apache-2.0.txt", brand.say("{product}4.bat"), "subflow_qt_main.py", "UNIFIED.md"]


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
    rule_version_identity(version)
    return version


SEMVER = re.compile(r"^\d+\.\d+\.\d+$")


def rule_version_identity(app_version):
    """رقم البرنامج واحد في كل حاجة، ورقم المحرك رقم حقيقي بيتقرا ويتحرس.

    القاعدة دي موجودة لأن الرقمين كانوا نفس الكونستانت قبل كده، فأي سطر
    بيقول «المحرك 3.4.36» كان بيقرا نسخة البرنامج. دلوقتي الاتنين منفصلين،
    والقواعد دي هي اللي بتمنعهم يرجعوا يتفرّقوا في صمت.
    """
    engine = re.search(r'ENGINE_VERSION\s*=\s*"([^"]+)"', read("video_clean.py"))
    ui = re.search(r'UI_VERSION\s*=\s*"([^"]+)"', read(os.path.join("subflow_qt", "__init__.py")))
    problems = []
    if not engine:
        problems.append("ENGINE_VERSION not found in video_clean.py")
    elif not SEMVER.match(engine.group(1)):
        problems.append("ENGINE_VERSION %r is not a x.y.z version" % engine.group(1))
    if not ui:
        problems.append("UI_VERSION not found in subflow_qt/__init__.py")
    elif ui.group(1) != app_version:
        problems.append("UI_VERSION %s != APP_VERSION %s" % (ui.group(1), app_version))
    if problems:
        bad("3b version identity", "; ".join(problems))
    else:
        ok("3b version identity", "app %s · engine %s · ui %s"
           % (app_version, engine.group(1), ui.group(1)))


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
    data = json.loads(read("lang.json"))
    ar, en = data.get("ar") or {}, data.get("en") or {}
    if set(ar) != set(en):
        bad("5 ar/en same keys", "only ar: %d, only en: %d"
            % (len(set(ar) - set(en)), len(set(en) - set(ar))))
    else:
        ok("5 ar/en same keys", "%d keys" % len(ar))
    empty = [k for k, v in list(ar.items()) + list(en.items()) if not str(v).strip()]
    if empty:
        bad("5b no empty strings", ", ".join(empty[:5]))
    else:
        ok("5b no empty strings")
    # %s / %d counts must match between the two languages
    def tokens(text):
        return sorted(re.findall(r"%[sdfr%]", str(text)))
    mismatched = [k for k in ar if tokens(ar[k]) != tokens(en.get(k, ""))]
    if mismatched:
        bad("5c same %-placeholders", ", ".join(mismatched[:5]))
    else:
        ok("5c same %-placeholders")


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


LICENSE_MARKERS = {
    "licenses/GPL-3.0.txt": "GNU GENERAL PUBLIC LICENSE",
    "licenses/LGPL-3.0.txt": "GNU LESSER GENERAL PUBLIC LICENSE",
    "licenses/Apache-2.0.txt": "Apache License",
}
COLLECT_ALL_ROWS = ["faster-whisper", "ctranslate2", "tokenizers", "onnxruntime",
                    "PyAV", "tkinterdnd2", "sentencepiece", "pysubs2", "fpdf2",
                    "arabic-reshaper", "python-bidi", "uharfbuzz", "huggingface_hub",
                    "certifi", "pip", "keyring"]


def license_problems(root=HERE):
    """Release-blocker license gate. Pure-ish: reads files under root only."""
    problems = []

    def text(rel):
        try:
            with open(os.path.join(root, rel), encoding="utf-8") as handle:
                return handle.read()
        except OSError:
            return ""

    for rel, marker in LICENSE_MARKERS.items():
        body = text(rel)
        if marker not in body or len(body) < 5000:
            problems.append("%s missing or truncated" % rel)
    notice = text("licenses/README.md")
    for needle in ("FFmpeg", "GPL-3.0", "Qt", "LGPL-3.0", "three years"):
        if needle not in notice:
            problems.append("licenses/README.md lacks %r" % needle)
    try:
        manifest = json.loads(text("ffmpeg.json") or "{}")
    except ValueError:
        manifest = {}
    sha = str(manifest.get("sha256", ""))
    if not re.fullmatch(r"[0-9a-f]{64}", sha):
        problems.append("ffmpeg.json sha256 not pinned")
    if not manifest.get("version") or manifest.get("license") != "GPL-3.0":
        problems.append("ffmpeg.json version/license missing")
    fallback = manifest.get("fallback") or {}
    if not re.fullmatch(r"[0-9a-f]{64}", str(fallback.get("sha256", ""))):
        problems.append("ffmpeg.json fallback sha256 not pinned")
    if not str(fallback.get("url", "")).startswith("https://"):
        problems.append("ffmpeg.json fallback url missing")
    # القايمة بتقول إنها بتوصف اللي البيلد بينزّله. الهاش لوحده ما بيثبتش ده:
    # مانيفست بيشاور على أرشيف rolling وبصمة أرشيف مثبّت بيفضل أخضر، واللي
    # بيتبع تعليماتنا بينزّل ملف تاني. فالمقارنة بالـURL كمان.
    workflow = text(".github/workflows/build-windows.yml")
    for field, env_name in (("url", "FFMPEG_URL"), ("fallback.url", "FFMPEG_FALLBACK_URL")):
        value = manifest.get(field.split(".")[0]) if "." in field else manifest.get(field)
        if "." in field:
            value = (manifest.get(field.split(".")[0]) or {}).get(field.split(".")[1])
        match = re.search(r"%s:\s*'([^']+)'" % env_name, workflow)
        if not match:
            problems.append("%s is not in the build workflow, so the manifest cannot be checked"
                            % env_name)
        elif str(value or "") != match.group(1):
            problems.append("ffmpeg.json %s is %r but the build downloads %r"
                            % (field, value, match.group(1)))
    # الملاحظات التشغيلية بتقول إن الـruleset بيطلب أنهي contexts. اللي كان
    # مكتوب فيها سبعة ساب الاثنين بتوع الـverdict بره، فأي حد بيقراها يقدر
    # يستنتج إن البوابة اختيارية. الحارس هنا بيقارن العدد باللي مكتوب،
    # وبيمنع القايمة من إنها تنزل من غيرهم تاني.
    notes = text("docs/OPERATING-NOTES.md")
    claimed = re.search(r"requires (\w+) contexts:([^\n]+)", notes)
    if not claimed:
        problems.append("OPERATING-NOTES.md no longer states the required contexts")
    else:
        words = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7,
                 "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
        said = words.get(claimed.group(1).lower())
        if said is None:
            try:
                said = int(claimed.group(1))
            except ValueError:
                said = None
        # القايمة بتخلص عند أول نقطة: اللي بعدها كلام عن الحارس، ومش context.
        named = re.findall(r"`([^`]+)`", claimed.group(2).split(". ")[0])
        if said is not None and said != len(named):
            problems.append("OPERATING-NOTES.md says %r required contexts and lists %d"
                            % (claimed.group(1), len(named)))
        for context in ("verdict/code", "verdict/readiness"):
            if context not in named:
                problems.append("OPERATING-NOTES.md omits %r from the required contexts, so a "
                                "reader can conclude the verdict gate is optional" % context)
    inventory = text("THIRD_PARTY_LICENSES.md")
    for row in COLLECT_ALL_ROWS:
        if row.lower() not in inventory.lower():
            problems.append("THIRD_PARTY_LICENSES.md lacks row: %s" % row)
    for spec in ("subflow.spec", "subflow_qt.spec"):
        body = text(spec)
        for needle in ('"LICENSE"', '"README.txt"', "licenses", "ffmpeg.json",
                       "THIRD_PARTY_LICENSES.md"):
            if needle not in body:
                problems.append("%s does not ship %s" % (spec, needle))
    # الـworkflow بيثبت نفس الهاشين اللي في المانيفست: لو واحد منهم اتغيّر
    # لوحده، البناء بيبوظ أو بيشحن بناء مش اللي في الورق — فالفرق هنا فشل.
    workflow = text(os.path.join(".github", "workflows", "build-windows.yml"))
    if workflow:
        for key, expected in (("FFMPEG_SHA256", sha),
                              ("FFMPEG_FALLBACK_SHA256", str(fallback.get("sha256", "")))):
            found = re.search(key + r"""\s*:\s*'([0-9a-fA-F]{64})'""", workflow)
            if not found:
                problems.append("build-windows.yml does not pin %s" % key)
            elif expected and found.group(1).lower() != expected.lower():
                problems.append("build-windows.yml %s differs from ffmpeg.json" % key)
    bat = text("build_exe.bat")
    if "ffmpeg.json" not in bat or "Get-FileHash" not in bat:
        problems.append("build_exe.bat lacks pinned ffmpeg verification")
    return problems


def rule_licenses():
    problems = license_problems()
    if problems:
        bad("13 license texts and ffmpeg pin", "; ".join(problems[:6]))
    else:
        ok("13 license texts and ffmpeg pin", "GPL/LGPL/Apache + ffmpeg.json")



def ci_honesty_problems(root=HERE):
    """CI must run every discovered test, not unittest discover's subset.

    Pure-ish: reads files under root only. No workflow (packaged tree)
    means nothing to guard; a workflow that reverts to discover, that runs the
    inventory check without the history it compares against, or that carries a
    committed inventory again, is a release-blocking problem.
    """
    workflow_path = os.path.join(root, ".github", "workflows",
                                 "build-windows.yml")
    if not os.path.exists(workflow_path):
        return []
    problems = []
    with open(workflow_path, encoding="utf-8") as handle:
        workflow = handle.read()
    if "python tools/run_tests.py" not in workflow:
        problems.append("build-windows.yml does not run tools/run_tests.py")
    if "unittest discover" in workflow:
        problems.append("build-windows.yml still uses unittest discover, "
                        "which silently skips plain test_* functions")
    if not os.path.exists(os.path.join(root, "tools", "run_tests.py")):
        problems.append("tools/run_tests.py missing")
    # The inventory check compares the tree with the base commit, so a
    # checkout without the history has nothing to compare against. A shallow
    # checkout does not fail that check, it fails it closed: every run would
    # report no base. Requiring it here keeps the two in step.
    checkouts = workflow.count("actions/checkout@")
    full = workflow.count("fetch-depth: 0")
    if full != checkouts:
        problems.append("build-windows.yml checks out %d time(s) and asks for "
                        "full history %d time(s); the inventory check needs "
                        "the base commit in every job that runs it"
                        % (checkouts, full))
    if "--check-baseline" not in workflow:
        problems.append("build-windows.yml never runs the inventory check "
                        "(tools/run_tests.py --check-baseline)")
    # A committed inventory is what this rule used to require. It is a problem
    # now: the reference is the base commit, so a file here would be a file
    # nothing reads that every pull request still has to carry.
    if os.path.exists(os.path.join(root, "tools", "test_baseline.json")):
        problems.append("tools/test_baseline.json is back: the inventory is "
                        "read from the base commit now, so this file would "
                        "only be a merge conflict with a number in it")
    removals_path = os.path.join(root, "tools", "test_removals.json")
    if os.path.exists(removals_path):
        try:
            with open(removals_path, encoding="utf-8") as handle:
                removals = json.load(handle)
        except ValueError:
            problems.append("tools/test_removals.json is not valid JSON")
        else:
            if not isinstance(removals, dict):
                problems.append("tools/test_removals.json is not an object")
            else:
                for key in sorted(removals):
                    reason = removals[key]
                    if not isinstance(key, str) or not isinstance(reason, str) \
                            or not reason.strip():
                        problems.append("tools/test_removals.json records %r "
                                        "with no reason" % (key,))
    return problems



def _always_leaves(stmt):
    """True when this statement cannot fall through to the next one."""
    if isinstance(stmt, (ast.Return, ast.Raise, ast.Break, ast.Continue)):
        return True
    if isinstance(stmt, ast.If):
        return (bool(stmt.body) and bool(stmt.orelse)
                and _block_leaves(stmt.body) and _block_leaves(stmt.orelse))
    if isinstance(stmt, (ast.With, ast.AsyncWith)):
        return _block_leaves(stmt.body)
    if isinstance(stmt, getattr(ast, "Try", ())) \
            or isinstance(stmt, getattr(ast, "TryStar", ())):
        if not _block_leaves(stmt.body):
            return False
        for handler in stmt.handlers:
            if not _block_leaves(handler.body):
                return False
        if stmt.orelse and not _block_leaves(stmt.orelse):
            return False
        return True
    return False


def _block_leaves(block):
    for stmt in block:
        if _always_leaves(stmt):
            return True
    return False


def _statement_blocks(node):
    """Every statement list that runs as one block, for one AST node."""
    for field in ("body", "orelse", "finalbody"):
        block = getattr(node, field, None)
        if isinstance(block, list) and block and isinstance(block[0], ast.stmt):
            yield block
    for handler in getattr(node, "handlers", []) or []:
        yield handler.body


def unreachable_problems():
    """Statements that can never run because the statement before them cannot
    fall through: a return, raise, break or continue, an if with both branches
    leaving, a with whose body leaves, or a try whose body and every handler
    leave. Narrow on purpose - it never guesses about loops or conditions."""
    problems = []
    for name in sorted(os.listdir(HERE)):
        if not name.endswith(".py"):
            continue
        try:
            tree = ast.parse(read(name))
        except Exception:
            continue
        for node in ast.walk(tree):
            for block in _statement_blocks(node):
                for index, stmt in enumerate(block[:-1]):
                    if not _always_leaves(stmt):
                        continue
                    dead = block[index + 1]
                    problems.append(
                        "%s:%d %s never runs (line %d always leaves)"
                        % (name, dead.lineno, type(dead).__name__, stmt.lineno))
                    break
    return problems


def rule_version_readback():
    """الرقم اللي جوّه الـexe لازم يتقرا من الملف المبني نفسه.

    tools/version_stamp.py بيكتب المورد، لكن «المورد مكتوب» و«ويندوز بيقراه من
    الملف اللي بنشحنه» ادعاءين مختلفين. القاعدة دي بتتأكد إن خط CI بيفتح الـexe
    المبني ويقرا منه VersionInfo، مش إنه بيقرا الرقم من المصدر.
    """
    workflow = os.path.join(HERE, ".github", "workflows", "build-windows.yml")
    if not os.path.exists(workflow):
        ok("18 version read back from the exe", "no workflow (packaged tree)")
        return
    sys.path.insert(0, os.path.join(HERE, "tools"))
    try:
        import version_stamp
    except Exception as error:
        bad("18 version read back from the exe",
            "tools/version_stamp.py cannot be imported: %s" % error)
        return
    with open(workflow, encoding="utf-8") as handle:
        problems = version_stamp.readback_problems(handle.read())
    if problems:
        bad("18 version read back from the exe", "; ".join(problems))
    else:
        ok("18 version read back from the exe", "build-windows.yml reads VersionInfo")


def rule_unreachable():
    problems = unreachable_problems()
    if problems:
        bad("16 nothing after a return", "; ".join(problems[:5]))
    else:
        ok("16 nothing after a return")

def rule_ci_honesty():
    problems = ci_honesty_problems()
    if problems:
        bad("14 CI runs every discovered test", "; ".join(problems))
    else:
        ok("14 CI runs every discovered test",
           "tools/run_tests.py + the base commit")


def shard_count_problems(root=HERE):
    """The tests job's shard matrix and the timings job's expectation must agree.

    How many shards exist is a literal in the tests job (`shard: [1, 2, 3, 4]`).
    How many the comparator waits for is a separate literal in the timings job
    (`check_timings.py --expect 4`). Adding a fifth shard means changing both,
    and nothing else notices when only one of them changes: the comparator would
    then wait for a shard that never runs, or accept a set that is short of the
    matrix - which is the hole the comparator was fixed to close, reopened from
    the other side.
    """
    workflow_path = os.path.join(root, ".github", "workflows",
                                 "build-windows.yml")
    if not os.path.exists(workflow_path):
        return []
    with open(workflow_path, encoding="utf-8") as handle:
        workflow = handle.read()
    matrix = re.search(r"^\s*shard:\s*\[([^\]]*)\]", workflow, re.MULTILINE)
    expect = re.search(r"check_timings\.py\s+--expect\s+(\d+)", workflow)
    problems = []
    if matrix is None:
        problems.append("build-windows.yml declares no shard matrix "
                        "(`shard: [1, 2, ...]`) for the timings job to agree with")
    if expect is None:
        problems.append("build-windows.yml never tells tools/check_timings.py "
                        "how many shards to expect (`--expect N`)")
    if problems:
        return problems
    entries = [piece.strip() for piece in matrix.group(1).split(",")
               if piece.strip()]
    try:
        numbers = [int(piece) for piece in entries]
    except ValueError:
        return ["build-windows.yml's shard matrix is not a list of numbers: [%s]"
                % matrix.group(1).strip()]
    wanted = int(expect.group(1))
    if numbers == list(range(1, wanted + 1)):
        return []
    matrix_line = workflow.count("\n", 0, matrix.start()) + 1
    expect_line = workflow.count("\n", 0, expect.start()) + 1
    return ["build-windows.yml line %d declares %d shard(s) (%s) and line %d "
            "tells check_timings.py to expect %d; a shard added or removed in "
            "one place has to be added or removed in the other, or the "
            "comparator waits for a shard that never runs or reads a set that "
            "is short of the matrix as the whole run"
            % (matrix_line, len(numbers), ", ".join(str(number) for number in numbers),
               expect_line, wanted)]


def rule_shard_count():
    problems = shard_count_problems()
    if problems:
        bad("18 shard count matches the timings job", "; ".join(problems))
    else:
        ok("18 shard count matches the timings job",
           "the tests matrix and check_timings.py --expect")


def setup_list_problems(root=HERE):
    """setup.bat lists that drifted from tools/setup_files.txt.

    Five loops in setup.bat carry the same file list: copy, verify, the
    empty-file check, the byte-size comparison, and the delete loop. Kept by
    hand they drift, and a drifted list still passes its own test because the
    test compares the lists to each other. So one list is the source and
    tools/gen_setup_lists.py writes it into all five.
    """
    problems = []
    source = os.path.join(root, "tools", "setup_files.txt")
    target = os.path.join(root, "setup.bat")
    if not os.path.exists(source):
        return ["tools/setup_files.txt missing"]
    if not os.path.exists(target):
        return ["setup.bat missing"]
    try:
        sys.path.insert(0, os.path.join(root, "tools"))
        import gen_setup_lists
    except Exception as error:
        return ["tools/gen_setup_lists.py cannot be imported: %s" % error]
    try:
        names = gen_setup_lists.read_source(source)
        with open(target, encoding="utf-8") as handle:
            text = handle.read()
        problems.extend(gen_setup_lists.problems(text, names))
    except Exception as error:
        problems.append("setup.bat lists cannot be read: %s" % error)
    return problems


def rule_setup_lists():
    problems = setup_list_problems()
    if problems:
        bad("15 setup.bat lists come from one list", "; ".join(problems))
    else:
        ok("15 setup.bat lists come from one list", "tools/setup_files.txt")


def rule_stamp():
    """الـexe لازم يقول نسخته، والرقم من APP_VERSION ومطابق لتاج الإصدار.

    البناء المثبت كان FileVersion/ProductVersion فاضيين، فمفيش طريقة تعرف أي
    نسخة شغالة على جهاز حد. القاعدة دي بتمنع الرقم يرجع يتفرّق: الـspecs لازم
    تاخده من tools/version_stamp.py، والرقم لازم يطابق التاج لو الكوميت متاج.
    """
    sys.path.insert(0, os.path.join(HERE, "tools"))
    try:
        import version_stamp
    except Exception as error:
        bad("17 exe version stamp",
            "tools/version_stamp.py cannot be imported: %s" % error)
        return
    problems = []
    for name in ("subflow_qt.spec", "subflow.spec"):
        path = os.path.join(HERE, name)
        if not os.path.exists(path):
            problems.append("%s is missing" % name)
            continue
        with open(path, encoding="utf-8") as handle:
            problems.extend(version_stamp.spec_problems(handle.read(), name))
    version = None
    try:
        version = version_stamp.app_version(HERE)
        version_stamp.version_tuple(version)
    except SystemExit as error:
        problems.append(str(error))
    if version:
        mismatch = version_stamp.tag_problem(version, version_stamp.tags_at_head(HERE))
        if mismatch:
            problems.append(mismatch)
    if problems:
        bad("17 exe version stamp", "; ".join(problems))
    else:
        ok("17 exe version stamp", "both specs, from APP_VERSION %s" % version)


def run_rules():
    """كل القواعد، بالترتيب اللي في main."""
    rule_files()
    rule_compile()
    version = rule_version()
    if version:
        rule_readme(version)
    rule_lang()
    rule_strings_used()
    rule_callbacks()
    rule_no_tk_in_workers()
    rule_no_stray_files()
    rule_licenses()
    rule_ci_honesty()
    rule_setup_lists()
    rule_stamp()
    rule_version_readback()
    rule_unreachable()
    rule_shard_count()
    if "--selftest" in sys.argv:
        rule_selftest()


def main():
    print(brand.say("{product} release check - %s") % HERE)
    print("=" * 62)
    try:
        run_rules()
    except Exception as error:
        # قاعدة وقعت مش معناه إن الشجرة سليمة: من غير السطر ده الملف بيتقفل
        # بـtraceback وقاعدة مش مسمّاة، فالسطر الأخير اللي بيتقري هو استثناء
        # مش «NOT READY». الاسم بيقول أي نوع وقع، والشجرة بتبقى NOT READY.
        bad("rule crashed", "%s: %s" % (type(error).__name__, error))
    print("=" * 62)
    print("%d checks, %d failed" % (CHECKS[0], len(FAILS)))
    if FAILS:
        print("NOT READY TO SHIP")
        return 1
    print("READY")
    return 0


if __name__ == "__main__":
    sys.exit(main())
