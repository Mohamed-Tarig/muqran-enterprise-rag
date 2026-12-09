# مراجعة 03 — الـ Chunking والـ Embeddings والـ Retrieval (Milestone 03)

> **الهدف:** إنك تقدر تشرح الـ query path من الـ chunk لغاية الـ vector search، وتدافع عن كل رقم في جدول التجارب: ليه اخترنا الموديل دا، وليه ما بنثق في فرق 2%، وكيف ضمنّا إنو موظف عادي ما يشوف مستند سري.
>
> **طريقة الاستخدام:** زي المراجعات القبلها. اقرأ من 1 لـ 4، وحل التمارين في 6 براك، وبعدين خلّي الـ AI يسألك أسئلة 5.
>
> **المطلوب:** مستوى 3 أو أكتر في 2.1 و 2.4 و 2.5 و 2.6، ومستوى 2 أو أكتر في الباقي.

---

## 1. الصورة الكبيرة

```mermaid
flowchart LR
    P[Parsed artifact] --> C[Chunker<br/>structure-aware]
    C --> PG[(document_chunks<br/>PostgreSQL = الحقيقة)]
    C --> E[Embedder<br/>qwen3-embedding 0.6B via Ollama]
    E --> Q[(Qdrant<br/>collection لكل generation)]
    PG -. active version + ACL .-> Q
    U[سؤال + groups المستخدم] --> R[Retriever]
    R -->|filter داخل البحث| Q
    R --> EV[Eval: 128 سؤال<br/>hit@k, MRR, leaks, McNemar]
```

### الـ pitch في دقيقتين

> "I built the retrieval half of the RAG pipeline as a pipeline stage, not a script. The worker chunks parsed documents with a structure-aware chunker, embeds them through a separately served embedding model, and writes them to Qdrant. Each combination of chunker and embedding model is an **index generation** with its own collection, so I never mix vector spaces, and switching models is a backfill, not a migration.
> PostgreSQL stays the source of truth: chunk text, the ACL, and which version of each document is **active**, taking the effective date into account. Qdrant holds a derived copy of the ACL and activation flag, used as a **filter inside the vector search**, so unauthorized or superseded chunks never enter the top-k.
> Then I measured. On 110 scored questions, the production setup reaches **98% recall at 5**, MRR 0.91, zero permission leaks, and about 15 ms p50 latency. I compared chunkers and three multilingual embedding models with a **paired significance test**. That taught me that several differences that looked meaningful were noise. The remaining failures point at the next steps: stale FAQs outranking policies, and exact identifiers like error codes. Those need hybrid search and reranking."

---

## 2. المفاهيم

### 2.1 الـ Chunking: ليه structure-aware؟ — [structure.py](../../app/chunking/structure.py)

الـ chunk هو **وحدة الـ retrieval** و**وحدة الـ context** الحتمشي للـ LLM. عشان كدا بيأثر في حاجتين: هل الإجابة حتتلقى، وكم token حتدفع.

| Chunker | كيف بيقسم | المشكلة |
|---|---|---|
| Fixed / recursive | بالحجم بس (فقرات، بعدين أسطر، بعدين جمل) | ممكن يقطع جدول في النص، و chunk واحد ممكن يجمع آخر قسم مع أول قسم بعدو |
| **Structure-aware** ✅ | بالأقسام (heading path)، وبعدين بالحجم | كود أكتر، ومعتمد على جودة الـ parser |

**القواعد الأربعة (لازم تحفظها):**
1. **الجدول المقطوع بين صفحتين بيتلصق تاني.** دي اكتشفناها في الداتا الحقيقية: جدول الـ per diem في PDF اتقسم لـ table block تاني ما عندو header، فسطر "GCC countries | SAR 650" كان حيبقى chunk براهو وما معروف هو جدول شنو.
2. **الـ chunk ما بيخلط أقسام**، إلا لو قسم صغير (أقل من 200 حرف) اتضم لأخوه تحت نفس الأب.
3. **الجدول الكبير بيتقسم بالصفوف، والـ header بيتكرر** في كل جزء.
4. **الفقرة الطويلة بتتقسم عند نهاية الجملة.** الـ test كشف bug هنا: الـ splitter كان بيرمي النقطة في حدود الـ chunk، لأنو بيعمل `split(". ")`. الحل إنو الـ separator يفضل لاصق في القطعة.

**الـ contextual header:** بنضيف "عنوان المستند + مسار القسم" للنص الـ **بيتعمل ليهو embedding** بس. النص المخزن ما بيتغير، عشان الـ citation يطابق المستند.

### 2.2 الـ Embeddings: اختيار الموديل — [app/embeddings/](../../app/embeddings/)

- **ليه Ollama؟** الموديل شغال في process منفصل، زي ما في production بتستخدم TEI أو Azure OpenAI embeddings. الـ app ما محتاجة PyTorch (حجم 2GB+)، وتبديل الموديل بقى config.
- **Asymmetric prompts:** موديلات زي qwen3-embedding و embeddinggemma اتدربت إنو السؤال يجي بـ instruction معين ("Instruct: ... Query: ...") والمستند بدونو. لو نسيت الحتة دي، الجودة بتنزل **بدون أي error**. عشان كدا في `ModelProfile` لكل موديل.
- **الموديلات الاتقارنت:** bge-m3 (568M)، embeddinggemma (300M)، qwen3-embedding (0.6B). التلاتة multilingual.

### 2.3 الـ Index generation — [generation.py](../../app/indexing/generation.py) و [ADR-008](../adr/008-index-generations-and-activation.md)

**المشكلة:** vectors من موديلين مختلفين **ما بتتقارن**. لو غيّرت الموديل وعملت reindex لنص المستندات بس، الـ collection حيبقى فيها vector spaces مخلوطة، والبحث حيبقى عشوائي في نص الداتا.

**الحل:** الـ generation = chunker + version + parameters + model + header flag، وكل generation ليها collection براها:
`muqran__structure-1.0-1000-200-150__qwen3-embedding-0.6b`

- `document_versions.index_generation` بيقول كل version اتعمل ليها index بأنهو generation.
- `--stale-index` بيعمل enqueue للـ versions الـ generation بتاعتها مختلفة. **دا نفس pattern الـ stale parse من milestone 02.** الفكرة العامة: أي output مشتق لازم تحفظ معاهو **هوية الكود الولّدو**.
- **Bug لقيناهو:** الاسم الأول ما كان فيهو الـ chunk size. تجربتين بأحجام مختلفة كانو حيكتبو في **نفس الـ collection**. أي parameter بيغيّر الـ output لازم يكون جزء من الهوية.
- **Deterministic chunk IDs:** `uuid5(version, chunker, version, index)`. لو الـ job اتعاد، الـ points بتتكتب فوق بعض، ما بتتكرر. ونفس الـ ID هو الـ key في Postgres وفي Qdrant.

### 2.4 الـ Activation: ياتو version بيتعرض؟ — [activation.py](../../app/indexing/activation.py)

**القاعدة:** الـ active version هو أحدث version اتعمل ليهو index و `effective_from` بتاعو فات أو فاضي.

- سياسة السفر v2 اتنشرت 24 نوفمبر وسارية من 1 ديسمبر. لو سألت يوم 28 نوفمبر، v1 هي الـ active. **التحدي دا حطيناهو في الـ corpus في milestone 02، وهسي اتحل.**
- `reconcile_index` بيشتغل دوري (cron)، وبيفعّل الـ versions الجا تاريخها.

**ترتيب العمليات (أهم حتة في الـ milestone، احفظها):**

```text
1. upsert points بـ is_active=false     ← بره أي transaction
2. commit في Postgres: chunks + indexed + active_version + complete job   ← fenced
3. بعد الـ commit: sync الـ is_active والـ ACL في Qdrant
```

| لو فشل في... | النتيجة | ليه آمن |
|---|---|---|
| قبل 2 | points مخفية، والـ job بيتعاد | ما في حاجة ظاهرة |
| 3 | الـ version الجديد مخفي، والقديم لسه بيتعرض | **stale لكن ما over-permissive**. الـ reconcile بيصلحو |

**المبدأ:** لو عندك store اتنين بدون distributed transaction، رتّب الكتابات عشان أي فشل في النص يكون **fail closed**، وخلي في **reconcile** يصلح الـ drift. البديل الأقوى هو **outbox pattern**، وهو مذكور في الـ ADR كبديل.

**حالة خاصة:** لو بتعمل reindex للـ version الـ active نفسو (مثلاً parser جديد)، الـ points بتتكتب بـ `is_active=true` من الأول. لو ما عملنا كدا، الـ version الـ active كان حيختفي لحظة لغاية الـ sync.

### 2.5 الصلاحيات داخل البحث — [vector_index.py](../../app/indexing/vector_index.py)

```text
filter: access_groups ∈ groups المستخدم  AND  is_active = true
```

| الطريقة | المشكلة |
|---|---|
| Post-filter (ابحث، وبعدين شيل الممنوع) | بترجع أقل من k نتيجة، و**ترتيب** النتائج اتأثر بالـ chunks السرية |
| تقول للـ LLM "ما تستخدم السري" | الـ LLM **ما** authorization layer |
| **Pre-filter داخل الـ vector query** ✅ | الـ top-k بيتحسب على المسموح بس |

**الطبقة التانية: [PostgresAccessGuard](../../app/retrieval/guard.py).** الـ ACL في Qdrant **نسخة**، والنسخة ممكن تتأخر. مثلاً: سحبنا صلاحية مستند من `all_employees` في Postgres، والـ sync لسه ما وصل Qdrant. عشان كدا كل نتيجة بتتراجع في Postgres قبل ما ترجع: المستند موجود؟ ما ممسوح؟ المستخدم عندو صلاحية **هسي**؟ الـ chunk من الـ active version؟

- **سحب الصلاحية فوري** (الـ guard بيرفض). **منح صلاحية جديدة** بيستنى الـ sync، لأنو Qdrant لسه بيفلتر بالقديم. الاتجاهين **fail closed**.
- بنجيب 2×k من Qdrant عشان لو الـ guard شال حاجات، النتائج ما تنقص.
- دي "recheck evidence before generation" الكانت مكتوبة في ADR-004 من Day 02، واتنفذت هسي.

- **Fail closed:** مستخدم بدون groups ما بيرجع ليهو شي. ومستند ACL بتاعو فاضي (زي الـ rows القديمة قبل الـ migration) ما بيشوفو زول لغاية الـ sync.
- **الـ eval بيقيس الـ leaks من الـ catalog، ما من الـ index payload.** لو الـ ACL في Qdrant غلط، الـ test حيكشفو. لو قسنا من الـ payload، كنا حنصدّق الغلط.

### 2.6 قياس الـ Retrieval صاح — [metrics.py](../../eval/retrieval/metrics.py) و [compare_retrieval.py](../../eval/compare_retrieval.py)

| المقياس | بيجاوب على |
|---|---|
| hit@k | هل أي دليل جا في أول k؟ |
| recall@k | كم نسبة الأدلة الجات؟ مهم للسؤال المحتاج حقيقتين |
| MRR@10 | الدليل جا في الترتيب كم؟ (1/rank) |
| leaks | كم chunk ممنوع رجع؟ لازم 0 |
| distractor_outranks_evidence | المصدر القديم أو الـ FAQ الغلط جا فوق السياسة؟ |
| context_chars@5 | كم نص حيتبعت للـ LLM؟ (تكلفة) |

**الدرس الأهم: الإحصاء.** كل سؤال تجربة **مزدوجة** (نفس السؤال، نظامين)، فبنستخدم **McNemar exact test**. الأسئلة البينفع فيها الاتنين أو بيفشلو الاتنين **ما بتقول شي**. البتفرق هي الأسئلة الواحد نجح فيها والتاني فشل.

- qwen3 مقابل bge-m3: qwen3 فاز في 13 سؤال، و bge-m3 في 4، و p = 0.049.
- **لكن Codex لقى مشكلة أعمق:** في أسئلة **ما مستقلة**. نفس الحقيقة متسألة بالعربي والإنجليزي، أو بـ 3 صيغ (زي Q105–Q107). تحسين واحد في الـ ranking بيتحسب 3 انتصارات. الحل إننا نجمع الأسئلة الليها **نفس الـ evidence** في "family" واحدة، ونعمل الاختبار على الـ families. بقت 4 مقابل 12، و **p = 0.077**.
- وكمان عملنا 7 مقارنات. مع Bonferroni، الحد بقى 0.05 ÷ 7 ≈ 0.007. القول الأمين: "the best on every metric, suggestive but not proven".
- **أقوى نتيجة في الجدول:** structure-aware أحسن من recursive عند نفس حجم الـ context (p = 0.031 بالأسئلة، و 0.049 بالـ families).
- الـ contextual header: 5 مقابل 5، فما في فرق.

---

## 3. القرارات والـ trade-offs

| القرار | البديل | ليه | التكلفة |
|---|---|---|---|
| Structure-aware chunking | Recursive | نفس الـ recall بـ 78% context أقل؛ وعند نفس الـ budget أحسن بشكل significant | بيعتمد على الـ parser |
| Collection لكل generation | Collection واحدة | ما بنخلط vector spaces، والـ reindex آمن | لازم re-embed كامل، والمساحة بتتضاعف وقت الانتقال |
| Postgres حقيقة، Qdrant derived | Qdrant بس | الـ rebuild ممكن، والـ ACL والـ activation في مكان transactional | dual write و reconcile |
| is_active في الـ payload | `version_id IN (...)` من Postgres | ما في round trip، والـ filter ثابت الحجم | لازم sync و reconcile |
| Pre-filter ACL | Post-filter | top-k صحيح، وما بيتسرب ترتيب | الـ payload index لازم يكون مضبوط |
| Embedding server منفصل (Ollama) | PyTorch في الـ app | app خفيفة، والموديل config | network hop (~10ms) |
| qwen3-embedding 0.6B | bge-m3 | أحسن في كل المقاييس، خصوصاً العربي | الفرق ما مثبت إحصائياً، والـ indexing أبطأ 3 مرات |

---

## 4. حاجات ما تدّعيها في الإنترفيو

- "Recall 98%" **بدون** سياق. قول: "on 110 questions over 31 short synthetic documents, where retrieval is close to the ceiling".
- إنو qwen3 "أحسن بشكل مثبت". قول: "best on every metric, borderline significance, not robust to multiple-comparison correction".
- "Blue/green index switching". الـ generations موجودة، لكن ما في **serving generation** منفصل عن الـ indexing generation لسه. حالياً التبديل بيعرض collection فاضية لغاية ما الـ backfill يخلص.
- "Hybrid search" أو "reranking". دي milestone 04.
- إنو **منح** صلاحية بيظهر فوراً. السحب فوري (بالـ guard)، والمنح بعد الـ sync أو الـ reconcile (كل 5 دقائق).
- "Rolling deploys are safe". الـ job ما بيحفظ الـ generation المقصودة، فـ worker بإعدادات قديمة ممكن يكمّل job للـ generation الجديدة. (ملاحظة Codex المؤجلة.)

---

## 5. أسئلة الإنترفيو

**Q1. How did you choose your chunk size and strategy?**
> I didn't pick a number from a blog post; I measured. Structure-aware chunking follows headings, keeps tables whole or splits them by rows with the header repeated, and repairs tables that a page break split. Against a recursive splitter at the same 1,000-character limit, recall was identical but the recursive chunks sent 78% more text to the LLM. At a comparable context budget, structure-aware was significantly better at rank 1. So the gain is mainly context efficiency and precision.

**Q2. What happens when you change the embedding model?**
> Vectors from different models live in different spaces, so I never mix them. Each chunker-plus-model combination is an index generation with its own collection. Versions record which generation indexed them, and a stale-index backfill re-queues the rest. Chunk IDs are deterministic, so re-runs are idempotent. The missing piece is a separate serving pointer, so the new collection can be filled while the old one keeps serving.

**Q3. How do you enforce document permissions in retrieval?**
> As a filter inside the vector search: the user's groups must intersect the chunk's ACL, and the chunk must belong to the active version. Post-filtering would return fewer than k results and still let restricted content influence ranking. Empty groups or an empty ACL return nothing. Because the ACL in Qdrant is a copy that can lag, every hit is then re-checked against PostgreSQL before it's returned, so a revocation is effective immediately. In evaluation I compute leaks against the corpus catalog, not the index payload, so a wrong ACL in the index would be caught. I measured zero leaks across all runs.

**Q4. PostgreSQL and Qdrant can't share a transaction. How do you keep them consistent?**
> I order the writes so any partial failure fails closed. New points are written invisible, PostgreSQL commits the activation, then the Qdrant payload is synced. If the sync fails, users keep seeing the previous version, never something unapproved. A periodic reconcile job recomputes the truth from PostgreSQL and repairs drift. It also activates versions whose effective date has arrived. An outbox table would give stronger delivery guarantees. At this scale, reconcile reaches the same end state with less machinery.

**Q5. A policy is published today but takes effect next month. What does your system answer?**
> The old one. The active version is the newest indexed version whose effective date has passed. The new version is indexed in advance but invisible, and the reconcile job flips it on its effective date. Publication date and effective date are different things, and the eval corpus includes exactly this case.

**Q6. Model A has 86% hit@1 and model B 78%. Is A better?**
> Maybe. On the same questions, only the discordant ones matter, so I use McNemar's exact test. A won 13 questions where B failed, B won 4, p about 0.05. But some questions share evidence, the same fact asked in two languages, so they aren't independent. Clustering by evidence family gives p = 0.077. And I ran seven comparisons. So A is the reasonable choice, but not a proven one. I'd want more independent questions before claiming it.

**Q7. Why serve embeddings from a separate process?**
> It decouples the application from the ML runtime: no PyTorch in the API image, model changes are configuration, and the embedding service can scale or move to a GPU node on its own. The cost is a network hop of about 10 ms. In Azure the same role is Azure OpenAI embeddings, or a model deployed on an endpoint.

**Q8. What are your main remaining retrieval failures?**
> Three patterns. First, stale secondary sources: an old FAQ is semantically closer to the question than the policy table. That needs source authority in ranking, or a reranker. Second, exact identifiers like error codes and phone numbers, where dense embeddings are weak; hybrid search with BM25 helps. Third, near-duplicates across documents. Each failure is a concrete test case for the next milestone.

**Q9. Did the contextual header help?**
> Not measurably: five questions improved and five got worse. These documents are short, and the section title rarely adds information the chunk doesn't already have. I kept it because it has no query-time cost and should matter more for long documents, but I wouldn't claim it helps here.

**Q10. How do you know your experiment pipeline matches production?**
> The experiment runner builds a separate collection from the same active versions using the same chunker and embedder code. After switching production to the winning generation through the real worker path, the evaluation reproduced the experiment's numbers exactly. That's a useful sanity check that the offline evaluation measures what users get.

---

## 6. تمارين عملية (براك، وبدون AI)

1. **Table continuation:** شوف `merge_table_continuations`. اكتب test لجدولين متجاورين في نفس القسم ونفس عدد الأعمدة لكن **ما** مرتبطين. شنو حيحصل؟ كيف تصلحها؟ (فكّر في: header متطابق؟ مسافة بين الصفحات؟)
2. **Generation:** غيّر `CHUNK_MAX_CHARS` لـ 800 في `.env` (أو export). شغّل `scripts.enqueue_backfill --stale-index` وبعدين `run_worker --drain` و `eval.run_retrieval --label size800`. قارن بـ `compare_retrieval`. ارجع الإعداد بعداك.
3. **Fail closed:** في `test_indexing_worker.py` في test بيكسر الـ sync. اشرح بالكلام ليه المستخدم ما بيشوف الـ version الجديد، ولا القديم إذا ما كان في واحد.
4. **McNemar يدوي:** بـ b=4 و c=13 احسب الـ p-value بالقانون (binomial، n=17). بعدين احسب حد Bonferroni لـ 7 مقارنات.
5. **Leak test:** عدّل مؤقتاً الـ ACL بتاع HR-POL-003 في Postgres لـ `all_employees` من غير ما تغيّر الـ catalog، وشغّل `reconcile_index` والـ eval. كم leak طلع؟ ليه الـ eval كشفو؟ ارجع التعديل.
6. **Failure analysis:** خُد Q102 (carry-over). شوف أول 5 chunks في `eval/results/retrieval_production.json`. اقترح طريقتين ترفع السياسة فوق الـ FAQ، واشرح الـ trade-off في كل واحدة.
7. **تصميم (مستوى 4):** صمّم "serving generation" منفصل عشان تبديل الموديل يبقى blue/green حقيقي. شنو بيتغيّر في الـ worker والـ retriever والـ reconcile؟ وشنو بيحصل للمستندات الجديدة الجات وقت الـ backfill؟

---

## 7. ملاحظات من مراجعة Codex

Codex لقى 13 ملاحظة (4 high، 8 medium، 1 low). اتصلح منها 12، وواحدة اتوثقت. **دي أهم قسم في الملف للإنترفيو.** كل واحدة منها سؤال system design حقيقي.

| # | الملاحظة | الحل | الدرس |
|---|---|---|---|
| H1 | سحب الصلاحية في Postgres ما بيوصل Qdrant لغاية الـ reconcile، والمستند الممسوح نهائياً ما بيتشاف أصلاً | `PostgresAccessGuard` بيراجع كل نتيجة، والـ reconcile بيمسح points المستندات المختفية | **الـ copy ما authority.** راجع في المصدر |
| H2 | worker A عمل commit لـ v2 ووقف؛ worker B عمل commit لـ v3 و sync؛ بعدين A صحى ورجّع v2 | الـ sync بيقرا الحالة **وقت الـ sync** تحت row lock | لا تكتب **قيم قديمة** في store تاني. اكتب **الحقيقة الحالية** |
| H3 | attempt قديم انتهى وقتو ممكن يكتب points بـ flags قديمة بعد ما الـ retry نجح | لو الـ ownership ضاع، بنعمل re-sync من الحقيقة | الـ fencing بيحمي Postgres بس، والـ side effects البرة محتاجة إصلاح |
| H4 | `--build` بدون prefix كان **حيمسح الـ collection البتخدم المستخدمين** | رفض صريح | أدوات التجارب لازم ما تقدر تلمس production |
| M1 | **مستند جديد كان بيتسجل بـ ACL فاضي.** التعديل بتاعي ما اتطبق في فرع الإنشاء | إصلاح + test | ما اتكشف لأنو الـ dev DB كان فيهو المستندات من قبل. **اختبر الـ first-run path** |
| M2 | تصحيح `effective_from` بدون تغيير المحتوى كان بيتجاهل | بيتحدث في الـ registration، والـ reconcile بقى دوري في الـ worker | الـ metadata برضو بيانات |
| M3 | الـ job ما بيحفظ الـ generation | **اتوثق كـ limitation** | — |
| M4 | chunks بأحجام مختلفة كانت بتكتب فوق بعض في Postgres | `chunker_params` في الـ ID والـ unique key | أي parameter بيغيّر الـ output جزء من الهوية (نفس درس 2.3) |
| M5 | جدولين مختلفين بنفس عدد الأعمدة كانو بيتلصقو، والصف المكمّل في الصفحة 2 كان بيتنسب للصفحة 1 | الدمج بس لو في **دليل page break** (صفحات متتالية)، وكل صف عندو صفحتو | الـ heuristic لازم يطلب دليل |
| M6 | جدول بصف واحد أكبر من الحد كان **بيختفي**؛ صف ضخم ممكن يتقطع ذيلو بصمت في الـ embedding | الحفاظ عليهو، تقسيم الصف بـ header، و `truncate=False` | الـ silent truncation أخطر من الـ error |
| M7 | McNemar بيحسب الأسئلة المرتبطة كأنها مستقلة | اختبار على مستوى الـ evidence families | الـ statistical unit لازم تكون مستقلة |
| M8 | version قديم فيهو نفس الجملة كان بياخد credit | الـ evidence بيتثبت على الـ version الصحيح وقت `as_of` | الـ metric نفسو ممكن يكون عندو bug |
| L1 | p95 لعينة صغيرة كان أكبر من أي قيمة اتقاست | nearest-rank percentile | — |

---

## 8. شنو الجاي

**Milestone 04: Generation with citations.** الـ LLM (Qwen3 محلي عبر Ollama)، و context assembly، و citations بتتحقق من النص، و abstention لما ما في دليل، وتعامل مع التعارض. وبعدين end-to-end eval: correctness و faithfulness و citation accuracy و abstention. وبعداها hybrid search و reranking عشان المشاكل الفوق.
