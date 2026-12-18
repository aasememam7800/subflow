# -*- coding: utf-8 -*-
"""Turn the samples into a worksheet a person can finish in ten minutes.

One page, no network, no account: open it, read each line, click a verdict, and
press Save. What comes out is the review JSON that `merge_review.py` puts back
into samples.json, so the next run of `check_translation.py` has a human verdict
next to every automatic one.

    py -3.11 tests/asr-eval/translation/make_worksheet.py samples.json \\
        --checks checks.json --html worksheet.html --csv worksheet.csv

The CSV is for anyone who would rather read it in a spreadsheet; the columns are
the same questions.
"""
import argparse
import csv
import html
import json
import os

VERDICTS = [
    ("correct", "Correct rendering"),
    ("wrong_numbers", "Number wrong"),
    ("wrong_names", "Name or term wrong"),
    ("wrong_meaning", "Meaning wrong"),
    ("unintelligible", "Not intelligible"),
]

TEMPLATE = """<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<title>Translation review - set v1</title>
<style>
 body { font: 15px/1.45 -apple-system, "Segoe UI", Arial, sans-serif; margin: 24px; color: #1b1b1b; }
 h1 { font-size: 20px; margin: 0 0 4px; }
 p.lead { margin: 0 0 20px; color: #555; }
 table { border-collapse: collapse; width: 100%; }
 th, td { text-align: left; vertical-align: top; padding: 10px 8px; border-top: 1px solid #ddd; }
 th { font-size: 12px; text-transform: uppercase; letter-spacing: .04em; color: #666; }
 td.src { width: 26%; font-size: 16px; direction: rtl; text-align: right; }
 td.mt { width: 30%; }
 td.ref { width: 22%; color: #444; }
 tr.done { background: #f4fbf4; }
 .origin { color: #777; font-size: 12px; display: block; margin-top: 4px; }
 .prot { font-size: 12px; color: #8a5a00; margin-top: 6px; }
 label { display: block; font-size: 13px; margin: 2px 0; cursor: pointer; }
 .auto { font-size: 12px; margin-top: 6px; }
 .auto .fail { color: #a11; font-weight: 600; }
 .auto .pass { color: #256b25; }
 textarea { width: 100%; font: inherit; font-size: 13px; }
 button { font: inherit; padding: 10px 18px; margin-top: 18px; cursor: pointer; }
 #count { color: #555; margin-left: 12px; }
</style></head><body>
<h1>Translation review</h1>
<p class="lead">For each line: is the translation a correct rendering of what was said?
Read the source, then the machine output. Numbers, names and terms must survive.
Mark it correct only if you would ship the line.</p>
<table>
<thead><tr><th>Source (as spoken)</th><th>Machine output</th><th>Reference (optional)</th>
<th>Verdict</th></tr></thead>
<tbody>
__ROWS__
</tbody></table>
<button id="save">Save review JSON</button><span id="count"></span>
<script>
const DATA = __DATA__;
const rows = () => Array.from(document.querySelectorAll("tr.sample"));
function collect() {
  return rows().map(row => {
    const verdict = row.querySelector("input[type=radio]:checked");
    return {id: row.dataset.id,
            verdict: verdict ? verdict.value : "",
            note: row.querySelector("textarea").value};
  });
}
function refresh() {
  const done = collect().filter(item => item.verdict).length;
  document.getElementById("count").textContent = done + " of " + rows().length + " marked";
  rows().forEach(row => {
    row.classList.toggle("done", !!row.querySelector("input[type=radio]:checked"));
  });
}
document.addEventListener("change", refresh);
document.getElementById("save").addEventListener("click", () => {
  const payload = {version: 1, set: DATA.set, reviewed_at: new Date().toISOString(),
                   reviewer: DATA.reviewer, samples: collect()};
  const blob = new Blob([JSON.stringify(payload, null, 1)], {type: "application/json"});
  const link = document.createElement("a");
  link.href = URL.createObjectURL(blob);
  link.download = "review.json";
  link.click();
});
refresh();
</script>
</body></html>
"""


def auto_summary(finding):
    if not finding:
        return ""
    parts = []
    for check in finding.get("checks", []):
        css = "pass" if check["ok"] else "fail"
        parts.append('<span class="%s">%s%s</span>'
                     % (css, "ok: " if check["ok"] else "FAIL: ",
                        html.escape(check["check"])))
    return '<div class="auto">' + " &middot; ".join(parts) + "</div>"


def build_rows(samples, checks):
    rows = []
    for sample in samples:
        sample_id = sample.get("id", "")
        verdict_inputs = "".join(
            '<label><input type="radio" name="v-%s" value="%s"> %s</label>'
            % (html.escape(sample_id), value, html.escape(label))
            for value, label in VERDICTS)
        rows.append(
            '<tr class="sample" data-id="%s">'
            '<td class="src">%s<span class="origin">%s</span></td>'
            '<td class="mt">%s%s</td>'
            '<td class="ref">%s<div class="prot">keep: %s</div></td>'
            '<td>%s<textarea rows="2" placeholder="what is wrong, in one line"></textarea></td>'
            "</tr>" % (
                html.escape(sample_id),
                html.escape(sample.get("source", "")),
                html.escape(sample.get("origin", "")),
                html.escape(sample.get("machine", "") or "(no machine output yet)"),
                auto_summary(checks.get(sample_id)),
                html.escape(sample.get("reference", "") or ""),
                html.escape(", ".join(sample.get("protected") or [])),
                verdict_inputs,
            ))
    return "\n".join(rows)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build the human review worksheet")
    parser.add_argument("samples", help="samples.json")
    parser.add_argument("--checks", default="", help="checks.json from check_translation.py")
    parser.add_argument("--html", default="worksheet.html")
    parser.add_argument("--csv", default="worksheet.csv")
    parser.add_argument("--reviewer", default="")
    args = parser.parse_args(argv)

    with open(args.samples, encoding="utf-8") as handle:
        payload = json.load(handle)
    samples = payload.get("samples", [])
    checks = {}
    if args.checks and os.path.exists(args.checks):
        with open(args.checks, encoding="utf-8") as handle:
            checks = {item["id"]: item for item in json.load(handle).get("samples", [])}

    page = (TEMPLATE
            .replace("__ROWS__", build_rows(samples, checks))
            .replace("__DATA__", json.dumps({"set": payload.get("set", ""),
                                             "reviewer": args.reviewer})))
    with open(args.html, "w", encoding="utf-8") as handle:
        handle.write(page)

    with open(args.csv, "w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.writer(handle)
        writer.writerow(["id", "origin", "source", "machine", "reference",
                         "keep", "auto_verdict", "verdict", "note"])
        for sample in samples:
            finding = checks.get(sample.get("id", ""))
            writer.writerow([
                sample.get("id", ""), sample.get("origin", ""), sample.get("source", ""),
                sample.get("machine", ""), sample.get("reference", ""),
                " ".join(sample.get("protected") or []),
                "" if not finding else ("ok" if finding.get("ok") else "needs a human"),
                "", "",
            ])
    print("wrote %s and %s (%d samples)" % (args.html, args.csv, len(samples)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
