# Muqran Simulated Enterprise Corpus

This corpus and its evaluation set exist to test the system against conditions close to real enterprise use. All content is synthetic.

## The company

Muqran Technologies (شركة مقرن للتقنية) is a fictional technology and consulting company with about 500 employees. Its headquarters are in Riyadh, with offices in Jeddah and Dammam. Job grades run from G1 to G8. The working week is Sunday to Thursday.

| Source (folder) | Stands for | Documents |
|---|---|---:|
| `corporate` | HR and Legal SharePoint site | 11 |
| `it` | IT policies and knowledge base (Confluence-like) | 11 |
| `operations` | Operations and Finance document library | 10 |

## Layout

```
corpus/
├── catalog.toml          # every document: ID, source, language, access group, format, revisions
└── documents/<source>/   # Markdown masters, one file per revision (<id>.v1.md, <id>.v2.md)
eval/datasets/
├── build_muqran_qa.py    # source of the QA set (edit this file)
└── muqran_qa_v1.jsonl    # generated QA set (128 questions)
scripts/build_corpus.py   # renders a dated snapshot into ../muqran-knowledge-sources
```

## Building snapshots

```bash
uv run python -m scripts.build_corpus --as-of 2026-06-30 --out ../muqran-knowledge-sources
uv run python -m scripts.build_corpus --as-of 2026-12-09 --out ../muqran-knowledge-sources
```

The builder renders the revision that was published on or before `--as-of`, writing a Markdown, Word (DOCX), PDF or scanned-PDF file. The output is **byte-for-byte deterministic**: DOCX archives get fixed ZIP timestamps, and PDFs get fixed metadata with no random document ID. Without this, every rebuild would change the content hashes and register fake new versions.

`muqran-knowledge-sources` is its own git repository, and each snapshot is one commit, so the source history can be inspected with `git log`.

PDF rendering needs an Arabic-capable font (`tahoma.ttf`). The builder looks for it in `MUQRAN_FONT_DIR`, then in `/mnt/c/Windows/Fonts` (WSL). A different font version produces different PDF bytes for the same snapshot.

## Challenge catalogue

| Challenge | Where it appears | What it tests |
|---|---|---|
| Arabic, English and mixed documents | 14 Arabic, 17 English, 1 bilingual FAQ | Multilingual and cross-lingual retrieval |
| Real formats | 15 Markdown, 7 DOCX, 9 PDF, 1 scanned PDF | Parser robustness |
| Arabic PDFs | HR-PRC-001, LEG-POL-001, OPS-SOP-002 | Presentation forms, RTL ordering, bidi artefacts |
| Scanned PDF with no text layer | HR-FRM-001 | OCR gap: must fail permanently, not retry |
| Tables carrying the answer | Leave, travel, SLA, approval matrices | Table extraction and table-aware chunking |
| Superseded revisions | HR-POL-001, IT-POL-001, IT-KB-001, OPS-POL-001 (v1 then v2) | Version-aware retrieval |
| Stale secondary sources | Handbook (Jan) and FAQ (May) contradict Leave Policy v2 | Source authority, recency |
| Genuine conflict | Procurement Policy vs Delegation of Authority Matrix (SAR 50k–100k) | Surfacing conflicts, not guessing |
| Restricted documents | Salary bands, backup standard, runbook, BCP, approval matrix | Permission-aware retrieval, no leakage |
| Future-dated policy | Travel Policy v2 published 24 Nov, effective 1 Dec | `effective_from` vs publication date |
| Near-duplicate facts | Many "N days", "SAR N", approval rules | Precision of retrieval and reranking |
| Documents added later | IT-KB-004, OPS-POL-005 appear only in December | Incremental sync |

## Evaluation set

128 questions: 79 in English and 49 in Arabic. 16 of them should not be answered, either because they are out of scope or because the asking user lacks permission.

| Category | Count | Meaning |
|---|---:|---|
| direct | 59 | One fact from one document, same language |
| table | 20 | Answer lives in a table cell or row |
| cross_lingual | 12 | Question and document in different languages |
| restricted | 10 | Same or similar questions asked by users with and without access |
| unanswerable | 10 | Not in the corpus, or based on a false premise |
| version_update | 4 | Current answer differs from the superseded revision |
| stale_source | 3 | FAQ or handbook contradicts the authoritative policy |
| conflict | 3 | Two current documents disagree |
| multi_doc / multi_part | 4 | Answer needs several facts |
| history | 2 | Asks about a past state (needs version history) |
| ocr | 1 | Answer only exists in the scanned form |

Each record has these fields:

```json
{"id": "Q047", "category": "table", "language": "ar",
 "question": "كم يوماً إجازة سنوية يستحق موظف في الدرجة G3؟",
 "user_groups": ["all_employees"], "as_of": "2026-12-09", "answerable": true,
 "expected_answer": "25 يوم عمل (الإصدار 2.0 من سياسة الإجازات).",
 "evidence": [{"external_id": "HR-POL-001", "text": "G1 إلى G4 | 25 يوماً"}],
 "distractors": [{"external_id": "HR-HBK-001", "text": "...22 working days...", "reason": "stale handbook summary"}],
 "requires": [], "notes": ""}
```

**Relevance labels are evidence spans, not chunk IDs.** A retrieved chunk is relevant if it belongs to the evidence document and contains the span after whitespace normalisation. The labels therefore stay valid when the chunking strategy changes, so chunking strategies can be compared on the same dataset. A span that a chunker splits across two chunks counts as a miss. This is deliberate: it penalises chunkers that cut through table rows or sentences.

`tests/test_corpus.py` checks every evidence and distractor span against the source revision. It also renders and parses the whole snapshot and checks that every evidence span survives extraction, so it doubles as a regression test for ingestion quality.

## Known limitations

- Documents are shorter than many real policies, at about 370 words on average (11.8k words in total).
- A table cell taller than one page would be truncated by the PDF renderer. The corpus has none, and the extraction test would catch one.
- There are no images, charts, headers and footers, multi-column layouts or tracked changes.
- Expected answers are written by hand and have not been validated by subject-matter experts.
