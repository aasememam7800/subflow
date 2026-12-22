# -*- coding: utf-8 -*-
"""Every test double for process_one must accept the parameters the real one does.

A keyword parameter added to process_one left two doubles on the old signature.
One failed as "unexpected keyword argument"; the other failed as a five second
timeout waiting for a job to start, because the worker thread raised before the
first status signal, and the shard read like a slow runner. This gate makes that
lag fail as itself, at the double, before it can look like anything else.

Two things make it a gate rather than decoration:

  * The parameter list is read from the real function, never written down here.
    Adding a parameter to engine.process_one fails every double that has not
    caught up, without anyone editing this file.

  * The doubles are found by walking the tree, not by a list of the ones we
    remember. A plain `grep "def process_one"` finds the FakeEngine method and
    misses both assignment sites in test_qt_folder_watch.py; `grep
    "process_one ="` finds those two and misses the method; neither sees a
    lambda passed as `SimpleNamespace(process_one=...)`, a
    `mock.patch.object(engine, "process_one", ...)`, a `setattr`, or a
    `functools.partial`. All of those are collected from the AST here, and a
    site whose callable cannot be resolved fails the gate instead of being
    skipped, so it cannot pass by having stopped looking.

A double that is genuinely narrower than the real function is not the same
thing as a stale one, and the gate tells them apart by asking for the omission
to be declared, per site, with the exact parameter names and a reason. A
declared omission is only accepted when the omitted parameters are optional in
the real signature, so the declaration cannot hide a parameter the worker
actually passes. Nothing in the tree is narrower today, so NARROWER is empty:
the first narrower double has to say so out loud, and the declaration is
re-checked on every run rather than trusted once.
"""
import ast
import inspect
import os
import sys
import tempfile

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
sys.path.insert(0, ROOT)

import tkstub  # noqa: E402

tkstub.install()

import engine  # noqa: E402
import video_clean  # noqa: E402


# Sites allowed to accept fewer parameters than the real function, keyed by
# "path:line kind". The value is (omitted parameter names, reason). Every
# omitted name is checked against the real signature on every run: an optional
# parameter may be omitted, a required one may not, so a declaration cannot
# quietly cover a parameter the worker passes.
NARROWER = {}


class Unresolved(Exception):
    """A site that substitutes for process_one and cannot be read."""


_DEFAULT = object()


def _ast_signature(node):
    """The signature of a def/lambda node, without importing the module."""
    args = node.args
    params = []
    positional = list(args.posonlyargs) + list(args.args)
    first_default = len(positional) - len(args.defaults)
    for index, arg in enumerate(positional):
        kind = (inspect.Parameter.POSITIONAL_ONLY
                if index < len(args.posonlyargs)
                else inspect.Parameter.POSITIONAL_OR_KEYWORD)
        default = inspect.Parameter.empty if index < first_default else _DEFAULT
        params.append(inspect.Parameter(arg.arg, kind, default=default))
    if args.vararg:
        params.append(inspect.Parameter(args.vararg.arg,
                                        inspect.Parameter.VAR_POSITIONAL))
    for arg, default in zip(args.kwonlyargs, args.kw_defaults):
        params.append(inspect.Parameter(
            arg.arg, inspect.Parameter.KEYWORD_ONLY,
            default=inspect.Parameter.empty if default is None else _DEFAULT))
    if args.kwarg:
        params.append(inspect.Parameter(args.kwarg.arg,
                                        inspect.Parameter.VAR_KEYWORD))
    return inspect.Signature(params)


class Site(object):
    def __init__(self, path, line, kind, signature=None, blind=False):
        self.path = path
        self.line = line
        self.kind = kind
        self.signature = signature
        self.blind = blind

    @property
    def key(self):
        return "%s:%d %s" % (self.path, self.line, self.kind)


def _module_bindings(tree):
    """Every def and every simple `name = value`, by name and line.

    A double is often reached through a name: `fake_process_one` defined above
    the assignment, or `original = engine._vc.process_one` saved for the
    `finally` that puts the real one back. Both have to be followed to the
    value, or the gate reports that it cannot read a double that is perfectly
    readable two lines up.
    """
    found = {}
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            found.setdefault(node.name, []).append((node.lineno, node))
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if len(targets) == 1 and isinstance(targets[0], ast.Name) \
                    and node.value is not None:
                found.setdefault(targets[0].id, []).append((node.lineno, node.value))
    return found


def _text(node):
    try:
        return ast.unparse(node)
    except Exception:
        return type(node).__name__


def _resolve(node, bindings, where, line, seen=()):
    """('signature', sig), ('blind', why) or ('reference', None)."""
    if isinstance(node, (ast.Lambda, ast.FunctionDef, ast.AsyncFunctionDef)):
        return "signature", _ast_signature(node)
    if isinstance(node, ast.Name):
        if node.id in seen:
            raise Unresolved("%s: `%s` is defined in terms of itself"
                             % (where, node.id))
        candidates = [(number, value) for number, value in
                      (bindings.get(node.id) or []) if number <= line]
        if not candidates:
            raise Unresolved("%s: `%s` is not defined above this line, so its "
                             "parameters cannot be read" % (where, node.id))
        _, value = max(candidates, key=lambda pair: pair[0])
        return _resolve(value, bindings, where, line, seen + (node.id,))
    if isinstance(node, ast.Attribute) and node.attr == "process_one":
        # e.g. `fake.process_one = self.engine.process_one`: a reference to an
        # implementation this gate cannot read statically. It is not a new
        # signature, so it is recorded and left alone.
        return "reference", None
    if isinstance(node, ast.Call):
        name = _text(node.func).split(".")[-1]
        if name in ("Mock", "MagicMock", "NonCallableMock"):
            return "blind", "%s accepts anything" % _text(node.func)
        if name == "partial" and node.args:
            if node.keywords:
                raise Unresolved("%s: functools.partial with keyword arguments "
                                 "is not read by this gate" % where)
            kind, inner = _resolve(node.args[0], bindings, where, line)
            if kind != "signature":
                return kind, inner
            bound = len(node.args) - 1
            return "signature", inner.replace(
                parameters=list(inner.parameters.values())[bound:])
        raise Unresolved("%s: the callable is built by `%s`, which this gate "
                         "cannot read" % (where, _text(node.func)))
    raise Unresolved("%s: the substituted value is `%s`, which is not a "
                     "callable this gate can read" % (where, _text(node)))


def _literal(node, value):
    return isinstance(node, ast.Constant) and node.value == value


def _add(sites, relative, line, kind, value, bindings, blind=False):
    where = "%s:%d %s" % (relative, line, kind)
    if blind:
        sites.append(Site(relative, line, kind, None, True))
        return
    resolved, payload = _resolve(value, bindings, where, line)
    if resolved == "signature":
        sites.append(Site(relative, line, kind, payload))
    elif resolved == "blind":
        sites.append(Site(relative, line, kind, None, True))
    else:
        sites.append(Site(relative, line, kind, None, False))


def _collect(node, relative, bindings, sites):
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) \
            and node.name == "process_one":
        sites.append(Site(relative, node.lineno, "definition",
                          _ast_signature(node)))
        return
    if isinstance(node, (ast.Assign, ast.AnnAssign)):
        targets = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in targets:
            named = ((isinstance(target, ast.Name) and target.id == "process_one")
                     or (isinstance(target, ast.Attribute)
                         and target.attr == "process_one"))
            if named and node.value is not None:
                _add(sites, relative, node.lineno, "assignment", node.value,
                     bindings)
        return
    if isinstance(node, ast.keyword) and node.arg == "process_one":
        _add(sites, relative, node.value.lineno, "keyword", node.value,
             bindings)
        return
    if not isinstance(node, ast.Call):
        return
    name = _text(node.func).split(".")[-1]
    if name == "object" and len(node.args) >= 2 \
            and _literal(node.args[1], "process_one"):
        value = node.args[2] if len(node.args) > 2 else None
        for keyword in node.keywords:
            if keyword.arg in ("new", "new_callable"):
                value = keyword.value
        _add(sites, relative, node.lineno, "patch.object", value, bindings,
             blind=value is None)
    elif name == "patch" and node.args and _literal(node.args[0], "process_one"):
        value = node.args[1] if len(node.args) > 1 else None
        for keyword in node.keywords:
            if keyword.arg in ("new", "new_callable"):
                value = keyword.value
        _add(sites, relative, node.lineno, "patch", value, bindings,
             blind=value is None)
    elif name == "patch" and node.args and isinstance(node.args[0], ast.Constant) \
            and isinstance(node.args[0].value, str) \
            and node.args[0].value.split(".")[-1] == "process_one":
        value = node.args[1] if len(node.args) > 1 else None
        for keyword in node.keywords:
            if keyword.arg in ("new", "new_callable"):
                value = keyword.value
        _add(sites, relative, node.lineno, "patch", value, bindings,
             blind=value is None)
    elif name == "setattr" and len(node.args) >= 3 \
            and _literal(node.args[1], "process_one"):
        _add(sites, relative, node.lineno, "setattr", node.args[2],
             bindings)


def discover(root=ROOT):
    """Every place in the tree where something stands in for process_one."""
    sites = []
    for folder, subfolders, files in os.walk(root):
        subfolders[:] = [name for name in subfolders
                         if name not in (".git", "__pycache__")]
        for filename in sorted(files):
            if not filename.endswith(".py"):
                continue
            path = os.path.join(folder, filename)
            relative = os.path.relpath(path, root).replace(os.sep, "/")
            with open(path, encoding="utf-8") as handle:
                tree = ast.parse(handle.read(), filename=path)
            bindings = _module_bindings(tree)
            for node in ast.walk(tree):
                _collect(node, relative, bindings, sites)
    sites.sort(key=lambda site: (site.path, site.line))
    return sites


def _without_self(signature):
    names = list(signature.parameters)
    if names and names[0] in ("self", "cls"):
        return signature.replace(
            parameters=list(signature.parameters.values())[1:])
    return signature


def _named(signature):
    return [name for name, parameter in signature.parameters.items()
            if parameter.kind not in (inspect.Parameter.VAR_POSITIONAL,
                                      inspect.Parameter.VAR_KEYWORD)]


def problems_for(site, signature, real, narrower=()):
    """Why this double cannot stand in for the real function, or []."""
    if site.blind:
        return []
    signature = _without_self(signature)
    if any(parameter.kind is inspect.Parameter.VAR_POSITIONAL
           for parameter in signature.parameters.values()) \
            and any(parameter.kind is inspect.Parameter.VAR_KEYWORD
                    for parameter in signature.parameters.values()):
        return []          # `lambda *args, **kwargs`: accepts every call.
    real_names = _named(real)
    problems = []
    optional = set(name for name, parameter in real.parameters.items()
                   if parameter.default is not inspect.Parameter.empty)
    for name in narrower:
        if name not in real.parameters:
            problems.append("%s omits %r, which the real function does not have"
                            % (site.key, name))
        elif name not in optional:
            problems.append("%s omits %r, which is required in the real "
                            "signature, so no caller can leave it out"
                            % (site.key, name))
    expected = [name for name in real_names if name not in narrower]
    actual = _named(signature)
    if actual != expected:
        problems.append(
            "%s declares (%s); the real function declares (%s). A call that "
            "works on the real function can fail here as a TypeError, which is "
            "the lag this gate exists to name."
            % (site.key, ", ".join(actual), ", ".join(real_names)))
        return problems
    positional = [name for name, parameter in real.parameters.items()
                  if name in expected
                  and parameter.kind in (inspect.Parameter.POSITIONAL_ONLY,
                                         inspect.Parameter.POSITIONAL_OR_KEYWORD)]
    keywords = dict((name, None) for name in expected)
    for call, arguments in (("positional", positional), ("keyword", keywords)):
        try:
            if call == "positional":
                signature.bind(*arguments)
            else:
                signature.bind(**arguments)
        except TypeError as error:
            problems.append("%s cannot take the %s call the real function "
                            "accepts: %s" % (site.key, call, error))
    return problems


def real_signature():
    return inspect.signature(engine.process_one), \
        inspect.signature(video_clean.process_one)


def test_the_facade_and_the_implementation_accept_the_same_parameters():
    facade, implementation = real_signature()
    assert list(facade.parameters) == list(implementation.parameters), (
        "engine.process_one %s and video_clean.process_one %s disagree; the "
        "facade forwards by name, so a parameter added on one side only is a "
        "call that fails inside the engine" % (tuple(facade.parameters),
                                               tuple(implementation.parameters)))
    assert [p.kind for p in facade.parameters.values()] == \
        [p.kind for p in implementation.parameters.values()], (
            "the facade and the implementation disagree on parameter kinds")


def test_every_double_in_the_tree_accepts_the_real_parameters():
    real, _ = real_signature()
    sites = discover()
    assert sites, ("no test double for process_one was found in the tree. The "
                   "gate has nothing to check, so it must not pass: either the "
                   "search broke or every double was removed, and both need a "
                   "human to look.")
    problems = []
    for site in sites:
        narrower = NARROWER.get(site.key, ((), ""))[0]
        if site.signature is not None:
            problems.extend(problems_for(site, site.signature, real, narrower))
    assert not problems, "\n".join(problems)


def test_a_stale_double_fails_and_names_the_parameter_it_is_missing():
    real, _ = real_signature()
    stale = inspect.Signature(
        inspect.Parameter(name, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        for name in list(real.parameters)[:-1])
    site = Site("tests/fake.py", 1, "assignment")
    problems = problems_for(site, stale, real)
    assert problems, "a double one parameter behind the real function passed"
    assert list(real.parameters)[-1] in problems[0]


def test_a_narrower_double_passes_when_the_omission_is_declared_and_optional():
    real, _ = real_signature()
    optional = [name for name, parameter in real.parameters.items()
                if parameter.default is not inspect.Parameter.empty]
    if optional:
        omitted = optional[-1]
    else:
        omitted = "extra_optional"
        real = real.replace(parameters=list(real.parameters.values()) + [
            inspect.Parameter(omitted, inspect.Parameter.POSITIONAL_OR_KEYWORD,
                              default=None)])
    narrow = inspect.Signature(
        parameter for name, parameter in real.parameters.items()
        if name != omitted)
    site = Site("tests/fake.py", 2, "assignment")
    assert problems_for(site, narrow, real, (omitted,)) == []


def test_a_declared_omission_of_a_required_parameter_is_rejected():
    real, _ = real_signature()
    first = list(real.parameters)[0]
    narrow = inspect.Signature(
        parameter for name, parameter in real.parameters.items()
        if name != first)
    site = Site("tests/fake.py", 3, "assignment")
    problems = problems_for(site, narrow, real, (first,))
    assert problems and "required" in problems[0]


def test_a_double_with_swapped_parameters_fails_even_though_it_binds():
    real, _ = real_signature()
    names = list(real.parameters)
    swapped = names[:]
    swapped[-1], swapped[-2] = swapped[-2], swapped[-1]
    signature = inspect.Signature(
        inspect.Parameter(name, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        for name in swapped)
    site = Site("tests/fake.py", 4, "assignment")
    problems = problems_for(site, signature, real)
    assert problems, ("a double that swaps two parameters passed; every call "
                      "would hand the wrong value to the wrong argument")


def test_a_blind_double_is_accepted_and_a_positional_only_lambda_is_not():
    real, _ = real_signature()
    blind = inspect.Signature([
        inspect.Parameter("args", inspect.Parameter.VAR_POSITIONAL),
        inspect.Parameter("kwargs", inspect.Parameter.VAR_KEYWORD)])
    site = Site("tests/fake.py", 5, "assignment")
    assert problems_for(site, blind, real) == []
    positional_only = inspect.Signature([
        inspect.Parameter("args", inspect.Parameter.VAR_POSITIONAL)])
    problems = problems_for(site, positional_only, real)
    assert problems, ("a `lambda *_:` double accepts positional arguments "
                      "only; it rejects every named parameter, which is how it "
                      "broke as a timeout")


def test_the_search_finds_defs_assignments_patches_and_keywords():
    fixture = (
        "import functools\n"
        "import unittest.mock as mock\n"
        "class Fake(object):\n"
        "    def process_one(self, video, settings):\n"
        "        pass\n"
        "def wrapper(video, settings, job, on_status, on_progress, on_cue=None):\n"
        "    pass\n"
        "fake = Fake()\n"
        "fake.process_one = wrapper\n"
        "fake.process_one = lambda *a, **k: None\n"
        "SimpleNamespace(process_one=wrapper)\n"
        "mock.patch.object(fake, 'process_one', wrapper)\n"
        "mock.patch.object(fake, 'process_one')\n"
        "mock.patch('mod.process_one', wrapper)\n"
        "setattr(fake, 'process_one', wrapper)\n"
        "fake.process_one = functools.partial(wrapper, 'video')\n"
    )
    folder = tempfile.mkdtemp()
    path = os.path.join(folder, "test_fixture.py")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(fixture)
    sites = discover(folder)
    kinds = sorted(site.kind for site in sites)
    for kind in ("definition", "assignment", "keyword", "patch.object",
                 "patch", "setattr"):
        assert kind in kinds, (kind, kinds)
    assert kinds.count("assignment") >= 3, kinds
    assert any(site.blind for site in sites), "a value-less patch is not blind"
    assert any(site.signature is not None
               and list(site.signature.parameters)[:1] == ["settings"]
               for site in sites), "a partial did not drop its bound parameter"
