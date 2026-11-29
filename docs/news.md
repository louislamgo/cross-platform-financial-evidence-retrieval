# Financial-news handoff

**Owner** Zechen Duan

- [ ] Complete financial-news collection, text extraction, and passage preprocessing.
- [ ] Export permitted records with `source_type: news`, stable passage IDs,
      canonical URLs, company or ticker information, and available publication times.
- [ ] Record coverage, source terms, and how to reproduce the export. Share the
      local JSONL path or a small permitted fixture for integration.

Use `src/financial_evidence/collectors/news/` and coordinate shared
preprocessing changes under `src/financial_evidence/preprocessing/`.
Follow the [document schema](document-schema.md) and the
[handoff checks](development.md#working-with-team-exports).
