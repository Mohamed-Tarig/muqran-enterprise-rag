# مراجعة 07 — الأداء والـ Capacity والـ Deployment (Milestone 07)

> **الهدف:** إنك تقدر تقول بأرقام مقاسة **كم مستخدم النظام بيستحمل** على GPU واحد، ووين بيروح الزمن، وشنو بيحصل لما الطلب يزيد عن الـ capacity. وكمان إنك تشرح كيف النظام بيتشحن (image واحد بثلاث أدوار)، وكيف حيتنقل لـ Azure، وكم حيكلّف تقريباً.
>
> **طريقة الاستخدام:** زي المراجعات القبلها. اقرأ من 1 لـ 4، وحل التمارين في 6 براك، وبعدين خلّي الـ AI يسألك أسئلة 5.
>
> **المطلوب:** مستوى 3 أو أكتر في 2.1 و 2.3 و 2.4 و 2.6، ومستوى 2 أو أكتر في الباقي.

---

## 1. الصورة الكبيرة

```mermaid
flowchart LR
    U[10 مستخدمين في نفس اللحظة] --> A[API<br/>rate limit + body limit]
    A --> G{Admission gate<br/>2 شغالين + 8 منتظرين}
    G -->|في مكان| R[Retrieval<br/>~41 ms]
    G -->|مليان| X[503 + Retry-After<br/>في أقل من 130 ms]
    R --> L[qwen3:8b على GPU واحد<br/>~2 ثانية للإجابة]
    L --> V[Validation + recheck]
    V --> U
```

**الخلاصة في سطر:** الـ GPU هو عنق الزجاجة. الـ retrieval بياخد 41 ms، والـ model بياخد 2 ثانية، والـ 8 ثواني الباقية في الـ peak **انتظار في الصف**.

### الأرقام اللي لازم تحفظها

| | الرقم |
|---|---|
| أعلى throughput | ~55-60 طلب مكتمل في الدقيقة، منها ~45-50 إجابة فعلية (الباقي abstentions) |
| p95 في الـ peak المطلوب (10 مستخدمين) | 12.3 ثانية (المطلوب ≤ 15)، و 0% رفض |
| وين بيروح الزمن في الـ peak | 7.9 s انتظار، و 2.0 s generation، و 41 ms retrieval |
| الطلب المتوقع | 1,000 طلب في اليوم ≈ **2 في الدقيقة** في ساعات الدوام |
| Burst من 30 طلب | 10 اتجاوبوا، و 20 اترفضوا (كلهم بـ Retry-After) في أقل من 130 ms |
| Mixed storm (10 مهذبين + 10 عدوانيين) | قبل الإصلاح: المهذبين 5.9 في الدقيقة والعدوانيين 41.3. بعد الإصلاح: 32.9 ضد 4.0 |
| Gate 2 ضد gate 1 | +36% throughput (بـ 4 مستخدمين) |
| الـ tokens لكل طلب (من الـ audit) | 1,824 input، و 45 output |

### الـ pitch في دقيقتين

> I load-tested the system on the single GPU it runs on. The virtual users are closed-loop, each a distinct directory user, so the per-user rate limit isn't what's being measured.
>
> It saturates at about 55 to 60 completed requests a minute. At the required peak of 10 concurrent users, p95 is 12.3 seconds against a 15-second target, with nothing rejected. I measure queue wait directly on the server: at the peak, 8 of the 10 seconds is waiting for a GPU slot, 2 seconds is the model call, and 41 milliseconds is retrieval.
>
> Above capacity, the gate rejects in about 130 milliseconds with Retry-After. The interesting finding came from mixing well-behaved clients with clients that retry instantly. The aggressive ones took 88% of the throughput, because they grabbed every freed slot while the polite ones were still waiting. I fixed it by having the gate enforce each caller's Retry-After, and the split flipped to 33 against 4 per minute.
>
> Deployment is one non-root image with three roles. The Azure plan uses Container Apps and Azure OpenAI with a shared token budget. It also lists the code changes required before the image can run there.

---

## 2. المفاهيم

### 2.1 Closed-loop ضد open-loop load testing — [run_load.py](../../eval/load/run_load.py)

- **Closed-loop:** كل virtual user بيرسل طلب، **ويستنى الإجابة**، وبعدين يرسل التاني. عدد الطلبات الشغالة في نفس الوقت ثابت (= عدد المستخدمين). دا بيشبه "10 موظفين قاعدين قدام الشاشة".
- **Open-loop:** الطلبات بتجي بمعدل ثابت (مثلاً 1 كل ثانية) **سواء الـ server رد ولا لا**. دا بيشبه الـ internet traffic الحقيقي، وبيكشف لما الصف بيكبر بلا حد.

نحنا استخدمنا closed-loop لأنو الـ requirement مكتوب كـ "10 concurrent". والـ burst والـ storm بيغطوا جزء من حالة الـ open-loop.

**فخ معروف (coordinated omission):** في الـ closed-loop، لما الـ server يبطأ، الـ client كمان بيبطأ في الإرسال، فالـ latency المقاسة بتطلع أحسن من الحقيقة. عشان كدا الـ burst test مهم: 30 طلب في نفس اللحظة من غير انتظار.

### 2.2 ليه الـ throughput بيقيف بعد مستخدمين اتنين

| المستخدمين | HTTP 200 في الدقيقة | p95 |
|---|---|---|
| 1 | 39 | 2.1 s |
| 2 | 56 | 3.2 s |
| 4 | 58 | 5.8 s |
| 8 | 60 | 9.5 s |
| 10 | 58 | 12.3 s |

- الـ GPU بيشتغل على **2 sequences في نفس الوقت** (`OLLAMA_NUM_PARALLEL=2`). أكتر من كدا الطلبات بتنتظر.
- **قانون Little:** `L = λ × W`. يعني عدد الطلبات في النظام = المعدل × الزمن. بـ 10 مستخدمين و ~0.96 طلب في الثانية (57.7 في الدقيقة): W ≈ 10 / 0.96 ≈ 10.4 ثانية. ودا تقريباً الـ p50 المقاس (10.3). **الأرقام متسقة مع بعض.**
- عشان كدا زيادة المستخدمين بتزيد الانتظار بس، ما بتزيد الإجابات.
- **انتبه:** حوالي واحد من كل خمسة `200` هو abstention (`insufficient_evidence`). لو قلت "60 إجابة في الدقيقة" بتكون بالغت. الإجابات الفعلية ~45-50. (دي ملاحظة من Codex.)

### 2.3 وين بيروح الزمن (stage histograms)

الـ runner بيقرأ `/metrics` قبل وبعد كل level من **نفس العملية**، ويطرح الـ `sum` والـ `count` والـ buckets لكل stage. وضفنا stage اسمها **`queue`** بتقيس الانتظار مباشرة: من لحظة القبول في الصف لحد ما الطلب ياخد slot.

| Stage | المتوسط في الـ peak (10) |
|---|---|
| queue | 7.9 s |
| retrieval | 41 ms |
| generation | 2.0 s |
| total (جوه الـ server) | 10.0 s |

**الـ counts متطابقة (96 لكل stage)، والأرقام بتجمع صاح.** في النسخة الأولى كنت بستنتج الانتظار بالطرح (total ناقص generation)، والـ stages كانت بـ counts مختلفة. Codex قال الاستنتاج دا ما مثبت، فقسناهو مباشرة.

معنى الأرقام:
- تحسين الـ retrieval (cache، أو index أسرع) **ما بيفيد بالمرة** في الـ latency.
- الحاجات اللي بتفيد: model أسرع، أو GPU تاني، أو model managed.
- الـ retrieval p95 **أقل من 100 ms** (من حدود الـ buckets). الـ histogram بيدي حد أعلى، مش percentile دقيق.

دي أهم فكرة في الـ performance engineering: **قيس قبل ما تحسّن، وحسّن عنق الزجاجة بس.**

### 2.4 الـ Admission control: ليه نرفض بدل ما ننتظر

الـ gate (من M05) فيهو 2 شغالين + 8 منتظرين. الطلب الحادي عشر بياخد `503` مع `Retry-After` فوراً.

ليه دا أحسن من صف بلا حد؟
1. **الـ latency محدودة:** أي طلب اتقبل، قدامو 8 بس. عشان كدا الـ p95 وقف عند ~12-13 ثانية حتى بـ 16 مستخدم.
2. **الـ client بيعرف بسرعة:** 130 ms بدل timeout بعد 60 ثانية.
3. **الـ memory محدودة:** ما في آلاف الـ coroutines المنتظرة.

**الـ Retry storm، والـ bug اللي الاختبار الأول خبّاهو:**

- **الاختبار الأول:** كل الـ users كانوا عدوانيين (بيعيدوا فوراً من غير Retry-After). طلع ~26,000 طلب في 90 ثانية، والـ throughput الكلي ما نقص. فاستنتجت إنو "الـ storm ما بيضر".
- **ملاحظة Codex:** ما في مجموعة مهذبة في نفس الاختبار. فعملت **mixed test**: 10 مهذبين + 10 عدوانيين مع بعض.
- **النتيجة: المهذبين اتجوعوا.** خدوا 5.9 في الدقيقة، والعدوانيين 41.3. كل ما slot يفضى، العدواني بياخدو في milliseconds، والمهذب لسه نايم الـ 5 ثواني.
- **الإصلاح ([limits.py](../../app/security/limits.py)):** الـ gate بيتذكر الـ Retry-After لكل caller. لو رجع قبل الزمن، بيترفض **من غير ما يتحسب في الصف** (`capacity_retry_too_early` في الـ metrics). كدا الإعادة بدري ما بتكسبك حاجة.
- **بعد الإصلاح:** المهذبين 32.9 في الدقيقة والعدوانيين 4.0.
- **التكلفة المتبقية (اتقاست واتوثقت):** الـ throughput الكلي نزل لـ ~37. الـ storm بيرسل ~240 طلب في الثانية، وكل واحد بيتعمل ليهو JWT verify و directory lookup في Postgres قبل ما يترفض، ودا بياكل CPU وـ DB connections. الحل الحقيقي **قبل الـ API**: الـ rate limit (10 في الدقيقة في الإنتاج) والـ API Management.

**الدرس:** اختبار بيقيس المجموع (total throughput) ممكن يخبّي مشكلة **توزيع** (منو اللي خد الـ throughput). قيس كل مجموعة لوحدها.

### 2.5 Gate 1 ضد gate 2

| Slots | 4 مستخدمين: إجابات/دقيقة | p95 |
|---|---|---|
| 1 | 42.3 | 7.3 s |
| 2 | 57.7 | 5.8 s |

- 2 slots أحسن بـ 36%، لأنو الـ GPU عندو وقت فاضي بين خطوات الـ sequence الواحدة (memory-bound decoding)، والـ sequence التانية بتملاه.
- ليه ما 4؟ كل slot محتاج KV cache خاص بيهو، والـ peak المقاس ~8.2 GB من 12. وكمان **الـ gate لازم يساوي parallelism الـ Ollama**: لو الـ gate أوسع، الصف بيتنقل من الـ API (محدود ومراقب) لجوه Ollama (لا محدود ولا مراقب).

### 2.6 ليه ما في streaming (الـ TTFT deviation)

الـ requirement كان TTFT p95 ≤ 3 ثواني، ونحنا ما بنعمل streaming. فالـ TTFT = الـ latency الكاملة. **دا قرار مقصود ومكتوب:**

كل إجابة بتتعمل ليها validation قبل ما تطلع:
- الـ citations لازم تكون من passages المستخدم مسموح ليهو يشوفها، والـ model فعلاً استلمها.
- الـ links الخطرة بتتشال.
- الـ conflicts الما اتأكدت بتتحجب.
- الـ access بيتراجع للـ directory قبل الـ response مباشرة.

لو عملنا streaming، النص بيطلع **قبل** الـ checks دي. وما في طريقة "ترجّع" جملة المستخدم شافها. في assistant للسياسات الداخلية، جملة غلط أو مقيدة بتظهر وتختفي أسوأ من انتظار 10 ثواني.

البدائل لو الـ TTFT بقى إلزامي: progress events من غير نص، أو streaming لجمل validated واحدة واحدة، أو model أسرع.

### 2.7 الـ Container: image واحد بثلاث أدوار — [Dockerfile](../../Dockerfile)، [compose.yaml](../../compose.yaml)

- **Multi-stage:** الـ build stage فيهو uv و `uv sync --frozen` من الـ lock file. الـ runtime stage فيهو الـ venv بس.
- **Non-root:** uid 10001. لو في RCE، المهاجم ما root.
- **ما في secrets:** `.dockerignore` بيشيل `.env*` و `secrets/` و `data/`. الـ config من الـ environment وقت التشغيل. والـ API بياخد **الـ public key بس** (read-only mount).
- **ثلاث أدوار بنفس الـ image:** `migrate` (مرة واحدة، والـ API والـ worker بيستنوهو يخلص بنجاح)، و `api`، و `worker`. نفس الكود ونفس الـ dependencies، فما في drift.
- **`/health` ضد `/ready`:** الـ health للـ liveness (العملية حية؟). والـ ready للـ traffic (Postgres و Qdrant والـ index الصاح موجودين؟).
- **مشكلة حقيقية لاقيتها:** Ollama على الـ host بيسمع على `127.0.0.1` بس، والـ container ما بيقدر يوصل ليهو. الحلول: `OLLAMA_HOST=0.0.0.0` مع firewall، أو Ollama في container بالـ GPU (profile `gpu`).
- **مشكلة تانية:** Compose بيقرأ `.env` للـ interpolation كمان. لو كتبت `${OLLAMA_URL:-...}`، حياخد قيمة `localhost` من `.env`، ودي غلط جوه الـ container. عشان كدا استخدمت اسم مختلف (`COMPOSE_OLLAMA_URL`).

### 2.8 Azure: الـ mapping والتكلفة — [ADR-012](../adr/012-azure-deployment-and-cost.md)

| محلي | Azure |
|---|---|
| API / worker / migrate | Container Apps / Container Apps Job |
| PostgreSQL | Flexible Server (private endpoint، Entra auth) |
| Qdrant | Qdrant على Container Apps (أو Qdrant Cloud). **ما** AI Search حالياً |
| Ollama | **Azure OpenAI** (default)، و GPU VM كـ fallback |
| dev_identity | Entra ID + Microsoft Graph |
| `.env` و secrets | Key Vault + managed identity |
| logs و metrics | Log Analytics + Managed Prometheus |
| — | API Management قدام الـ API |

**حساب التكلفة بالأرقام المقاسة:** 1,000 طلب × 30 يوم × 1,824 token = **~55 مليون input token في الشهر**، و ~1.4 مليون output. بأسعار model صغير، دا **عشرات الدولارات**. أما GPU VM شغال 24/7 فبمئات الدولارات. **الـ tokens أرخص حاجة في الفاتورة**، والتكلفة الحقيقية في الخدمات الشغالة دايماً (APIM، والـ DB، والـ containers).

**بس:** تغيير الـ model بيرجّع كل الـ evidence للصفر. لازم QA والـ known-item والـ injection والـ judge يتعادوا. وتغيير الـ embedding model يعني index generation جديدة.

---

## 3. القرارات والـ trade-offs

| القرار | البديل | ليه |
|---|---|---|
| ما في streaming | Streaming tokens | الـ validation محتاج الإجابة كاملة، وما في "سحب" لجملة طلعت |
| Gate = 2 = `OLLAMA_NUM_PARALLEL` | 1، أو أوسع من Ollama | اتقاس: +36% مع 2. والأوسع بينقل الصف لمكان ما مراقب |
| الرفض فوراً لما الصف (8) يتملى | صف بلا حد | latency محدودة، و fail fast، و memory محدودة |
| الـ gate بيفرض الـ Retry-After لكل caller | نثق في الـ clients | الـ mixed test ورّى إنو العدوانيين بياخدوا 88% من الـ throughput |
| قياس الـ queue كـ stage منفصلة | الاستنتاج بالطرح | الطرح بين stages بـ counts مختلفة ما دليل |
| Closed-loop مع backoff، زائد burst و storm | open-loop بس | الـ requirement "10 concurrent"، والسيناريوهات التانية بتغطي العدوانية |
| users منفصلين للـ load test | user واحد | user واحد كان حيقيس الـ rate limit مش الـ GPU |
| Image واحد بثلاث أدوار | image لكل خدمة | ما في drift بين الـ API والـ worker والـ migrations |
| Azure OpenAI default | GPU VM | بالحجم دا الـ tokens بعشرات الدولارات والـ VM بالمئات. بس لازم re-evaluation |
| Qdrant يفضل | Azure AI Search | الـ ACL في كل branch والـ Arabic BM25 اتقاسوا هنا. AI Search محتاج يتعاد كلو |
| الأسعار كـ formula، مش أرقام | جدول أسعار | الأسعار بتتغير بالمنطقة والوقت. الأرقام المقاسة هي الـ tokens |

---

## 4. حاجات ما تدّعيها في الإنترفيو

- إنو النظام "بيستحمل 500 مستخدم". بيستحمل **10 في نفس اللحظة** بالـ p95 المطلوب. الـ 500 موظف ما بيسألوا مع بعض.
- إنو الـ TTFT target اتحقق. **ما اتحقق**، وقصداً.
- إنو الـ deployment على Azure اتعمل. اتصمم واتوثق بس. الـ compose stack هو اللي اتجرّب end to end.
- إنو أرقام التكلفة دقيقة. order of magnitude، والأسعار لازم تتراجع في الـ Pricing Calculator.
- إنو الـ load test بيمثل الإنتاج. GPU واحد و 32 مستند وأسئلة من الـ QA set. الأسئلة الحقيقية ممكن تكون أطول.
- إنو 2 slots هو الأمثل. اتقاس 1 ضد 2 بس، و 3 أو 4 ما اتجربوا.
- إنو النظام محمي من الـ retry storms. الـ fairness اتصلحت، بس الـ storm لسه بينزّل الـ throughput لـ ~37 لأنو الـ auth بيتعمل قبل الرفض.
- إنو الأرقام ثابتة. كل level اتشغل مرة واحدة، والـ variance ما معروفة.
- إنو "60 إجابة في الدقيقة". الـ `200` فيها abstentions.
- إنو الـ load test مستقل عن الـ cache. ما في answer cache في النظام، فالمقارنة عادلة. بس الـ model كان warm.

---

## 5. أسئلة الإنترفيو

**Q1. How did you load test an LLM application?**
> I wrote closed-loop virtual users with async httpx. Each signs in as its own directory user, so I'm measuring the GPU and not the per-user rate limit. Each sends a real question from the evaluation set, waits for the full answer, then sends the next, and backs off for the time a 503 or 429 asks. Each concurrency level runs 90 seconds on a warm model. Meanwhile I sample nvidia-smi and diff the server's Prometheus stage histograms before and after, so every run tells me both what the client saw and where the server spent the time. I added two adversarial scenarios: 30 requests at once, and clients that ignore Retry-After.

**Q2. What's the capacity, and is it enough?**
> Saturation is about 55 to 60 completed requests a minute on one RTX 3060, from two users up. About one in five of those is a correct abstention, so real answers are 45 to 50 a minute. The requirement is 10 concurrent with p95 under 15 seconds. I measured 12.3 seconds with nothing rejected, so it's met with modest margin. Daily volume isn't the constraint: a thousand requests a day is about two a minute in working hours. The peak is what sizes the system.

**Q3. Where does the time go?**
> I added a queue stage to the server's histogram, so wait time is measured, not inferred. At 10 users, queue is 7.9 seconds, generation 2.0 and retrieval 41 milliseconds, out of 10.0 in the server, over the same 96 requests. It's consistent with Little's law: 10 in the system at 0.96 requests a second is about 10.4 seconds. So optimizing retrieval would do nothing for latency. Only more or faster model capacity helps.

**Q4. What happens above capacity?**
> The admission gate allows two running and eight waiting. Beyond that it returns 503 with Retry-After immediately. In a 30-request burst, 10 were served and 20 were told to retry within 130 milliseconds, all with Retry-After. The line cap bounds how many requests are ahead of you, not how long they take. At 16 users, p95 rose to 17 seconds because some generations take 5 seconds. Rejecting some requests is the right trade for an interactive tool.

**Q5. What if clients don't respect Retry-After?**
> My first test had only aggressive clients. Total throughput held, and I concluded a storm was harmless. A reviewer pointed out I hadn't measured who got the throughput. With ten polite and ten aggressive clients together, the aggressive ones took 88%: 41 answers a minute against 6, because they grabbed every freed slot while the polite clients were still waiting out Retry-After. I made the gate enforce each caller's Retry-After: retrying early is refused without being considered, so it gains nothing. Afterwards it was 33 against 4. The remaining cost is CPU. About 240 requests a second each get a JWT check and a directory lookup before being refused, and total throughput fell to about 37. That traffic has to be stopped before the API, by rate limits and API Management.

**Q6. Why not stream tokens? Your TTFT target is 3 seconds.**
> Because every answer is validated before release. Citations must refer to passages the user may see and the model was given, unsafe links are removed, and access is rechecked against the directory just before the response leaves. Streaming would show text before those checks, and you can't un-show a sentence. For an internal policy assistant, a wrong or unauthorized sentence that flickers on screen is worse than a ten-second wait. I documented it as a deliberate deviation. If TTFT became mandatory, I'd stream progress events first, then validated sentences one at a time.

**Q7. How did you choose the concurrency limit?**
> By measurement. One generation slot gave 42 completed requests a minute at four users. Two gave 58, a 36% gain, with lower p95, because decoding is memory-bound and a second sequence fills the gaps. I didn't go higher: each slot needs its own KV cache and the GPU already peaks around 8.2 GB of 12. I also keep the API limit equal to Ollama's own parallelism. A wider gate just moves the queue into Ollama, where it's neither bounded nor visible.

**Q8. How do you package and deploy it?**
> One multi-stage image, installed from the lock file with uv, running as a non-root user, with no secrets inside. The same image runs three roles: a one-shot migration job, the API and the ingestion worker. Compose starts the API and worker only after migrations complete successfully and Qdrant is healthy. Liveness is /health, and traffic should follow /ready, which checks the database, the vector store and that the serving index has the right schema and coverage. I verified the whole stack end to end with an authenticated question.

**Q9. How would you run this on Azure, and what would it cost?**
> Container Apps for the API, worker and migration job, PostgreSQL Flexible Server, Qdrant on Container Apps with persistent storage, Entra ID and Graph for identity, Key Vault with managed identities, Azure Monitor, and API Management in front. For the model, I'd default to Azure OpenAI. From the audit table, a request averages 1,800 prompt tokens and 45 output tokens, so a thousand requests a day is about 55 million input tokens a month: tens of dollars on a small model, against hundreds for an always-on GPU VM. The catch is that a new model invalidates the evaluation, so it has to pass the QA, injection and judge suites again, and a new embedding model needs a new index generation.

**Q10. What changes when you run several API replicas?**
> The admission gate is per process. With N replicas, each one's limit must be its share of model capacity, or the total can exceed the quota. If the limit must be exact, move it to a shared limiter such as Redis. The rate limiter has the same issue. The worker doesn't scale with the API, since index generations have a single writer. Rollback is independent for code, through Container Apps revisions, and for data, by reactivating the previous index generation.

**Q11. Why keep Qdrant instead of Azure AI Search?**
> Two things I built and measured depend on it. The access filter is inside every prefetch branch of one hybrid query, and the bilingual BM25 tokenizer took ID lookups from 35% to 86%. AI Search would replace both with its own security filters and analyzers, which would need the same evaluation again. At this corpus size one Qdrant node is enough. When the corpus or the ops burden grows, versioned index generations let me run AI Search side by side and switch over.

---

## 6. تمارين عملية (براك، وبدون AI)

1. **Little's law:** بـ 8 مستخدمين الـ throughput كان 56.7 في الدقيقة. احسب W المتوقع، وقارنو بالـ p50 المقاس (8.1 s). ليه الـ p50 ممكن يطلع أقل من المتوسط؟
2. **Coordinated omission:** عدّل `virtual_user` عشان يرسل طلب كل ثانية مهما حصل (open-loop). شغّلو بمعدل 1.2/ثانية، وبعدين 0.8/ثانية. شنو بيحصل للـ latency في الحالتين؟ وليه؟
3. **Gate واسع:** شغّل الـ API بـ `MAX_CONCURRENT_GENERATIONS=4` و Ollama لسه بـ `NUM_PARALLEL=2`. قيس الـ p95 والـ stage histograms. وين ظهر الانتظار؟ ولقيتو في الـ metrics ولا لا؟
4. **Percentile:** `percentile()` بيستخدم nearest-rank. بـ 96 طلب، أنهي index هو الـ p95؟ وكم طلب بيكون فوقو؟ ليه الـ p99 بـ 96 sample ما موثوق؟
5. **التكلفة:** خلي الطلب 5,000 في اليوم والـ prompt 4,000 token (corpus أكبر). احسب الـ tokens في الشهر. في أنهي نقطة الـ GPU VM بيبقى أرخص من الـ tokens؟ (استخدم أسعار حقيقية من الـ Pricing Calculator.)
6. **Multi-replica:** عندك 3 replicas وكل واحد gate = 2، والـ model quota بيستحمل 4 في نفس الوقت. شنو بيحصل في الـ peak؟ صمّم limiter مشترك بـ Redis، وفكّر شنو بيحصل لو replica مات وهو ماسك slot.
7. **Container:** شغّل `docker compose exec api id` و `ls -la /app/secrets`. بعدين جرّب تكتب في `/app/app`. ينفع؟ لو ينفع، كيف تخلي الـ filesystem read-only (`read_only: true` + tmpfs)؟

---

## 7. ملاحظات من مراجعة Codex

Codex لقى 17 ملاحظة (5 high، و 11 medium، و 1 low). 9 منها اتصلحت في الكود أو الـ compose أو القياس، و 8 اتعالجت في التصميم والوثائق (ADR-012 و DEPLOYMENT.md). **وملاحظة واحدة (13) كشفت bug حقيقي في السيرفر، ما في الوثائق بس.**

| # | الملاحظة | الحل | الدرس |
|---|---|---|---|
| H1 | limit ثابت لكل replica بيتضاعف مع الـ autoscaling، والـ concurrency ما بتفرض RPM/TPM حقين Azure OpenAI | budget مشترك (Redis) للـ requests والـ tokens لكل deployment، والـ gate المحلي بس كحماية، والـ 429 من upstream بيترجم لـ Retry-After | الوحدة الصح للـ limit هي وحدة الـ quota |
| H2 | Qdrant على Azure Files ما مدعوم (Qdrant محتاج block storage) | Qdrant Cloud أو VM/AKS بـ managed disk | راجع الـ storage requirements قبل ما ترسم الصندوق |
| H3 | APIM Basic v2 ما بيوصل لـ private backend، والـ ingress العام بيخلي الناس يتجاوزوا APIM | Standard v2 + internal ingress + allowlist للـ routes (من غير `/metrics`) + quotas بالـ `oid` | الـ edge control لازم يكون الطريق الوحيد |
| H4 | "نفس الـ image" بس الكود محتاج adapters (Azure OpenAI، JWKS، managed identity للـ DB، Blob) | قسم "Release prerequisites" في الـ ADR | الفرق بين infrastructure mapping و code readiness |
| H5 | الـ release order والـ rollback للـ index generation ناقصين | ترتيب جديد لما الـ generation يتغير، وفي الإنتاج serving setting منفصل + dual-write في فترة الـ rollback | الـ rollback للـ data أصعب من الـ code |
| M6 | الـ worker (uid 10001) ما بيقدر يكتب في `./data` حق الـ host | `user: HOST_UID:HOST_GID` للـ worker | الـ bind mounts والـ non-root بيتصادموا |
| M7 | `pg_isready` على الـ socket بينجح قبل ما الـ TCP يجهز (init server) | `-h 127.0.0.1` | الـ health check لازم يختبر نفس الطريق اللي الـ client بيستخدمو |
| M8 | "healthy" ما معناها الـ query path شغال (Qdrant TCP بس، الـ models، الـ fresh volume) | Qdrant `/readyz`، وخطوات الـ bootstrap، و smoke test | — |
| M9 | الـ API والـ worker بياخدوا الـ superuser حق الـ DB | اتوثق: محلي بس، وفي الإنتاج roles منفصلة بـ least privilege | — |
| M10 | "answers/min" بتحسب الـ abstentions | `http_200` و `answered` منفصلين، والـ status mix | الاسم لازم يقول بالظبط شنو بيتعد |
| M11 | الـ queue time مستنتج بالطرح، والـ retrieval p95 من mean | stage `queue` جديدة، و counts و bucket bounds، ورفض الـ scrape الفاشل والـ counter reset | قيس الحاجة مباشرة |
| M12 | الأوامر ما بتعيد إنتاج النتائج (rate limit، port، levels ناقصة) | كل ملف فيهو الـ command والـ server settings والـ elapsed، والـ docs فيها الأوامر الكاملة | الـ reproducibility جزء من النتيجة |
| M13 | الـ storm ما فيهو مجموعة مهذبة، و "كل الـ 503 فيها Retry-After" ما متسجل | **mixed test كشف إنو المهذبين اتجوعوا (5.9 ضد 41.3)**. الـ gate بقى يفرض الـ Retry-After، فبقت 32.9 ضد 4.0 | **المجموع ممكن يخبّي مشكلة توزيع** |
| M14 | body مش JSON أو Retry-After بصيغة تاريخ بيوقفوا الـ run | `ask_once` مشتركة بتعد الأخطاء وما بترفع exception، و parsing للتاريخ مع حدود | أداة القياس لازم ما تضيّع الـ run |
| M15 | الـ scheduled worker بيـ poll للأبد، والـ artifacts على disk محلي | `--drain`، و singleton، و Blob Storage | — |
| M16 | "البيانات في الـ region" بتعتمد على نوع الـ deployment | regional (Standard) deployment في region معتمدة، مش Global أو Data Zone | الـ data residency تفصيلة عقد، ما افتراض |
| L17 | الـ percentile فيهو off-by-one (p95 من 1..100 طلع 96) | `ceil(p·n/100) − 1`، وإعادة كل القياسات | — |

**الدرس الأكبر:** النسخة الأولى من PERFORMANCE.md كانت بتقول "الـ retry storm ما بيضر الشغل الحقيقي". كان صاح عن المجموع وغلط عن التوزيع. لو ما كان في review، كان النظام حيطلع للإنتاج والـ client الما بيحترم الـ Retry-After (مثلاً script كاتبو زول بسرعة) بياخد الـ GPU من الكل.

---

## 8. شنو الجاي

دي آخر milestone في الخطة. الجاي ملخص المشروع كامل للإنترفيو: القصة من البداية، والأرقام المهمة من كل milestone، والحاجات اللي ما تدّعيها.
