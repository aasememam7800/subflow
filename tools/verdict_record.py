#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""The verdict record: one strict, machine-readable shape for a review verdict.

Today a verdict is prose in a pull-request comment. Nothing reads it, so a
missing verdict blocks nothing and a verdict that names the wrong pull request
or a head that has since moved reads exactly like a good one. This module is
the strict shape the comment must carry, and the checks that decide whether a
record actually governs the pull request it was posted on.

The block a reviewer writes in the comment body:

    <!-- subflow-verdict v1
    {
      "schema": "subflow.verdict/v1",
      "pr": 173,
      "layer": "code",
      "verdict": "approve",
      "issuer": "aasememam7800",
      "issued_at": "2026-12-19T21:21:36Z",
      "head_sha": "34c5d8807f5f05012d29bb523316c5e1b99f9f01",
      "base_sha": "7dd8fe87258b8b79c9e80b0875e59d739bb7fac6",
      "tested_merge_sha": "4f8f87a91b60e1d5394dcc12990f9789f89b9a33",
      "scope": "engine.py, filestate.py, subflow_qt/{preflight,queue,state,strings,window}.py",
      "evidence": ["7/7 checks on the head", "merge ref tree equals the head tree"],
      "not_tested": ["windowed Windows layer", "real-device capture"],
      "dual_coverage": {"same_person": true, "rests_on": "independent review comment 7874499946"}
    }
    -->

Everything in this file is pure: no network, no clock, no filesystem. The
caller supplies the pull request's current head, the base tip, the merge
commit's parents and the comment's own author and timestamp, and gets back a
decision per layer plus the reason for every record that was thrown away. That
split is deliberate: the gate's rules are the part that has to be provable, and
a rule that needs a network to test is a rule nobody tests.
"""

import json
import re

SCHEMA = "subflow.verdict/v1"

# The two layers that review a change here. They are separate on purpose: a
# code verdict answers "is this right", a readiness verdict answers "is this
# ready to land", and one has been arriving without the other.
LAYERS = ("code", "readiness")

VERDICTS = ("approve", "reject")

BEGIN = "<!-- subflow-verdict"
END = "-->"

_HEX40 = re.compile(r"^[0-9a-f]{40}$")
_LOGIN = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")

# A record may not claim a time further in the future than this past the
# comment that carries it. GitHub stamps the comment; the record's own
# `issued_at` is only worth keeping if it agrees with the platform's clock.
FUTURE_SKEW_SECONDS = 300

REQUIRED = ("schema", "pr", "layer", "verdict", "issuer", "issued_at",
            "head_sha", "base_sha", "scope", "evidence", "not_tested")

OPTIONAL = ("tested_merge_sha", "dual_coverage", "attestation", "notes",
            "code_comment_id")


class VerdictError(ValueError):
    """A record that cannot be read as the shape it claims to be."""


def _is_sha(value):
    return isinstance(value, str) and bool(_HEX40.match(value))


def _nonempty_str(value):
    return isinstance(value, str) and value.strip() != ""


def _parse_time(value, field):
    """ISO-8601 with an explicit offset, returned as an aware datetime.

    A time without an offset is refused rather than assumed to be UTC: the
    record is evidence, and "when" that depends on a guess is not evidence.
    """
    import datetime
    if not _nonempty_str(value):
        raise VerdictError("%s must be an ISO-8601 timestamp" % field)
    text = value.strip()
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        stamp = datetime.datetime.fromisoformat(text)
    except ValueError:
        raise VerdictError("%s is not an ISO-8601 timestamp: %r" % (field, value))
    if stamp.tzinfo is None:
        raise VerdictError("%s has no UTC offset, so the time it names is "
                           "not a fact: %r" % (field, value))
    return stamp


def parse_body(body):
    """Every verdict block in one comment body, in the order they appear.

    A block that opens and never closes is an error, not a silent skip: a
    verdict that is invisible to the gate is the failure this exists to stop.
    """
    if not isinstance(body, str):
        raise VerdictError("comment body is not text")
    found = []
    index = 0
    while True:
        start = body.find(BEGIN, index)
        if start < 0:
            break
        stop = body.find(END, start)
        if stop < 0:
            raise VerdictError("a verdict block opens and never closes")
        inner = body[start + len(BEGIN):stop].strip()
        if inner.startswith("v1"):
            inner = inner[2:].strip()
        try:
            record = json.loads(inner)
        except ValueError as error:
            raise VerdictError("the verdict block is not JSON: %s" % error)
        found.append(record)
        index = stop + len(END)
    return found


# Who may sign a record, and how. A record is written by an agent on the
# issuer's behalf, and the comment says so in its last line. The gate cannot read
# intent from a shared account, so it reads the one thing the comment does say:
# the signature, and it has to name the issuer the machine block names. A
# comment signed by someone else is a record about that person, not by the
# issuer, and it is refused with both names rather than quietly accepted.
SIGNATURE_PHRASE = "written by his assistant"
ISSUER_NAMES = {"aasememam7800": ("Aasem Emam",)}


def prose_of(body):
    """The comment with every verdict block taken out.

    The prose is what the record attests in words. It is not decoration: a block
    on its own is a shape without a claim, and the gate has to be able to tell
    the two apart.
    """
    parts = []
    index = 0
    while True:
        start = body.find(BEGIN, index)
        if start < 0:
            parts.append(body[index:])
            break
        parts.append(body[index:start])
        stop = body.find(END, start)
        if stop < 0:
            break
        index = stop + len(END)
    return "".join(parts)


def check_prose(body, record):
    """None when the comment says what it attests and who says so, else why not."""
    prose = prose_of(body)
    lines = [line.strip() for line in prose.splitlines() if line.strip()]
    if not lines:
        return ("the comment is only a verdict block: a record has to say in "
                "words what it attests, and a block alone says nothing")
    issuer = (record.get("issuer") or "").strip()
    names = ISSUER_NAMES.get(issuer)
    if not names:
        return ("no signature name is recorded for issuer %r, so the signature "
                "line cannot be checked against it" % issuer)
    last = lines[-1].lstrip("-\u2013\u2014*_ ").strip()
    if not any(name.lower() in last.lower() for name in names):
        return ("the signature line names %r, which is not the issuer %r "
                "(expected one of: %s)" % (last[:80], issuer, ", ".join(names)))
    if SIGNATURE_PHRASE not in last.lower():
        return ("the signature line %r does not say the record was %s"
                % (last[:80], SIGNATURE_PHRASE))
    return None


def validate(record):
    """The record as a normalised dict, or VerdictError naming what is wrong.

    Strict on purpose. An unknown key is refused instead of ignored, because a
    typo in a field name (`head` for `head_sha`) would otherwise drop the one
    binding that matters and leave a record that looks complete.
    """
    if not isinstance(record, dict):
        raise VerdictError("a verdict record must be a JSON object")
    for key in REQUIRED:
        if key not in record:
            raise VerdictError("missing required field %r" % key)
    unknown = sorted(set(record) - set(REQUIRED) - set(OPTIONAL))
    if unknown:
        raise VerdictError("unknown field(s): %s" % ", ".join(unknown))

    if record["schema"] != SCHEMA:
        raise VerdictError("schema must be %r, got %r"
                           % (SCHEMA, record["schema"]))

    pr = record["pr"]
    if not isinstance(pr, int) or isinstance(pr, bool) or pr <= 0:
        raise VerdictError("pr must be a positive integer, got %r" % (pr,))

    if record["layer"] not in LAYERS:
        raise VerdictError("layer must be one of %s, got %r"
                           % (", ".join(LAYERS), record["layer"]))
    if record["verdict"] not in VERDICTS:
        raise VerdictError("verdict must be one of %s, got %r"
                           % (", ".join(VERDICTS), record["verdict"]))

    issuer = record["issuer"]
    if not _nonempty_str(issuer) or not _LOGIN.match(issuer.strip()):
        raise VerdictError("issuer must be a GitHub login, got %r" % (issuer,))

    issued = _parse_time(record["issued_at"], "issued_at")

    if not _is_sha(record["head_sha"]):
        raise VerdictError("head_sha must be a full 40-character commit sha, "
                           "got %r" % (record["head_sha"],))
    for field in ("base_sha", "tested_merge_sha"):
        if field in record and record[field] is not None:
            if not _is_sha(record[field]):
                raise VerdictError("%s must be a full 40-character commit sha, "
                                   "got %r" % (field, record[field]))

    if not _nonempty_str(record["scope"]):
        raise VerdictError("scope must name what the verdict covers")
    evidence = record["evidence"]
    if not isinstance(evidence, list) or not evidence:
        raise VerdictError("evidence must be a non-empty list of what was "
                           "seen firsthand")
    for item in evidence:
        if not _nonempty_str(item):
            raise VerdictError("every evidence entry must be a non-empty string")
    not_tested = record["not_tested"]
    if not isinstance(not_tested, list):
        raise VerdictError("not_tested must be a list, empty only if the "
                           "verdict claims nothing was left untested")
    for item in not_tested:
        if not _nonempty_str(item):
            raise VerdictError("every not_tested entry must be a non-empty string")

    dual = record.get("dual_coverage")
    if dual is not None:
        if not isinstance(dual, dict):
            raise VerdictError("dual_coverage must be an object")
        unknown_dual = sorted(set(dual) - {"same_person", "rests_on"})
        if unknown_dual:
            raise VerdictError("dual_coverage has unknown field(s): %s"
                               % ", ".join(unknown_dual))
        if not isinstance(dual.get("same_person"), bool):
            raise VerdictError("dual_coverage.same_person must be true or false")
        if dual["same_person"] and not _nonempty_str(dual.get("rests_on")):
            raise VerdictError("dual_coverage.rests_on must cite the extra "
                               "review a same-person claim rests on")

    attestation = record.get("attestation")
    if attestation is not None:
        if not isinstance(attestation, dict):
            raise VerdictError("attestation must be an object")
        unknown_att = sorted(set(attestation) - {"channel", "ref", "at"})
        if unknown_att:
            raise VerdictError("attestation has unknown field(s): %s"
                               % ", ".join(unknown_att))
        if not _nonempty_str(attestation.get("ref")):
            raise VerdictError("attestation.ref must name the trusted-channel "
                               "message the verdict came from")
        _parse_time(attestation.get("at"), "attestation.at")

    # A readiness verdict answers "is this ready to land", and until
    # 2026-12-26 it answered that without naming the code record it was
    # resting on. #532 merged on a readiness record that rested on "every
    # check passed", and the check it rested on was green over a rejection, so
    # nothing in the chain ever read a decision. The reference is required
    # from a readiness record now, and the gate fails readiness when the code
    # record it names is absent, is for another head, or is a reject.
    code_comment_id = record.get("code_comment_id")
    if record["layer"] == "readiness":
        if code_comment_id is None:
            raise VerdictError("a readiness record must name the code record it "
                               "rests on in code_comment_id")
        if (not isinstance(code_comment_id, int)
                or isinstance(code_comment_id, bool) or code_comment_id <= 0):
            raise VerdictError("code_comment_id must be the positive integer id "
                               "of the code comment it rests on, got %r"
                               % (code_comment_id,))
    elif code_comment_id is not None:
        raise VerdictError("code_comment_id belongs to a readiness record, not "
                           "to a code record")

    normalised = dict(record)
    normalised["issuer"] = issuer.strip()
    normalised["issued_at"] = record["issued_at"].strip()
    normalised["_issued"] = issued
    return normalised


def _reject(reason):
    return {"ok": False, "reason": reason}


def bind(record, ctx):
    """Does this record govern the pull request being merged, right now?

    ctx keys:
      pr            the pull request the comment was posted on
      head_sha      the pull request's current head
      base_tip      the tip of the base branch right now, or None when it
                    could not be read; a record names the base it was issued
                    on, and an older base is accepted only when the head still
                    lands on the tip as the same tree
      lands         callable(head_sha, base_tip) -> (bool, reason): does the
                    head contain the tip and merge into its own tree
      merge_parents map tested_merge_sha -> list of parent shas (or absent)
      author        the login that posted the comment
      comment_at    aware datetime of the comment
      issuers       set of logins allowed to issue verdicts

    Every one of these is a way a verdict can be right in spirit and wrong in
    fact. The specific failure this was built for: a verdict for one pull
    request cited on another, and a verdict naming a head that had moved.
    """
    if record["pr"] != ctx["pr"]:
        return _reject("names PR #%s but was posted on PR #%s"
                       % (record["pr"], ctx["pr"]))
    if record["head_sha"] != ctx["head_sha"]:
        return _reject("names head %s, but the pull request head is %s"
                       % (record["head_sha"][:7], ctx["head_sha"][:7]))
    if record["issuer"].lower() != str(ctx["author"]).lower():
        return _reject("claims issuer %r but was posted by %r"
                       % (record["issuer"], ctx["author"]))
    if record["issuer"].lower() not in {i.lower() for i in ctx["issuers"]}:
        return _reject("issuer %r is not on the verdict issuer list"
                       % (record["issuer"],))
    issued = record["_issued"]
    if (issued - ctx["comment_at"]).total_seconds() > FUTURE_SKEW_SECONDS:
        return _reject("issued_at %s is later than the comment that carries it"
                       % record["issued_at"])
    # A verdict names one composition: this head on this base. The base moves
    # under it as the queue merges, so the question is not whether the base
    # still has the same sha but whether the composition still lands the way it
    # was read. The rule, set by the reviewer: the verdict holds when the head
    # contains the current tip and the merge tree equals the head tree, and any
    # content change voids it. Ancestry alone is not enough - a head can
    # contain the tip and still have been changed after the review - so the
    # equality is measured by `lands` rather than inferred from the graph.
    base_sha = record["base_sha"]
    base_tip = ctx.get("base_tip")
    if not base_tip:
        return _reject("the base tip could not be read, so the composition "
                       "this verdict names cannot be confirmed")
    if base_sha != base_tip:
        lands = ctx.get("lands")
        unchanged, why = (False, "no merge tree was supplied to show it still "
                                 "lands as read") if lands is None else lands(
            record["head_sha"], base_tip)
        if not unchanged:
            # The composition has moved on: the head no longer merges onto the
            # tip as the reviewer read it. A verdict is still about the files
            # this pull request changes, so it holds when nothing that moved
            # between the base it names and the tip is a file this pull request
            # touches. That is a weaker claim than "behaviourally independent",
            # and the difference is deliberate: disjoint files do not prove the
            # two changes cannot interact - a base change can add a test this
            # code now fails, or change a helper's meaning without touching the
            # file - so the shards on the merged head are what catches that, not
            # this record. What it does remove is the toll: every merge moved
            # main and staled every approved head, including heads whose files
            # nobody had touched.
            disjoint = ctx.get("disjoint")
            if disjoint is None:
                separate, why_disjoint = False, "no file list was supplied"
            else:
                try:
                    separate, why_disjoint = disjoint(base_sha, base_tip)
                except Exception as error:  # a question that cannot be asked is a refusal
                    separate, why_disjoint = False, ("the file lists could not "
                                                     "be read: %s" % error)
            if not separate:
                return _reject("names base %s, but the base tip is %s and the "
                               "merge does not land as read: %s; and the files "
                               "that moved are not disjoint from this pull "
                               "request's: %s"
                               % (base_sha[:7], base_tip[:7],
                                  why or "no reason given",
                                  why_disjoint or "no reason given"))
    tested = record.get("tested_merge_sha")
    if tested:
        # Not `ctx.get(...) or {}`: a lazy mapping is empty until its first
        # question, and `or` would replace it with a plain empty dict, so every
        # tested merge would read as "not a commit in this repository".
        parents_map = ctx.get("merge_parents")
        if parents_map is None:
            parents_map = {}
        parents = parents_map.get(tested)
        if parents is None:
            return _reject("names tested merge %s, which is not a commit in "
                           "this repository" % tested[:7])
        if record["head_sha"] not in parents:
            return _reject("names tested merge %s, which does not have the "
                           "head %s as a parent"
                           % (tested[:7], record["head_sha"][:7]))
        # A commit with the head as one parent is not necessarily the merge
        # that lands. A verdict names one composition - this base, then this
        # head, in that order, because that is the merge GitHub makes when it
        # merges the pull request - and a merge that arranges the same two
        # commits the other way round tests a tree nobody will ever ship. So
        # the tested merge has to be exactly base-then-head, and a commit that
        # is not a two-parent merge at all is refused for its own reason.
        if len(parents) != 2:
            return _reject("names tested merge %s, which has %d parent%s and is "
                           "not a merge of the base and the head"
                           % (tested[:7], len(parents),
                              "" if len(parents) == 1 else "s"))
        if parents != [record["base_sha"], record["head_sha"]]:
            if parents == [record["head_sha"], record["base_sha"]]:
                return _reject("names tested merge %s, whose parents are the "
                               "head then the base; the merge that lands is "
                               "base %s then head %s"
                               % (tested[:7], record["base_sha"][:7],
                                  record["head_sha"][:7]))
            return _reject("names tested merge %s, whose first parent is %s, "
                           "not the base %s it names"
                           % (tested[:7], parents[0][:7],
                              record["base_sha"][:7]))
    return {"ok": True, "reason": ""}


def _moment(item):
    """When a record was issued, for ordering two records about one head."""
    import datetime
    record = item.get("record") or item
    floor = datetime.datetime.min.replace(tzinfo=datetime.timezone.utc)
    return (record.get("_issued") or floor,
            item.get("comment_at") or floor,
            item.get("comment_id") or 0)


def _with_uncounted(text, entry):
    """A reason that keeps the records the layer could not use."""
    notes = entry.get("uncounted")
    return "%s; %s" % (text, notes) if notes else text


def _note_uncounted(entry, layer, refused, chosen, ctx):
    """A record the gate could not use never helps the layer it names.

    Decided by the reviewer on 2026-12-26, after #532 merged with a rejection
    on its head and a green `verdict/code` check: a layer never falls back to
    an older record on the same head. An unreadable block fails the layer it
    names, and a refused record that names the head under judgement never
    helps.

    The rule is about the newest record, not about any record: a refusal older
    than the record that binds has been superseded and does not touch the
    layer. That matters in both directions and the ordinary case is the
    approve one - a pull request is approved, the base moves so the
    composition no longer lands, the reviewer re-approves on the new tip. The
    older refused approve must not hold the layer down, exactly as an older
    refused reject must not.
    """
    notes = []
    # Every unreadable block is charged to the layer it names, and to both
    # layers when it names none. Nothing inside an unreadable block is read
    # for a reason to charge it somewhere else.
    unreadable = [item for item in (ctx.get("unreadable") or [])
                  if not item.get("layers") or layer in item.get("layers")]
    if unreadable:
        first = unreadable[0]
        entry["passed"] = False
        entry.setdefault("refused_by", "unreadable_record")
        notes.append("%d verdict block(s) on this pull request were not "
                     "counted, first: comment %s: %s"
                     % (len(unreadable), first.get("comment_id"),
                        first.get("message")))
    here = [item for item in refused
            if item.get("head_sha") == ctx.get("head_sha")]
    if here:
        newest = max(here, key=_moment)
        why = "comment %s: %s" % (newest.get("comment_id"),
                                  newest.get("reason"))
        # What a person reads on a green check comes from here, so the verdict
        # is named as a noun: "an approval", not "a approve".
        named = {"approve": "an approval", "reject": "a rejection"}[
            newest["verdict"]]
        if chosen is not None and _moment(chosen) > _moment(newest):
            # A readable record issued after this refusal supersedes it. The
            # refusal is still named, because it was written and not counted.
            notes.append("%s naming this head could not be counted (%s) and "
                         "a later readable record supersedes it"
                         % (named, why))
        elif newest["verdict"] == "approve":
            entry["passed"] = False
            entry.setdefault("refused_by", "uncounted_approve")
            notes.append("the newest record naming this head is %s that could "
                         "not be counted (%s), so it cannot pass the layer"
                         % (named, why))
        else:
            entry["passed"] = False
            entry.setdefault("refused_by", "uncounted_reject")
            notes.append("the newest record naming this head is %s that could "
                         "not be counted (%s); a rejection blocks the layer "
                         "until a later readable record supersedes it"
                         % (named, why))
    if notes:
        entry["uncounted"] = "; ".join(notes)
        for text in notes:
            if entry.get("reason"):
                entry["reason"] = "%s; %s" % (entry["reason"], text)
            else:
                entry["reason"] = text


def evaluate(candidates, ctx):
    """One decision per layer.

    `candidates` are dicts: {"record": <validated record>, "comment_id": ...,
    "author": ..., "comment_at": <aware datetime>, "url": ...}. The newest
    valid record per layer wins, so a rejection can be superseded by a later
    approval and an approval can be withdrawn by a later rejection.
    """
    result = {"layers": {}, "same_person_dual": False,
              "independent_issuers": [], "records_seen": len(candidates)}
    chosen_issued = {}
    for layer in LAYERS:
        valid = []
        refused = []
        for cand in candidates:
            record = cand["record"]
            if record["layer"] != layer:
                continue
            local = dict(ctx)
            local["author"] = cand["author"]
            local["comment_at"] = cand["comment_at"]
            verdict = bind(record, local)
            if not verdict["ok"]:
                refused.append({"comment_id": cand.get("comment_id"),
                                "url": cand.get("url"),
                                "verdict": record["verdict"],
                                "reason": verdict["reason"],
                                "issued_at": record["issued_at"],
                                "head_sha": record["head_sha"],
                                "_issued": record["_issued"],
                                "comment_at": cand["comment_at"]})
                continue
            valid.append(cand)
        valid.sort(key=lambda c: (c["record"]["_issued"],
                                  c["comment_at"],
                                  c.get("comment_id") or 0))
        if not valid:
            result["layers"][layer] = {
                "passed": False,
                "reason": "no valid %s verdict for head %s" % (layer, ctx["head_sha"][:7])
                          if not refused else
                          "no %s verdict binds this pull request" % layer,
                "chosen": None,
                "refused": refused,
            }
            _note_uncounted(result["layers"][layer], layer, refused, None, ctx)
            continue
        chosen = valid[-1]
        record = chosen["record"]
        chosen_issued[layer] = record["_issued"]
        result["layers"][layer] = {
            "passed": record["verdict"] == "approve",
            "reason": ("%s verdict from %s at %s"
                       % (record["verdict"], record["issuer"],
                          record["issued_at"]))
                      if record["verdict"] == "approve" else
                      ("reject from %s at %s" % (record["issuer"],
                                                 record["issued_at"])),
            "chosen": {
                "comment_id": chosen.get("comment_id"),
                "url": chosen.get("url"),
                "issuer": record["issuer"],
                "verdict": record["verdict"],
                "issued_at": record["issued_at"],
                "head_sha": record["head_sha"],
                "scope": record["scope"],
                "evidence": record["evidence"],
                "not_tested": record["not_tested"],
                "dual_coverage": record.get("dual_coverage"),
                "attestation": record.get("attestation"),
                "code_comment_id": record.get("code_comment_id"),
            },
            "refused": refused,
        }
        _note_uncounted(result["layers"][layer], layer, refused, chosen, ctx)

    # The protocol says code first, then readiness: a readiness verdict answers
    # "is this ready to land", and nothing is ready before the change itself has
    # been approved. Until 2026-12-20 that order was a habit, not a rule - #223
    # at 8cc31788 merged with readiness signed 58 seconds ahead of code and the
    # pair went green. So it is a rule now, and it fails closed.
    readiness = result["layers"]["readiness"]
    if readiness["passed"]:
        code = result["layers"]["code"]
        # The readiness record names the code record it rests on, and it has to
        # be the one that decides this head. #532 merged on a readiness record
        # that rested on "every check passed", and the check it rested on was
        # green over a rejection: the reference is what makes that impossible.
        rests = (readiness["chosen"] or {}).get("code_comment_id")
        cited = None
        for cand in candidates:
            if (cand.get("comment_id") == rests
                    and cand["record"]["layer"] == "code"):
                cited = cand
                break
        binding = (code.get("chosen") or {}).get("comment_id")
        if not code["passed"]:
            readiness["passed"] = False
            readiness["refused_by"] = "no_code_verdict"
            readiness["reason"] = _with_uncounted(
                "no approved code verdict on head %s: a readiness verdict cannot "
                "pass before the code verdict it is readying exists, so sign code "
                "first and re-sign readiness on the same head"
                % ctx["head_sha"][:7], readiness)
        elif chosen_issued["code"] > chosen_issued["readiness"]:
            readiness["passed"] = False
            readiness["refused_by"] = "code_after_readiness"
            readiness["reason"] = _with_uncounted(
                "the code verdict was issued at %s, later than the readiness "
                "verdict at %s: readiness was signed against a change the code "
                "layer had not approved yet, so both have to be re-signed in "
                "order on this head"
                % (code["chosen"]["issued_at"],
                   readiness["chosen"]["issued_at"]), readiness)
        elif cited is None:
            readiness["passed"] = False
            readiness["refused_by"] = "code_record_absent"
            readiness["reason"] = _with_uncounted(
                "the readiness record rests on code comment %s, which is not on "
                "this pull request: a readiness verdict has to name a code "
                "record that exists" % rests, readiness)
        elif binding != rests:
            readiness["passed"] = False
            readiness["refused_by"] = "code_record_not_the_one_that_binds"
            readiness["reason"] = _with_uncounted(
                "the readiness record rests on code comment %s, and the code "
                "verdict that decides this head is %s: readiness rests on the "
                "code record that decides the head, not on another one"
                % (rests, binding), readiness)

    # Independence is reported, never manufactured. Two layers signed by one
    # login are one reviewer wearing two hats until the record says otherwise,
    # and even then it is not counted twice.
    issuers = []
    for layer in LAYERS:
        chosen = result["layers"][layer]["chosen"]
        if chosen:
            issuers.append(chosen["issuer"].lower())
    result["independent_issuers"] = sorted(set(issuers))
    declared_same = any(
        ((result["layers"][layer]["chosen"] or {}).get("dual_coverage") or {})
        .get("same_person")
        for layer in LAYERS
    )
    result["same_person_dual"] = declared_same or len(set(issuers)) < 2
    result["independent_reviewers"] = 0 if not issuers else (
        1 if result["same_person_dual"] else len(set(issuers)))
    result["passed"] = all(result["layers"][layer]["passed"] for layer in LAYERS)
    return result
