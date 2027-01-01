# AI eval report

- Dataset: recruitment-skills-analysis-evals v1 (24 cases, 82 labelled requirements)
- Engine requested: local; seen: local
- Model(s): taxonomy-rules-v1
- **Result: PASS**

| Metric | Value |
|---|---|
| Verdict accuracy | 100.0% |
| Macro F1 | 1.000 |
| Gap precision / recall | 100.0% / 100.0% |
| Requirement coverage | 100.0% |
| Extra prediction rate | 0.0% |
| Quote verification (150 quotes) | 100.0% |
| Unsupported claim rate | 0.0% |
| Human review rate | 40.2% |
| Fairness invariance (5 name/pronoun variants) | PASS |
| Mean confidence | 75.2% |
| Latency mean / p95 / max | 3.0 ms / 1.8 ms / 42.5 ms |
| Estimated tokens / cost | 0 / $0.0000 |

## Per-verdict scores

| Verdict | Support | Precision | Recall | F1 |
|---|---:|---:|---:|---:|
| met | 37 | 100.0% | 100.0% | 1.000 |
| partial | 32 | 100.0% | 100.0% | 1.000 |
| gap | 12 | 100.0% | 100.0% | 1.000 |
| uncertain | 1 | 100.0% | 100.0% | 1.000 |

_Synthetic labelled data only. Passing these evals is evidence about these cases, not proof of fairness or accuracy on real candidates._
