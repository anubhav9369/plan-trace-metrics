#!/usr/bin/env python3
"""Aggregate metrics across a directory of approval traces.

A single trace is one run of an InspectablePlan; over a week of runs
a human reviewer wants the trend, not one more per-trace page. This
tool reads every ``*.jsonl`` trace in a directory (the ``trace.jsonl``
format from plan-trace-replay / plan-trace-summary: one JSON event
per line with ``step_id``, ``ts``, ``modality``, ``kind``, ``ref``,
``note``) and reports:

- totals: traces, steps, events, wall-clock span
- decision rates: approve / reject / refine shares of all decisions
- irreversible coverage: the share of irreversible steps (any event
  with kind ``send``) proven by two modalities, the rule from
  plan-multimodal-trace
- evidence hygiene: events with no evidence ref
- modality and kind counts across all traces
- mean and median run span, and a per-trace table
- warnings: traces with missing refs or single-modality irreversible
  steps, so the reviewer knows which runs to open first

Usage:
    python3 plan_trace_metrics.py traces_dir [--md metrics.md] [--json metrics.json]

Exit codes: 0 = OK (report written); 3 = INVALID input
(missing directory, no ``*.jsonl`` files, bad JSON, missing fields,
unparseable timestamp). Stdlib only.
"""
import argparse
import json
import os
import statistics
import sys
from datetime import datetime, timezone

REQUIRED_FIELDS = ("step_id", "ts", "modality", "kind")
DECISION_KINDS = ("approve", "reject", "refine")
IRREVERSIBLE_KINDS = ("send",)


def parse_ts(value, lineno):
    """Parse an ISO-8601 timestamp; raise ValueError with context."""
    try:
        ts = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        raise ValueError(f"line {lineno}: unparseable ts {value!r}")
    if ts.tzinfo is None:
        ts = ts.replace(tzinfo=timezone.utc)
    return ts


def load_trace(path):
    """Load a trace.jsonl file. Returns a list of events in file order.

    Raises ValueError on any malformed line; FileNotFoundError when the
    file does not exist.
    """
    events = []
    with open(path, encoding="utf-8") as f:
        for lineno, line in enumerate(f, start=1):
            line = line.strip()
            if not line:
                continue
            try:
                event = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError(f"{path} line {lineno}: invalid JSON: {exc}")
            if not isinstance(event, dict):
                raise ValueError(f"{path} line {lineno}: event is not a JSON object")
            for field in REQUIRED_FIELDS:
                if field not in event or event[field] in (None, ""):
                    raise ValueError(f"{path} line {lineno}: missing field {field!r}")
            event = dict(event)
            event["ts"] = parse_ts(event["ts"], lineno)
            event.setdefault("ref", "")
            event.setdefault("note", "")
            events.append(event)
    if not events:
        raise ValueError(f"{path}: trace is empty")
    return events


def trace_stats(name, events):
    """Per-trace statistics for one loaded trace."""
    steps = {}
    order = []
    for event in events:
        step_id = event["step_id"]
        if step_id not in steps:
            steps[step_id] = []
            order.append(step_id)
        steps[step_id].append(event)

    first_ts = min(e["ts"] for e in events)
    last_ts = max(e["ts"] for e in events)
    decisions = {kind: 0 for kind in DECISION_KINDS}
    for event in events:
        if event["kind"] in decisions:
            decisions[event["kind"]] += 1

    irreversible = 0
    irreversible_two_modality = 0
    for step_id in order:
        step_events = steps[step_id]
        if any(e["kind"] in IRREVERSIBLE_KINDS for e in step_events):
            irreversible += 1
            if len({e["modality"] for e in step_events}) >= 2:
                irreversible_two_modality += 1

    return {
        "trace": name,
        "steps": len(order),
        "events": len(events),
        "span_seconds": (last_ts - first_ts).total_seconds(),
        "decisions": decisions,
        "decision_total": sum(decisions.values()),
        "irreversible_steps": irreversible,
        "irreversible_two_modality": irreversible_two_modality,
        "missing_refs": sum(1 for e in events if not e.get("ref")),
        "modalities": sorted({e["modality"] for e in events}),
    }


def rate(part, whole):
    """A share as a percentage, or None when there is nothing to share."""
    if whole == 0:
        return None
    return round(100.0 * part / whole, 1)


def aggregate(traces_dir):
    """Aggregate every ``*.jsonl`` trace in ``traces_dir``.

    Raises FileNotFoundError when the directory is missing and
    ValueError when it holds no traces or a trace is invalid.
    """
    if not os.path.isdir(traces_dir):
        raise FileNotFoundError(f"no such directory: {traces_dir}")
    names = sorted(f for f in os.listdir(traces_dir) if f.endswith(".jsonl"))
    if not names:
        raise ValueError(f"no trace files (*.jsonl) in {traces_dir}")

    per_trace = []
    kind_counts = {}
    modality_counts = {}
    for name in names:
        events = load_trace(os.path.join(traces_dir, name))
        per_trace.append(trace_stats(name, events))
        for event in events:
            kind_counts[event["kind"]] = kind_counts.get(event["kind"], 0) + 1
            modality_counts[event["modality"]] = \
                modality_counts.get(event["modality"], 0) + 1

    total_decisions = sum(t["decision_total"] for t in per_trace)
    approvals = sum(t["decisions"]["approve"] for t in per_trace)
    rejections = sum(t["decisions"]["reject"] for t in per_trace)
    refinements = sum(t["decisions"]["refine"] for t in per_trace)
    total_irreversible = sum(t["irreversible_steps"] for t in per_trace)
    covered = sum(t["irreversible_two_modality"] for t in per_trace)
    spans = [t["span_seconds"] for t in per_trace]

    warnings = []
    for t in per_trace:
        if t["missing_refs"]:
            warnings.append({
                "trace": t["trace"],
                "type": "missing-evidence-ref",
                "detail": f"{t['missing_refs']} event(s) with no evidence ref",
            })
        single = t["irreversible_steps"] - t["irreversible_two_modality"]
        if single:
            warnings.append({
                "trace": t["trace"],
                "type": "single-modality-irreversible",
                "detail": f"{single} irreversible step(s) proven by one modality only",
            })

    return {
        "traces": len(per_trace),
        "steps": sum(t["steps"] for t in per_trace),
        "events": sum(t["events"] for t in per_trace),
        "total_span_seconds": sum(spans),
        "mean_span_seconds": round(statistics.mean(spans), 1),
        "median_span_seconds": round(statistics.median(spans), 1),
        "decisions": {
            "approve": approvals,
            "reject": rejections,
            "refine": refinements,
            "total": total_decisions,
        },
        "approval_rate_pct": rate(approvals, total_decisions),
        "rejection_rate_pct": rate(rejections, total_decisions),
        "refine_rate_pct": rate(refinements, total_decisions),
        "irreversible_steps": total_irreversible,
        "irreversible_two_modality": covered,
        "irreversible_coverage_pct": rate(covered, total_irreversible),
        "missing_refs": sum(t["missing_refs"] for t in per_trace),
        "kind_counts": dict(sorted(kind_counts.items())),
        "modality_counts": dict(sorted(modality_counts.items())),
        "warnings": warnings,
        "per_trace": per_trace,
    }


def _pct(value):
    return f"{value}%" if value is not None else "n/a"


def render_markdown(report):
    """Render the aggregate report as Markdown."""
    lines = ["# Trace metrics", ""]
    lines.append(f"- Traces: {report['traces']}")
    lines.append(f"- Steps: {report['steps']}")
    lines.append(f"- Events: {report['events']}")
    lines.append(f"- Total span: {report['total_span_seconds']:.0f}s "
                 f"(mean {report['mean_span_seconds']:.0f}s, "
                 f"median {report['median_span_seconds']:.0f}s)")
    lines.append("")
    lines.append("## Decisions")
    lines.append("")
    d = report["decisions"]
    lines.append(f"- Approve: {d['approve']} ({_pct(report['approval_rate_pct'])})")
    lines.append(f"- Reject: {d['reject']} ({_pct(report['rejection_rate_pct'])})")
    lines.append(f"- Refine: {d['refine']} ({_pct(report['refine_rate_pct'])})")
    lines.append(f"- Total decisions: {d['total']}")
    lines.append("")
    lines.append("## Irreversible steps")
    lines.append("")
    lines.append(f"- Irreversible steps: {report['irreversible_steps']}")
    lines.append(f"- With two-modality proof: {report['irreversible_two_modality']} "
                 f"({_pct(report['irreversible_coverage_pct'])})")
    lines.append(f"- Events with no evidence ref: {report['missing_refs']}")
    lines.append("")
    lines.append("## Modalities and kinds")
    lines.append("")
    lines.append("- Modalities: " + ", ".join(
        f"{k} ×{v}" for k, v in report["modality_counts"].items()))
    lines.append("- Kinds: " + ", ".join(
        f"{k} ×{v}" for k, v in report["kind_counts"].items()))
    lines.append("")
    lines.append("## Per trace")
    lines.append("")
    lines.append("| Trace | Steps | Events | Span | Approve | Reject | Refine | "
                 "Irrev. | 2-mod. | Missing refs |")
    lines.append("| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |")
    for t in report["per_trace"]:
        lines.append(
            f"| {t['trace']} | {t['steps']} | {t['events']} | "
            f"{t['span_seconds']:.0f}s | {t['decisions']['approve']} | "
            f"{t['decisions']['reject']} | {t['decisions']['refine']} | "
            f"{t['irreversible_steps']} | {t['irreversible_two_modality']} | "
            f"{t['missing_refs']} |")
    lines.append("")
    lines.append("## Warnings")
    lines.append("")
    if not report["warnings"]:
        lines.append("None — every event has an evidence ref, and every "
                     "irreversible step has two-modality proof.")
    else:
        for w in report["warnings"]:
            lines.append(f"- **{w['trace']}** ({w['type']}): {w['detail']}")
    lines.append("")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Aggregate metrics across a directory of approval traces.")
    parser.add_argument("traces_dir", help="directory holding *.jsonl traces")
    parser.add_argument("--md", dest="md", help="write Markdown report to this file")
    parser.add_argument("--json", dest="json", help="write JSON report to this file")
    args = parser.parse_args(argv)

    try:
        report = aggregate(args.traces_dir)
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 3
    except ValueError as exc:
        print(f"error: invalid input: {exc}", file=sys.stderr)
        return 3

    if args.md:
        with open(args.md, "w", encoding="utf-8") as f:
            f.write(render_markdown(report))
    if args.json:
        with open(args.json, "w", encoding="utf-8") as f:
            json.dump(report, f, indent=2)
            f.write("\n")
    print(f"{report['traces']} traces, {report['steps']} steps, "
          f"{report['events']} events, "
          f"approval {_pct(report['approval_rate_pct'])}, "
          f"irreversible coverage {_pct(report['irreversible_coverage_pct'])}, "
          f"{len(report['warnings'])} warning(s)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
