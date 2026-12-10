# Proposed shared event scope

This is the selected working case. Confirm it with all four team members before
presenting the pilot judgments as the final benchmark. The scoped collector
configuration is [`config/nvda-q3-fy2027.json`](../config/nvda-q3-fy2027.json).

| Field | Selection |
| --- | --- |
| Event ID | `nvda-fy2027-q3-earnings` |
| Company | NVIDIA Corporation |
| Ticker | `NVDA` |
| Event label | `Q3 FY2027 earnings` |
| Earnings release and call | November 17, 2026 |
| Evidence window | November 16-23, 2026, inclusive, America/New_York |

The window starts one calendar day before the release and extends through the
following week. Apply the same publication-date window to news, SEC filings,
and call materials when possible. Keep `observed_at` separate from
`published_at`; GDELT discovery time is not a publisher timestamp. Record any
sources outside the window or with unknown publication dates as coverage gaps
or explicit exceptions in the handoff.

## Starting sources

- [NVIDIA Q3 FY2027 earnings release](https://investor.nvidia.com/news/press-release-details/2026/NVIDIA-Announces-Financial-Results-for-Third-Quarter-Fiscal-2027/default.aspx)
- [SEC Form 8-K filed November 17, 2026](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000088/0001045810-26-000088-index.htm)
- [SEC Form 8-K filed November 23, 2026](https://www.sec.gov/Archives/edgar/data/1045810/000104581026000090/0001045810-26-000090-index.htm), reporting the CEO reinstatement under Item 5.02.
- [Earnings-call transcript hosted for NVIDIA](https://s201.q4cdn.com/141608511/files/content_files/NVDA-3Q27-Earnings-Transcript.pdf). Its opening text and Bloomberg notice prohibit reproduction or transcription without consent; no Q&A transcript is exported.

The news pipeline discovers candidate articles for this event. Review their
headlines and URLs, verify publisher dates and permitted body text, and mark
any headline-only records for evaluation. The GDELT DOC API only covers a
rolling recent window, so save a permitted local export for reproducibility.
The [real-data pilot](../evaluation/nvda-q3-pilot-report.md) records the current
eleven-article searchable selection, SEC and earnings exhibit coverage, and remaining gaps.
