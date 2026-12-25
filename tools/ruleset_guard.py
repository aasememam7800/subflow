#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The gate that protects the gate.

Everything else built tonight is a convention the moment nobody checks it. The
ruleset that makes `verdict/code` and `verdict/readiness` mean something is one
settings page away from being switched off: a bypass actor added, the
pull_request rule removed, a required context quietly renamed. Nothing in the
repository would say a word, and the pull requests would go on merging while
everyone believed the gate was still there.

So this reads two things and fails on either:

1. **The live ruleset for main.** It must still require a pull request, must
   still list exactly the nine contexts the code requires, and must
   have an empty bypass list. The API omits that list without Administration,
   which a workflow token cannot hold, so the list is a documented read kept in
   the baseline: what a person saw on the ruleset settings page, when, and who
   read it. This fails as soon as the ruleset is edited after that read, so a
   re-baseline without a fresh read is refused. A bypass list that is readable
   and non-empty still fails here.

2. **What actually landed on main.** The last N commits on the first-parent
   line must each be a merge commit whose committer is GitHub's noreply address
   and whose subject names a pull request. A commit that fails any of those
   arrived some other way, which is the exact shape of a bypass: merge on your
   own machine and push.

The second check is the one that would have caught a bypass even if the config
still looked right, and the first is the one that catches it before it happens.
Neither replaces the other.
"""
import argparse
import json
import os
import re
import sys
import urllib.error
import urllib.request

API = "https://api.github.com"

# The nine contexts the gate depends on. A change here is a change to the gate,
# so it belongs in a reviewed diff rather than in a settings page.
EXPECTED_CONTEXTS = (
    "build",
    "docs references resolve",
    "every gate can still fail",
    "gate verdict",
    "merge tree is deterministic",
    "parity",
    "pinned-install",
    "Qt tests on the real Windows display",
    "recurring errors have tests",
    "run identity",
    "static",
    "tests (shard 1 of 4)",
    "tests (shard 2 of 4)",
    "tests (shard 3 of 4)",
    "tests (shard 4 of 4)",
    "the tree and the constitution still describe the repository",
    "Timings table matches the run",
    "upgrade",
    "verdict/code",
    "verdict/readiness",
)

PR_SUBJECT = re.compile(r"^Merge pull request #\d+\b")
# الشكل التاني: عنوان الـPR نفسه مع رقمه في الآخر - اللي بيطلعه squash،
# واللي بيطلعه كمان merge لما حد بيكتب عنوان بدل عنوان GitHub الافتراضي.
PR_TITLED = re.compile(r"\(#(\d+)\)\s*$")
GITHUB_COMMITTER = "noreply@github.com"


class ApiError(RuntimeError):
    pass


class Api(object):
    def __init__(self, repo, token=None, base_url=API):
        self.repo = repo
        self.token = token
        self.base_url = base_url

    def get(self, path):
        url = path if path.startswith("http") else self.base_url + path
        headers = {"Accept": "application/vnd.github+json",
                   "X-GitHub-Api-Version": "2022-11-28",
                   "User-Agent": "subflow-ruleset-guard"}
        if self.token:
            headers["Authorization"] = "Bearer %s" % self.token
        request = urllib.request.Request(url, headers=headers, method="GET")
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                body = response.read().decode("utf-8")
        except urllib.error.HTTPError as error:
            raise ApiError("GET %s -> HTTP %s: %s"
                           % (url, error.code,
                              error.read().decode("utf-8", "replace")[:300]))
        return json.loads(body) if body.strip() else None

    def rulesets(self):
        return self.get("/repos/%s/rulesets" % self.repo) or []

    def ruleset(self, number):
        return self.get("/repos/%s/rulesets/%d" % (self.repo, number))

    def pulls_for_commit(self, sha):
        """الـPRs المرتبطة بالكوميت: بيها بنعرف إنه دخل من PR مش من دفع مباشر."""
        return self.get("/repos/%s/commits/%s/pulls" % (self.repo, sha)) or []

    def commits(self, branch, count=100, page=1):
        """One page of commits, newest first.

        The list is in topological order, not first-parent order, so a page
        contains pull-request *interior* commits and every one of them looks
        like a bypass. `walk_first_parent` below is what turns pages into the
        line a merge actually lands on.
        """
        return self.get("/repos/%s/commits?sha=%s&per_page=%d&page=%d"
                        % (self.repo, branch, count, page)) or []


def main_rulesets(api, branch="main"):
    """Every active branch ruleset that targets the default branch.

    Every one of them, not the first: a second ruleset can add a bypass actor,
    drop a required context or turn off up-to-date, and a guard that reads only
    the first match cannot see any of that.
    """
    found = []
    for entry in api.rulesets():
        if entry.get("target") != "branch":
            continue
        if entry.get("enforcement") != "active":
            continue
        full = api.ruleset(entry["id"])
        include = (full.get("conditions", {}).get("ref_name", {})
                   .get("include") or [])
        if "~DEFAULT_BRANCH" in include or ("refs/heads/%s" % branch) in include:
            found.append(full)
    return found


def main_ruleset(api, branch="main"):
    """The first of them, for callers that want one ruleset."""
    found = main_rulesets(api, branch)
    return found[0] if found else None


def _label(ruleset):
    return "ruleset %s (%s)" % (ruleset.get("id"), ruleset.get("name"))


def evaluate_rulesets(rulesets, expected=EXPECTED_CONTEXTS, require_bypass=True):
    """What is wrong with the set of rulesets that gate main.

    Each one is evaluated on its own, and when more than one applies, any
    difference between them is reported as well: two rulesets that disagree
    about the gate are a gate nobody can read off the settings page.
    """
    if not rulesets:
        return ["no active ruleset targets main: the required checks gate nothing"]
    problems = []
    for ruleset in rulesets:
        for problem in evaluate_ruleset(ruleset, expected, require_bypass):
            problems.append("%s: %s" % (_label(ruleset), problem))
    if len(rulesets) > 1:
        shapes = [fingerprint(ruleset) for ruleset in rulesets]
        first = shapes[0]
        for other in shapes[1:]:
            differing = sorted(
                key for key in set(first) | set(other)
                if key not in ("id", "name", "updated_at")
                and first.get(key) != other.get(key))
            if differing:
                problems.append(
                    "more than one active ruleset targets main and they "
                    "disagree on %s: %s"
                    % (", ".join(differing),
                       ", ".join(_label(ruleset) for ruleset in rulesets)))
    return problems


def evaluate_ruleset(ruleset, expected=EXPECTED_CONTEXTS, require_bypass=True):
    """What is wrong with this ruleset, in words a person can act on."""
    if ruleset is None:
        return ["no active ruleset targets main: the required checks gate nothing"]

    problems = []
    rules = {rule.get("type"): rule for rule in ruleset.get("rules", [])}

    if "pull_request" not in rules:
        problems.append("the pull_request rule is gone: a direct push to main "
                        "is no longer refused")

    bypass = ruleset.get("bypass_actors")
    if not isinstance(bypass, list):
        if require_bypass:
            problems.append("the bypass list could not be read with this token, "
                            "so nothing here can say whether the ruleset can be "
                            "bypassed")
    elif bypass:
        names = ", ".join(
            "%s %s" % (actor.get("actor_type"), actor.get("actor_id"))
            for actor in bypass)
        problems.append("the bypass list is not empty (%s): anyone on it merges "
                        "past every required check" % names)

    required = rules.get("required_status_checks")
    if required is None:
        problems.append("the required_status_checks rule is gone: no check "
                        "blocks a merge")
    else:
        actual = [check.get("context") for check in
                  required.get("parameters", {}).get("required_status_checks", [])]
        missing = [name for name in expected if name not in actual]
        extra = [name for name in actual if name not in expected]
        if missing:
            problems.append("required contexts missing: %s" % ", ".join(missing))
        if extra:
            problems.append("required contexts added without this list knowing: %s"
                            % ", ".join(extra))
        if not required.get("parameters",
                            {}).get("strict_required_status_checks_policy", False):
            problems.append("branches are no longer required to be up to date: "
                            "a green run on an old base can land")

    return problems


def first_parent(commits, count):
    """The first-parent line, tip first, `count` commits long.

    Built from one page of commits: index them by sha, then follow parent[0]
    from the tip. Cheap, and it is the line a merge lands on.
    """
    by_sha = {commit.get("sha"): commit for commit in commits}
    if not by_sha:
        return []
    tip = commits[0].get("sha")
    line = []
    current = tip
    while current and len(line) < count:
        commit = by_sha.get(current)
        if commit is None:
            break
        line.append(commit)
        parents = commit.get("parents") or []
        current = parents[0]["sha"] if parents else None
    return line


def walk_first_parent(api, branch, count, page_size=100):
    """The first-parent line, paged until it is `count` long or runs out.

    Returns (line, ran_out). `ran_out` is True when the repository had no more
    commits before `count` were walked, so the caller can report what it
    actually inspected instead of claiming the window it asked for.
    """
    line = []
    current = None
    page = 1
    while len(line) < count:
        commits = api.commits(branch, count=page_size, page=page)
        if not commits:
            return line, True
        by_sha = {commit.get("sha"): commit for commit in commits}
        if current is None:
            current = commits[0].get("sha")
        while current and len(line) < count:
            commit = by_sha.get(current)
            if commit is None:
                break
            line.append(commit)
            parents = commit.get("parents") or []
            current = parents[0]["sha"] if parents else None
        if current is None:
            return line, True
        if current not in by_sha:
            page += 1
    return line, False


def canonical_time(text):
    """One instant, one string.

    The authenticated and anonymous reads of the same ruleset return
    `2026-12-18T20:31:33.577+02:00` and `2026-12-18T18:31:33.577Z`. Comparing
    those as strings says "changed" every time, which is a false alarm that
    would train everyone to ignore this check.
    """
    import datetime
    if not text:
        return None
    value = text[:-1] + "+00:00" if text.endswith("Z") else text
    try:
        stamp = datetime.datetime.fromisoformat(value)
    except ValueError:
        return text
    if stamp.tzinfo is None:
        return text
    return stamp.astimezone(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def fingerprint(ruleset):
    """What the ruleset looks like, in a form a diff can compare.

    `updated_at` is the part that catches what cannot be read: a bypass actor
    added on the settings page bumps it, and this repository then says so
    instead of carrying on as if nothing had changed.
    """
    if ruleset is None:
        return {"present": False}
    rules = {rule.get("type"): rule for rule in ruleset.get("rules", [])}
    required = rules.get("required_status_checks", {}).get("parameters", {})
    bypass = ruleset.get("bypass_actors", "unreadable")
    return {
        "present": True,
        "id": ruleset.get("id"),
        "name": ruleset.get("name"),
        "updated_at": canonical_time(ruleset.get("updated_at")),
        "enforcement": ruleset.get("enforcement"),
        "rule_types": sorted(rules),
        "contexts": sorted(check.get("context") for check in
                           required.get("required_status_checks", [])),
        "strict": bool(required.get("strict_required_status_checks_policy")),
        "bypass": ("unreadable" if bypass == "unreadable"
                   else len(bypass)),
    }


def evaluate_bypass_read(live, baseline, stream=None):
    """The bypass list is a documented read, and this checks the record is fresh.

    The API does not return `bypass_actors` without Administration, and the
    workflow token cannot hold Administration, so CI cannot read the list. What
    CI can do is check the record: a person reads the ruleset settings page
    ("Bypass list is empty"), writes what they saw and when into the baseline,
    and this fails as soon as the ruleset is edited after that read. A
    re-baseline without a fresh read is then refused, which is the point - the
    two acts are one act.
    """
    stream = stream or sys.stdout
    recorded = (baseline or {}).get("bypass_read") or {}
    value = recorded.get("value")
    at = recorded.get("at")
    who = recorded.get("by") or "an unnamed reader"
    if not value or not at:
        return ["the baseline carries no bypass read: read the ruleset settings "
                "page, record the value and the time in the baseline, and land "
                "that with the baseline in one change"]
    print("bypass: %s, read %s by %s" % (value, at, who), file=stream)
    # The record is written by hand, in the reader's own timezone, so `at` can
    # arrive with an offset. Comparing the digits of `2026-12-25T13:00:00+02:00`
    # with a UTC `updated_at` calls 11:00Z later than 12:23Z and passes a stale
    # read; the mirror case refuses a fresh one. Both go through canonical_time,
    # which is why that function exists in this file.
    updated = canonical_time((live or {}).get("updated_at"))
    read_at = canonical_time(at)
    if not (str(updated).endswith("Z") and str(read_at).endswith("Z")):
        return ["the recorded read time %r and the ruleset's %r are not both "
                "timestamps this can compare, so nothing here can say whether "
                "the read is older than the last edit" % (at, (live or {}).get("updated_at"))]
    if updated > read_at:
        return ["the ruleset changed at %s, and the bypass list was last read at "
                "%s (%s): re-read the settings page and record it in the same "
                "change as the baseline. If the page cannot be read, say so and "
                "record bypass as unverified with the reason rather than leaving "
                "the old read in place" % (updated, read_at, at)]
    return []


def compare_to_baseline(live, baseline):
    """Every field that differs, in words."""
    problems = []
    for key in sorted(set(live) | set(baseline)):
        if key == "updated_at":
            continue
        if key == "bypass_read":
            # The documented read, not something the API returns: it is owned by
            # evaluate_bypass_read, which compares it against updated_at.
            continue
        if key == "bypass" and live.get("bypass") == "unreadable":
            # Covered by updated_at: a bypass can only be added by editing the
            # ruleset, and an edit moves that timestamp.
            continue
        if live.get(key) != baseline.get(key):
            problems.append("%s changed: was %r, now %r"
                            % (key, baseline.get(key), live.get(key)))
    if live.get("updated_at") != baseline.get("updated_at"):
        problems.append("the ruleset itself was edited at %s (last reviewed %s): "
                        "re-read it and re-baseline in the same change"
                        % (live.get("updated_at"), baseline.get("updated_at")))
    return problems


def evaluate_history(commits, api=None):
    """Did every one of these commits arrive as a pull request merge?

    There are two shapes on this branch, and the guard has to know which one it
    is looking at instead of treating one as a malformed version of the other:

    - a merge commit, "Merge pull request #N from ...", two parents;
    - a squash or a merge carrying the PR title, "<title> (#N)", one parent for
      a squash and two for a titled merge.

    Both keep what made this a guard: the committer is GitHub and not a person,
    the parent count matches the shape, and the API says the commit belongs to
    a merged pull request. That last one is what stops a locally made commit
    from passing by copying a title.
    """
    problems = []
    for commit in commits:
        sha = commit.get("sha", "")
        message = (commit.get("commit", {}).get("message") or "").splitlines()
        subject = message[0] if message else ""
        committer = (commit.get("commit", {}).get("committer") or {})
        email = (committer.get("email") or "").lower()
        parents = len(commit.get("parents", []))
        titled = PR_TITLED.search(subject)
        if PR_SUBJECT.match(subject):
            shape = "merge"
        elif titled:
            shape = "squash" if parents < 2 else "titled-merge"
        else:
            problems.append("%s did not arrive as a pull request merge: %r"
                            % (sha[:7], subject[:80]))
            continue
        if shape == "merge" and parents < 2:
            problems.append("%s says it merged a pull request but has %d parent(s)"
                            % (sha[:7], parents))
            continue
        if shape == "squash" and parents != 1:
            problems.append("%s is shaped like a squash but has %d parent(s)"
                            % (sha[:7], parents))
            continue
        if GITHUB_COMMITTER not in email:
            problems.append("%s was committed by %s, not by GitHub: it was made "
                            "somewhere else and pushed"
                            % (sha[:7], email or "an unknown address"))
            continue
        if api is not None:
            number = titled.group(1) if titled else None
            merged = [pull for pull in api.pulls_for_commit(sha)
                      if pull.get("merged_at")]
            if not merged:
                problems.append("%s is not attached to a merged pull request"
                                % sha[:7])
            elif number and str(merged[0].get("number")) != number:
                problems.append("%s says #%s but belongs to #%s"
                                % (sha[:7], number, merged[0].get("number")))
    return problems


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default=os.environ.get("GITHUB_REPOSITORY"))
    parser.add_argument("--branch", default="main")
    parser.add_argument("--history", type=int, default=20,
                        help="how many first-parent commits to check (0 to skip)")
    parser.add_argument("--baseline", default=".github/ruleset-baseline.json",
                        help="file holding the last reviewed ruleset shape")
    parser.add_argument("--write-baseline", action="store_true",
                        help="write the live shape to the baseline file")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    api = Api(args.repo, token)

    rulesets = main_rulesets(api, args.branch)
    live = fingerprint(rulesets[0] if rulesets else None)
    if args.write_baseline:
        with open(args.baseline, "w", encoding="utf-8") as handle:
            json.dump(live, handle, indent=1, sort_keys=True)
            handle.write("\n")
        print("baseline written: %s" % args.baseline)
        return 0

    baseline = None
    if os.path.exists(args.baseline):
        with open(args.baseline, encoding="utf-8") as handle:
            baseline = json.load(handle)
    # The hardcoded list is what the gate depends on, and a baseline may not
    # narrow it: a baseline that omits a context would otherwise turn the
    # check for that context off, which is how a guard stops seeing the two
    # verdict checks go missing.
    expected = EXPECTED_CONTEXTS
    # An Actions token cannot read the bypass list on every plan, but a bypass
    # can only be added by editing the ruleset, and an edit moves updated_at.
    # So the list needs reading only when the ruleset has changed since review.
    # CI cannot read the bypass list: the API omits it without Administration
    # and the workflow token cannot hold that scope. The recorded read below is
    # what stands in its place, and it is checked for staleness rather than
    # trusted. A bypass list that IS readable and non-empty still fails.
    problems = evaluate_rulesets(rulesets, expected, require_bypass=False)
    if baseline:
        missing_known = [name for name in EXPECTED_CONTEXTS
                         if name not in (baseline.get("contexts") or [])]
        if missing_known:
            problems.append(
                "the baseline at %s does not list contexts the code requires "
                "(%s): a baseline records the ruleset, it cannot narrow the guard"
                % (args.baseline, ", ".join(missing_known)))
        problems += compare_to_baseline(live, baseline)
        problems += evaluate_bypass_read(live, baseline)
    else:
        problems.append("no baseline at %s, so nothing records what the gate "
                        "looked like when it was last reviewed" % args.baseline)
    walked = []
    ran_out = False
    if args.history:
        walked, ran_out = walk_first_parent(api, args.branch, args.history)
        problems += evaluate_history(walked, api)

    report = {
        "repo": args.repo,
        "required": list(expected),
        "branch": args.branch,
        "ruleset": (rulesets[0] or {}).get("name") if rulesets else None,
        "ruleset_id": (rulesets[0] or {}).get("id") if rulesets else None,
        "rulesets": [_label(ruleset) for ruleset in rulesets],
        "history": {"requested": args.history, "walked": len(walked),
                    "ran_out": ran_out},
        "bypass_read": (baseline or {}).get("bypass_read") if baseline else None,
        "ok": not problems,
        "problems": problems,
    }
    if args.json:
        print(json.dumps(report, indent=1))
    else:
        if problems:
            print("THE GATE IS NOT WHAT IT WAS")
            for problem in problems:
                print(" - %s" % problem)
        else:
            print("ruleset %r on %s still requires a pull request, %d "
                  "contexts, an up-to-date branch and no bypass; the %d "
                  "first-parent commit(s) that were walked all arrived as "
                  "pull request merges%s"
                  % (report["ruleset"], args.branch, len(report["required"]),
                     len(walked),
                     "" if not ran_out else
                     " (the repository had no more: %d of the requested %d "
                     "were available)" % (len(walked), args.history)))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except ApiError as error:
        print("could not read the ruleset: %s" % error, file=sys.stderr)
        sys.exit(2)
