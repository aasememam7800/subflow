#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Turn the verdict comments on a pull request into two status checks.

`verdict_record.py` decides what a valid verdict is. This file is the part that
talks to GitHub: it reads the event that woke the workflow, fetches the
comments, runs the rules, and reports `verdict/code` and `verdict/readiness`
for the commit the pull request is on right now.

It does not post those two as check runs through the API any more. A check run
created that way was not counted by a required status check even when its name,
its app and its head all matched the ruleset, so the verdicts never blocked
anything. `--decision` writes the two results where the workflow's own jobs can
read them, and the workflow reports them as job checks named exactly
`verdict/code` and `verdict/readiness`. This file no longer publishes anything:
a comment on a pull request re-runs the pull_request_target run instead, so the
check that carries the verdict is always a job check.

Why two checks and not one: the two layers are separate questions, and the
failure that prompted this was one of them silently missing. Two names make
"code approved, readiness absent" visible in the checks list instead of buried
in prose.

Why the checks are posted on the head and not on the merge ref: a verdict
governs a head. When the head moves the checks are posted again against the new
head and the old verdict no longer binds, which is the behaviour rule 25 of the
constitution asks for and the behaviour the audit found missing.

Nothing here runs code from the pull request. The workflow checks out the base
branch, so a change cannot edit the gate that judges it.

Usage (the workflow passes the event through the environment):

    python tools/verdict_gate.py --event "$GITHUB_EVENT_PATH" \\
        --event-name "$GITHUB_EVENT_NAME" --repo "$GITHUB_REPOSITORY"

Exit codes: 0 when a decision was reached (whatever its conclusion), 1 when the
gate could not reach one at all — the workflow then reports both verdicts as
failed with that reason rather than leaving a required check missing.
"""
import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import verdict_record as vr  # noqa: E402

API = "https://api.github.com"
CHECK_NAMES = {"code": "verdict/code", "readiness": "verdict/readiness"}
ISSUER_FILE = ".github/verdict-issuers.txt"
LAYER_TITLE = {"code": "Code verdict", "readiness": "Readiness verdict"}


class ApiError(RuntimeError):
    pass


class Api(object):
    def __init__(self, repo, token, base_url=API):
        self.repo = repo
        self.token = token
        self.base_url = base_url
        self._commit_cache = {}

    def _request(self, method, path, payload=None):
        url = path if path.startswith("http") else self.base_url + path
        data = None
        headers = {
            "Accept": "application/vnd.github+json",
            "Authorization": "Bearer %s" % self.token,
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "subflow-verdict-gate",
        }
        if payload is not None:
            data = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        request = urllib.request.Request(url, data=data, headers=headers,
                                         method=method)
        # One retry on a 5xx: GitHub returns 500 from the check-runs endpoint
        # now and then, and a gate that gives up leaves a required check
        # missing, which reads to the pull request as a stuck merge.
        for attempt in (1, 2):
            try:
                with urllib.request.urlopen(request, timeout=30) as response:
                    body = response.read().decode("utf-8")
                break
            except urllib.error.HTTPError as error:
                detail = error.read().decode("utf-8", "replace")[:400]
                if error.code >= 500 and attempt == 1:
                    time.sleep(2)
                    continue
                raise ApiError("%s %s -> HTTP %s: %s"
                               % (method, url, error.code, detail))
            except urllib.error.URLError as error:
                if attempt == 1:
                    time.sleep(2)
                    continue
                raise ApiError("%s %s -> %s" % (method, url, error))
        return json.loads(body) if body.strip() else None

    def get(self, path):
        return self._request("GET", path)

    def post(self, path, payload):
        return self._request("POST", path, payload)

    def pull(self, number):
        return self.get("/repos/%s/pulls/%d" % (self.repo, number))

    def issue_comments(self, number):
        comments = []
        page = 1
        while page <= 10:
            batch = self.get("/repos/%s/issues/%d/comments?per_page=100&page=%d"
                             % (self.repo, number, page))
            comments.extend(batch)
            if len(batch) < 100:
                break
            page += 1
        return comments

    def commit_parents(self, sha):
        if sha not in self._commit_cache:
            info = self.get("/repos/%s/commits/%s" % (self.repo, sha))
            self._commit_cache[sha] = [p["sha"] for p in info.get("parents", [])]
        return self._commit_cache[sha]

    def pulls_for_commit(self, sha):
        data = self.get("/repos/%s/commits/%s/pulls" % (self.repo, sha))
        return data or []

def read_issuers(path=ISSUER_FILE):
    if not os.path.exists(path):
        raise ApiError("%s is missing, so the gate cannot tell who may issue a "
                       "verdict" % path)
    issuers = set()
    with open(path, encoding="utf-8") as handle:
        for line in handle:
            line = line.split("#", 1)[0].strip()
            if line:
                issuers.add(line)
    if not issuers:
        raise ApiError("%s lists no issuers" % path)
    return issuers


def aware(text):
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    return datetime.datetime.fromisoformat(text)


LAYER_IN_BLOCK = re.compile(r'"layer"\s*:\s*"(code|readiness)"')

# The block's own terminator, in either form, and the fence that closes the
# code block it lives in. A block that cannot be parsed still has an end in the
# text, and the search for its layer has to stop there.
BLOCK_ENDS = ("-->", "--&gt;")
FENCE = "```"


def blocks(body):
    """Every verdict block in a comment, each with its own text and offset.

    `verdict_record.parse_body` walks the blocks and raises on the first one it
    cannot close, so the caller never learns which block failed. This walks the
    same boundaries and hands each block back on its own, so a failure is
    charged to the block that failed and to nothing else: not to the prose
    around it, and not to another block in the same comment.

    Each entry is {"start": offset, "stop": offset or None, "closed": bool,
    "text": the block's own text}. An unclosed block runs to the end of the
    comment, so its text is cut at the escaped terminator or the closing fence
    when either is there - the only text that can be attributed to it.
    """
    found = []
    index = 0
    while True:
        start = body.find(vr.BEGIN, index)
        if start < 0:
            break
        # The end of this block is the nearest terminator of either form. The
        # literal one closes the block; the escaped one is a block that never
        # closed, and it still marks where this block stops and the next text
        # begins - without that, a comment carrying an escaped terminator and a
        # later literal one would be read as a single block.
        ends = [(body.find(marker, start), marker) for marker in BLOCK_ENDS]
        ends = [(at, marker) for at, marker in ends if at >= 0]
        if not ends:
            tail = body[start:]
            cut = len(tail)
            fence = tail.find(FENCE, len(vr.BEGIN))
            if fence >= 0:
                cut = fence
            found.append({"start": start, "stop": None, "closed": False,
                          "text": tail[:cut]})
            break
        at, marker = min(ends)
        if marker == vr.END:
            found.append({"start": start, "stop": at, "closed": True,
                          "text": body[start:at + len(vr.END)]})
            index = at + len(vr.END)
        else:
            found.append({"start": start, "stop": None, "closed": False,
                          "text": body[start:at]})
            index = at + len(marker)
    return found


def layers_in_block(text):
    """Every layer one block names inside itself, in the order they appear.

    The argument is a single block's own text, never a whole comment: the
    answer has to come from the block that failed. A block that names one layer
    fails that layer. A block that names both - a field saying code and a
    sentence inside the same block about the readiness record - fails both,
    because the block is unreadable and nothing inside it can be trusted to say
    which layer it was for. An empty list means it names none, which fails both
    for the same reason. Unreadable is not "no verdict".
    """
    seen = []
    for found in LAYER_IN_BLOCK.finditer(text):
        if found.group(1) not in seen:
            seen.append(found.group(1))
    return seen


def _uncounted_note(comment, error):
    """The line a run reports for a block it could not count.

    One shape for every unreadable block: the comment id and why it could not
    be read. There is no second shape for a block that seems to be about some
    other head, because nothing inside a block the parser cannot read is read
    for anything, and a block that is about another head is excluded by binding
    only when it is readable.
    """
    return "comment %s: %s" % (comment.get("id"), error)


class FilesThatMoved(object):
    """Are the files that moved between the record's base and the tip disjoint?

    The gate bound a record's base to the tip exactly, so every merge staled
    every approved head - including heads whose files nobody had touched. The
    rule set on 22 December accepts a moved base when the two file sets do not
    meet. This answers that question and nothing else: `git diff --name-only`
    between the base the record names and the tip now, against the pull
    request's own file list from the API, with every page read.

    It is the smaller claim, in both directions: the record no longer claims
    the composition was tested - it claims that the files it reviewed are not
    the ones that moved. What looks at the composition is the shard run on the
    merged head, and nothing else here does. Two files can interact without
    being the same file, a moved base can add a test this code now fails, and
    neither is visible from a file list.

    The record's base must also be an ancestor of the tip: a commit from
    another branch is not a base this pull request sat on, and disjointness
    between two unrelated commits proves nothing.
    """

    def __init__(self, api, number, root=None):
        self.api = api
        self.number = number
        self._root = root or os.getcwd()
        self._cache = {}
        self._files = None

    def _git(self, *args):
        try:
            proc = subprocess.run(("git",) + args, cwd=self._root,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as error:
            return 1, "", str(error)
        return (proc.returncode, proc.stdout.decode("utf-8", "replace"),
                proc.stderr.decode("utf-8", "replace"))

    def _pull_files(self):
        if self._files is not None:
            return self._files
        found = set()
        page = 1
        while True:
            batch = self.api.get("/repos/%s/pulls/%d/files?per_page=100&page=%d"
                                 % (self.api.repo, self.number, page))
            if not batch:
                break
            found.update(item.get("filename") or "" for item in batch)
            if len(batch) < 100:
                break
            page += 1
        self._files = {name for name in found if name}
        return self._files

    def __call__(self, record_base, base_tip):
        key = (record_base, base_tip)
        if key not in self._cache:
            self._cache[key] = self._answer(record_base, base_tip)
        return self._cache[key]

    def _answer(self, record_base, base_tip):
        try:
            mine = self._pull_files()
        except (ApiError, KeyError, TypeError) as error:
            return False, ("this pull request's file list could not be read: %s"
                           % error)
        if not mine:
            return False, "this pull request lists no files, so nothing is shown to be disjoint"
        code, out, err = self._git("fetch", "--no-tags", "--quiet", "origin",
                                   record_base, base_tip)
        if code != 0:
            last = ((err or "").strip().splitlines() or ["no message"])[-1]
            return False, "the two commits could not be fetched (%s)" % last
        # The record's base has to be behind the tip. A commit from another
        # branch is not a base this pull request ever sat on, and a diff
        # between two unrelated commits can be disjoint while saying nothing
        # about what happened between them - so ancestry is refused on its own,
        # before disjointness is asked. Before this rule existed, `lands` was
        # what refused that shape; loosening `lands` would otherwise have
        # removed the refusal with it.
        code, _out, _err = self._git("merge-base", "--is-ancestor",
                                     record_base, base_tip)
        if code != 0:
            return False, ("%s is not an ancestor of the tip %s, so the record's "
                           "base is not a composition this pull request ever sat "
                           "on" % (record_base[:7], base_tip[:7]))
        code, out, err = self._git("diff", "--name-only", record_base, base_tip)
        if code != 0:
            last = ((err or "").strip().splitlines() or ["no message"])[-1]
            return False, ("the files that moved between %s and %s could not be "
                           "read (%s)" % (record_base[:7], base_tip[:7], last))
        moved = {line.strip() for line in (out or "").splitlines() if line.strip()}
        overlap = sorted(moved & mine)
        if overlap:
            return False, ("the files that moved include %s, which this pull "
                           "request also changes" % ", ".join(overlap[:5]))
        return True, ("%d file(s) moved between %s and %s, none of them among "
                      "this pull request's %d" % (len(moved), record_base[:7],
                                                  base_tip[:7], len(mine)))


def collect(api, number, head_sha, issuers, comments=None, lands=None,
            disjoint=None):
    """The validated, bound decision for one pull request."""
    pull = api.pull(number)
    # The tip of the base branch now, and only that. The sha frozen onto the
    # pull request when it was opened is not the base any more once main moves,
    # and a verdict is bound to one exact composition: this head on this base.
    # When the tip cannot be read the gate says so instead of falling back to a
    # stale sha, because a stale sha would make an old verdict look current.
    base_ref = (pull.get("base") or {}).get("ref") or "main"
    try:
        base_tip = api.get("/repos/%s/git/ref/heads/%s"
                           % (api.repo, base_ref))["object"]["sha"]
    except (ApiError, KeyError, TypeError) as error:
        raise ApiError("could not read the tip of %s, so no verdict can be "
                       "bound to a composition: %s" % (base_ref, error))
    if comments is None:
        comments = api.issue_comments(number)
    candidates = []
    problems = []
    unreadable = []
    for comment in comments:
        body = comment.get("body") or ""
        if vr.BEGIN not in body:
            continue
        # Block by block, so a block that cannot be read is charged to itself.
        # A comment may carry one block per layer, and the first of them being
        # readable says nothing about the second.
        for block in blocks(body):
            text = block["text"]
            layers = layers_in_block(text)
            try:
                records = vr.parse_body(text)
            except vr.VerdictError as error:
                problems.append(_uncounted_note(comment, error))
                note = {"comment_id": comment.get("id"), "layers": layers,
                        "message": str(error), "offset": block["start"]}
                unreadable.append(note)
                continue
            for raw in records:
                try:
                    validated = vr.validate(raw)
                except vr.VerdictError as error:
                    problems.append(_uncounted_note(comment, error))
                    note = {"comment_id": comment.get("id"), "layers": layers,
                            "message": str(error), "offset": block["start"]}
                    unreadable.append(note)
                    continue
                why = vr.check_prose(body, validated)
                if why:
                    # A record that does not say who says it is not a verdict
                    # the gate may count, however well-formed its block is.
                    problems.append("comment %s: %s"
                                    % (comment.get("id"), why))
                    unreadable.append({"comment_id": comment.get("id"),
                                       "layers": [validated.get("layer")],
                                       "message": why,
                                       "offset": block["start"]})
                    continue
                # Only a record that passed both checks is a candidate. The
                # append used to sit outside this loop, so a failure fell
                # through to it with whatever `validated` held - an
                # UnboundLocalError when the failure was a parse error, and a
                # refused record offered as the chosen one otherwise.
                candidates.append({
                    "record": validated,
                    "comment_id": comment.get("id"),
                    "author": (comment.get("user") or {}).get("login", ""),
                    "comment_at": aware(comment.get("created_at")),
                    "url": comment.get("html_url"),
                })
    ctx = {
        "pr": number,
        "head_sha": head_sha,
        "base_tip": base_tip,
        "lands": lands if lands is not None else LandsAsRead(os.getcwd()),
        "disjoint": (disjoint if disjoint is not None
                     else FilesThatMoved(api, number)),
        "merge_parents": _MergeParents(api, candidates),
        "author": "",
        "comment_at": aware(pull.get("created_at")),
        "issuers": issuers,
        "unreadable": unreadable,
    }
    result = vr.evaluate(candidates, ctx)
    result["problems"] = problems
    result["pr"] = number
    result["head_sha"] = head_sha
    # The tuple the decision was reached on. The head is the one the caller
    # asked about; the base is the tip read above, which is the one every
    # verdict had to name exactly to bind at all.
    result["base_sha"] = base_tip
    return result


class LandsAsRead(object):
    """Does this head still land on the current tip as the tree that was read?

    Two questions, both measured in git rather than inferred from the graph:
    is the tip an ancestor of the head, and does merging the tip into the head
    produce the head's own tree. The second is what makes the rule safe - a
    head can contain the tip and still have been changed after the review, and
    then the merge tree is not the head tree and the verdict is void.
    """

    def __init__(self, root, git=None):
        self._root = root
        self._git = git or self._run_git
        self._cache = {}

    def _run_git(self, *args, **kwargs):
        env = kwargs.get("env")
        try:
            proc = subprocess.run(("git",) + args, cwd=self._root, env=env,
                                  stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        except OSError as error:
            return 1, "", str(error)
        return (proc.returncode, proc.stdout.decode("utf-8", "replace"),
                proc.stderr.decode("utf-8", "replace"))

    def __call__(self, head_sha, base_tip):
        key = (head_sha, base_tip)
        if key not in self._cache:
            self._cache[key] = self._answer(head_sha, base_tip)
        return self._cache[key]

    MIN_GIT = (2, 38)
    # The major and minor, anchored on the prefix git itself prints. The last
    # token is not the version on every git: Apple's ends in "(Apple Git-148)"
    # and some vendors append their own build, so reading the last token refused
    # supported builds for a reason that had nothing to do with the code being
    # judged. Anchored at the start, a suffix cannot reach the numbers, and a
    # line that is not git's version line still parses to nothing.
    VERSION = re.compile(r"^git version (\d+)\.(\d+)")

    def _git_version(self):
        """(version, the text git printed). The text is what a refusal names."""
        code, out, _err = self._git("--version")
        text = (out or "").strip()
        if code != 0 or not text:
            return None, text or "an unreadable git version"
        found = self.VERSION.match(text)
        if not found:
            return None, text
        return (int(found.group(1)), int(found.group(2))), text

    def _answer(self, head_sha, base_tip):
        code, _out, err = self._git("fetch", "--no-tags", "--quiet", "origin",
                                    base_tip, head_sha)
        if code != 0:
            last = ((err or "").strip().splitlines() or ["no message"])[-1]
            return False, "the two commits could not be fetched (%s)" % last
        # The measurement is `merge-tree --write-tree` or nothing. A fallback
        # would be a second implementation of the very thing this gate exists to
        # measure, and when the two disagree the gate would approve a tree it
        # did not compute with nothing in the output saying which one ran. A
        # refusal that names the missing capability is a fact; a quieter
        # approximation is a guess.
        version, version_text = self._git_version()
        if version is None or version < self.MIN_GIT:
            return False, ("this git cannot answer the question: the gate needs "
                           "`merge-tree --write-tree`, which git added in 2.38, and "
                           "this is %s" % version_text)
        code, out, err = self._git("merge-tree", "--write-tree", base_tip, head_sha)
        tree = (out or "").strip().splitlines()[:1]
        if code != 0 or not tree:
            last = ((err or "").strip().splitlines() or [""])[-1]
            return False, ("merging the current tip into the head does not land cleanly"
                           + (" (%s)" % last if last else ""))
        code, out, _err = self._git("rev-parse", head_sha + "^{tree}")
        head_tree = (out or "").strip()
        if code != 0 or not head_tree:
            return False, "the head tree could not be read"
        if tree[0] == head_tree:
            return True, ""
        # The rule has already decided: what would land is not what was read.
        # The ancestry question only explains why, in words a person can act on.
        code, _out, _err = self._git("merge-base", "--is-ancestor", base_tip, head_sha)
        if code != 0:
            return False, ("the head does not contain the current tip, so the merge "
                           "would land as a tree nobody read")
        return False, ("the merge tree %s is not the head tree %s"
                       % (tree[0][:7], head_tree[:7]))


class _MergeParents(dict):
    """Lazily answers "what are this commit's parents" for tested_merge_sha.

    A dict subclass so the pure evaluator keeps its plain mapping contract,
    and a missing commit answers with None, which the evaluator refuses.
    """

    def __init__(self, api, candidates):
        dict.__init__(self)
        self._api = api
        self._shas = {c["record"].get("tested_merge_sha") for c in candidates
                      if c["record"].get("tested_merge_sha")}

    def get(self, sha, default=None):
        if sha not in self._shas:
            return default
        if sha not in self:
            try:
                dict.__setitem__(self, sha, self._api.commit_parents(sha))
            except ApiError:
                dict.__setitem__(self, sha, [])
        return dict.get(self, sha, default)


def merge_group_targets(api, event):
    """Every pull request the queue put into this merge commit.

    The queue builds one commit on top of the base; for a group of entries that
    commit is a chain of merges. Walking the first-parent chain and taking the
    second parent of each merge recovers the heads that are about to land, and
    each of them has to carry its own verdicts.
    """
    group = event.get("merge_group") or {}
    head = group.get("head_sha")
    base = group.get("base_sha")
    if not head or not base:
        raise ApiError("the merge_group event carries no head_sha/base_sha")
    targets = []
    current = head
    seen = set()
    while current and current != base and current not in seen:
        seen.add(current)
        parents = api.commit_parents(current)
        if len(parents) < 2:
            # Not a merge commit: nothing queued on top of the base can be
            # recovered from it, so say so instead of passing on an empty set.
            raise ApiError("commit %s has %d parent(s), so the queued pull "
                           "requests cannot be recovered from it"
                           % (current[:7], len(parents)))
        queued_head = parents[1]
        pulls = api.pulls_for_commit(queued_head)
        match = [p for p in pulls
                 if (p.get("head") or {}).get("sha") == queued_head]
        if not match:
            raise ApiError("head %s in the merge group resolves to no pull "
                           "request" % queued_head[:7])
        targets.append((match[0]["number"], queued_head))
        current = parents[0]
    if current != base:
        raise ApiError("the merge group's first-parent chain did not reach the "
                       "base %s" % base[:7])
    if not targets:
        raise ApiError("the merge group contains no pull request")
    return targets


def summary_markdown(result, layer):
    entry = result["layers"][layer]
    lines = []
    if entry["chosen"]:
        chosen = entry["chosen"]
        lines.append("**%s** from `%s` at %s"
                     % (chosen["verdict"], chosen["issuer"], chosen["issued_at"]))
        lines.append("")
        lines.append("- head `%s` (the pull request's current head)"
                     % chosen["head_sha"])
        lines.append("- scope: %s" % chosen["scope"])
        lines.append("- evidence seen: %s" % "; ".join(chosen["evidence"]))
        lines.append("- not tested: %s"
                     % ("; ".join(chosen["not_tested"]) or "(nothing declared)"))
        if chosen["url"]:
            lines.append("- comment: %s" % chosen["url"])
        if chosen.get("attestation"):
            lines.append("- attestation: %s `%s` at %s"
                         % (chosen["attestation"].get("channel", "?"),
                            chosen["attestation"]["ref"],
                            chosen["attestation"]["at"]))
    else:
        lines.append("**No %s verdict binds PR #%s at head `%s`.**"
                     % (layer, result["pr"], result["head_sha"]))
        lines.append("")
        lines.append("Post a comment on this pull request carrying a "
                     "`subflow-verdict` block for this exact head. The shape "
                     "is in `docs/review-chain.md`.")
    if entry["refused"]:
        lines.append("")
        lines.append("Refused verdicts on this pull request:")
        for item in entry["refused"]:
            lines.append("- comment %s (%s): %s"
                         % (item["comment_id"], item["verdict"], item["reason"]))
    if result.get("problems"):
        lines.append("")
        lines.append("Unreadable verdict blocks:")
        for problem in result["problems"]:
            lines.append("- %s" % problem)
    return "\n".join(lines)


def independence_line(result):
    if not result["independent_issuers"]:
        return ("Independence: no verdict to attribute yet, so this is zero "
                "reviewers rather than one or two.")
    if result["same_person_dual"]:
        return ("Independence: **same-person dual coverage**. The layers above "
                "come from %s, which is one reviewer, not two."
                % (", ".join("`%s`" % i for i in result["independent_issuers"])
                   or "no login"))
    return ("Independence: %d distinct issuer(s): %s."
            % (result["independent_reviewers"],
               ", ".join("`%s`" % i for i in result["independent_issuers"])))


def write_decision(path, number, head_sha, result):
    """Write the two verdicts where the workflow's job checks can read them.

    The gate used to publish the verdicts as check runs created through the
    API. A check run made that way is not counted by a required status check
    even when the name, the app and the head all match, so the verdicts never
    blocked anything. The workflow now runs one job per verdict and the job's
    own check carries the decision; this file is the hand-off between the job
    that decides and the jobs that report.
    """
    decision = {
        "pull_request": number,
        "head_sha": head_sha,
        "base_sha": result.get("base_sha"),
        "passed": bool(result["passed"]),
        # A block that could not be read is not a verdict, and it is not
        # nothing either: somebody wrote it and it was not counted. It travels
        # with the decision whatever the decision was, so a run that passed on
        # other records still names the attempt. Before this the note existed
        # only inside the reason of a layer that had already failed, which is
        # exactly the case where nobody needs to be told.
        "unreadable": list(result.get("problems") or []),
        "layers": {},
    }
    for layer in vr.LAYERS:
        entry = result["layers"][layer]
        decision["layers"][layer] = {
            "check": CHECK_NAMES[layer],
            "passed": bool(entry["passed"]),
            "reason": entry["reason"],
        }
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(decision, handle, indent=1, ensure_ascii=False)
    print("  decision written: %s" % path)
    return decision


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", required=True,
                        help="path to the event payload JSON")
    parser.add_argument("--event-name", required=True,
                        help="GITHUB_EVENT_NAME")
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--dry-run", action="store_true",
                        help="decide and print, post nothing")
    parser.add_argument("--decision", default="",
                        help="write the decision as JSON to this path "
                             "(used by the workflow's job checks)")
    parser.add_argument("--issuers", default=ISSUER_FILE)
    parser.add_argument("--pr", type=int,
                        help="pull request to evaluate, for workflow_dispatch")
    args = parser.parse_args(argv)

    with open(args.event, encoding="utf-8") as handle:
        event = json.load(handle)

    if args.event_name == "issue_comment" and not event.get("issue", {}).get(
            "pull_request"):
        print("not a pull request comment; nothing to gate")
        return 0

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    api = Api(args.repo, token)
    issuers = read_issuers(args.issuers)
    details = "https://github.com/%s/blob/%s/docs/review-chain.md" % (
        args.repo, os.environ.get("GITHUB_BASE_REF") or "main")

    if args.event_name == "merge_group":
        targets = merge_group_targets(api, event)
    elif args.event_name == "issue_comment":
        number = event["issue"]["number"]
        targets = [(number, api.pull(number)["head"]["sha"])]
    elif args.event_name in ("pull_request_target", "pull_request"):
        pull = event["pull_request"]
        targets = [(pull["number"], pull["head"]["sha"])]
    elif args.event_name == "workflow_dispatch":
        number = args.pr or (event.get("inputs") or {}).get("pr")
        if not number:
            raise ApiError("workflow_dispatch needs --pr or an inputs.pr")
        number = int(number)
        targets = [(number, api.pull(number)["head"]["sha"])]
    else:
        raise ApiError("unsupported event %r" % args.event_name)

    for number, head_sha in targets:
        result = collect(api, number, head_sha, issuers)
        print("PR #%s head %s -> %s" % (number, head_sha,
                                        "PASS" if result["passed"] else "BLOCKED"))
        for layer in vr.LAYERS:
            entry = result["layers"][layer]
            print("  %-18s %-8s %s" % (CHECK_NAMES[layer],
                                       "pass" if entry["passed"] else "fail",
                                       entry["reason"]))
        for problem in result.get("problems") or []:
            print("  unreadable verdict block, not counted: %s" % problem)
        print("  %s" % independence_line(result))
        if args.decision:
            write_decision(args.decision, number, head_sha, result)
        if args.dry_run:
            print(summary_markdown(result, "code"))
        else:
            print("  decision only: the workflow reports it as the job checks "
                  "%s and %s" % (CHECK_NAMES["code"], CHECK_NAMES["readiness"]))
    # Exit 0 either way: the check runs carry the decision, and a blocked pull
    # request is a red check, not a crashed workflow. A crash here would leave
    # a required check missing, which is a different and worse failure.
    #
    # ومفيش عدّاد فشل هنا عن قصد: كان بيتحسب وما بيتقراش، ولو خرجته اتعلقت
    # بعدد الفشل كان حكم محجوب بقى workflow واقع — وده اللي السطور اللي فوق
    # بتقول إنه أسوأ.
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ApiError as error:
        print("verdict gate could not reach a decision: %s" % error,
              file=sys.stderr)
        sys.exit(1)
