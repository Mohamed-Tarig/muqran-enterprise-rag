# مراجعة 02 — الـ Corpus الواقعي، الـ Eval set، وفهم المستندات (Milestone 02)

> **الهدف:** إنك تقدر تشرح **ليه** بنينا corpus واقعي و eval set **قبل** ما نكتب سطر retrieval واحد، وتشرح المشاكل الحقيقية بتاعة استخراج النص من PDF عربي، وتدافع عن كل قرار.
>
> **طريقة الاستخدام:** زي مراجعة 01. اقرأ الأقسام من 1 لـ 4، حل تمارين قسم 6 براك، وبعدين خلّي الـ AI يسألك أسئلة قسم 5.
>
> | المستوى | المعنى |
> |---|---|
> | 1 | بتعرّف المفهوم |
> | 2 | بتشرح ليه استخدمناهو في مقرن |
> | 3 | بتعدّل أو تكتب الكود بتاعو براك |
> | 4 | بتدافع عن الـ trade-offs، بتعرف الـ failure modes، وبتقترح بدائل |
>
> **المطلوب:** مستوى 3 أو أكتر في 2.3 و 2.4 و 2.5، ومستوى 2 أو أكتر في الباقي.

---

## 1. الصورة الكبيرة

الـ corpus القديم كان 15 مستند صغير، في المتوسط 4 blocks للمستند. كان كافي عشان نختبر الـ pipeline، لكنه **ما بيكشف أي مشكلة retrieval**. كل سؤال كان بيلقى إجابتو في أول نتيجة، فأي chunking أو embedding كان حيطلع "ممتاز". دا اسمو **evaluation that can't fail**، وهو أخطر من عدم وجود evaluation، لأنو بيديك ثقة غلط.

```mermaid
flowchart LR
    M[Markdown masters<br/>corpus/documents<br/>v1, v2 per doc] --> B[build_corpus.py<br/>--as-of DATE]
    C[catalog.toml<br/>format, ACL, revisions] --> B
    B -->|md / docx / pdf / scanned| K[(muqran-knowledge-sources<br/>git repo, 1 commit per snapshot)]
    K -->|sync| I[Ingestion pipeline<br/>Milestone 01]
    I --> P[Parsed artifacts]
    Q[eval/datasets<br/>128 questions<br/>evidence spans] -.->|test: every span survives| P
```

### الـ pitch في دقيقتين

> "Before building retrieval, I built the thing that would tell me whether retrieval works. I designed a simulated enterprise corpus for a fictional company: 32 documents across three sources, Arabic and English, in Markdown, Word, PDF and one scanned PDF. I put the problems real companies have into it on purpose: superseded policy versions, an outdated handbook that contradicts the current policy, two current documents that genuinely conflict, restricted documents, and a policy published before it takes effect.
> The corpus is generated from Markdown masters by a deterministic builder, so the same date always produces the same bytes. That matters because my ingestion detects versions by content hash.
> On top of it I wrote a 128-question eval set. Relevance labels are **verbatim evidence spans**, not chunk IDs, so they survive changes to chunking. Questions also carry the asking user's groups, to test permission leaks, and distractors, to test that the system prefers the current, authoritative source.
> Running real PDFs through the parser exposed Arabic-specific extraction bugs: presentation-form glyphs, text in visual order, soft hyphens, and table cells. I fixed them, versioned the parser, and used a stale-checkpoint backfill to reprocess only the affected documents."

---

## 2. المفاهيم

### 2.1 ليه corpus مُصنّع (synthetic)؟ وليه "واقعي"؟

| الخيار | المشكلة |
|---|---|
| مستندات شركة حقيقية | مافي عندنا، وفيها بيانات شخصية وسرية |
| Dataset عام (مثلاً Wikipedia QA) | ما فيهو versions، ولا صلاحيات، ولا تناقضات، ولا PDF عربي |
| Synthetic **بسيط** | الـ evaluation ما بيفشل أبداً |
| **Synthetic مصمم بتحديات** ✅ | بنتحكم في الـ ground truth، وبنحط المشاكل المعروفة عن قصد |

**الفكرة المهمة:** كل تحدي في الـ corpus مربوط بـ category في الـ eval set. مثلاً الـ handbook القديم موجود عشان يختبر `stale_source`. ما في حاجة موجودة "للزينة". الجدول الكامل في [corpus/README.md](../../corpus/README.md).

**أمثلة حقيقية من الـ corpus:**
- **Version update:** سياسة الإجازات v1 بتقول 22 يوم للدرجات G1–G4، و v2 بتقول 25. لو الـ retrieval جاب v1، الإجابة غلط رغم إنها "من مستند رسمي".
- **Stale secondary source:** الـ handbook (يناير) والـ FAQ (مايو) لسه بيقولوا 22. في الشركات الحقيقية دا بيحصل **دايماً**: الناس بتحدّث السياسة وتنسى الـ FAQ.
- **Conflict حقيقي:** Procurement Policy بتقول Operations Director بيوافق لغاية 100,000 ريال، و Delegation of Authority Matrix بتقول CFO من 50,001. **الإجابة الصحيحة هي إنك تقول في تعارض**، ما إنك تختار واحد.
- **Future-effective:** Travel Policy v2 اتنشرت 24 نوفمبر لكنها سارية من 1 ديسمبر. لو سألت يوم 28 نوفمبر، الإجابة الصحيحة من v1.

### 2.2 الـ Builder الـ deterministic — [build_corpus.py](../../scripts/build_corpus.py)

- **المدخل:** Markdown master لكل revision، و [catalog.toml](../../corpus/catalog.toml) بيحدد الـ format، والـ access group، وتاريخ كل revision.
- **`--as-of`:** بيختار آخر revision اتنشرت قبل التاريخ دا. نفس الكود بيولّد snapshot يونيو و snapshot ديسمبر، فبنحاكي **الزمن**.

**ليه الـ determinism مهم هنا بالذات؟** الـ ingestion بتاعتنا بتكتشف الـ versions بـ SHA-256 للـ bytes. لو الـ builder حط timestamp جوه الـ DOCX (ملف zip) أو random ID جوه الـ PDF، كل build جديد حيطلع hash مختلف، فالـ sync حيسجل **versions وهمية** لمستندات ما اتغيرت. عشان كدا:
- DOCX: `_normalize_zip` بيعيد كتابة الـ zip بـ `FIXED_ZIP_TIME`.
- PDF: metadata ثابت (`FIXED_PDF_DATE`) و `no_new_id`.
- الكتابة **atomic**: بنعمل render لكل حاجة في الذاكرة أول، وبعدين كل ملف بـ temp file + `os.replace`. لو الـ render فشل في النص، الـ snapshot القديم ما بيتخرب.

**Caveat تقوله بصراحة:** الـ PDF bytes معتمدة على ملف الـ font (`tahoma.ttf`). لو font version مختلف، الـ hashes بتختلف. عشان كدا في `MUQRAN_FONT_DIR`.

**Snapshot كـ git commit:** `muqran-knowledge-sources` repo منفصل، وكل snapshot commit. دا بيخليك تشوف `git diff` بين يونيو وديسمبر، زي ما بتشوف تاريخ SharePoint.

### 2.3 تصميم الـ Eval set — [build_muqran_qa.py](../../eval/datasets/build_muqran_qa.py)

**القرار الأهم: الـ relevance label هو evidence span نصي، ما chunk ID.**

| Label بـ chunk ID | Label بـ evidence span ✅ |
|---|---|
| لو غيّرت الـ chunk size، كل الـ labels بتبوظ | بيفضل صالح مع أي chunking |
| ما بتقدر تقارن chunking strategies | بتقارنهم على نفس الـ dataset |
| سهل تحسبو | محتاج matching بعد whitespace normalization |

الـ chunk **relevant** لو هو من نفس المستند وبيحتوي على الـ span كامل. لو الـ chunker قطع الـ span بين chunkين، دا **miss**، وعن قصد: بنعاقب الـ chunker البيقطع صف جدول أو جملة في النص.

**باقي الحقول وليه موجودة:**
- `user_groups`: نفس السؤال بيتسأل من موظف عادي ومن مدير، عشان نختبر إن الـ system ما بيسرّب محتوى restricted. سؤال الموظف العادي عن salary bands **لازم** يطلع "ما عندك صلاحية / ما لقيت".
- `distractors`: نص **موجود فعلاً** لكنو غلط للسؤال دا (قديم، stale، restricted). بيخلينا نقيس "الـ system جاب الحاجة الغلط" ما بس "ما جاب الصاح".
- `answerable: false` (16 سؤال): out of scope، أو false premise (Q124: "كم يوماً إجازة الأبوة لموظفي مكتب دبي؟"، ومقرن ما عندها مكتب في دبي)، أو ما عندو صلاحية. الـ **abstention** جزء من الجودة.
- `requires`: `ocr` و `version_history`. دي أسئلة **عارفين** إن النظام الحالي ما بيقدر يجاوبها، وبنحطها عشان القياس يكون أمين.
- `as_of`: التاريخ البنسأل فيهو. بدونو أسئلة الـ version ما ليها معنى.

**الـ tests بتحمي الـ dataset** ([test_corpus.py](../../tests/test_corpus.py)):
1. كل evidence span موجود حرفياً في الـ revision الصحيحة.
2. الـ superseded distractor موجود في revision قديمة و**ما موجود** في الحالية. لو حد عدّل v2 وكتب فيها الرقم القديم، الـ test بيفشل.
3. الـ evidence مرئي لـ `user_groups` بتاعة السؤال.
4. **Extraction survival:** بيعمل build لـ snapshot ديسمبر، يعمل parse لكل ملف، ويتأكد إن كل span **نجا** من الاستخراج. دا حوّل الـ eval set لـ regression test للـ parser نفسو، ودا الكشف أغلب bugs القسم الجاي.

### 2.4 مشاكل الـ PDF العربي — [pdf.py](../../app/ingestion/parsers/pdf.py)

PDF ما فيهو "نص". فيهو **glyphs في مواقع**. استخراج النص هو إعادة بناء تخمينية. دي المشاكل الحقيقية الطلعت:

| المشكلة | الشكل | الحل |
|---|---|---|
| **Presentation forms** | "ﺍﻹﺟﺎﺯﺓ" بحروف U+FExx، فما بتطابق "الإجازة" العادية | Normalization 1.2: fold لكل حرف بـ NFKC (2.5) |
| **Visual order** | الكلمة مخزنة مقلوبة، يعني بترتيب العرض من الشمال لليمين | `_restore_logical_order` |
| **Soft hyphen** | U+00AD في آخر السطر بيقسم الكلمة | `_repair_soft_hyphens` و `_join_lines` |
| **Wrapped lines** | كل سطر block منفصل، فالجملة بتتقطع | `_join_lines` |
| **No headings** | PDF ما فيهو `<h1>` | `HEADING_SIZE_RATIO = 1.08` مقارنة بـ `_dominant_body_size` |
| **Tables** | `table.extract()` بيرجع الخلايا العربية بترتيب visual، والتنوين في مكان غلط | `find_tables` للحدود، و `_cell_text` (clipped `get_text`) للنص. **بدون** `sort=True` لأنو قلب ترتيب الكلمات |
| **Bidi suffix** | "10%" بقت "10 %"، فالـ evidence ما اتطابق | `DETACHED_NUMBER_SUFFIX` |
| **Duplicate table text** | نص الجدول بيطلع مرتين: كـ table وكـ text blocks | نتخطى الـ text block لو `_mostly_inside` جدول |

**كشف الـ visual order (الجزء الذكي):** الحروف العربية في presentation forms ليها **شكل حسب الموقع**: initial، medial، final، isolated. في الترتيب المنطقي الصحيح، الحرف الـ initial أو medial **لازم** يجي بعدو حرف medial أو final. فـ `_order_violations` بيعد كم زوج متجاور بيكسر القاعدة دي، في الاتجاهين. الاتجاه الأقل كسراً هو الصحيح. القرار بيتعمل **بالتصويت** على مستوى السطر (`_restore_logical_order`)، لأنو كلمات زي "و" أو "إلى" ما بتحسم حاجة. بعد القلب، الأرقام والإنجليزي (`LTR_RUN`) بنرجعهم لاتجاههم الأصلي.

**ليه per line ما per document؟** لأنو PDF واحد ممكن يكون فيهو أسطر logical وأسطر visual، حسب الـ generator وحسب الجداول.

### 2.5 Normalization: ليه ما full NFKC؟ — [normalization.py](../../app/ingestion/normalization.py)

NFKC بيحل الـ presentation forms، لكنو كمان **بيغيّر حاجات ما دايرنها**:
- "²" بقت "2"، و "ﬁ" بقت "fi"، و full-width characters بتتغير، و "½" بقت "1⁄2".
- دا بيغيّر معنى، وبيخلي الـ citation ما يطابق النص الأصلي.

فبنطبّق NFKC **بس** على الحروف في المدى U+FB50–FDFF و U+FE70–FEFE (`_fold_presentation_char`). ولو الحرف isolated diacritic (U+FE70–FE7F)، NFKC بيرجّع مسافة قبل الحركة، فبنشيلها.

**المبدأ:** normalization محافظ ومحدد بالضبط. أي تغيير في الـ normalization **يغيّر الـ version** (1.1 → 1.2)، لأنو بيغيّر الـ output، فالـ checkpoints القديمة بقت stale.

### 2.6 الـ Stale-checkpoint backfill — [backfill.py](../../app/ingestion/backfill.py)

**المشكلة:** صلحنا الـ parser. عندنا 35 version في حالة `parsed`، لكن parsed **بالكود القديم**. الـ backfill العادي (`--target parsed`) ما حيلمسهم لأنهم وصلوا المرحلة خلاص.

**الحل:** `enqueue_stale_parses` بيقارن لكل version parsed الـ tuple `(parser_name, parser_version, normalization_version)` المحفوظ في الـ checkpoint بالـ parser الحالي من الـ registry. لو مختلف، بيعمل enqueue.

- نفس `_enqueue` المشترك: `ON CONFLICT DO NOTHING` على الـ partial unique index، و `RETURNING` عشان نعرف كم اتضاف فعلاً.
- الـ predicate لازم يكون literal SQL (`text(...)`)، ما bound parameters. مع bound parameters، PostgreSQL ما بيقدر يثبت إن الـ predicate بيطابق الـ index في الـ generic plan، فبيطلع خطأ 42P10. دي لقاها Codex في مراجعة Day 07.
- **الـ versioning هو اللي خلّى دا ممكن.** لو ما كنا بنحفظ parser version في الـ checkpoint من Day 07، كان الحل الوحيد "reprocess everything".

**النتيجة الحقيقية:** 35 stale، 35 اتعملو، والتشغيل التاني لقى 0.

### 2.7 Timeline run: محاكاة الزمن الحقيقي

| الخطوة | النتيجة | الدرس |
|---|---|---|
| Sync يونيو | 29 parsed، 1 failed | الـ scanned PDF فشل **permanent** من أول محاولة، ما retry بلا فايدة |
| Sync ديسمبر | 2 created، 4 updated، 26 unchanged | الـ hashing والـ determinism شغالين صاح |
| Sync تاني | كله unchanged | idempotent |
| Stale backfill | 35، وبعدو 0 | الـ upgrade path شغال |

---

## 3. القرارات والـ trade-offs

| القرار | البديل | ليه اخترناهو | التكلفة |
|---|---|---|---|
| Synthetic corpus مصمم | Dataset عام | تحكم في الـ ground truth والتحديات | ممكن يكون "أسهل" من الواقع، والمستندات أقصر |
| Markdown masters + renderers | كتابة DOCX و PDF يدوي | Revisions و formats من مصدر واحد | الـ PDF المولّد أنظف من PDF ممسوح أو قديم حقيقي |
| Deterministic build | Build عادي | الـ hash-based versioning ما يكتشف تغييرات وهمية | معتمد على font version |
| Evidence spans | Chunk IDs | مستقل عن الـ chunking | Span مقسوم = miss (مقصود)، والـ matching محتاج normalization |
| Distractors و user_groups في الـ dataset | Relevance بس | بيقيس الأخطاء الخطيرة: قديم، مسرّب | تكلفة كتابة يدوية |
| Per-character presentation folding | Full NFKC | ما بيغيّر معنى رموز تانية | كود أكتر |
| Visual-order detection بـ joining rules | `sort=True` أو bidi library | شغال على مستوى الكلمة بدون اعتماد على الـ layout | بيعتمد على presentation forms، فما بيشتغل لو النص مخزن logical بدون forms (ودا أصلاً ما محتاج إصلاح) |
| Versioned parser + stale backfill | Reprocess all | بنعيد المعالجة للمتأثر بس | لازم تتذكر تعمل bump للـ version |
| Scanned PDF يفشل permanent | OCR | OCR scope كبير براهو | سؤال واحد في الـ eval معروف إنو حيفشل |

---

## 4. حاجات ما تدّعيها في الإنترفيو

- ما تقول "الـ eval set بتاعنا validated". الإجابات مكتوبة يدوياً وما راجعها subject-matter expert.
- ما تقول "بندعم OCR" أو "بندعم `effective_from`". الاتنين **معروفين ومكتوبين** كـ gaps.
- ما تقول "الـ PDF parser بتاعنا بيتعامل مع أي PDF". اتختبر على PDFs ولّدناها نحن بـ PyMuPDF. PDFs من Word أو scanners أو multi-column ما اتختبرت.
- ما تقول "128 سؤال كافي لـ statistical significance". فرق 2 أو 3 أسئلة بين نظامين **ما** معناهو حاجة. قول: "it catches regressions and big differences; for fine-grained comparisons I'd need more questions or confidence intervals".
- ما تخلط بين الـ eval set و الـ benchmark العام. دا **domain-specific**، ودي ميزتو.

---

## 5. أسئلة الإنترفيو

**Q1. Why build an evaluation set before building retrieval?**
> Without it every design choice is a guess, and demo questions tend to be easy. Building it first forces me to define what "correct" means: right document, right version, respecting permissions, abstaining when appropriate. It also stops me from tuning the dataset to fit the system after the fact.

**Q2. Why label relevance with evidence spans instead of chunk IDs?**
> Chunk IDs depend on the chunking strategy, so every chunking experiment would invalidate the labels. A verbatim span is a property of the document. A chunk is relevant if it comes from the right document and contains the span. A side benefit: a chunker that splits a table row across chunks gets penalized, which is exactly what I want to detect.

**Q3. How do you evaluate that the system doesn't leak restricted documents?**
> Each question carries the asking user's groups. Some questions are asked twice, by a user with access and one without. For the user without access, the expected outcome is abstention, and any retrieved chunk from the restricted document counts as a leak. The metric should be zero leaks, not a percentage. And permission filtering should happen in retrieval, before the LLM sees anything.

**Q4. A user asks about annual leave and the handbook says 22 days, the current policy says 25. How should the system handle it?**
> Retrieval may return both, since they are semantically identical. The system should prefer the authoritative, current source using metadata: document type, version status, effective date. Ideally it answers with 25 and cites the policy, maybe noting that the handbook is outdated. My eval set has these as distractors, so I can measure how often the stale source wins.

**Q5. And when two current documents genuinely conflict?**
> Then picking one is wrong. The correct behavior is to surface the conflict with both citations and suggest who owns the decision. I test that explicitly with the procurement policy vs the delegation-of-authority matrix. In a real company, this is also a signal to report back to the document owners.

**Q6. What makes Arabic PDF extraction hard?**
> PDFs store positioned glyphs, not text. For Arabic, generators often store contextual presentation forms instead of base letters, and sometimes store them in visual order, so the extracted word is reversed and doesn't match the user's query. On top of that: soft hyphens, wrapped lines, bidi artifacts like a percent sign detached from its number, and tables whose cells come out in the wrong order. Each of those silently breaks retrieval, because the text looks fine to a human but doesn't match.

**Q7. How did you detect reversed Arabic text?**
> Using the shape of the glyphs. In logical order, an initial or medial form must be followed by a medial or final form. I count joining-rule violations reading the word forward and backward. The direction with fewer violations is the logical one. Then I vote across words in the line, since short words are ambiguous, and reverse the line while keeping Latin and digit runs in their original direction.

**Q8. Why not apply full Unicode NFKC normalization?**
> It solves presentation forms but also rewrites other characters: superscripts, ligatures, fractions, full-width characters. That can change meaning and break exact-match citations. So I apply NFKC only within the Arabic presentation-form ranges. Normalization is versioned, because any change to it changes the output.

**Q9. You fixed a parser bug. How do you reprocess documents without reprocessing everything?**
> Every parse checkpoint records the parser name, parser version and normalization version. A stale backfill compares those with the current registry and enqueues only mismatches, using an insert with ON CONFLICT DO NOTHING on a partial unique index, so it never creates a second active job for a version. Running it twice is safe: the second run finds nothing.

**Q10. Why does your corpus builder need to be deterministic?**
> Ingestion detects new versions by hashing bytes. DOCX is a zip with timestamps, PDFs embed creation dates and random IDs. A non-deterministic build would create fake versions on every rebuild and trigger reprocessing and re-embedding for nothing. The same idea applies in production: if a connector exports documents, check whether the export is stable before you hash it.

**Q11. What's the weakest part of this evaluation setup?**
> The documents are synthetic and generated by the same tooling I parse with, so real-world PDFs will be messier. Answers are written by me, not validated by domain experts. And 128 questions is enough for regressions but not for small differences. Next steps would be adding real-world-style PDFs, inter-annotator review, and reporting confidence intervals.

**Q12. How would you handle a policy that's published but not yet effective?**
> Model `effective_from` and `effective_to` separately from publication or ingestion time. At query time, filter or rank by the query date. Store the future version but don't serve it as current until it takes effect. I haven't implemented this yet; the corpus contains that case precisely so I can't forget it.

---

## 6. تمارين عملية (براك، وبدون AI)

1. **Evidence span:** افتح [muqran_qa_v1.jsonl](../../eval/datasets/muqran_qa_v1.jsonl)، اختار سؤال `table` عربي، وشوف الـ evidence في الـ Markdown master. بعدين عدّل سطر في v2 وشغّل `uv run python -m pytest tests/test_corpus.py -q`. أي test فشل وليه؟ (ارجع التعديل.)
2. **Visual order يدوياً:** خُد كلمة "الإجازة"، واكتب الـ position (initial/medial/final/isolated) لكل حرف. اعكس الترتيب وعد الـ violations في الاتجاهين بنفس قاعدة `_order_violations`.
3. **NFKC:** في Python شغّل `unicodedata.normalize("NFKC", s)` على "ﺍﻹﺟﺎﺯﺓ" وعلى "x²" وعلى "ﬁle". اشرح ليه طبقنا الأولى بس.
4. **Determinism:** شغّل الـ builder مرتين على نفس `--as-of` في folders مختلفة، وقارن الـ hashes بـ `sha256sum`. بعدين علّق سطر `_normalize_zip` في `render_docx` (مؤقتاً) وكرر. شنو اتغير؟
5. **Stale backfill:** غيّر `NORMALIZATION_VERSION` لـ "1.3" مؤقتاً، وشغّل `uv run python -m scripts.enqueue_backfill --stale` على الـ dev DB. كم version حيطلع stale؟ ليه كلهم؟ (ارجع القيمة، وشغّل الـ worker أو امسح الـ jobs.)
6. **تصميم:** اكتب 3 أسئلة eval جديدة: واحد `conflict`، وواحد `restricted` لمستخدم ما عندو صلاحية، وواحد `unanswerable` بـ false premise. حدد الـ evidence والـ distractors لكل واحد.
7. **Metric design (للمستوى 4):** عرّف مقياس لـ "stale source win rate" باستخدام حقل `distractors`. شنو المقام وشنو البسط؟

---

## 7. ملاحظات من مراجعة Codex

Codex راجع الـ milestone ولقى 12 ملاحظة (3 high، 5 medium، 4 low)، اتصلح منها 10. الملاحظات دي بتوريك أنواع الـ bugs البتفوت عليك لو اختبرت الـ happy path بس:

| الملاحظة | الدرس |
|---|---|
| أي text block بيلمس جدول كان بيتمسح كلو، فـ caption قريب من الجدول ضاع | استخدم threshold (`_mostly_inside`)، ما أي تقاطع |
| الـ builder كان بيكتب الملفات واحد واحد، فـ renderer فشل في النص بيخلي snapshot مخلوط | render كله في الذاكرة، وبعدين atomic writes |
| قلب block عربي كامل بيبدّل ترتيب الأسطر، وكان بيقلب "١٢" لـ "٢١" | القلب per line، و `LTR_RUN` بيشمل الأرقام العربية-الهندية |
| الـ superseded distractor كان بينجح لو موجود في **أي** revision، حتى الحالية | لازم يكون موجود في القديمة **وغايب** من الحالية |
| Folding للفتحة المعزولة (U+FE76) بيدخل مسافة جوه الكلمة | شيل المسافة الـ NFKC بيضيفها لـ U+FE70–FE7F |
| عناوين H3 (11.5pt مقابل 10.5pt) ما اتعرفت | الـ ratio نزل لـ 1.08 |
| "Riyadh-based" على سطرين بقت "Riyadhbased" | الـ soft hyphen بيتشال، والـ hard hyphen بيتحفظ |
| "1 ." كان بيتصلح بعد كشف القوائم | `_repair_line` قبل `_split_list_items` |

**الاتنين الما اتصلحو (موثقين في [corpus/README.md](../../corpus/README.md)):**
1. خلية جدول أطول من صفحة بتتقطع في الـ PDF renderer. الـ corpus ما فيهو حالة زي دي، والـ extraction test حيكشفها.
2. Travel v2 مستقبلية السريان، فـ snapshot 25 نوفمبر ما فيهو v1. دا **تحدي** متعمد للـ system (`effective_from`)، ما bug في الـ corpus.

وملاحظتين اتوثقو كـ caveats: اعتماد الـ PDF hashes على الـ font، وإنو الـ evidence ممكن يتقسم بين chunkين متجاورين (قرار مقصود في 2.3).

---

## 8. شنو الجاي

**Milestone 03: RAG vertical slice.** الـ chunking (heading و table aware) ← multilingual embeddings ← Qdrant مع payload filters للصلاحيات ← retrieval evaluation على الـ 128 سؤال (Recall@k و MRR و leak count و stale-win rate) ← LLM مع citations و abstention.
