# -*- coding: utf-8 -*-
"""The version resource that goes inside the exe, from one source.

Why this module exists: the installed build reported blank FileVersion and
ProductVersion, so nobody could tell which build a person was running. A
resource is only worth having if it cannot lie. A number typed into the spec
drifts from the release tag the moment either one moves, and a wrong number is
worse than none. So:

- The number is APP_VERSION in video_clean.py, the same constant check_release
  compares against bootstrap.py and UI_VERSION. Nothing here hardcodes it.
- A build made for a release tag refuses to run when the tag and that constant
  disagree, so a "v4.0.1" build can never ship stamped 4.0.0.

Both specs (subflow_qt.spec and subflow.spec) call build() and pass the result
as PyInstaller's version= argument. Stdlib only: this runs in the build, not in
the app.
"""
import os
import re
import subprocess
import sys

APP_VERSION_LINE = re.compile(r'APP_VERSION\s*=\s*"([^"]+)"')
SEMVER = re.compile(r"^(\d+)\.(\d+)\.(\d+)$")
# What a spec has to say to carry the stamp: take the file from here, and pass
# it to EXE() as version=. Kept here so the release gate and the tests check the
# same strings the specs are written with.
STAMP_CALL = "version_stamp.build("
VERSION_ARG = re.compile(r"version\s*=\s*(?:VERSION_FILE|version_stamp\.build\()")
LITERAL_VERSION = re.compile(r"version=\s*(?:['\"]|\d)")


def app_version(root):
    """APP_VERSION from video_clean.py: the one place the number is written."""
    path = os.path.join(root, "video_clean.py")
    with open(path, encoding="utf-8") as handle:
        found = APP_VERSION_LINE.search(handle.read())
    if not found:
        raise SystemExit("no APP_VERSION in %s" % path)
    return found.group(1)


def version_tuple(version):
    """The number as (4, 0, 0, 0), from "4.0.0": the resource wants four."""
    found = SEMVER.match(str(version))
    if not found:
        raise SystemExit("%r is not an x.y.z version, so it cannot be stamped" % (version,))
    return tuple(int(part) for part in found.groups()) + (0,)


def tag_problem(version, tags):
    """None when every release tag on this commit agrees with the stamp.

    A commit with no tag is a development build, and APP_VERSION is all there
    is to say about it. A commit carrying a v-tag is a release build, and the
    stamp has to be that tag's version: that is the drift this refuses.
    """
    wanted = "v" + str(version)
    for tag in tags or ():
        text = str(tag).strip()
        if text.startswith("v") and text != wanted:
            return ("this commit is tagged %s but the version stamp is %s"
                    % (text, version))
    return None


def tags_at_head(root):
    """The tags pointing at HEAD, or [] when git or the tags are not there."""
    try:
        output = subprocess.check_output(["git", "tag", "--points-at", "HEAD"],
                                         cwd=root, stderr=subprocess.DEVNULL)
    except Exception:
        return []
    return [line.strip() for line in output.decode("utf-8", "replace").splitlines()
            if line.strip()]


def ref_tag(ref):
    """The tag in a CI ref such as refs/tags/v4.0.0, or "" for a branch."""
    text = str(ref or "")
    return text[len("refs/tags/"):] if text.startswith("refs/tags/") else ""


def stamp_version(root, ref=None, tags=None):
    """The version to stamp. SystemExit when a release tag disagrees with it."""
    version = app_version(root)
    version_tuple(version)          # an unreadable number stops the build here
    found = list(tags if tags is not None else tags_at_head(root))
    from_ref = ref_tag(ref if ref is not None else os.environ.get("GITHUB_REF", ""))
    if from_ref:
        found.append(from_ref)
    problem = tag_problem(version, found)
    if problem:
        raise SystemExit("version stamp refused: " + problem)
    return version


def version_file_text(version, exe_name, product_name, description="", company=""):
    """The version file PyInstaller reads, in the shape pyi-grab_version writes.

    A literal VSVersionInfo(...) expression: PyInstaller evaluates it against its
    own versioninfo names, so the file must not import anything itself.

    CompanyName is written only when `company` is given. #245's hand-written
    resources carried no CompanyName on purpose - nobody has registered a company
    behind this name, and inventing one is a claim the file cannot back up - so
    the generator keeps that decision rather than defaulting to the old name.
    """
    numbers = version_tuple(version)
    vers = "(%d, %d, %d, %d)" % numbers
    entries = []
    if company:
        entries.append("StringStruct(u'CompanyName', u'%s')" % company)
    entries.extend([
        "StringStruct(u'FileDescription', u'%s')" % (description or product_name),
        "StringStruct(u'FileVersion', u'%s')" % version,
        "StringStruct(u'InternalName', u'%s')" % exe_name,
        "StringStruct(u'LegalCopyright', u'')",
        "StringStruct(u'OriginalFilename', u'%s.exe')" % exe_name,
        "StringStruct(u'ProductName', u'%s')" % product_name,
        "StringStruct(u'ProductVersion', u'%s')" % version,
    ])
    return "\n".join([
        "# Generated by tools/version_stamp.py from APP_VERSION %s - do not edit." % version,
        "VSVersionInfo(",
        "  ffi=FixedFileInfo(",
        "    filevers=%s," % vers,
        "    prodvers=%s," % vers,
        "    mask=0x3f,",
        "    flags=0x0,",
        "    OS=0x40004,",
        "    fileType=0x1,",
        "    subtype=0x0,",
        "    date=(0, 0)",
        "    ),",
        "  kids=[",
        "    StringFileInfo(",
        "      [",
        "      StringTable(",
        "        u'040904B0',",
        "        [",
    ] + ["        " + entry + "," for entry in entries[:-1]] + [
        "        " + entries[-1] + "])",
        "      ]),",
        "    VarFileInfo([VarStruct(u'Translation', [1033, 1200])])",
        "  ]",
        ")",
        "",
    ])
def build(path, exe_name, product_name, description="", root=None, ref=None, tags=None):
    """Write the version file for this build and return its path.

    Called from the specs, so a build cannot produce an exe without a stamp:
    PyInstaller needs the file to exist before EXE() runs.
    """
    root = root or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    version = stamp_version(root, ref=ref, tags=tags)
    folder = os.path.dirname(os.path.abspath(path))
    if folder and not os.path.isdir(folder):
        os.makedirs(folder)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(version_file_text(version, exe_name, product_name, description))
    return path


READBACK_STEP = "Read the version back out of the built exe"
STAMP_FIELDS = ("FileVersion", "ProductVersion", "FileVersionRaw")
# What "acts on the exit code" looks like in a PowerShell step: either the step
# ends on the verifier's code, or it branches on it and exits. Reading
# $LASTEXITCODE and doing nothing with it is the shape this refuses, because a
# step that only prints it satisfies every other requirement here.
PROPAGATES = re.compile(r"exit\s+\$LASTEXITCODE"
                        r"|if\s*\(\s*\$LASTEXITCODE[^)]*\)\s*\{(?:[^}]|\n)*?exit\s+1")


def version_numbers(text):
    """"4.0.1" or "4.0.1.0" as (4, 0, 1), or None when it is not a version.

    Trailing zeros are padding, not a different version: the resource writes
    four numbers and some tools print all four, so 4.0.1 and 4.0.1.0 are the
    same build. Everything else is compared as numbers, which is what stops
    4.0.10 from passing as 4.0.1.
    """
    parts = str(text or "").strip().split(".")
    if not parts or len(parts) > 4:
        return None
    numbers = []
    for part in parts:
        if not part.isdigit():
            return None
        numbers.append(int(part))
    while len(numbers) > 3 and numbers[-1] == 0:
        numbers.pop()
    return tuple(numbers)


def stamp_mismatch(expected, file_version, product_version, raw_file_version):
    """None when the built exe carries `expected`, else the sentence to fail with.

    All three fields are compared, not just checked for being there: a resource
    that says FileVersion 4.0.1 and ProductVersion 3.9.0 is not a build anyone
    should install, and printing a field is not checking it.
    """
    want = version_numbers(expected)
    if not want:
        return "%r is not a version, so a built exe cannot be checked against it" % (expected,)
    for label, value in (("FileVersion", file_version),
                         ("ProductVersion", product_version),
                         ("FileVersionRaw", raw_file_version)):
        text = str(value or "").strip()
        if not text:
            return "the built exe has no %s: the version resource is missing" % label
        got = version_numbers(text)
        if got is None:
            return "the built exe's %s (%s) is not a version" % (label, text)
        if got != want:
            return ("the built exe says %s %s, but this build is %s"
                    % (label, text, expected))
    return None


VERIFY_OPTIONS = ("--file-version", "--product-version", "--raw-file-version")


def check_release_file(release_path, latest_path, version, names, hashes_path=None):
    """--check-release: the same rule the read-back runs, called from the workflow.

    release_problems was exercised by tests and called by nothing, so the rule that
    ran at publish time was the shell and the rule that was tested was this module.
    Now the workflow calls this, and the shell checks stay as the sentences a
    failure prints.
    """
    import json
    with open(release_path, encoding="utf-8") as handle:
        release = json.load(handle)
    latest_tag = None
    if latest_path:
        try:
            with open(latest_path, encoding="utf-8") as handle:
                latest_tag = json.load(handle).get("tag_name")
        except (OSError, ValueError):
            latest_tag = ""
    hashes = None
    if hashes_path:
        hashes = {}
        with open(hashes_path, encoding="utf-8") as handle:
            for line in handle:
                parts = line.split()
                if len(parts) == 2:
                    hashes[parts[1].lstrip("*")] = parts[0].lower()
    problems = release_problems(release, version, names, hashes=hashes,
                               latest_tag=latest_tag)
    for problem in problems:
        print(problem)
    return 1 if problems else 0


def main(argv=None):
    """--verify-stamp: compare what a built exe reports against APP_VERSION.

    The workflow extracts the three fields with PowerShell and hands them here,
    so the comparison is one tested function rather than a second rule written
    in a YAML step.

    There is deliberately no way to pass the expected version: the verifier's
    job is to compare the exe against the constant in this tree, and a check
    that can be told a different constant is not a check on what was built.
    """
    args = list(sys.argv[1:] if argv is None else argv)
    if args[:1] == ["--check-release"]:
        rest = list(args[1:])
        values = {"--release": None, "--latest": None, "--version": None,
                  "--hashes": None}
        names = []
        while rest:
            key = rest.pop(0)
            if key == "--name":
                if not rest:
                    print("--name needs a value")
                    return 2
                names.append(rest.pop(0))
                continue
            if key not in values:
                print("unknown option: %s" % key)
                return 2
            if not rest:
                print("%s needs a value" % key)
                return 2
            values[key] = rest.pop(0)
        if not values["--release"] or not values["--version"] or not names:
            print("usage: version_stamp.py --check-release --release FILE "
                  "[--latest FILE] --version X --name NAME [--name NAME] [--hashes FILE]")
            return 2
        return check_release_file(values["--release"], values["--latest"],
                                  values["--version"], names, values["--hashes"])
    if args[:1] != ["--verify-stamp"]:
        print("usage: version_stamp.py --verify-stamp --file-version X "
              "--product-version X --raw-file-version X")
        return 2
    options = dict.fromkeys(VERIFY_OPTIONS, "")
    rest = args[1:]
    while rest:
        key = rest.pop(0)
        if key not in options:
            print("unknown option: %s (the expected version is APP_VERSION in "
                  "video_clean.py and cannot be passed in)" % key)
            return 2
        if not rest:
            print("%s needs a value" % key)
            return 2
        options[key] = rest.pop(0)
    expected = app_version(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    problem = stamp_mismatch(expected, options["--file-version"],
                             options["--product-version"], options["--raw-file-version"])
    if problem:
        print(problem)
        return 1
    print("the exe carries version %s in all three fields" % expected)
    return 0


def step_block(workflow, name):
    """One `- name:` step out of a workflow file, or "" when it is not there."""
    lines = str(workflow or "").splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip() == "- name: " + name:
            start = index
            break
    if start is None:
        return ""
    end = len(lines)
    for index in range(start + 1, len(lines)):
        if lines[index].startswith("      - name:"):
            end = index
            break
    return "\n".join(lines[start:end])


ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
STEP_CALL = re.compile(r"run:\s*bash\s+(tools/publish_steps/[A-Za-z0-9_.-]+\.sh)\s*$", re.M)
PUBLISH_STEPS = ("Work out which run to copy from",
                 "Check the build has binaries to publish",
                 "The artifact carries both names, for this exact version",
                 "Split into parts and push to the builds branch",
                 "Put both installers on the release for this version",
                 "Read the release back and refuse if it is not the pair this build made")


def step_call(workflow, name):
    """The script a step calls, or "" when it still builds its command inline."""
    found = STEP_CALL.search(step_block(workflow, name))
    return found.group(1) if found else ""


def step_text(workflow, name, root=None):
    """What a step actually runs: its script when it calls one, else its block.

    The bodies live in tools/publish_steps/ so that a rehearsal executes the same
    code the publish runs. The rules below are about what runs, so they read the
    script; a rule that kept reading the YAML would pass on a step that calls a
    script which no longer makes the comparison.
    """
    block = step_block(workflow, name)
    script = step_call(workflow, name)
    if not script:
        return block
    path = os.path.join(root or ROOT, script)
    try:
        with open(path, encoding="utf-8") as handle:
            return block + "\n" + handle.read()
    except OSError:
        return block


def inline_step_problems(workflow):
    """Steps that still carry their body, so a rehearsal cannot run them.

    A body in the workflow can only be exercised by copying it somewhere else,
    and a copy is not the thing that runs.
    """
    problems = []
    for name in PUBLISH_STEPS:
        if not step_block(workflow, name):
            problems.append("publish-installer.yml has no step named %r" % (name,))
        elif not step_call(workflow, name):
            problems.append("the step %r does not call a script under "
                            "tools/publish_steps/, so the only way to exercise it is to "
                            "copy its text, and a copy is not what runs" % (name,))
    return problems


def readback_problems(workflow):
    """What is missing from CI's read-back of the built exe, as sentences.

    Writing the resource and Windows being able to read it out of the shipped
    file are two different claims. Only a step that opens the built exe can
    check the second one, so this refuses a workflow that stops at the first.

    What this cannot do: run the step. It reads the YAML, so it proves the step
    names the verifier, hands it all three fields and contains an exit that
    propagates the verifier's code. It cannot prove that branch is reachable,
    which is why the step is kept to five lines a person can read.
    """
    block = step_text(workflow, READBACK_STEP)
    if not block:
        return ["build-windows.yml has no step named %r" % READBACK_STEP]
    problems = []
    if "VersionInfo" not in block:
        problems.append("the read-back step does not open the built file's VersionInfo")
    for field in STAMP_FIELDS:
        if field not in block:
            problems.append("the read-back step does not pass %s to the comparison" % field)
    if "--verify-stamp" not in block:
        problems.append("the read-back step does not run version_stamp.py --verify-stamp, "
                        "so the fields are printed and never compared")
    elif not PROPAGATES.search(block):
        problems.append("the read-back step does not act on the verifier's exit code, "
                        "so a wrong version would pass the build")
    return problems


BUILT_VERSION_STEP = "The artifact carries both names, for this exact version"
SPLIT_STEP = "Split into parts and push to the builds branch"
UPLOAD_STEP = "Put both installers on the release for this version"
RELEASE_READBACK_STEP = ("Read the release back and refuse if it is not the pair "
                         "this build made")
ZEROS = re.compile(r"^0+(?:\.0+){1,3}$")
# الشكل اللي الفحص بيتكتب بيه في الـworkflow، عشان الاختبار يشوف نفس اللي بيشتغل.
ZERO_REFUSAL = re.compile(r"\^0\+\(\\\.0\+\)\{1,3\}")
SHA_BOTH = re.compile(r'sha256sum\s+"\$base"\s+"\$legacy"')
GUARDED_LEGACY = re.compile(r'legacy="\$\{INSTALLER_LEGACY_NAME:-\}"')
ISS_VERSION_KEYS = ("VersionInfoVersion", "VersionInfoProductVersion")
# المقارنات نفسها، مش الحقول: أربع مقارنات في خطوات النشر كان ممكن تتشال
# والاختبارات كلها تفضل خضرا لأنها كانت بتدور على اسم الحقل مش على المقارنة.
REQUIRED_COMPARISONS = {
    "the digest compared to this build's checksum":
        '[ "$got_digest" != "sha256:$want_hash" ]',
    "releases/latest compared to this tag": '[ "$latest_tag" != "$tag" ]',
    "the exact asset set compared to this build's names":
        '[ "${on_release[*]:-}" != "${wanted[*]:-}" ]',
    "both names uploaded, not the new one only":
        'for name in "$INSTALLER_NAME" "$INSTALLER_LEGACY_NAME"; do',
}


def built_version_problem(value):
    """None when a value read out of a built installer can stand as its version.

    A version resource that was never written reads back as 0.0.0.0, and one
    that is missing reads back as nothing. A check that only asks "is it empty?"
    passes the first one, and then the publish step computes 0.0.0 from it and
    refuses every release forever with a message about the artifact not being
    the build. A wrong constant is not covered by a check for absence.
    """
    text = str(value or "").strip()
    if not text:
        return "the installer carries no FileVersion: the version resource is empty"
    if ZEROS.match(text):
        return ("the installer carries FileVersion %s: a resource written as zeros is "
                "the absence of a version, not one" % text)
    if version_numbers(text) is None:
        return "the installer's FileVersion %r is not a version" % (text,)
    return None


def _iss_section(text, name):
    """The lines of one [Section] out of an Inno script, or ""."""
    lines = str(text or "").splitlines()
    start = None
    for index, line in enumerate(lines):
        if line.strip().lower() == "[%s]" % name.lower():
            start = index + 1
            break
    if start is None:
        return ""
    end = len(lines)
    for index in range(start, len(lines)):
        if lines[index].strip().startswith("["):
            end = index
            break
    return "\n".join(lines[start:end])


def iss_problems(text, name="installer_qt.iss"):
    """What is wrong with an installer script's own version resource.

    Inno writes 0.0.0.0 into the setup exe when VersionInfoVersion is not set,
    so the number read back out of the installer is a constant that says nothing
    about the build - and every check downstream is then checking a constant.
    Both fields, because they are the same omission one line apart.
    """
    problems = []
    setup = _iss_section(text, "Setup")
    if not setup:
        return ["%s: no [Setup] section, so there is nowhere for the version "
                "resource to be declared" % name]
    for key in ISS_VERSION_KEYS:
        found = re.search(r"^\s*%s\s*=\s*(\S+)\s*$" % key, setup, re.M)
        if not found:
            problems.append("%s: [Setup] has no %s, so Inno writes 0.0.0.0 into the "
                            "installer's version resource" % (name, key))
        elif found.group(1).strip() != "{#MyAppVersion}":
            problems.append("%s: %s is %r, not the app version {#MyAppVersion}, so the "
                            "installer carries a second number that drifts from the "
                            "build" % (name, key, found.group(1).strip()))
    if not re.search(r'^\s*#define\s+MyAppVersion\s+"', str(text or ""), re.M):
        problems.append("%s: no #define MyAppVersion default, so the value has nothing "
                        "to fall back to when it is not passed on the command line" % name)
    return problems


RELEASE_FLAGS = ("draft", "prerelease")
DIGEST = re.compile(r"sha256:[0-9a-fA-F]{64}")


def release_problems(release, version, names, hashes=None, latest_tag=None):
    """What is wrong with a release an installed copy has to be able to find.

    The updater reads releases/latest, and GitHub never returns a draft or a
    prerelease from it: the request 404s, the check fails, and it says nothing.
    The version it compares against and the asset name it builds both come from
    the tag, so a tag that is not "v" plus the version makes every installed
    copy check, fail and stay silent. All four are checked here because each one
    alone leaves a release that exists and cannot be reached.

    The asset metadata is checked the way the client checks it
    (subflow_update.py:144-150): state "uploaded", a browser_download_url equal
    to the URL the updater builds itself, a sha256 digest present, and - when
    `hashes` maps a name to the sha256 this build recorded - a digest equal to
    it. A release can pass names, sizes and our own checksum and still be
    refused by every installed copy for any of those three.

    When `latest_tag` is given it is what releases/latest returned: it must be the
    same tag, because that endpoint is the one the client reads, and it is the
    only check here that asks the client's own question rather than a substitute
    for it. It cannot see a hotfix of an older version published after this one -
    that is the updater's choice of feed, fixed in its own change.

    This is the rule; the workflow checks the same things in bash because it
    cannot call this module, and publish_problems refuses a workflow that has
    stopped checking them.
    """
    problems = []
    if not isinstance(release, dict):
        return ["the release is not an object"]
    for flag in RELEASE_FLAGS:
        if type(release.get(flag)) is not bool:
            problems.append("the release does not say whether it is a %s" % flag)
        elif release[flag]:
            problems.append("the release is a %s: releases/latest does not return it, "
                            "so every installed copy's update check fails and stays "
                            "silent" % flag)
    tag = str(release.get("tag_name") or "")
    want = "v%s" % (version,)
    if tag != want:
        problems.append("the release's tag is %r, not %r: the updater takes the version "
                        "from the tag and builds the asset name from it, so any other "
                        "tag makes every installed copy fail silently" % (tag, want))
    assets = release.get("assets")
    if not isinstance(assets, list):
        problems.append("the release does not list its assets")
    else:
        if latest_tag is not None and str(latest_tag) != want:
            problems.append("releases/latest is %r where this build is %r: a client reading "
                            "that endpoint would not pick this release" % (latest_tag, want))
        found = sorted(str(a.get("name") or "") for a in assets
                       if isinstance(a, dict) and str(a.get("name") or "").endswith(".exe"))
        wanted = sorted(names)
        if found != wanted:
            problems.append("the release carries %s where this build made %s"
                            % (found or "no installer", wanted))
        for asset in assets:
            if not isinstance(asset, dict):
                continue
            name = str(asset.get("name") or "")
            if name not in wanted:
                continue
            if asset.get("state") != "uploaded":
                problems.append("%s on the release is in state %r, not 'uploaded': an "
                                "installed copy refuses metadata in any other state"
                                % (name, asset.get("state")))
            want_url = ("https://github.com/aasememam7800/subflow/releases/download/"
                        "%s/%s" % (want, name))
            if asset.get("browser_download_url") != want_url:
                problems.append("%s on the release points at %r where the updater builds "
                                "%r itself and compares"
                                % (name, asset.get("browser_download_url"), want_url))
            digest = asset.get("digest")
            if not isinstance(digest, str) or not DIGEST.fullmatch(digest):
                problems.append("%s on the release has no sha256 digest: the updater "
                                "requires one and refuses the asset without it" % name)
            elif hashes is not None:
                want_hash = str(hashes.get(name) or "").lower()
                if want_hash and digest.lower() != "sha256:" + want_hash:
                    problems.append("%s on the release has digest %s, this build recorded "
                                    "sha256:%s" % (name, digest, want_hash))
    return problems


def publish_problems(workflow, root=None):
    """What is missing from the publish workflow's own guarantees, as sentences.

    Three claims live here and each one is checked as text, because this module
    cannot run a GitHub workflow: the built version is refused when it is zeros,
    the pair that was checked is the pair that is exported and hashed, and the
    installers reach the release without a hand doing it. The last one has two
    halves - the upload, and reading the release back afterwards - because an
    upload that returned success is not the same claim as the release carrying
    the bytes this build made.

    `root` is where the step scripts are read from, so a test can point the
    rules at a changed copy of one script and see the rule refuse. It defaults
    to this repository, which is what production reads.
    """
    problems = inline_step_problems(workflow)
    built = step_text(workflow, BUILT_VERSION_STEP, root)
    if not built:
        problems.append("publish-installer.yml has no step named %r" % BUILT_VERSION_STEP)
    else:
        if not ZERO_REFUSAL.search(built):
            problems.append("the publish step refuses an empty built version but not one "
                            "written as zeros, so 0.0.0.0 passes as a version and every "
                            "release is refused forever")
        for name in ("INSTALLER_LEGACY_PATH", "INSTALLER_LEGACY_NAME", "INSTALLER_VERSION"):
            if "%s=" % name not in built:
                problems.append("the publish step does not export %s, so a later step "
                                "reads nothing where the pair or its tag should be" % name)
    split = step_text(workflow, SPLIT_STEP, root)
    if not split:
        problems.append("publish-installer.yml has no step named %r" % SPLIT_STEP)
    else:
        if not SHA_BOTH.search(split):
            problems.append("setup.sha256 does not cover both installer names, so the "
                            "legacy asset is published with no checksum to verify it by")
        if not GUARDED_LEGACY.search(split):
            problems.append("the split step reads INSTALLER_LEGACY_NAME without checking "
                            "it, so a missing export dies as an unbound variable under "
                            "set -u instead of naming what is missing")
    upload = step_text(workflow, UPLOAD_STEP, root)
    if upload and REQUIRED_COMPARISONS["both names uploaded, not the new one only"] not in upload:
        problems.append("the upload step does not loop over both installer names, so the "
                        "legacy asset can be dropped without a test noticing")
    if not upload:
        problems.append("publish-installer.yml has no step named %r, so the installers "
                        "reach the release by hand or not at all" % UPLOAD_STEP)
    else:
        for needle in (".draft", ".prerelease", ".tag_name"):
            if needle not in upload:
                problems.append("the upload step does not refuse a release that is a "
                                "draft, a prerelease or tagged differently (%s), so it "
                                "attaches installers to something no installed copy can "
                                "reach" % needle)
        if "gh release upload" not in upload:
            problems.append("the upload step does not upload a release asset")
        if "--clobber" not in upload:
            problems.append("the upload step does not replace an asset of the same name, "
                            "so a second publish of one version fails instead of "
                            "correcting it")
    readback = step_text(workflow, RELEASE_READBACK_STEP, root)
    if not readback:
        problems.append("publish-installer.yml has no step named %r, so nothing checks "
                        "what the release actually carries" % RELEASE_READBACK_STEP)
    else:
        if "--check-release" not in readback:
            problems.append("the read-back step does not call version_stamp.py "
                            "--check-release, so the tested rule has no production caller "
                            "and only the shell decides")
        if "repos/$REPO/releases/latest" not in readback:
            problems.append("the read-back step does not ask releases/latest, which is the "
                            "endpoint every installed copy reads")
        for needle in (".draft", ".prerelease", ".tag_name"):
            if needle not in readback:
                problems.append("the read-back step does not assert %s, so a release that "
                                "exists and cannot be reached passes" % needle)
        for needle in (".state", "browser_download_url", ".digest"):
            if needle not in readback:
                problems.append("the read-back step does not assert %s, which the updater "
                                "requires before it will download anything" % needle)
        for label in ("the digest compared to this build's checksum",
                      "releases/latest compared to this tag",
                      "the exact asset set compared to this build's names"):
            if REQUIRED_COMPARISONS[label] not in readback:
                problems.append("the read-back step no longer makes the comparison for %s; "
                                "reading the field is not checking it" % label)
        if ".assets" not in readback:
            problems.append("the read-back step does not read the release's asset list")
        if '"$artifact/setup.sha256"' not in readback:
            problems.append("the read-back step does not compare against the checksums "
                            "the same build wrote")
        if "size" not in readback:
            problems.append("the read-back step does not compare the asset size against "
                            "the file this build made")
    return problems


def spec_problems(text, name="spec"):
    """What is wrong with one spec's stamp, as sentences. Empty means nothing."""
    problems = []
    if STAMP_CALL not in text:
        problems.append("%s: no %s...), so the exe ships without a FileVersion"
                        % (name, STAMP_CALL))
    if not VERSION_ARG.search(text):
        problems.append("%s: EXE() does not pass version=, so the file is never used"
                        % name)
    if LITERAL_VERSION.search(text):
        problems.append("%s: a literal version= in the spec drifts from the "
                        "release tag; take it from version_stamp" % name)
    return problems


if __name__ == "__main__":
    raise SystemExit(main())
