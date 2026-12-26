#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Replay the gate on a head and compare it with the checks the head carries.

On 2026-12-26 a pull request merged with a rejection on its head and a green
`verdict/code` check, and the disagreement was only visible by hand: the
comment set, fed to `verdict_gate.collect`, produced one answer, and the
published check said another. Whichever of the two was wrong, nothing in the
repository compared them.

This does that comparison. It reads the pull request's comments, replays
`collect` for the head the pull request is on now, reads the last published
conclusion per context from the checks API, and exits non-zero when the two
disagree - so a job that runs it fails, rather than the branch protection
reading whichever answer came last.

It judges nothing about the code. It answers one question: did the check the
head carries say the same thing as the decision the same inputs produce?

Usage:

    python tools/replay_verdict_gate.py --repo owner/name --pr 532
    python tools/replay_verdict_gate.py --repo owner/name --pr 532 --head <sha>

Exit codes: 0 when every context agrees, 1 when any context disagrees, 2 when
the comparison could not be made at all (no token, no such pull request, the
base tip unreadable). A comparison that cannot be made is not agreement.
"""
import argparse
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

import verdict_gate  # noqa: E402
import verdict_record as vr  # noqa: E402

# A context that is missing publishes nothing, and "nothing" is not a pass: a
# required status check treats a skipped context as satisfied, which is exactly
# how a head can carry no verdict and still be mergeable.
PUBLISHED_NAMES = {"code": "verdict/code", "readiness": "verdict/readiness"}


def expected(decision, layer):
    """What the check for this layer should say, given the decision."""
    return "success" if decision["layers"][layer]["passed"] else "failure"


def disagreements(decision, published):
    """Every context where the published conclusion and the decision differ.

    `published` maps a context name to its last conclusion, or to None when
    the head carries no run of that name at all.
    """
    found = []
    for layer in vr.LAYERS:
        name = PUBLISHED_NAMES[layer]
        want = expected(decision, layer)
        got = published.get(name)
        reason = decision["layers"][layer].get("reason") or "no reason given"
        if got is None:
            found.append("%s: the head carries no run of this context, and the "
                         "decision says %s (%s)" % (name, want, reason))
        elif got != want:
            found.append("%s: published %s, the decision says %s (%s)"
                         % (name, got, want, reason))
    return found


def last_conclusion(api, head_sha, name):
    """The conclusion of the last run of one context on a commit, or None."""
    runs = api.get("/repos/%s/commits/%s/check-runs?per_page=100"
                   % (api.repo, head_sha))
    found = None
    for run in (runs or {}).get("check_runs") or []:
        if run.get("name") == name:
            found = run.get("conclusion")
    return found


def replay(api, number, head_sha=None, issuers=None):
    """(decision, published, head) for one pull request, as the gate sees it."""
    pull = api.pull(number)
    head = head_sha or (pull.get("head") or {}).get("sha")
    if not head:
        raise verdict_gate.ApiError("pull request %s names no head" % number)
    if issuers is None:
        issuers = verdict_gate.read_issuers(verdict_gate.ISSUER_FILE)
    decision = verdict_gate.collect(api, number, head, issuers)
    published = {}
    for layer in vr.LAYERS:
        name = PUBLISHED_NAMES[layer]
        published[name] = last_conclusion(api, head, name)
    return decision, published, head


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", required=True, help="owner/name")
    parser.add_argument("--pr", type=int, required=True)
    parser.add_argument("--head", default="",
                        help="the head to replay; default is the pull "
                             "request's head right now")
    parser.add_argument("--issuers", default=verdict_gate.ISSUER_FILE)
    args = parser.parse_args(argv)

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    if not token:
        print("no token: set GITHUB_TOKEN or GH_TOKEN")
        return 2
    api = verdict_gate.Api(args.repo, token)
    try:
        decision, published, head = replay(
            api, args.pr, args.head or None,
            verdict_gate.read_issuers(args.issuers))
    except (verdict_gate.ApiError, vr.VerdictError) as error:
        print("the comparison could not be made: %s" % error)
        return 2
    found = disagreements(decision, published)
    print("replayed PR #%s head %s: decision %s, published %s"
          % (args.pr, head,
             "pass" if decision.get("passed") else "blocked",
             json.dumps(published, sort_keys=True)))
    if not found:
        print("the published checks agree with the decision")
        return 0
    for line in found:
        print("::error::%s" % line)
    print("%d context(s) disagree with the decision the same inputs produce"
          % len(found))
    return 1


if __name__ == "__main__":
    sys.exit(main())
