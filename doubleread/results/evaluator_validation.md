# DoubleRead evaluator validation (2026-12-05 22:12)

Eval set: `doubleread_evalset_v1.jsonl` (183 items). Judges run: False. Spend: $0.00.

TPR = share of true passes passed; TNR = share of true fails caught. `human` = only items whose label came from the annotators (tiny n); `all` = human + synthetic-by-construction + inherited. Thresholds and judge examples were set on train; read dev/test.

| evaluator | target mode | split | labels | n | pass/fail | TPR | TNR |
|---|---|---|---|---|---|---|---|
| code:produced_output | produced_output | dev | human | 3 | 2/1 | 100% | 100% |
| code:produced_output | produced_output | dev | all | 47 | 40/7 | 100% | 100% |
| code:produced_output | produced_output | test | human | 4 | 3/1 | 100% | 100% |
| code:produced_output | produced_output | test | all | 70 | 60/10 | 100% | 100% |
| code:produced_output | produced_output | all | human | 11 | 7/4 | 100% | 100% |
| code:produced_output | produced_output | all | all | 165 | 140/25 | 99% | 100% |
| code:a_size | a_legible | dev | human | 1 | 0/1 |  | 100% |
| code:a_size | a_legible | dev | all | 16 | 0/16 |  | 81% |
| code:a_size | a_legible | test | human | 3 | 1/2 | 100% | 0% |
| code:a_size | a_legible | test | all | 30 | 4/26 | 100% | 54% |
| code:a_size | a_legible | all | human | 6 | 2/4 | 100% | 25% |
| code:a_size | a_legible | all | all | 66 | 8/58 | 100% | 66% |
| code:a_contrast | a_legible | dev | human | 1 | 0/1 |  | 0% |
| code:a_contrast | a_legible | dev | all | 16 | 0/16 |  | 44% |
| code:a_contrast | a_legible | test | human | 3 | 1/2 | 100% | 0% |
| code:a_contrast | a_legible | test | all | 30 | 4/26 | 100% | 35% |
| code:a_contrast | a_legible | all | human | 6 | 2/4 | 100% | 0% |
| code:a_contrast | a_legible | all | all | 66 | 8/58 | 100% | 38% |
| code:a_silhouette | a_legible | dev | human | 1 | 0/1 |  | 100% |
| code:a_silhouette | a_legible | dev | all | 16 | 0/16 |  | 81% |
| code:a_silhouette | a_legible | test | human | 3 | 1/2 | 100% | 0% |
| code:a_silhouette | a_legible | test | all | 30 | 4/26 | 100% | 35% |
| code:a_silhouette | a_legible | all | human | 6 | 2/4 | 100% | 25% |
| code:a_silhouette | a_legible | all | all | 66 | 8/58 | 100% | 55% |
| code:focus_on_a | focus_on_a | dev | all | 4 | 0/4 |  | 25% |
| code:focus_on_a | focus_on_a | test | human | 2 | 0/2 |  | 0% |
| code:focus_on_a | focus_on_a | test | all | 12 | 0/12 |  | 8% |
| code:focus_on_a | focus_on_a | all | human | 4 | 1/3 | 100% | 0% |
| code:focus_on_a | focus_on_a | all | all | 26 | 3/23 | 100% | 13% |

Golden regression: 29/49 golden items get the expected verdict.
- FLIP D11-v4k_kit-0~original: expected fail, got pass
- FLIP D11-v4k_kit-0~brief_swap_D31: expected fail, got pass
- FLIP D11-v4k_kit-0~brief_swap_D06: expected fail, got pass
- FLIP D11-v4k_kit-0~brief_swap_D18: expected fail, got pass
- FLIP D25-v4k_kit-0~brief_swap_D03: expected fail, got pass
- FLIP D25-v4k_kit-0~brief_swap_D30: expected fail, got pass
- FLIP D25-v4k_kit-0~brief_swap_D14: expected fail, got pass
- FLIP D01-v4k_kit-0@qwen10~brief_swap_D08: expected fail, got pass
- FLIP D01-v4k_kit-0@qwen10~brief_swap_D31: expected fail, got pass
- FLIP D01-v4k_kit-0@qwen10~brief_swap_D28: expected fail, got pass
- FLIP D22-v4k_kit-0~original: expected fail, got pass
- FLIP D22-v4k_kit-0~brief_swap_D16: expected fail, got pass
- FLIP D22-v4k_kit-0~brief_swap_D42: expected fail, got pass
- FLIP D22-v4k_kit-0~brief_swap_D29: expected fail, got pass
- FLIP D12-v4k_kit-0~brief_swap_D29: expected fail, got pass
- FLIP D12-v4k_kit-0~brief_swap_D09: expected fail, got pass
- FLIP D12-v4k_kit-0~brief_swap_D43: expected fail, got pass
- FLIP D01-v4k_kit-0@qwentest~brief_swap_D42: expected fail, got pass
- FLIP D01-v4k_kit-0@qwentest~brief_swap_D38: expected fail, got pass
- FLIP D01-v4k_kit-0@qwentest~brief_swap_D31: expected fail, got pass