# ملخص المشروع كامل — للإنترفيو

> **الهدف:** ملف واحد تقراهو قبل الإنترفيو. فيهو القصة من الأول للآخر، والأرقام المهمة من كل milestone، والحاجات اللي ما تدّعيها، والأسئلة اللي بتربط المراحل ببعض. التفاصيل في ملفات المراجعة 01–07.
>
> **طريقة الاستخدام:** احفظ الأفكار، ما تحفظ النص. اتمرن تحكي الـ pitch بتاع الدقيقة والخمسة دقائق بصوت عالي، وبعدين خلّي الـ AI يسألك أسئلة القسم 5 بالترتيب العشوائي.

---

## 1. القصة في دقيقة (English)

> I built Muqran, an internal knowledge assistant for a fictional 500-person company. It answers policy questions in Arabic and English from SharePoint-style documents, and it only uses documents the asking employee is allowed to see.
>
> I treated it as a production system, not a demo. The ingestion pipeline is versioned and idempotent, and authorization is resolved from the directory and enforced inside the vector search. Answers are validated in code: citations must be real and authorized, and the system abstains instead of guessing.
>
> Every design decision was measured end to end. For example, I built hybrid search, query translation and a reranker. Hybrid helps document-ID lookups, from 35% to 86% found first, so it runs only for those queries. Translation and the reranker didn't improve answers, so they ship turned off.
>
> On one consumer GPU it meets the peak target of 10 simultaneous users at 12.3 seconds p95. An external code review found a fairness bug under retry storms, which I fixed in the admission gate.

## 2. القصة في خمسة دقائق (المراحل)

```mermaid
flowchart LR
    S[SharePoint-like sources<br/>32 docs, AR/EN, MD/DOCX/PDF] --> I[Ingestion<br/>versions, jobs, artifacts]
    I --> P[Parsing<br/>Arabic PDF fixes]
    P --> C[Chunking + embeddings<br/>index generations]
    C --> Q[(Qdrant<br/>dense + BM25, ACL in payload)]
    U[Employee + Entra-style token] --> API[FastAPI<br/>scope, rate limit, gate]
    API --> D[Directory<br/>groups from source of truth]
    API --> R[Retrieval<br/>auto routing, ACL filter in every branch]
    R --> Q
    R --> G[Postgres guard<br/>active + authorized]
    G --> L[qwen3:8b<br/>JSON schema]
    L --> V[Validation<br/>citations, numbers, links, recheck]
    V --> A[Answer + citations<br/>or abstain]
    API --> O[Audit, metrics, logs]
```

| Milestone | شنو اتبنى | الرقم أو الدليل اللي بتحكيهو |
|---|---|---|
| 01 Ingestion | هوية المستند منفصلة عن الـ versions، والـ SHA-256، والـ artifact store الـ immutable، وطابور jobs في Postgres بـ `SKIP LOCKED` و fencing، والـ stages والـ checkpoints | إعادة الـ sync لمحتوى ما اتغير = لا شيء. والـ worker الـ job حقو اتسحب منو ما بيقدر يكتب فوق المحاولة الجديدة |
| 02 Corpus والـ eval | 32 مستند (versions متجاوزة، و FAQ قديم بيناقض الـ policy، و PDF عربي، و scanned)، و 128 سؤال الـ labels فيها evidence spans | bugs حقيقية في استخراج النص العربي من PDF (glyphs، والترتيب البصري، والجداول) اتصلحت، والـ parser بقى versioned |
| 03 Retrieval | structure-aware chunker، وـ index generations، والـ ACL والتفعيل كـ filter **جوه** الـ vector search، و guard في Postgres | Recall@5 = 98%، و MRR 0.91، وصفر leaks، و ~15 ms. واختيار الـ embedding model بـ paired test |
| 04 Generation | JSON schema، والـ passages فيها authority، والـ validation في الكود (citations، و number grounding، والـ re-authorization) | 8B: 83% judged correct ضد 4B: 59% (p < 0.001). abstention صاح 100%، وصفر leaks |
| 05 API والأمان | RS256 مع scope، والـ groups من الـ directory (مش من الـ token)، وإعادة التحقق قبل الإطلاق، و rate limit، و gate، و audit، و metrics | prompt injection: 0/16 وصلت للموظف، مع clean controls |
| 06 Hybrid | BM25 عربي في نفس الـ collection، و RRF، والـ ACL في كل branch، و routing | ID lookups من 35% لـ 86% (p = 2e-6 بالمستندات). الترجمة والـ reranker اتقاسوا واتقفلوا |
| 07 الأداء والـ deployment | load test، و queue metric، و image واحد non-root، و compose، و Azure ADR والتكلفة | p95 12.3 s في الـ peak (10). الـ GPU هو عنق الزجاجة (8 من 10 ثواني انتظار). bug الـ fairness اتصلح |

### الخيط اللي بيربط القصة

1. **الصلاحيات طبقات، ما طبقة واحدة:** الـ filter جوه الـ vector search ← الـ Postgres guard ← الـ validation للـ citations ← إعادة قراءة الـ directory قبل الإطلاق. ولو طبقة فشلت، التانية بتمسك.
2. **الضمانات في الكود، مش في الـ prompt:** الـ model ممكن يتجاهل الـ prompt. الكود ما بيتجاهل.
3. **القياس بيغيّر القرار:** الـ hybrid والترجمة والـ reranker كلهم "best practices"، وكلهم اتقاسوا end to end، واتنين منهم اتقفلوا.
4. **الـ review الخارجي بيلقى حاجات حقيقية:** في كل milestone، Codex لقى مشاكل الـ tests ما مسكتها (مثلاً الـ readiness، والـ cache timing، والـ fairness).

---

## 3. أهم الأرقام (احفظها)

| | الرقم | السياق اللازم |
|---|---|---|
| Recall@5 | 98% | 110 سؤال، و 31 مستند قصير synthetic، قريب من السقف |
| Judged correct | ~82% (8B auto) | judge محلي 8B، اتراجع بالإيد على عينة |
| Abstention صاح | 100% | على الأسئلة الما ليها إجابة والمقيدة |
| Leaks | 0 | في كل الـ runs |
| Injection | 0/16 | بس 4 منها منعت الإجابة الصحيحة (availability) |
| ID lookups | 35% ← 86% | p = 2e-6، على مستوى المستندات |
| Latency (فرد) | ~1.5 s p50 | warm model، و RTX 3060 |
| Peak (10 users) | 12.3 s p95 | المطلوب ≤ 15 |
| Throughput | ~55-60 في الدقيقة | منها ~45-50 إجابة فعلية |
| Tokens/طلب | 1,824 in و 45 out | من الـ audit، 1,115 طلب |

---

## 4. حاجات ما تدّعيها (من كل المراحل)

- **الـ corpus صغير و synthetic:** 32 مستند، وانت كاتب الأسئلة. الأرقام بتمسك regressions والفروقات الكبيرة، ما الفروقات الصغيرة.
- **الـ judge مش مستقل:** نفس عائلة الـ model، وعلى نفس الـ GPU.
- **ما في Entra حقيقي:** نفس العقد (RS256، و iss، و aud، و scope) مع IdP للتطوير.
- **ما في OCR:** المستند الـ scanned معروف إنو ما بيتفهرس.
- **الـ conflict detection ما شغال:** الـ model ما بيكشف التعارض بشكل موثوق. محتاج check حتمي.
- **ما في streaming:** الـ TTFT target ما اتحقق، وقصداً.
- **ما في Azure deployment:** اتصمم واتوثق بس، والـ compose هو اللي اتجرّب.
- **الـ blue/green للـ index ناقص:** ما في serving generation منفصل، والـ jobs ما بتثبّت الـ generation.
- **الـ rate limit والـ gate in-process:** مع replicas كتيرة محتاجين shared store.
- **قول منو عمل شنو:** الـ AI ساعد في الكتابة، وانت صممت التجارب، وقريت النتائج، وقررت. وكون صريح في دا.

---

## 5. أسئلة بتربط المراحل (Cross-cutting)

**Q1. Walk me through what happens when an employee asks a question.**
> 1. The API checks the token: signature, issuer, audience and the `Knowledge.Ask` scope.
> 2. It resolves the user's groups from the directory, never from the token or the request, and applies the per-user rate limit and the admission gate.
> 3. Retrieval embeds the question. If the question contains a document ID, it adds a BM25 branch fused with RRF. The access filter is inside every branch, so unauthorized chunks never enter the top-k.
> 4. PostgreSQL then confirms each chunk is from the active version and still authorized.
> 5. The model gets the passages as labelled JSON and must return schema-constrained JSON with passage citations.
> 6. Code validates the citations and numbers and removes unsafe links. Just before release, it re-reads the directory and rechecks every passage.
> 7. The question is audited, and the user gets an answer with citations, or an abstention.

**Q2. How do you guarantee an employee never sees a document they're not allowed to see?**
> Defense in depth. The ACL is a filter inside the vector search, in every hybrid branch. PostgreSQL, the source of truth, rechecks each passage. Citations are validated against passages the user was allowed to see. And the directory is re-read just before release, so a permission revoked during generation still takes effect. Every evaluation run checks for leaks, and there were none. There is one known residual: BM25's IDF is computed over the whole collection before filtering, so restricted documents slightly influence ranking. It's documented as a side channel.

**Q3. What was the hardest bug?**
> Pick one and tell it concretely:
> - **Arabic PDF extraction.** Text came out in visual order, with presentation-form glyphs.
> - **The `num_ctx` mismatch.** It made Ollama reload the model on every request, so latency jumped to 8.5 seconds.
> - **The retry-storm fairness bug.** Total throughput looked fine, but aggressive clients took 88% of it.
>
> The pattern in all three: the symptom was far from the cause, and I found it by measuring, not guessing.

**Q4. How did you decide what to build?**
> I built the evaluation set before retrieval, so every later choice could be measured. Then I measured the whole system, not one stage. Hybrid search had similar retrieval metrics, but end to end it lost five answers and gained none, so it only runs for identifier queries. The reranker had good similarity scores but demoted official policies below FAQs, so it's off. A best practice isn't a decision until it's measured on your data.

**Q5. How do you know your evaluation is trustworthy?**
> Partly:
> - **Relevance labels are evidence spans**, so they survive chunking changes.
> - **Deterministic metrics come first**: key facts, stale values, leaks, grounding. The LLM judge covers only what strings can't, and I checked it by hand on a sample.
> - **Differences go through paired tests.** At the document level for known-item lookups, because three phrasings of one document aren't independent.
>
> The limits: the set is small, I wrote it, and the judge isn't independent. I treat differences of a few questions as noise. I measured that noise floor at about one question.

**Q6. What would you do with three more months?**
> 1. **Authority and recency as ranking features.** An outdated FAQ still outranks a policy on one question.
> 2. **Structured extraction for tables.** The remaining errors are mostly numeric ranges read from the wrong row.
> 3. **A deterministic conflict check.**
> 4. **A real Entra tenant and the Azure adapters.**
> 5. **A serving index generation separate from the indexing one, with jobs pinned to it.**
> 6. **A larger evaluation set written by people who didn't write the documents, plus feedback-driven evaluation from production.**

**Q7. RAG or fine-tuning for this?**
> RAG. The knowledge changes: policies are superseded, and dates decide which version applies. Answers need citations for trust and audit, and access differs per user. Fine-tuning can't enforce per-user permissions or cite a source, and every policy change would mean retraining. Fine-tuning might help with format or tone, but this model already follows a JSON schema.

**Q8. Why a local model instead of an API?**
> For development, data stays on the machine and there's no per-token cost while running thousands of evaluation calls. For production, the ADR recommends Azure OpenAI. At 1,000 requests a day, tokens cost tens of dollars a month, while a GPU VM costs hundreds. Changing the model means rerunning every evaluation, and changing the embedding model means a new index generation.

---

## 6. كيف تعمل demo (5 دقائق)

1. `docker compose up -d`، وبعدين `curl localhost:8000/ready`. وريهم إنو الـ readiness بيشيك الـ index، ما الـ connectivity بس.
2. سؤال عادي بالعربي، وبعدين نفس السؤال بالإنجليزي. وريهم الـ citations.
3. سؤال مقيد (مثلاً رواتب) بـ user عادي: النظام بيعمل abstain. وبعدين بـ user من HR: بيجاوب.
4. سؤال فيهو رقم مستند (`HR-POL-003`). اشرح الـ routing.
5. افتح `/metrics` بعد شوية أسئلة. اشرح الـ stage histograms والـ queue.
6. افتح `docs/PERFORMANCE.md` واحكي قصة الـ fairness bug.

---

## 7. خريطة الملفات

| عايز تراجع | الملف |
|---|---|
| القرارات المعمارية | [docs/adr/](../adr/) (001–012) |
| الـ retrieval والتجارب | [RETRIEVAL.md](../RETRIEVAL.md)، [ADR-011](../adr/011-hybrid-retrieval.md) |
| الـ generation والتقييم | [GENERATION.md](../GENERATION.md) |
| الأمان والـ threat model | [SECURITY.md](../SECURITY.md) |
| الأداء | [PERFORMANCE.md](../PERFORMANCE.md) |
| الـ deployment والـ Azure | [DEPLOYMENT.md](../DEPLOYMENT.md)، [ADR-012](../adr/012-azure-deployment-and-cost.md) |
| مراجعات التعلم | 01–07 في الفولدر دا |
