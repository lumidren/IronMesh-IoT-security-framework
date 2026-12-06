#!/usr/bin/env python3
"""Turn tool reports into GitHub Actions annotations so CI failures are readable without logs.

    annotate.py bandit REPORT.json [--prefix DIR]
    annotate.py gosec REPORT.json [--prefix DIR]
    annotate.py cargo-deny REPORT.jsonl
    annotate.py checkov REPORT.json (a file, or the directory checkov wrote results_json.json to)
    annotate.py lines LOGFILE PATTERN [--title TITLE]

Paths in the reports are relative to the tool's working directory; --prefix makes them
repository-relative so the annotation lands on the right file. GitHub keeps at most 10 error
annotations per step, so every tool first gets one summary annotation listing all findings,
followed by per-finding annotations for the first few. Always exits 0: the calling step keeps
the tool's own exit status.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import PurePosixPath

ANSI = re.compile(r"\x1b\[[0-9;]*[A-Za-z]")
PER_FINDING = 8
MAX_ANNOTATIONS = 10  # error annotations GitHub keeps per step
SUMMARY_CHARS = 3800  # below GitHub's ~4 KiB message cap


def _esc(text: str) -> str:
    return text.replace("%", "%25").replace("\r", "%0D").replace("\n", "%0A")


def _path(prefix: str, path: str) -> str:
    workspace = os.environ.get("GITHUB_WORKSPACE", "")
    if workspace and path.startswith(workspace):
        return path[len(workspace) :].lstrip("/")
    path = path.replace("\\", "/").removeprefix("./")
    return str(PurePosixPath(prefix) / path) if prefix else path


def _chunks(lines: list[str], limit: int) -> list[str]:
    """Join lines into blocks of at most ``limit`` characters (a longer line is cut)."""
    out: list[str] = []
    cur = ""
    for line in (ln[:limit] for ln in lines):
        if cur and len(cur) + 1 + len(line) > limit:
            out.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        out.append(cur)
    return out


def _emit(tool: str, findings: list[tuple[str, str, str, str]]) -> None:
    """findings: (file, line, title, message)."""
    if not findings:
        return
    # GitHub cuts each annotation message at about 4 KiB, so the summary is split into parts
    # (each of the 10 error annotations a step may emit is used before per-finding ones).
    parts = _chunks([f"{f}:{ln} {t}: {m}" for f, ln, t, m in findings], SUMMARY_CHARS)
    shown = parts[:MAX_ANNOTATIONS]
    for i, part in enumerate(shown, 1):
        label = f" ({i}/{len(parts)})" if len(parts) > 1 else ""
        print(f"::error title={tool}: {len(findings)} finding(s){label}::{_esc(part)}")
    per_finding = max(0, min(PER_FINDING, MAX_ANNOTATIONS - len(shown)))
    for f, ln, t, m in findings[:per_finding]:
        loc = f"file={f}," if f else ""
        loc += f"line={ln}," if ln else ""
        print(f"::error {loc}title={t}::{_esc(m[:3000])}")


def bandit(report: str, prefix: str) -> None:
    with open(report, encoding="utf-8") as fh:
        data = json.load(fh)
    findings = [
        (
            _path(prefix, r["filename"]),
            str(r.get("line_number", 1)),
            f"bandit {r.get('test_id')} {r.get('issue_severity')}/{r.get('issue_confidence')}",
            r.get("issue_text", ""),
        )
        for r in data.get("results", [])
    ]
    _emit("bandit", findings)
    for e in data.get("errors", []):
        print(f"::warning title=bandit error::{_esc(json.dumps(e))}")


def gosec(report: str, prefix: str) -> None:
    with open(report, encoding="utf-8") as fh:
        data = json.load(fh)
    findings = [
        (
            _path(prefix, i.get("file", "")),
            str(i.get("line", "1")).split("-")[0],
            f"gosec {i.get('rule_id')} {i.get('severity')}/{i.get('confidence')}",
            f"{i.get('details', '')} | {i.get('code', '').strip()[:300]}",
        )
        for i in data.get("Issues") or []
    ]
    _emit("gosec", findings)
    for f, errs in (data.get("Golang errors") or {}).items():
        print(f"::warning title=gosec load error::{_esc(f + ': ' + json.dumps(errs))}")


def cargo_deny(report: str, prefix: str) -> None:
    del prefix
    findings: list[tuple[str, str, str, str]] = []
    with open(report, encoding="utf-8", errors="replace") as fh:
        for raw in fh:
            raw = ANSI.sub("", raw).strip()
            if not raw:
                continue
            try:
                entry = json.loads(raw)
            except json.JSONDecodeError:
                if "error" in raw.lower():
                    findings.append(("", "", "cargo deny", raw))
                continue
            fields = entry.get("fields", {}) if isinstance(entry, dict) else {}
            if str(fields.get("severity", "")).lower() != "error":
                continue
            krates = sorted(
                {
                    f"{g['Krate']['name']} {g['Krate']['version']}"
                    for g in fields.get("graphs", [])
                    if isinstance(g, dict) and "Krate" in g
                }
            )
            msg = f"[{fields.get('code', '')}] {fields.get('message', '')}"
            if krates:
                msg += " -- " + ", ".join(krates)
            for label in fields.get("labels", [])[:3]:
                msg += f"\n{label.get('message', '')}: {label.get('span', '')}"
            findings.append(("", "", f"cargo deny {fields.get('code', '')}", msg))
    _emit("cargo deny", findings)


def checkov(report: str, prefix: str) -> None:
    if os.path.isdir(report):
        report = os.path.join(report, "results_json.json")
    with open(report, encoding="utf-8") as fh:
        data = json.load(fh)
    findings: list[tuple[str, str, str, str]] = []
    # One framework gives a report object, several give a list of them; a run without
    # findings may give only a summary.
    for rep in data if isinstance(data, list) else [data]:
        if not isinstance(rep, dict):
            continue
        for c in (rep.get("results") or {}).get("failed_checks") or []:
            lines_ = c.get("file_line_range") or [1]
            path = (c.get("repo_file_path") or c.get("file_path") or "").lstrip("/")
            findings.append(
                (
                    _path(prefix, path),
                    str(lines_[0] or 1),
                    f"checkov {c.get('check_id')}",
                    f"{c.get('check_name', '')} [{c.get('resource', '')}]",
                )
            )
    _emit("checkov", findings)


def lines(log: str, pattern: str, title: str) -> None:
    rx = re.compile(pattern)
    with open(log, encoding="utf-8", errors="replace") as fh:
        hits = [ANSI.sub("", ln).rstrip() for ln in fh]
    # Compilers repeat the same diagnostic per translation unit; keep the first of each.
    unique = list(dict.fromkeys(ln for ln in hits if rx.search(ln)))
    _emit(title, [("", "", title, ln) for ln in unique])


def main() -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("bandit", "gosec", "cargo-deny", "checkov"):
        p = sub.add_parser(name)
        p.add_argument("report")
        p.add_argument("--prefix", default="")
    p = sub.add_parser("lines")
    p.add_argument("log")
    p.add_argument("pattern")
    p.add_argument("--title", default="ci")
    args = ap.parse_args()
    try:
        if args.cmd == "bandit":
            bandit(args.report, args.prefix)
        elif args.cmd == "gosec":
            gosec(args.report, args.prefix)
        elif args.cmd == "cargo-deny":
            cargo_deny(args.report, args.prefix)
        elif args.cmd == "checkov":
            checkov(args.report, args.prefix)
        else:
            lines(args.log, args.pattern, args.title)
    except (OSError, ValueError) as exc:
        print(f"::warning title=annotate.py::{_esc(str(exc))}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
