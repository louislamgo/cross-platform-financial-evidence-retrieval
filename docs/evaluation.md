# Evaluation handoff

**Owner** Lucy Zhou

A runnable synthetic benchmark and draft demo judgments are available. Each run
generates a citation QA worksheet tied to the frozen inputs. Start with the
[benchmark guide](../evaluation/README.md).
These prepare the workflow; the acceptance criteria below still require the
fixed combined real corpus, reviewed judgments, and actual citation QA.

- [ ] Define benchmark queries, a frozen corpus version, and relevance
      judgments keyed by stable passage ID.
- [ ] Implement and run the agreed relevance metrics and citation checks.
      Record metric definitions, cutoffs, and corpus or judgment limitations.
- [ ] Complete team QA on actual source exports across relevance and
      chronological views. Check metadata and citation links against the sources.

Use `evaluation/queries/`, `evaluation/judgments/`, and
`evaluation/scripts/` for evaluation work and store generated results locally
under `evaluation/results/`. Use the [retriever interface](architecture.md#interfaces-to-extend)
to run queries against the same BM25 baseline as the website. The
[verification record](development.md#verification-2026-11-27) covers functional
checks on the invented corpus.
