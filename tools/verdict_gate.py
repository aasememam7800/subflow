#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Turn the verdict comments on a pull request into two status checks.

`verdict_record.py` decides what a valid verdict is. This file is the part that
talks to GitHub: it reads the event that woke the workflow, fetches the
comments, runs the rules, and posts `verdict/code` and `verdict/readiness` on
the commit the pull request is on right now.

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

Exit codes: 0 when the checks were posted (whatever their conclusion), 1 when
the gate could not reach a decision and post it, which is a red workflow and a
missing required check rather than a quiet pass.
"""
import argparse
import datetime
import json
import os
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
        self._ancestor_cache = {}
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

    def is_ancestor(self, ancestor, descendant):
        key = (ancestor, descendant)
        if key not in self._ancestor_cache:
            data = self.get("/repos/%s/compare/%s...%s"
                            % (self.repo, ancestor, descendant))
            # "ahead" and "identical" both mean `ancestor` is behind or equal
            # to `descendant`, which is exactly "is an ancestor of".
            self._ancestor_cache[key] = data.get("status") in ("ahead",
                                                               "identical")
        return self._ancestor_cache[key]

    def pulls_for_commit(self, sha):
        data = self.get("/repos/%s/commits/%s/pulls" % (self.repo, sha))
        return data or []

    def post_check(self, head_sha, name, passed, title, summary, details_url):
        payload = {
            "name": name,
            "head_sha": head_sha,
            "status": "completed",
            "conclusion": "success" if passed else "failure",
            "output": {
                "title": title[:255],
                "summary": summary[:60000],
            },
        }
        if details_url:
            payload["details_url"] = details_url
        return self.post("/repos/%s/check-runs" % self.repo, payload)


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


def collect(api, number, head_sha, issuers, comments=None):
    """The validated, bound decision for one pull request."""
    pull = api.pull(number)
    # The tip of the base branch now, not the base sha frozen onto the pull
    # request when it was opened. The frozen one goes stale the moment main
    # moves, and an ancestor check against it refuses verdicts that are fine.
    base_ref = (pull.get("base") or {}).get("ref") or "main"
    try:
        base_tip = api.get("/repos/%s/git/ref/heads/%s"
                           % (api.repo, base_ref))["object"]["sha"]
    except (ApiError, KeyError, TypeError):
        base_tip = (pull.get("base") or {}).get("sha")
    if comments is None:
        comments = api.issue_comments(number)
    candidates = []
    problems = []
    for comment in comments:
        body = comment.get("body") or ""
        if vr.BEGIN not in body:
            continue
        try:
            records = vr.parse_body(body)
        except vr.VerdictError as error:
            problems.append("comment %s: %s" % (comment.get("id"), error))
            continue
        for raw in records:
            try:
                validated = vr.validate(raw)
            except vr.VerdictError as error:
                problems.append("comment %s: %s" % (comment.get("id"), error))
                continue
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
        "is_ancestor": api.is_ancestor,
        "merge_parents": _MergeParents(api, candidates),
        "author": "",
        "comment_at": aware(pull.get("created_at")),
        "issuers": issuers,
    }
    result = vr.evaluate(candidates, ctx)
    result["problems"] = problems
    result["pr"] = number
    result["head_sha"] = head_sha
    return result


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


def workflow_run_targets(api, run):
    """The pull requests a finished workflow run belongs to.

    `workflow_run.pull_requests` is empty for a run from a fork, and empty is
    not the same as "not a pull request": treating the two alike would make the
    gate go quiet exactly where it matters most. So when the payload carries
    nothing, the head sha is asked for its pull requests instead, and only a run
    that genuinely belongs to none is skipped.
    """
    head_sha = run.get("head_sha")
    for entry in run.get("pull_requests") or []:
        head = (entry.get("head") or {}).get("sha") or head_sha
        if head:
            return [(entry["number"], head)]
    if not head_sha:
        return []
    matches = [pull for pull in api.pulls_for_commit(head_sha)
               if (pull.get("head") or {}).get("sha") == head_sha]
    if not matches:
        return []
    return [(matches[0]["number"], head_sha)]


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


def post_for(api, result, details_url):
    posted = []
    for layer in vr.LAYERS:
        entry = result["layers"][layer]
        body = summary_markdown(result, layer) + "\n\n" + independence_line(result)
        title = ("%s: %s" % (LAYER_TITLE[layer], entry["reason"])
                 if entry["chosen"] else
                 "%s: no verdict for this head" % LAYER_TITLE[layer])
        api.post_check(result["head_sha"], CHECK_NAMES[layer], entry["passed"],
                       title, body, details_url)
        posted.append((CHECK_NAMES[layer], entry["passed"], title))
    return posted


def workflow_run_skip_reason(run):
    """ليه اللفّة دي ماتستاهلش بوابة، أو None لو تستاهل.

    لفّة بتتخلص `cancelled` معناها إن دفع جديد سبقها. الرأس الجديد له لفّته
    هو، وهي اللي بتحط الـchecks بتاعته؛ فبوابة اللفّة الملغية بتعمل دورتين
    وقرارين على رأسين لكل دفع، والضجة دي بتخلّي الناس تقفل البوابة بدل ما
    تصلّحها. الفشل مش كده: لفّة فشلت هي بالظبط وقت ما الحكم بيهم.
    """
    if str((run or {}).get("conclusion") or "") == "cancelled":
        return ("the upstream run was cancelled by a newer push; the new head's "
                "own run posts its own checks")
    return None


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--event", required=True,
                        help="path to the event payload JSON")
    parser.add_argument("--event-name", required=True,
                        help="GITHUB_EVENT_NAME")
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--dry-run", action="store_true",
                        help="decide and print, post nothing")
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
    elif args.event_name == "workflow_run":
        # The gate runs from main when another workflow finishes on a pull
        # request, because pull_request_target is blocked by GitHub's default
        # policy on public repositories and a pull_request trigger would run
        # the pull request's own copy of the gate.
        run = event.get("workflow_run") or {}
        skipped = workflow_run_skip_reason(run)
        if skipped:
            print(skipped)
            return 0
        targets = workflow_run_targets(api, run)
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

    failures = 0
    if not targets:
        print("this workflow run belongs to no pull request; nothing to gate")
        return 0
    for number, head_sha in targets:
        result = collect(api, number, head_sha, issuers)
        print("PR #%s head %s -> %s" % (number, head_sha,
                                        "PASS" if result["passed"] else "BLOCKED"))
        for layer in vr.LAYERS:
            entry = result["layers"][layer]
            print("  %-18s %-8s %s" % (CHECK_NAMES[layer],
                                       "pass" if entry["passed"] else "fail",
                                       entry["reason"]))
        print("  %s" % independence_line(result))
        if args.dry_run:
            print(summary_markdown(result, "code"))
        else:
            for name, passed, title in post_for(api, result, details):
                print("  posted %s: %s (%s)" % (name, passed, title))
        if not result["passed"]:
            failures += 1
    # Exit 0 either way: the check runs carry the decision, and a blocked pull
    # request is a red check, not a crashed workflow. A crash here would leave
    # a required check missing, which is a different and worse failure.
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ApiError as error:
        print("verdict gate could not reach a decision: %s" % error,
              file=sys.stderr)
        sys.exit(1)
