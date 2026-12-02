# plan-trace-metrics

Aggregate metrics across a directory of approval traces.

One trace is one run of an InspectablePlan; over a week of runs a
human reviewer wants the trend, not one more per-trace page. This
tool reads every `*.jsonl` trace in a directory (the `trace.jsonl`
format from
[plan-trace-replay](https://github.com/anubhav9369/plan-trace-replay):
one JSON event per line with `step_id`, `ts`, `modality`, `kind`,
`ref`, `note`) and reports:

- totals: traces, steps, events, wall-clock span (mean and median)
- decision rates: approve / reject / refine shares of all decisions
- irreversible coverage: the share of irreversible steps (any event
  with kind `send`) proven by two modalities — the rule from
  [plan-multimodal-trace](https://github.com/anubhav9369/plan-multimodal-trace)
- evidence hygiene: events with no evidence ref
- modality and kind counts across all traces
- a per-trace table, and warnings naming the traces with missing
  refs or single-modality irreversible steps, so the reviewer knows
  which runs to open first

Part of the Week 4 multimodal-tracing toolset for
BRJP26100123 — Building Trustworthy AI Systems through Explainability
and Human-in-the-Loop Control (BITS-RMIT).

## Usage

```bash
python3 plan_trace_metrics.py traces_dir \
    [--md metrics.md] [--json metrics.json]
```

Exit codes: `0` = OK (report written), `3` = INVALID input
(missing directory, no `*.jsonl` files, bad JSON, missing fields,
unparseable timestamp). Stdlib only — no dependencies.

## Example

`examples/traces/` holds two runs: `run-a.jsonl` is clean,
`run-b.jsonl` has a missing evidence ref and a send proven by text
only. The aggregate report (`examples/metrics.md`) catches both:

```bash
python3 plan_trace_metrics.py examples/traces \
    --md examples/metrics.md --json examples/metrics.json
# 2 traces, 6 steps, 13 events, approval 50.0%, irreversible coverage 50.0%, 2 warning(s)
```

## Tests

```bash
python3 -m unittest discover -s tests -v
```
