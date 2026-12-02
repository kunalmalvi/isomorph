# Demo walkthrough

Start with the coffee cooling, office heating or milk buffer example on the home page: all are everyday problems (a cooling mug, a thermostat, a storage tank) and finish in seconds with a fitted simulation. The offline engine check below uses the more specialist strip rolling scenario: reduce the thickness of copper or silver strip by passing it between rolls. The scenario is demo only. Material parameters are recalled, labelled and unverified (not checked against any source), and the simulation shows how the method works, not how to run a real mill.

## Offline check of the engine (works today)
```bash
python3 scripts/run_demo.py
```
It prints the ranked cross-domain matches, the derived concepts with their constraint checks and the hypotheses with their seeded validation outcomes. Output is also written to `data/demo/sample_investigation.json` and summarised in `docs/sample-discovery-report.md`.

## Walkthrough in the bundled app (works today, no install)
```bash
python3 ./isomorph serve        # or ISOMORPH_HOME=/tmp/isomorph python3 ./isomorph serve
```
1. Open http://localhost:8765. On the home page click a worked example (coffee cooling, office heating, milk buffer, water network or strip rolling). Each run finishes in seconds.
2. Watch the nine stages complete in the **Progress** tab. It also lists the phrases perception dropped or merged, with the rule and reason.
3. Open **Matches**. Look at the problem structure next to the analog structure, the recorded element pairs, and the pairs the mapper rejected for disagreeing relationships. Note plainly when the top match is weak (the roller demo scores about 35 to 38 out of 100).
4. Open the hypotheses. Each has a provenance label (`source`, `computation`, `user` or `ai_hypothesis`).
5. Open **Validation**. Check the baseline versus proposed numbers, the share of paired samples that improved and the caveat that outcomes are simulation under stated assumptions. A hypothesis without a fitted model stays `untested` and names the parameters it needs. Add them in the **Parameters** tab to run it.
6. Export the report as Markdown, or from the shell: `python3 ./isomorph analyze "your problem text"`.
7. Optional: `python3 scripts/run_examples.py` runs all five examples offline and `python3 ./isomorph learn status` shows the self-improving loop (nothing is learned on the current data). If the default data directory is read-only, prefix both commands with `ISOMORPH_HOME=/tmp/isomorph`.

The older FastAPI and Next.js walkthrough (register, New Discovery, Discovery Universe, Transformation Studio, Hypothesis Arena) needs the full stack, which was never run, so it is not part of this demo.

## Talking points
- Cross-domain only: same domain candidates are excluded from the search and listed as excluded.
- Every claim has a provenance label. Nothing is presented as proven.
- Scores are heuristic. Weights are configurable and must total 100.
