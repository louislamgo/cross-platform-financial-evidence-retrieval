# Shared document schema

Write one UTF-8 JSON object per line, with a passage and its provenance.
Use globally unique, stable IDs across all sources. For example, construct
an ID from the source pipeline, source document identifier, and passage number.

| Field | Type | Rule |
| --- | --- | --- |
| `id` | string | Required, nonempty, unique across all files |
| `company` | string | Required for strict handoff |
| `ticker` | string | Optional ticker, for example `EXHT` |
| `event` | string | Optional short event name |
| `source_type` | enum | Required for strict handoff. Use `news`, `sec_filing`, `earnings_call`, or `company_announcement` |
| `title` | string | Optional source or passage title |
| `contents` | string | Required, nonempty passage text |
| `source_url` | string | Required for strict handoff. Use a canonical HTTP(S) URL without embedded credentials |
| `published_at` | datetime | Optional publication date or timestamp |
| `observed_at` | datetime | Optional observation date or timestamp |
| `section` | string | Optional source section |
| `speaker` | string | Optional speaker for a transcript passage |
| `metadata` | object | Optional JSON dictionary, defaults to an empty object |

```json
{"id":"sec:demo-8k:01","company":"Example Harbor Technologies","ticker":"EXHT","event":"Q2 earnings","source_type":"sec_filing","title":"Q2 filing exhibit","contents":"The company cut full-year revenue guidance after shipments shifted into the following quarter.","source_url":"https://example.com/evidence/filing","published_at":"2026-08-05T16:00:00Z","section":"Results and outlook","metadata":{"synthetic":true}}
```

Use ISO 8601 timestamps with offsets where available. The loader normalizes
times to UTC. A date-only value means midnight UTC, and a time with no offset is
interpreted as UTC. The timeline uses publication time first, observation time
second, and shows undated rows last.

Omit optional fields or set them to `null` when unknown, except `metadata`,
which must be an object when supplied. The model trims string fields and
rejects blank values. Put extra producer fields in `metadata`. Unknown
top-level fields are ignored.

`FinancialDocument.from_jsonl(line)` accepts a record containing only `id`
and `contents`. In this mode, missing or null company, source type, and source
URL remain unknown. Invalid provided values still cause rejection. Use
`allow_incomplete=False` or `financial-evidence-load --strict` to require all
three citation fields. A usable citation also benefits from a title and a
publication or observation timestamp. An incomplete citation never receives
a made-up URL or source type.

`document.to_jsonl()` returns one serialized object. Append a newline
when writing it to a file. Blank lines are skipped. The loader reports invalid
UTF-8, invalid JSON, schema failures, duplicate IDs, and unreadable files.
