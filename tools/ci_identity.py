#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""هوية التشغيل: الـcommit والشجرة اللي الـrun اشتغل عليهم، وحكم يرفض شهادة من غيره.

المشكلة اللي الأداة دي اتعملت عشانها: نتيجة run اشتغل على رأس فرع اتقريت
كأنها دليل على الـPR، وحكم جاهزية اتبنى على run تاني خالص. الـrun نفسه بيعرف
الـSHA بتاعه، بس مفيش حاجة في اللوج بتقوله، ومفيش حاجة بترفض شهادة جاية من
شجرة مختلفة. المقارنة اليدوية هي اللي كانت بتسدّ المكان ده، والمقارنة اليدوية
مش دليل: محدش يقدر يعيدها، ومحدش بيلقطها لما تتحصل غلط.

للأداة وشّين:

- identity (الافتراضي): تطبع commit وtree كاملين (40 حرف) وتضيفهم للـstep
  summary، وتكتبهم في ci-identity.json لو اداها --out. ولو الـcheckout مش هو
  الـSHA اللي الـrun متسجل عليه (GITHUB_SHA) بتفشل: أي دليل من الـrun ده
  هيبقى على شجرة تانية، والفشل هنا أوضح من شهادة غلط بعدين.

- judge: تاخد الـSHA اللي بيتحكم عليه وملفات الشهادة (ci-identity.json من كل
  job، أو مجلد artifacts كامل) وترفض أي شهادة على commit أو tree مختلف،
  وتطبع حكم واحد صريح. الشهادة الغايبة فشل مش تخطٍّ: حكم من غير دليل وراه
  مش حكم.

الاستخدام:
    python tools/ci_identity.py                          # يطبع الهوية
    python tools/ci_identity.py --out ci-identity.json    # ويكتبها في ملف
    python tools/ci_identity.py judge --expected <sha> --evidence ci-identity*.json
    python tools/ci_identity.py --self-test               # إثبات إن الحكم بيفشل
"""
import argparse
import json
import os
import subprocess
import sys
import tempfile

ENV_KEYS = ("GITHUB_SHA", "GITHUB_REF", "GITHUB_EVENT_NAME", "GITHUB_RUN_ID",
            "GITHUB_RUN_ATTEMPT", "GITHUB_JOB", "GITHUB_WORKFLOW")

SUMMARY_BEGIN = "<!-- ci-identity -->"


def git(root, *args):
    """نفس git بلا استثناءات: الفشل بيتقرا ويتقال، مش بيتبلع."""
    return subprocess.run(("git",) + args, cwd=str(root), capture_output=True,
                          text=True, check=False)


def require_rev(root, spec):
    result = git(root, "rev-parse", "--verify", spec)
    if result.returncode != 0:
        raise SystemExit("cannot resolve %s in %s: %s"
                         % (spec, root, result.stderr.strip()))
    return result.stdout.strip()


def run_identity(root="."):
    """الهوية كاملة: الـcommit، الشجرة، الأبوان، والبيئة اللي الـrun شايلها."""
    commit = require_rev(root, "HEAD^{commit}")
    tree = require_rev(root, "HEAD^{tree}")
    parents = git(root, "rev-list", "--parents", "-n", "1", commit)
    parent_shas = parents.stdout.split()[1:] if parents.returncode == 0 else []
    record = {"commit": commit, "tree": tree, "parents": parent_shas}
    for key in ENV_KEYS:
        record[key.lower()] = os.environ.get(key, "")
    event_sha = os.environ.get("GITHUB_SHA", "").strip()
    record["event_sha"] = event_sha
    # في GitHub Actions الـcheckout الافتراضي هو GITHUB_SHA. لو مش هو، الشجرة
    # اللي اتفحصت مش الشجرة اللي الـrun بيتكلم عنها.
    record["checked_out_is_event_sha"] = (not event_sha) or event_sha == commit
    return record


def identity_lines(record):
    lines = ["=" * 68,
             "run identity",
             "  commit : %s" % record["commit"],
             "  tree   : %s" % record["tree"],
             "  parents: %s" % (" ".join(record["parents"]) or "(root commit)"),
             "  event  : %s %s" % (record.get("github_event_name") or "-",
                                   record.get("github_ref") or "-"),
             "  run    : %s attempt %s, job %s" % (
                 record.get("github_run_id") or "-",
                 record.get("github_run_attempt") or "-",
                 record.get("github_job") or "-"),
             "=" * 68]
    return lines


def append_summary(record):
    """الهوية في ملخص الـrun، اللي بيتقري من غير ما حد يفتح اللوج."""
    path = os.environ.get("GITHUB_STEP_SUMMARY", "")
    if not path:
        return
    block = "\n".join([
        SUMMARY_BEGIN,
        "### Run identity",
        "",
        "| | |",
        "|---|---|",
        "| commit | `%s` |" % record["commit"],
        "| tree | `%s` |" % record["tree"],
        "| event | `%s` `%s` |" % (record.get("github_event_name") or "-",
                                   record.get("github_ref") or "-"),
        "| run | `%s` attempt `%s` job `%s` |" % (
            record.get("github_run_id") or "-",
            record.get("github_run_attempt") or "-",
            record.get("github_job") or "-"),
        ""])
    try:
        with open(path, "a", encoding="utf-8") as handle:
            handle.write(block + "\n")
    except OSError as error:
        print("warning: cannot write the step summary: %s" % error)


def expand_evidence(paths):
    """ملف أو مجلد artifacts: كل ملفات JSON اللي جوّاه بتتحسب شهادة."""
    files = []
    for path in paths:
        if os.path.isdir(path):
            for base, _dirs, names in os.walk(path):
                for name in sorted(names):
                    if name.endswith(".json"):
                        files.append(os.path.join(base, name))
        else:
            files.append(path)
    return files


def load_evidence(path):
    with open(path, "r", encoding="utf-8") as handle:
        data = json.load(handle)
    if not isinstance(data, dict):
        raise ValueError("not an identity record")
    for key in ("commit", "tree"):
        if not isinstance(data.get(key), str) or len(data.get(key, "")) != 40:
            raise ValueError("no full %s in the record" % key)
    return data


def judge(expected, evidence_paths, root=".", expected_tree="", expect_jobs=None):
    """حكم واحد: شهادة من كل job متوقع، وكلها على نفس الـcommit ونفس الشجرة.

    الشجرة بتتقرا من المستودع نفسه افتراضيًا، وممكن تتقال صريح (--tree) لما
    الحكم بيتشغّل على شهادة مجمّعة من غير checkout للـcommit ده.

    expect_jobs هي قائمة الـjobs اللي لازم كل واحد فيهم يبعت شهادته. من غيرها
    الحكم بيقبل أي عدد من الملفات — وده بالظبط الثغرة اللي اتصلحت: كل job كان
    بيرفع نفس اسم الملف، والتنزيل بـmerge-multiple كان بيسيب ملف واحد، والحكم
    كان بيمشي على الملف الواحد ده كأنه شهادة الخمسة.
    """
    if not expected_tree:
        expected_tree = require_rev(root, "%s^{tree}" % expected)
    files = expand_evidence(evidence_paths)
    print("=" * 68)
    print("gate verdict")
    print("  judging commit: %s" % expected)
    print("  judging tree  : %s" % expected_tree)
    if expect_jobs is not None:
        print("  expected jobs : %s" % ", ".join(sorted(expect_jobs)))
    if not files:
        print("  no evidence: a verdict with nothing behind it is not a verdict")
        print("  VERDICT: NOT READY")
        print("=" * 68)
        return 1
    problems = []
    by_job = {}
    print("  evidence:")
    for path in files:
        try:
            record = load_evidence(path)
        except (OSError, ValueError) as error:
            problems.append("%s: unreadable evidence (%s)" % (path, error))
            print("    %-44s UNREADABLE (%s)" % (os.path.basename(path), error))
            continue
        job = str(record.get("github_job") or "")
        commit_ok = record["commit"] == expected
        tree_ok = record["tree"] == expected_tree
        if not commit_ok:
            problems.append("%s: ran on commit %s, judging %s"
                            % (path, record["commit"], expected))
        if not tree_ok:
            problems.append("%s: ran on tree %s, judging %s"
                            % (path, record["tree"], expected_tree))
        if expect_jobs is not None:
            if not job:
                problems.append("%s: the record does not say which job it came from"
                                % path)
            elif job in by_job:
                problems.append("%s: a second certificate for job %s (%s already "
                                "has one)" % (path, job, by_job[job]))
            else:
                by_job[job] = path
        print("    %-44s job=%-18s commit %s  tree %s"
              % (os.path.basename(path), job or "(none)",
                 "OK" if commit_ok else "MISMATCH",
                 "OK" if tree_ok else "MISMATCH"))
    if expect_jobs is not None:
        expected_set = set(expect_jobs)
        missing = sorted(expected_set - set(by_job))
        unexpected = sorted(set(by_job) - expected_set)
        if missing:
            problems.append("no certificate from job(s): %s" % ", ".join(missing))
        if unexpected:
            problems.append("certificate(s) from jobs that were not expected: %s"
                            % ", ".join(unexpected))
        print("  certificates: %d for %d expected job(s)"
              % (len(by_job), len(expected_set)))
    if problems:
        print("  VERDICT: NOT READY")
        for problem in problems:
            print("    - %s" % problem)
        print("=" * 68)
        return 1
    print("  VERDICT: READY (%d certificate(s), each job once, all on this commit "
          "and tree)" % len(by_job))
    print("=" * 68)
    return 0


def write_artifact(record, path):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2, sort_keys=True)
        handle.write("\n")


# ---------------------------------------------------------------- self-test

SELF_TEST_HELP = """\
كل حالة بتتأكد إن الحكم بيفشل لما لازم يفشل، مش بس إنه بينجح:
  1. شهادتين على نفس الـcommit والشجرة            -> READY (exit 0)
  2. شهادة واحدة على commit تاني                  -> NOT READY (exit 1)
  3. commit صح وشجرة غلط                          -> NOT READY (exit 1)
  4. شهادة مش موجودة                              -> NOT READY (exit 1)
  5. ولا شهادة خالص                               -> NOT READY (exit 1)
  6. شهادة من كل job متوقع                        -> READY (exit 0)
  7. job ناقص من الشهادات                         -> NOT READY (exit 1)
  8. شهادتين لنفس الـjob                          -> NOT READY (exit 1)
  9. شهادة من job مش متوقع                        -> NOT READY (exit 1)
"""


def self_test(root="."):
    commit = require_rev(root, "HEAD^{commit}")
    tree = require_rev(root, "HEAD^{tree}")
    other = "0" * 40
    cases = []

    def record(commit_sha, tree_sha):
        return {"commit": commit_sha, "tree": tree_sha}

    with tempfile.TemporaryDirectory() as tmp:
        def write(name, data):
            path = os.path.join(tmp, name)
            with open(path, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
            return path

        good_a = write("good-a.json", record(commit, tree))
        good_b = write("good-b.json", record(commit, tree))
        bad_commit = write("bad-commit.json", record(other, tree))
        bad_tree = write("bad-tree.json", record(commit, other))
        broken = os.path.join(tmp, "broken.json")
        with open(broken, "w", encoding="utf-8") as handle:
            handle.write("{not json")
        missing = os.path.join(tmp, "missing.json")

        cases.append(("two matching evidence files", [good_a, good_b], 0))
        cases.append(("one evidence from another commit", [good_a, bad_commit], 1))
        cases.append(("same commit, another tree", [good_a, bad_tree], 1))
        cases.append(("unreadable evidence", [broken], 1))
        cases.append(("evidence that is not there", [missing], 1))
        cases.append(("no evidence at all", [], 1))

        print(SELF_TEST_HELP)
        failures = 0
        for name, paths, want in cases:
            code = judge(commit, paths, root)
            verdict = "PASS" if code == want else "FAIL"
            if code != want:
                failures += 1
            print("SELF-TEST %s: %s -> exit %d (wanted %d)"
                  % (verdict, name, code, want))
            print("")

        # كل job لازم يبعت شهادته: ملف واحد مش شهادة عن الخمسة
        jobs = ["identity", "merge-tree", "docs-refs", "recurring-errors",
                "gate-self-tests"]

        def certificate(name, job, commit_sha=commit, tree_sha=tree):
            record = record_for(commit_sha, tree_sha)
            record["github_job"] = job
            return write(name, record)

        def record_for(commit_sha, tree_sha):
            return {"commit": commit_sha, "tree": tree_sha}

        every_job = [certificate("job-%s.json" % job, job) for job in jobs]
        job_cases = [
            ("a certificate from every expected job", every_job, 0),
            ("one job missing from the certificates", every_job[1:], 1),
            ("two certificates for the same job",
             every_job + [certificate("job-again.json", "identity")], 1),
            ("a certificate from a job nobody expected",
             every_job + [certificate("job-extra.json", "some-other-job")], 1),
            ("a certificate that does not name its job",
             [write("job-nameless.json", record_for(commit, tree))] + every_job[1:], 1),
        ]
        for name, paths, want in job_cases:
            code = judge(commit, paths, root, expect_jobs=jobs)
            verdict = "PASS" if code == want else "FAIL"
            if code != want:
                failures += 1
            print("SELF-TEST %s: %s -> exit %d (wanted %d)"
                  % (verdict, name, code, want))
            print("")
        cases.extend(job_cases)
    print("self-test: %d case(s), %d failure(s)" % (len(cases), failures))
    return 1 if failures else 0


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", default=".", help="the checkout to read")
    parser.add_argument("--out", default="", help="write the identity JSON here")
    parser.add_argument("--report-only", action="store_true",
                        help="record the identity even when the checkout is not "
                             "the run's SHA (the judge still refuses it later)")
    parser.add_argument("--self-test", action="store_true",
                        help="prove the judge refuses mismatched evidence")
    sub = parser.add_subparsers(dest="mode")
    judge_parser = sub.add_parser("judge", help="refuse evidence from another tree")
    judge_parser.add_argument("--expected", required=True,
                              help="the full SHA this verdict is about")
    judge_parser.add_argument("--evidence", nargs="+", default=[],
                              help="identity JSON files or artifact folders")
    judge_parser.add_argument("--tree", default="",
                              help="the tree the commit must have, when the "
                                   "commit itself is not checked out here")
    judge_parser.add_argument("--expect-jobs", default="",
                              help="comma-separated job names that must each "
                                   "have exactly one certificate")
    args = parser.parse_args(argv)

    if args.self_test:
        return self_test(args.root)

    if args.mode == "judge":
        jobs = [name.strip() for name in args.expect_jobs.split(",") if name.strip()]
        return judge(args.expected, args.evidence, args.root, args.tree,
                     expect_jobs=jobs or None)

    record = run_identity(args.root)
    for line in identity_lines(record):
        print(line)
    append_summary(record)
    if args.out:
        write_artifact(record, args.out)
        print("wrote %s" % args.out)
    if not record["checked_out_is_event_sha"] and not args.report_only:
        print("::error::the checkout is %s but this run is recorded against %s; "
              "anything measured here is evidence about another tree"
              % (record["commit"], record["event_sha"]))
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
