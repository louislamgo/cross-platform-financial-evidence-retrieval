# Filing and earnings-call handoff

**Owner** Shreyash Bhatkar

- [ ] Complete SEC filing collection and earnings-call passage extraction.
- [ ] Export `sec_filing` and `earnings_call` records with stable IDs,
      issuer information, source URLs, and available dates.
- [ ] Include section or speaker when available and document any coverage or
      transcript licensing constraints. Share the paths to permitted exports
      for integration.

Use `src/financial_evidence/collectors/sec/` and
`src/financial_evidence/collectors/transcripts/`. Follow the
[document schema](document-schema.md) and the
[handoff checks](development.md#working-with-team-exports).
