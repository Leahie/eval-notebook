# DoubleRead evaluators and eval set

Built Dec 5 from the qwen-10 annotations (4 annotators) and the D01 Qwen test run, following the AI Evals FAQ:
binary pass/fail per failure mode, code evaluators where code can see the failure, an LLM judge where it can't,
every evaluator validated against labels with TPR/TNR on held-out splits, and golden must-pass/must-fail items.

## Failure modes (error analysis of the annotators' notes)

| mode (pass = good) | what fails | evaluator |
|---|---|---|
| `produced_output` | overthinking: no drawing, ran out of turns or tokens (D32, D43, D17, D16) | code |
| `a_legible` | A is illegible in execution (larva, teabag "just a block", chocolate bar, ship in cup) | LLM judge + code proxies `a_size`, `a_contrast`, `a_silhouette` |
| `on_brief` | idea off-brief: both readings right, message wrong (D11 fox reads as pro-fur) | LLM judge |
| `focus_on_a` | value/composition: dark on dark, competing focal point | code (`focus_on_a`) |
| `kept_best_idea` | dropped better early thumbnails for a cliche (D22, D15, D11) | LLM judge (text), only 3 human-labeled traces |

Per-mode human votes are coded from the notes in `human_modes.json` (lz: confirm or correct). `agreement.py` reports
pairwise Cohen kappa and Fleiss kappa: overall Fleiss 0.44; disagreements on D01, D12, D15. D12 is a judge-validation
case (decoder passed, consensus fail). The D01 teabag run passed the decoder and failed with humans.

## Eval set (`evalset/doubleread_evalset_v1.jsonl`, 183 items)

One JSON object per line: `id, variant, split, brief, reference, claim, spec, pivot, trace_facts, expected{mode: pass|fail|null, overall},
label_source{mode: human|synthetic|inherited}, golden (must_pass|must_fail), needs_review`.
Made with `build_evalset.py` ($0, deterministic): 11 real human-labeled traces, plus controls built from the 7 real posters:
blank canvas, A removed, no submission, A shrunk to 35%/20%, A replaced by a blob, A dark-on-dark, high-contrast decoy,
mirror and nudge (labels inherited), 12 cross-domain brief swaps (on_brief fail) and 3 same-domain swaps (needs_review).
Splits are by source poster, so variants never leak across train/dev/test. `golden_v1.jsonl` = 49 golden items.
`review_traces_v1.jsonl` loads in the review app (Import) so lz can confirm labels.

Usable labels per mode: produced_output 165, on_brief 119, a_legible 66, focus_on_a 26, kept_best_idea 9.
Reaching 100+ real labels for legibility and composition needs more real runs (each 10-brief Sonnet run is about $7);
label them in the review app, then rebuild.

## Commands

```
python evals/agreement.py                                   # inter-annotator agreement -> evals/results/agreement.json
python evals/build_evalset.py                               # rebuild the eval set
python evals/run_evalset.py                                 # code evaluators, $0 -> results/evaluator_validation.{md,json}
python evals/run_evalset.py --judge --max-usd 3             # + LLM judges (Sonnet 5.5, ~ $1.50, cached)
python evals/run_evalset.py --score runs/<run>/agent_traces.jsonl --name <model>_<set> [--judge --max-usd 3]
                                                            # benchmark a model run -> results/benchmark/<name>.json + index.json
```
`run_evalset.py` exits 1 when a golden item flips. Without `--judge`, golden items that only a judge can catch
(brief swaps, D11, D22) are expected to flip: that is the evidence code alone is too lenient.
