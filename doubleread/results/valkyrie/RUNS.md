# Valkyrie runs (Vals AI)

Org: `skibidi` · Agent: `doubleread` (v4k_kit) · Dataset: `doubleread/replacement@3` (all three runs) · Tasks 0:5 = D01, D02, D08, D09, D11

| Model | Run ID | Label | Score | D01 | D02 | D08 | D09 | D11 |
|---|---|---|---|---|---|---|---|---|
| qwen | `90e4be96-5f7e-4ebc-9426-33e9e49b4847` | qwen-5task | 2/5 (0.4, CI 0.0–0.8) | PASS | decode (ablated: slot_kept) | PASS | produced (no submit) | decode (ablated: slot_kept) |
| sonnet | `32169177-2755-4db7-85e7-b8e9900379e5` | models-5task | 2/5 (0.4, CI 0.0–0.8) | decode (shown_read, absent_not_drawn, absent_inferred) | decode (shown_read, absent_not_drawn) | PASS | PASS | decode (shown_read, absent_not_drawn) |
| opus | `1fe199aa-2aea-4f8c-a60a-3ebb7a93e961` | opus-5task | 2/5 (0.4, CI 0.0–0.8) | decode (absent_inferred) | decode (shown_read, absent_not_drawn) | decode (shown_read, absent_not_drawn) | PASS | PASS |

Cells give PASS or the first failing gate (and the failed decode checks).

**Grading note.** These runs were graded in the sandbox by the decoder-only grader (gates 1+2: produced + blind decode
with ablation), because the published agent predated `evals/` (`result.json` says `grader: decoder_only`). The scores in
`../score/valk_*_5task.json` re-score the traces locally with `evals/doubleread_score.py` without `--judge`, so gate 3
(Sonnet judge) is pending; they agree with the Valkyrie rewards (2/5 each).

Traces: `sonnet_5task_32169177-….jsonl` and `opus_5task_1fe199aa-….jsonl` are here. The Qwen trace file (6.9 MB) exceeds the 5 MB limit and is not committed;
fetch it with `valk run download 90e4be96-5f7e-4ebc-9426-33e9e49b4847 --output <dir>`.
