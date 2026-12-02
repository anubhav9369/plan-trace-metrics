# Trace metrics

- Traces: 2
- Steps: 6
- Events: 13
- Total span: 750s (mean 375s, median 375s)

## Decisions

- Approve: 2 (50.0%)
- Reject: 1 (25.0%)
- Refine: 1 (25.0%)
- Total decisions: 4

## Irreversible steps

- Irreversible steps: 2
- With two-modality proof: 1 (50.0%)
- Events with no evidence ref: 1

## Modalities and kinds

- Modalities: audio ×2, image ×1, text ×10
- Kinds: approve ×2, draft ×2, fetch ×2, refine ×1, reject ×1, screenshot ×1, send ×2, voice-note ×2

## Per trace

| Trace | Steps | Events | Span | Approve | Reject | Refine | Irrev. | 2-mod. | Missing refs |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| run-a.jsonl | 3 | 7 | 390s | 1 | 0 | 0 | 1 | 1 | 0 |
| run-b.jsonl | 3 | 6 | 360s | 1 | 1 | 1 | 1 | 0 | 1 |

## Warnings

- **run-b.jsonl** (missing-evidence-ref): 1 event(s) with no evidence ref
- **run-b.jsonl** (single-modality-irreversible): 1 irreversible step(s) proven by one modality only
