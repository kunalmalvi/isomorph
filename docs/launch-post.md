# ISOMORPH: look for structural analogies across domains, then test the idea in a simulation

Draft. Not published. Every number below comes from `python3 scripts/bench_all.py`, `python3 scripts/run_examples.py` or the static demo page (`docs/demo/index.html`). Re-run them before posting.

## What it does

You describe a problem in plain words. ISOMORPH extracts entities, roles and relationships, searches 111 hand-written systems from other domains for ones with a similar structure, and turns each match into a hypothesis: "if you apply the mechanism that works in system X, this metric should improve". Where a small fitted model covers the idea and you supplied parameters, it runs a seeded simulation and reports whether the proposal beat the baseline. It is a Python standard library program with no runtime dependencies.

```
isomorph analyze --example coffee_cooling_demo
```

## A worked example

A mug of coffee is too hot, and the goal is to get it below 60 degrees within 10 minutes. The matcher's top results are weak (score 39.1, "only 1 of 5 relationships carried over"). The tool says so and labels them `weak`. One generated hypothesis, "add a controlled dissipation path", has a fitted Newton cooling model. In the simulation, time to target drops from 16.78 to 6.792 minutes, with the proposal better in 100% of the sensitivity samples. This is Newton's law of cooling with illustrative parameters I wrote for the example. It shows the mechanism working end to end, and it is not evidence about any real mug.

The office heating example is a stronger demonstration of the simulation side. A feedback controller cuts rms temperature error from 1.395 to 0.1315 against an open-loop boiler schedule, again with illustrative inputs. The milk buffer example supports "add a buffer" (cost per period 763.8 vs 154.6). The roller strip example, which uses inputs that were never checked against a source, ends `inconclusive` for adding sensing (better in 65% of seeded runs) and `supported` for closing the feedback loop. Most examples have several hypotheses that stay `untested` because no model covers them or parameters are missing. The tool reports those as untested instead of guessing.

All five are on the [demo page](demo/index.html) with their provenance labels, and the full fitted-model numbers are in [worked-examples-report.md](worked-examples-report.md).

## Provenance and strength labels

Each claim carries a label: `source` (cited), `computation` (a program produced it), `user` (you supplied it) or `ai_hypothesis` (a language model proposed it). Matches also carry a strength label (`weak`, `moderate`, `strong`). Those are `computation` heuristics with thresholds set on my own development data. On the 24 everyday probe problems no top match reads `strong`, and 1 of 6 `moderate` top matches is a labelled analog.

## Measured numbers, and what they are worth

All label sets were written by the author, who also wrote the matcher. None has an independent review. They are regression guards, not accuracy estimates.

| Set | Result | Caveat |
|---|---|---|
| Match probe, dev (24 everyday problems) | hit@1 0.333, hit@3 0.5, MRR 0.457 | Tuned on this set. It was 0.083 / 0.25 / 0.203 before the latest rules, which were chosen on it |
| Validation probe (23 everyday problems, frozen by hash) | hit@1 0.130, hit@3 0.304, MRR 0.256 | Unchanged by the latest rules. Written by an AI of the same family as the tuner, so weaker than human labels |
| Held-out retrieval (20 structured queries) | strong-analog hit@1 0.95, nDCG@10 0.835 | Author-labelled. Its aggregates were used as a go/no-go gate, so it is no longer a clean estimate |
| Held-out perception (25 problems) | detection recall 0.971, role accuracy 0.548 | Same gate caveat |

The honest summary: on structured text the matcher ranks the labelled analog first most of the time, and on everyday prose it finds the labelled analog first about 13% of the time on the one set it was not tuned on. Treat a top match as a prompt to think, and read the strength label.

## What I want from readers

An independent review of the labels. The repository has a reviewer packet (`docs/reviewer-packet/`) and an ingest script that reports agreement and Cohen's kappa against my labels. Nobody has used it yet. Disagreements are the most useful result, because they show where the numbers above are too kind.

## Limits

- Citations in the knowledge base are recalled, not verified.
- The simulation models are simplified. "Supported" means supported in simulation under stated assumptions.
- The bundled web UI and its screenshots have not been checked in a real browser in my environment.
- Seeding the knowledge base is manual, so coverage is thin outside the 111 systems.

## Try it

`pip install isomorph` once the first release is on PyPI, or clone [the repository](https://github.com/kunalmalvi/isomorph) and run `make test`, `make doctor`, `make run`.
