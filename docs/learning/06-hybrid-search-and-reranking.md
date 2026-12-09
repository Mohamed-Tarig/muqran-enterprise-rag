# مراجعة 06 — الـ Hybrid search والـ Routing والـ Reranking (Milestone 06)

> **الهدف:** إنك تقدر تشرح ليه الـ embeddings لوحدها ما كفاية في enterprise search، وكيف ضفنا BM25 جوه نفس الـ Qdrant collection من غير ما نكسر الـ ACL. والأهم: ليه **ما شغلناهو لكل الأسئلة**. بنينا ثلاث تحسينات معروفة (hybrid، وترجمة السؤال، و reranker) وقسناها end to end، وطلعت ما بتحسّن الإجابات. الحل النهائي **routing**: BM25 بس للأسئلة الفيها رقم مستند أو code.
>
> **طريقة الاستخدام:** زي المراجعات القبلها. اقرأ من 1 لـ 4، وحل التمارين في 6 براك، وبعدين خلّي الـ AI يسألك أسئلة 5.
>
> **المطلوب:** مستوى 3 أو أكتر في 2.1 و 2.4 و 2.5 و 2.7، ومستوى 2 أو أكتر في الباقي.

---

## 1. الصورة الكبيرة

```mermaid
flowchart LR
    Q[سؤال] --> R{فيهو identifier؟<br/>HR-POL-003 / E-403}
    R -->|لا| D[Dense بس<br/>زي M03]
    R -->|أيوه| H[Dense + BM25<br/>RRF في query واحد<br/>ACL في كل فرع]
    D & H --> G[PostgreSQL guard]
    G --> C[Context للـ LLM]
    X1[ترجمة السؤال]:::off -.-> H
    X2[Cross-encoder reranker]:::off -.-> G
    classDef off stroke-dasharray: 5 5,color:#888
```

المتقطّع: اتبنى واتقاس واتقفل.

### الـ pitch في دقيقتين

> "Dense retrieval already found the evidence in the top 5 for 98% of questions, so I asked where it still fails rather than how to raise an average. The clear gap was exact identifiers: when a query named a document ID, the right document came first only 35% of the time.
> I added BM25 as a sparse vector in the same Qdrant collection, with a bilingual tokenizer that handles Arabic diacritics, alef forms and attached prefixes, and fused it with dense search using Reciprocal Rank Fusion in one query, with the access filter inside every branch.
> Then I measured end to end, which changed the design. Hybrid search for every question lost five answers and gained none. Adding query translation gave the best recall but no better answers. A cross-encoder reranker demoted official policies below outdated FAQs. So the system routes: a query that names an identifier goes to hybrid, and everything else stays on dense. ID lookups went from 35% to 86%, with 20 documents better and none worse, and ordinary questions are exactly as before, at the same 1.5-second latency."

---

## 2. المفاهيم

### 2.1 ليه الـ embeddings بتفشل في exact match

الـ embedding بيمثّل **المعنى**. "OPS-POL-002" و "OPS-POL-003" عندهم نفس المعنى تقريباً (رقم مستند)، فالـ vectors قريبة جداً. نفس الشي مع "E-403" و "E-404". الـ BM25 بيعد **الكلمات**: لو "ops-pol-003" موجودة في الـ chunk بيلقاها، ولو نادرة وزنها كبير.

**القياس:** 93 query: كل مستند × 3 صيغ (الـ ID لوحدو، جملة إنجليزي، جملة عربي). الـ dense لقى المستند الصح أول نتيجة 35%، والـ auto 86%.

### 2.2 الـ BM25 بالتفصيل — [lexical.py](../../app/retrieval/lexical.py)

```
score(q, d) = Σ  IDF(t) × tf × (k1 + 1) / (tf + k1 × (1 − b + b × |d| / avgdl))
             t∈q
```

- **tf مع saturation** (k1 = 1.2): الكلمة المكررة 20 مرة ما بتاخد 20 ضعف.
- **IDF**: "ريال" في كل مستند → وزن صغير. "G5" نادرة → كبير.
- **b و avgdl**: الـ chunk الطويل بيتعاقب. الـ avgdl **اتقاس** (74.6 term، `eval.lexical_stats`). أول نسخة كانت 150 مخمّنة، و Codex وضّح إنها ممكن تعكس الترتيب.

**التقسيم:** الـ document vector فيهو جزء الـ tf، والـ Qdrant بيضرب في الـ IDF (`Modifier.IDF`)، والـ query فيهو 1 لكل كلمة.

**Indices:** hash ثابت (BLAKE2b، 32 bit)، **مش** `hash()` حق Python (بيتغيّر كل process). والـ test بيثبّت القيمة.

**`LEXICAL_VERSION`:** أي تغيير في الـ tokenizer أو الـ hash أو الثوابت بيغيّر الـ coordinates. عشان كدا الإصدار جزء من اسم الـ generation (`-bm25v2`)، والتغيير = re-index كامل. بدون كدا، الـ queries الجديدة بتدور في points مبنية بالـ tokenizer القديم، ومحدش بيلاحظ.

### 2.3 الـ Arabic normalization

| المشكلة | مثال | الحل |
|---|---|---|
| التشكيل والتطويل | الإِجَازَة | شيلهم |
| أشكال الألف، ى/ي، ة/ه | أ إ آ، إلى، إجازة | توحيد |
| أرقام هندية وفواصل | ٨٠٬٠٠٠، ١٫٢٥ | 80000، 1.25 |
| شرطات شبه الـ hyphen | OPS‑POL‑002 (non-breaking) | `-` |
| السوابق | والإجازات، بالإجازة، وإجازة | stem إضافي |
| اللواحق | الإجازات، الإجازة | stem إضافي |

**درس من Codex:** النسخة الأولى كانت **بتستبدل** الكلمة بالـ stem. "مدينة" (city) و "مدين" (debtor) بقوا نفس الـ term، و "وإجازة" ما كانت بتطابق "الإجازة". الحين بنحتفظ بالـ **surface form** ونضيف الـ stems كـ terms إضافية. يعني الـ stemming ممكن **يضيف** matches، لكن ما بيمسح فرق.

### 2.4 الـ RRF والـ ACL في كل فرع — [vector_index.py](../../app/indexing/vector_index.py)

**RRF:** `score = Σ 1 / (k + rank)`. بيستخدم الترتيب بس، فما محتاج يقارن cosine مع BM25 (مقاييس مختلفة).

**الأمان:** query واحد في Qdrant فيهو `prefetch` لكل بحث، و **كل prefetch عندو الـ ACL filter**، والـ fusion نفسو، وبعدين الـ PostgreSQL guard. لو الـ filter على الـ fusion بس، الـ prefetch ممكن يجيب top-30 كلها مقيدة، وترجع نتائج أقل أو فاضية.

**Side channel متبقي (Codex):** الـ Qdrant بيحسب الـ IDF على الـ collection **كلها قبل الفلترة**. يعني مستند HR مقيد بيأثر شوية على أوزان الكلمات، وبالتالي على **ترتيب** النتائج العامة. ما بيطلّع محتوى، بس هو تأثير. اتوثق كـ residual risk (T12). الحل الكامل: statistics لكل access tier، أو أوزان ثابتة من الـ corpus العام.

### 2.5 القياس غيّر التصميم: ليه routing

بنينا وقسنا كل الخيارات على نفس الـ collection، وغيّرنا متغير واحد كل مرة:

| | hit@1 | recall@5 | ID lookups | Judge (end to end) | p50 |
|---|---|---|---|---|---|
| Dense | 0.864 | 0.974 | 35% | 0.827 | 1.7 s |
| Hybrid لكل سؤال | 0.791 | 0.961 | 85% | — | — |
| Hybrid + ترجمة لكل سؤال | 0.836 | **0.988** | — | 0.782 (خسر 5، كسب 0) | — |
| **Auto (routing)** | 0.864 | 0.974 | **86%** | 0.818 (سؤال واحد = noise) | **1.5 s** |

**ليه الـ hybrid لكل سؤال أسوأ؟** في الأسئلة الـ cross-lingual (سؤال إنجليزي، مستند عربي)، الـ BM25 ما عندو كلمات مشتركة، فبيجيب مستندات إنجليزية غلط، والـ RRF بيديها نفس الوزن. الـ cross-lingual hit@1 وقع من 11/12 لـ 2/12.

**ليه الترجمة ما كفاية؟** رجّعت الـ cross-lingual وأدّت أحسن recall@5 (0.988). لكن الإجابات **ما اتحسّنت**: الـ passages الإضافية من مستندات تانية شتّتت الموديل 8B، فبقت الإجابات "partially correct" (نسي شرط)، ومرة قرأ صف غلط في جدول. **recall أحسن ≠ إجابات أحسن.**

**الـ routing:** الـ BM25 فايدتو المثبتة في الـ identifiers. فبنشغّلو هناك بس: token فيهو `-` ورقم (HR-POL-003 و E-403). الأسئلة العادية ما اتغيّرت (0 أسئلة مختلفة في الـ retrieval)، والـ ID lookups 35% → 86%.

### 2.6 الـ Reranker: اتقاس واتقفل — [rerank.py](../../app/retrieval/rerank.py)

- **Bi-encoder** (embedding): كل نص لوحدو، وبعدين بنقارن الـ vectors. سريع.
- **Cross-encoder** (reranker): بيقرا السؤال والـ chunk **مع بعض**. أدق، بس بيشتغل على كل pair، فبنستخدمو على top-20 بس.

`bge-reranker-v2-m3` (multilingual و Apache-2.0. الـ Jina v2 رفضناه لأنو license غير تجاري)، على **نفس** الـ candidate pool:

- الـ hit@1 ما اتغيّر، و +150 ms.
- الـ FAQ القديم فوق الدليل: 0.10 → **0.20**.
- Q107 (تعارض بين مستندين رسميين): مصفوفة الصلاحيات من rank 1 لـ **9**. يعني اتنين المستندات طلعوا من الـ context.

**ليه؟** الـ reranker بيكافئ النص "الأشبه بالسؤال". الـ FAQ مكتوب سؤال وجواب، فهو أشبه بالسؤال من السياسة. وما بيعرف authority ولا currency.

### 2.7 ثلاث bugs ما كانت حتظهر من غير قياس end to end

1. **Latency 8.5 ثانية:** عملت client منفصل للترجمة بـ `num_ctx=1024`، والإجابة بـ 4096. الـ Ollama بيعمل **reload للموديل** كل ما الـ `num_ctx` يتغيّر، يعني مرتين في كل سؤال. الـ retrieval eval لوحدو ما كشفها (ما في إجابات بين الترجمات). الحل: نفس الـ `num_ctx`.
2. **False premise:** لما الـ recall اتحسّن، الموديل جاوب سؤال عن "مكتب دبي" (الشركة ما عندها مكتب في دبي) بقاعدة إجازة الأبوة العامة. كان بيمتنع **بالصدفة** لأنو الـ chunk ما كان بيجي. الحين قاعدة 10: جاوب بس لو passage بيذكر المكان أو بيقول "كل المكاتب".
3. **Readiness كذّاب:** `/ready` كان بيشيك إنو Qdrant شغّال بس. بعد تغيير الـ generation، الـ collection الجديدة ممكن تكون ناقصة أو مش موجودة، والـ API بيقول ready. الحين بيشيك الـ schema وإنو كل version الـ PostgreSQL بيقدّمها موجودة في الـ index.

---

## 3. القرارات والـ trade-offs

| القرار | البديل | ليه |
|---|---|---|
| Routing (auto) | Hybrid لكل سؤال | اتقاس: الـ hybrid لكل سؤال خسر 5 إجابات وما كسب حاجة |
| الترجمة مقفولة | مفتوحة | أحسن recall، بس ما في تحسين في الإجابات، و +350 ms |
| الـ reranker مقفول | مفتوح | بيدفن المصادر الرسمية والمتعارضة |
| BM25 كـ sparse vector في نفس الـ collection | Postgres FTS أو Elasticsearch | filter واحد و consistency model واحد، و fusion في query واحد |
| Tokenizer خاص بالعربي | الـ BM25 الجاهز في Qdrant | الجاهز ما بيعمل normalization للعربي |
| `LEXICAL_VERSION` في اسم الـ generation | flag "bm25" بس | تغيير في الـ tokenizer ما بيختلط بـ points قديمة |
| الـ surface form + stems | stems بس | الـ stemming يضيف matches بس، ما يمسح فروق |
| ما في translation cache مشترك في الـ API | cache | الـ cache المشترك بيكشف بالـ timing إنو زول تاني سأل نفس السؤال |
| Known-item eval، والـ significance بالمستندات | الاعتماد على الـ QA set | الـ QA set ما فيهو ID lookups. والـ 3 صيغ لنفس المستند ما مستقلة |

---

## 4. حاجات ما تدّعيها في الإنترفيو

- إنو الـ hybrid "حسّن الـ retrieval" بشكل عام. حسّن **الـ ID lookups** (p = 2e-6 على مستوى المستندات). الأسئلة العادية ما اتغيّرت.
- إنو الـ hybrid حسّن الإجابات. الـ auto طابق الـ dense (فرق سؤال واحد = noise).
- إنو الـ reranker "ما بينفع". في **الـ setup دا** (corpus صغير، وما في authority features) أضر حالات مهمة. ممكن يفيد مع authority و recency.
- إنو الـ hybrid آمن 100%. الـ IDF بيتحسب على مستندات مقيدة (residual، T12).
- إنو الـ cross-lingual اتحل. الـ dense بيجيب 11/12 في rank 1، و 12/12 في top 5. الترجمة جاهزة بس مقفولة.
- إنو الـ Arabic stemming دقيق. خفيف وبقواعد، وما اتقاس لوحدو.

---

## 5. أسئلة الإنترفيو

**Q1. When do you need hybrid search instead of pure vector search?**
> When users search for things embeddings don't represent well: exact identifiers, codes and rare names. I measured it: with dense retrieval, a query naming a document ID found that document first 35% of the time, against 86% with BM25 added, and 20 documents improved with none worse. For ordinary natural-language questions on my corpus, BM25 didn't help, and end to end it hurt. So the answer isn't "always hybrid". It's "hybrid for the query types where lexical matching matters", and you find those by measuring query types separately.

**Q2. You built hybrid search and then didn't use it for most queries. Isn't that wasted work?**
> It's the result of measuring the whole system rather than one stage. Hybrid for every question had similar retrieval metrics. End to end, with the same prompt, it lost five answers and gained none, because the extra passages distracted the 8B generator. Hybrid with query translation had the best recall of anything I tried, and answers still didn't improve. Routing keeps the measured benefit, ID lookups from 35% to 86%, and leaves ordinary questions exactly as they were, at the same latency. The other modes are one setting away if a stronger generator or a larger evaluation changes the picture.

**Q3. How did you implement BM25 with your vector database?**
> As a sparse vector in the same Qdrant collection. Documents store the BM25 term-frequency part with saturation and length normalization, using an average length I measured, and Qdrant applies IDF. Term IDs come from a stable hash, and the tokenizer version is part of the index generation name, so a tokenizer change forces a rebuild instead of silently mixing coordinates. Dense and sparse searches are prefetch branches of one query fused with RRF, and every branch carries the access filter.

**Q4. What's special about Arabic for lexical search?**
> The same word has many surface forms. There are optional diacritics, several alef forms, and ta marbuta written as ha. Numbers come in Arabic-Indic digits with Arabic separators, and conjunctions and the article attach to the word. I normalize characters, digits and separators. For stemming, a reviewer caught a real bug: replacing words with stems merged "city" and "debtor" and missed "and-leave". Now each word keeps its surface form and adds conservative stems as extra terms, so stemming can add matches but never erase a distinction.

**Q5. Did you use a reranker?**
> I implemented a multilingual cross-encoder and compared it on the same candidate pool. Top-1 didn't move and latency went up 150 milliseconds. It also demoted exactly the sources that matter: outdated FAQs outranked the evidence twice as often, and for a question where two official documents conflict, both fell out of the context. A cross-encoder scores similarity to the question, and an FAQ written as Q&A looks more like a question than a policy does. It has no notion of authority or currency. It ships off, and the next step would be authority and recency as ranking features.

**Q6. Retrieval recall improved but answers didn't. What does that tell you?**
> That retrieval metrics are a proxy. Recall@5 rewards having the evidence somewhere in the context. It doesn't penalize the distractors you bring with it. A small generator is sensitive to those, and my remaining errors are generation errors: reading the wrong row of an Arabic table, or dropping a condition. Better recall also exposed a false-premise failure, a question about an office the company doesn't have. The model used to abstain only by luck. Always rerun the end-to-end evaluation after a retrieval change.

**Q7. How do you know a one-question difference is noise?**
> In the final run, routing lost one question against dense, and that question has no identifier. Its retrieval is byte-for-byte the same as dense, so the difference can only come from the generator and judge varying between runs. That gives me an empirical noise floor of about one question on this set. With 110 questions, I treat anything within a few questions as unproven and use paired tests: here, p = 1.0.

**Q8. How do you roll out an index schema change safely?**
> As a new index generation: the collection name includes the chunker, embedding model and lexical encoder version. The worker backfills it from stored parsed documents while the old collection serves, and the old one stays for rollback. I also made readiness meaningful. The API reports not ready until the collection exists with the expected vectors and contains every version the database serves. Before, it only checked that Qdrant was reachable, so a half-built index would have taken traffic. The remaining gap is dual-writes during the transition.

**Q9. Can retrieval leak restricted data even with filters?**
> Content can't, because the filter is in every search branch and results are rechecked against the database. Influence can. Qdrant computes BM25's IDF over the whole collection before filtering, so restricted documents slightly change term weights and therefore the order of public results. It's a weak side channel, but it's real, so it's documented. I also removed a shared translation cache from the API, because a cache hit is faster, and that timing would reveal that someone else recently asked the same question.

**Q10. What would you do next for retrieval?**
> Put authority and currency into ranking. An outdated FAQ still outranks the policy on one question, and nothing in this milestone fixed that. Then structured extraction for approval matrices and grade tables, because the remaining errors are numeric ranges in tables, and a deterministic lookup beats an 8B model reading a table row. And a larger query set written by people other than the document author, so small differences become measurable.

---

## 6. تمارين عملية (براك، وبدون AI)

1. **Normalization:** شغّل `tokenize()` على "فَٱلإِجَازَاتُ"، و "لِلْموظفين"، و "G5–G6"، و "وزارة". لقيت حالة الـ stem الإضافي بيضيف فيها term غلط (زي "وزارة" → "زار")؟ ليه دا مقبول هنا؟
2. **BM25 يدوي:** chunk فيهو 40 term وكلمة مكررة مرتين، و chunk تاني فيهو 120 term والكلمة مكررة 3 مرات. احسب الـ tf part للاتنين بـ avgdl = 75 وبعدين بـ 150. اتعكس الترتيب؟
3. **ACL في الـ fusion:** شيل الـ filter من الـ prefetch وخليهو على الـ fusion بس. شغّل `test_hybrid_search_never_returns_restricted_chunks`. فشل؟ لو لا، ليه؟ وشنو المشكلة التانية (فكّر في عدد النتائج)؟
4. **Routing:** `has_identifier` بيعتبر "G5" مش identifier. صمّم تجربة تقرر هل لازم يكون identifier. شنو الـ queries؟ وشنو الـ metric؟
5. **Reranker مع authority:** اضرب الـ score في معامل (official 1.0، guidance 0.8، summary 0.5). شغّل `--rerank`. اتصلحت Q102 و Q107؟ وأنهي أسئلة خربت؟
6. **num_ctx:** شغّل سؤالين ورا بعض بـ `num_ctx` مختلف عن طريق Ollama API، وقيس الزمن. وبعدين نفس الـ `num_ctx`. كم الفرق؟ وكيف تكتب test أو metric يمسك الـ regression دا؟
7. **تصميم (مستوى 4):** الـ corpus كبر لـ 500,000 chunk في 6 لغات. هل الترجمة لكل لغة معقولة؟ صمّم بديل (multilingual sparse زي SPLADE، أو language ID للـ corpus). شنو بتقيس عشان تقرر؟

---

## 7. ملاحظات من مراجعة Codex

Codex لقى 13 ملاحظة (1 high و 10 medium و 2 low). اتصلح منها 10 في الكود، و 3 اتوثقت. **وكمان: القياس البعد الإصلاحات غيّر قرار الـ milestone نفسو** (من hybrid + ترجمة لـ routing).

| # | الملاحظة | الحل | الدرس |
|---|---|---|---|
| H1 | بعد الـ upgrade، `/ready` أخضر والـ collection الجديدة ناقصة أو مش موجودة | الـ readiness بيشيك الـ schema والـ coverage (كل active version موجودة) | الـ connectivity مش readiness |
| M2 | الـ IDF بيتحسب على مستندات مقيدة قبل الفلترة | **اتوثق** (T12)، مع الحل المقترح | side channel بالـ ranking، مش بالمحتوى |
| M3 | الـ translation cache المشترك بيكشف بالـ timing إنو زول سأل نفس السؤال | ما في cache في الـ API | الـ cache مورد مشترك بين users |
| M4 | الترجمة ورثت timeout 120 ثانية، فممكن تحجز الـ GPU slots | client منفصل بـ 5 ثواني و 96 token | كل dependency محتاجة budget خاص بيها |
| M5 | الـ cache eviction ما thread-safe | lock، وفي الـ eval بس | — |
| M6 | الـ non-breaking hyphen بيكسر الـ ID، و "1.25" بقى رقمين، و "80,000SAR" ضاع | normalization للشرطات والكسور العشرية والفواصل | — |
| M7 | الـ stemmer بيدمج "مدينة" و "مدين"، وبيفوّت "وإجازة" | surface form + stems إضافية، وحرف العطف | الـ normalization لازم تضيف، ما تمسح |
| M8 | تغيير الـ tokenizer ما بيغيّر اسم الـ generation، فالـ points القديمة بتختلط | `LEXICAL_VERSION` في الاسم | أي حاجة بتغيّر الـ coordinates جزء من الـ identity |
| L9 | avgdl = 150 مخمّن ممكن يعكس الترتيب | اتقاس (74.6) واتثبّت، و script للقياس | — |
| M10 | قاعدة 10 بتشيك "اتذكر؟" مش "بينطبق؟" | لازم يتذكر **أو** يكون "كل المكاتب" | — |
| M11 | الـ p < 1e-13 بيعامل 3 صيغ لنفس المستند كأنها مستقلة، و HR-FRM-001 (scanned) محسوب miss | significance بالمستندات (p = 2e-6)، والـ coverage منفصل | الـ p-value الصح أضعف، بس صحيح |
| M12 | الـ ablations بتغيّر أكتر من متغير (pool مختلف مع الـ reranker، و exp collection، وإعدادات ترجمة مختلفة، والـ prompt والـ retrieval اتغيّروا مع بعض) | نفس الـ pool، وكل الـ runs على الـ serving collection، ونفس الـ client، و factorial (dense ضد hybrid بنفس الـ prompt) | **الـ factorial هو اللي كشف إنو الـ hybrid بيضر الإجابات** |
| L13 | أرقام في الـ ADR ما بتطابق ملفات النتائج | الـ ADR اتكتب من جديد من ملفات محددة، وكل رقم اتراجع | — |

**الدرس الأكبر:** النسخة الأولى من الـ ADR كانت بتقول "hybrid + ترجمة في الإنتاج". ملاحظة M12 خلّتني أعمل مقارنة نظيفة (متغير واحد)، فطلع إنو الـ hybrid بيضر الإجابات، والـ latency كانت 8.5 ثانية بسبب bug الـ `num_ctx`. لو ما كان في review، كان حيطلع للإنتاج تصميم أبطأ بخمس مرات وأسوأ شوية.

---

## 8. شنو الجاي

**Milestone 07: الأداء والـ deployment.** قياس الـ latency تحت ضغط (concurrent users على GPU واحد)، والـ caching الآمن، و Docker Compose للنظام كلو، والـ mapping لـ Azure (Container Apps، AI Search، Azure OpenAI، Entra ID، Key Vault)، والتكلفة.
