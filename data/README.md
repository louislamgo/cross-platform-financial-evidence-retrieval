# Corpus data

`samples/demo.jsonl` contains four invented passages for local testing. The
company, events, and passage text are fictional. The URLs under Example.com
stand in for citations.

`samples/nvda_q3fy27_news_headlines_raw.jsonl` contains public headline
metadata for the proposed NVIDIA event. It contains no article body text.
Use `financial-evidence-news --allow-headlines` to produce a partial export;
see [the news handoff](../docs/news.md).

Put team-produced JSONL under `processed/`. See the
[shared schema](../docs/document-schema.md) and the
[import steps](../README.md#add-team-data).
