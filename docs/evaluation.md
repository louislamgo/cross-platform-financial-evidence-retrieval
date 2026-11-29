# Evaluation handoff

**Owner** Lucy Zhou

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
