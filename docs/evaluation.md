# Evaluation handoff

**Owner** Lucy Zhou

A runnable synthetic benchmark and a [57-passage NVIDIA pilot](../evaluation/nvda-q3-pilot-report.md)
are available. Each run generates a citation QA worksheet tied to frozen inputs.
Start with the [benchmark guide](../evaluation/README.md). The pilot includes
single-source BM25 baselines, but its judgments are agent-drafted and still need
teammate review before use as final evaluation evidence.

- [x] Define 13 stable NVIDIA queries, a frozen corpus version, and draft
      judgments keyed by passage ID.
- [x] Implement and run P@K, nDCG@K, source coverage, and single-source baselines.
- [ ] Independently review judgments and complete citation QA before final claims.
- [ ] Complete team QA on actual source exports across relevance and
      chronological views. Check metadata and citation links against the sources.

Use `evaluation/queries/`, `evaluation/judgments/`, and
`evaluation/scripts/` for evaluation work and store generated results locally
under `evaluation/results/`. Use the [retriever interface](architecture.md#interfaces-to-extend)
to run queries against the same BM25 baseline as the website. The
[verification record](development.md#verification-2026-11-27) covers functional
checks on the invented corpus.
