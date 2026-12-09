# مراجعة 01 — أساس الـ Ingestion (Days 01–07)

> **الهدف:** إنك تقدر تشرح الجزء دا من النظام **براك**، من غير ما تفتح الكود، وتدافع عن كل قرار فيهو قدام interviewer.
>
> **طريقة الاستخدام:**
> 1. اقرأ الأقسام من 1 لـ 4، وافتح الملفات المذكورة جنب كل مفهوم.
> 2. حل التمارين في قسم 6 **براك** وبدون AI. دي أهم حاجة في الملف.
> 3. بعداك نعمل جلسة: أنا بسألك أسئلة القسم 5 بالإنجليزي وإنت بتجاوب، وبنقيّم كل إجابة بالمستويات التحت.
>
> | المستوى | المعنى |
> |---|---|
> | 1 | بتعرّف المفهوم |
> | 2 | بتشرح ليه استخدمناهو في مقرن |
> | 3 | بتعدّل أو تكتب الكود بتاعو براك |
> | 4 | بتدافع عن الـ trade-offs، بتعرف الـ failure modes، وبتقترح بدائل |
>
> **المطلوب:** مستوى 3 أو أكتر في الأقسام 2.4 لـ 2.7، ومستوى 2 أو أكتر في الباقي.

---

## 1. الصورة الكبيرة

```mermaid
flowchart LR
    S[Knowledge sources<br/>15 docs, 3 sources] -->|connector + manifest| R[Registration<br/>hash, identity, version]
    R -->|raw bytes| A[(Artifact store<br/>content-addressed)]
    R -->|version + job<br/>one transaction| P[(PostgreSQL<br/>source of truth)]
    P -->|claim: SKIP LOCKED| W[Worker]
    A --> W
    W -->|parse + normalize| PA[Parsed artifact JSON]
    PA --> A
    W -->|fenced finalize| P
    P -.->|next: chunk, embed| Q[(Qdrant<br/>derived index)]
```

### الـ pitch في دقيقتين (احفظ الفكرة، ما تحفظ النص)

> "Muqran is a bilingual enterprise RAG system. Before retrieval I focused on a reliable **ingestion path**, because a RAG system is only as good and as fresh as its index.
> Source connectors discover documents. Each document has a **stable identity** separate from its **versions**, and versions are detected with SHA-256 content hashing, so re-syncing unchanged content is a no-op.
> Raw bytes go to a **content-addressed, immutable artifact store**, so a worker always processes exactly the snapshot that was registered, even if the source changes meanwhile.
> Registration writes the version and its job in **one transaction**. Workers claim jobs from a PostgreSQL queue with `FOR UPDATE SKIP LOCKED`, process outside any transaction, and finalize in a **fenced** transaction, so a worker whose job was recovered can't overwrite the new attempt.
> The pipeline is **staged and idempotent**: jobs pin a target stage, versions track the furthest stage reached, and each stage checkpoints its output. That lets me roll out new stages, like indexing, or re-embed with a new model through a backfill, without editing database state by hand.
> PostgreSQL is the source of truth; the vector index is **derived** and can be rebuilt."

---

## 2. المفاهيم، module بـ module

### 2.1 ليه RAG أصلاً؟ (Day 01)

| السؤال | الإجابة المختصرة |
|---|---|
| RAG ولا fine-tuning؟ | سياسات الشركة **بتتغير** وعايزين **citations** و**صلاحيات لكل مستند**. الـ fine-tuning بيعلّم الموديل *أسلوب أو سلوك*، لكن ما بيديك مصدر تستشهد بيهو، وما بيقدر يمسح معلومة لما الصلاحية تتسحب، وأي تحديث محتاج تدريب من جديد. RAG بيحدّث المعرفة بمجرد ما تعيد الـ index |
| RAG ولا API؟ | "رصيد إجازاتي كم؟" دي داتا **structured** وخاصة بالموظف، فبتتجاب من **API** للنظام المصدر. "سياسة الإجازات بتقول شنو؟" دا **مستند**، فبتتجاب بـ RAG |
| RAG ولا Agent؟ | "قدّم لي إجازة" دي **فعل** (action)، ومحتاجة agent مع صلاحيات وتأكيد من المستخدم. مقرن في نطاقو الحالي **read-only** |

**الـ fine-tuning مفيد متين؟** لما عايز تغيّر شكل المخرجات أو اللهجة، أو تعلّم الموديل مصطلحات المجال، أو تصغّر موديل. وممكن تجمعو مع RAG في نفس النظام.

### 2.2 الـ Architecture (Day 02)

**فصل الـ ingestion عن الـ query path** ([ADR-002](../adr/002-ingestion-execution.md))
- الـ ingestion **بطيء**: parsing و embeddings على GPU. والـ query **لازم يكون سريع**، وهدفنا p95 للـ retrieval أقل من ثانية.
- لو خليتهم في نفس الـ process، مستند PDF كبير ممكن يبطّئ ردود المستخدمين، وفشل في الـ parser ممكن يوقع الـ API.
- الفصل بيخليك تعمل scale لكل جزء براهو: الـ workers حسب حجم الـ backlog، والـ API حسب عدد المستخدمين.

**Modular monolith ولا microservices** ([ADR-006](../adr/006-deployment-architecture.md))
- 500 موظف، وحوالي 10 طلبات متزامنة، وفريق صغير. الـ microservices بتجيب network calls و distributed tracing و deployments كتيرة، وكل الجهد دا بدون فايدة حقيقية بالحجم دا.
- الـ monolith **المقسم لـ modules** بيدينا حدود واضحة في الكود: `ingestion/` و `retrieval/` و `generation/`. ولو احتجنا بعدين نفصل حاجة، الحدود موجودة.
- **الاستثناء:** الـ worker و الـ model runtime شغالين كـ process منفصل من البداية، لأنو طريقة الـ scaling ونوع الموارد البيحتاجوها مختلفة.

**PostgreSQL مصدر الحقيقة، و Qdrant مشتق منها** ([ADR-005](../adr/005-storage-strategy.md))
- PostgreSQL فيها **transactions و constraints**، وهي البتعرف أي version هو الـ active وأي job انتهى.
- Qdrant بيعمل **ANN search** وفلترة بالـ metadata، لكن ما فيهو transactions مشتركة مع Postgres.
- لو Qdrant ضاع أو اتلف بنعيد بناءهو من الـ parsed artifacts. ولو Postgres ضاعت ما في طريقة نعرف بيها أي داتا صاح.

### 2.3 الـ Data model (Day 04) — [DATA_MODEL.md](../DATA_MODEL.md)

```
knowledge_sources 1──* documents 1──* document_versions 1──* ingestion_jobs
                         documents.active_version_id ──> document_versions (composite FK)
```

- **Identity ≠ Version:** `HR-GDE-001` مستند واحد، ليهو version 1 و version 2. الـ citations والصلاحيات وتاريخ المستند بتتعلق بالـ identity. والمحتوى نفسو بيتعلق بالـ version.
- **`UNIQUE(source_id, external_id)`:** مصدرين مختلفين ممكن يكون عندهم نفس الـ ID، مثلاً `DOC-1` في SharePoint و `DOC-1` في Confluence، فالـ uniqueness لازم تكون على المستوى بتاع المصدر.
- **Composite FK** `(documents.id, active_version_id) → (document_versions.document_id, document_versions.id)`: الـ FK العادي على `active_version_id` بيتأكد إنو الـ version **موجود**. لكن الـ composite بيتأكد إنو الـ version دا **تابع لنفس المستند**. يعني الـ DB نفسها بتمنع إنو مستند الإجازات يشاور على version من مستند الـ IT.
  > ودا السبب الخلى الـ join في السكربت يفشل بـ `AmbiguousForeignKeysError` يوم Day 07: بين الجدولين في **علاقتين**، فـ SQLAlchemy ما بتقدر تخمّن تستخدم ياتها.
- **الـ check constraints** في الـ DB، ما في الكود بس: أي تطبيق تاني، أو أي حد بيكتب SQL يدوي، برضو مجبور يلتزم بيها.

### 2.4 Transactions: `flush` و `commit` و `rollback`

دي أكتر حاجة التقرير قال إنها **ما اتفهمت**، فركّز فيها.

| العملية | بتعمل شنو |
|---|---|
| `session.add(obj)` | تحط الـ object في الـ session بس، ولسه ما في أي SQL اتبعت |
| `session.flush()` | ترسل الـ SQL للـ DB **جوه الـ transaction**. الـ constraints بتتفحص هسي، والـ IDs الافتراضية بتتولد. لكن **مافي حد تاني بيشوف التغيير** |
| `session.commit()` | تنهي الـ transaction. التغييرات بقت **دائمة** وبيشوفها الكل |
| `session.rollback()` | تلغي كل حاجة حصلت من بداية الـ transaction، بما فيها الـ flushes |

**ليه بنعمل `flush()` جوه الـ services؟** في [registration.py](../../app/ingestion/registration.py) بنحتاج `document.id` عشان ننشئ الـ version، وبنحتاج `version.id` عشان ننشئ الـ job. الـ `flush` بيدينا الـ IDs دي **بدون ما يعمل commit**. وبكدا الـ document والـ version والـ job بيتسجلوا كلهم مع بعض أو ما بيتسجل ولا واحد فيهم (atomic). **والـ commit قرارو عند الـ caller**، وهنا الـ caller هو `synchronize_source`، وبيعمل transaction واحدة لكل مصدر.

**النمط `with Session(engine) as session, session.begin():`** بيعمل commit لو البلوك خلص عادي، و rollback لو حصل exception.

**تجربة بتشوفها بعينك:** أي test بيستخدم `db_session` في [conftest.py](../../tests/conftest.py) شغال جوه transaction بتترجع في الآخر (rollback). عشان كدا الـ tests ما بتوسّخ قاعدة البيانات، ودا اسمو **transaction-based test isolation**.

### 2.5 الـ Synchronization والـ idempotency (Day 05)

- **Idempotent** يعني إنك لو شغّلت العملية مرتين بتطلع نفس النتيجة. شغّل `sync_sources` مرتين: في المرة التانية الـ hash بيكون نفسو، فالنتيجة `unchanged`، وما بيتعمل version ولا job جديد.
- **ليه SHA-256 وما `modified_at`؟** التاريخ بيتغير لو فتحت الملف وحفظتو بدون أي تعديل، ومرات ما بيتغير لو الملف اتنسخ. الـ hash مربوط **بالمحتوى نفسو**.
- **الـ row lock** (`with_for_update` على الـ document) بيمنع اتنين sync يعملوا نفس رقم الـ version لمستند واحد.
  - **فيهو ثغرة:** مستند **لسه ما موجود** ما عندو صف تقفلو. لو حصلت محاولتين تسجيل في نفس الوقت، الـ `UNIQUE` constraint بتمنع التكرار، لكن واحدة من العمليتين بتفشل بـ `IntegrityError`، والكود ما بيتعامل معاها بشكل لطيف. دي Issue B في التقرير.
- **حاجات ما مغطاة:** حذف مستند من المصدر (Issue E)، وتغيير الصلاحيات بدون ما المحتوى يتغير (Issue D). الاتنين **مهمين للأمان**، ورجعتهم في Day 16.

### 2.6 الـ Artifact store (Day 06) — [local.py](../../app/storage/artifacts/local.py)

- **Content-addressable:** اسم الملف هو الـ SHA-256 بتاع محتواهو، فـ:
  - نفس المحتوى بيتخزن مرة واحدة بس (dedup).
  - أي تلف بيتكشف وقت القراءة، لأنو الـ hash ما بيطابق الاسم.
  - الملف immutable: مافي طريقة "تعدّل" فيهو، لأنو أي محتوى جديد بيكون ليهو اسم جديد.
- **ليه immutable؟** الـ worker ممكن يشتغل بعد ساعة من الـ sync، وفي الفترة دي المستند في المصدر ممكن يكون اتغير. لكن الـ worker لازم يعالج **نفس الـ snapshot الاتسجل** مع الـ version، وإلا الـ version بيكون مكتوب فيهو hash لمحتوى مختلف عن المحتوى الاتعالج.
- **النشر الـ atomic:** بنكتب في ملف مؤقت، بعدها `fsync`، بعدها `os.link(temp, final)`.
  - الـ `link` **بيفشل لو الملف موجود**، يعني ما بيكتب فوق ملف موجود. وفي نفس الوقت الملف ما بيظهر إلا وهو كامل.
  - (Day 07) لو الملف الموجود في المسار **تالف** ونحن عندنا البايتات الصاح، بنستبدلو بـ `os.replace`، ودي برضو atomic.
- **مشكلة الـ orphans (Issue F):** الملف بينكتب **قبل** الـ commit. فلو الـ transaction فشلت بيفضل ملف ما في حاجة بتشاور عليهو. الضرر الوحيد إنو بياخد مساحة، والحل garbage collection بيمسح الملفات الما ليها reference.
  - **ليه ما نكتب الملف بعد الـ commit؟** لأنو كدا ممكن يبقى عندنا صف في الـ DB بيشاور على ملف **مافي**، ودا أسوأ بكتير.
  - القاعدة: **"اكتب البيانات الأول، وبعدها اكتب المؤشر عليها"**.

### 2.7 الـ Queue والـ Worker (Days 06–07) — [jobs.py](../../app/ingestion/jobs.py) و [worker.py](../../app/ingestion/worker.py)

**`SELECT ... FOR UPDATE SKIP LOCKED`**
- `FOR UPDATE`: بيقفل الصف، فأي transaction تانية عايزة تقفلو بتنتظر.
- `SKIP LOCKED`: بدل ما تنتظر، بتتخطى الصف المقفول وتاخد الصف البعدو.
- **النتيجة:** N workers ممكن يسحبوا jobs مختلفة في نفس الوقت، بدون ما يقيفوا ينتظروا بعض وبدون ما اتنين ياخدوا نفس الـ job.
- **ما بيضمن:** ترتيب صارم (FIFO)، ولا إنو الـ job يتنفذ مرة واحدة بالظبط.

**التقسيم لتلاتة transactions**
1. **Claim:** transaction قصيرة. الـ status بيبقى `running`، و `attempt_count += 1`، وبعدها **commit**.
2. **Work:** القراءة والـ parsing بتحصل **بدون أي transaction مفتوحة**. ليه؟ لو خليت الـ transaction مفتوحة وقت parsing بياخد 5 دقايق، بتمسك connection من الـ pool كل الفترة دي، وبتمسك row locks، وبتمنع الـ VACUUM ينضف.
3. **Finalize:** transaction فيها **fencing**.

**الـ at-least-once**
- لو الـ worker وقع بعد ما الـ claim اتعمل ليهو commit، الـ job بيفضل `running`. بعد الـ timeout (5 دقايق) بيرجع `retrying` عن طريق `recover_stale_jobs`، و worker تاني بيشتغل فيهو.
- يعني نفس الشغل ممكن يتنفذ **أكتر من مرة**، ودا اسمو **at-least-once**. عشان كدا كل خطوة لازم تكون **idempotent**.

**الـ fencing token**
- السيناريو: worker A أخد الـ job في المحاولة 1، وعلّق شوية، مثلاً GC pause أو الشبكة وقفت. الـ timeout حصل والـ job اتعمل ليهو recover، و worker B أخدو في المحاولة 2. بعد كدا A صحى وعايز يسجّل النتيجة.
- الحل: الـ finalize بيبحث عن الـ job بشرط `status='running' AND attempt_count = <رقم المحاولة البحملها الـ worker>`. A بيحمل الرقم 1، لكن الـ DB فيها 2، فـ A بيرجع `ownership_lost` وما بيكتب أي حاجة.
- **الـ attempt_count هنا هو الـ fencing token.** والـ `FOR UPDATE` في `get_owned_running_job` بيضمن إنو الفحص والكتابة يحصلوا كوحدة واحدة.
- **حدودو:** بيحمي الكتابة في Postgres بس. لكن لو A كتب في Qdrant قبل ما يفحص، الكتابة دي ما بتتمنع، ودي بنحلها في Day 15. وبرضو مافي heartbeat: لو parsing صاح أخد أكتر من 5 دقايق، الـ job بيتعمل ليهو recover وهو لسه شغال. الـ fencing بيخلي دا آمن، لكن الشغل البيتعمل بيضيع.

**ليه exactly-once مستحيل هنا؟** الـ worker ممكن يقع **بعد** ما الـ finalize اتعمل ليهو commit و**قبل** ما الـ log يتكتب، أو قبل أي side effect تاني. ما في نظام موزع بيضمن exactly-once للـ side effects من غير ما تكون العملية idempotent. الحل العملي: **at-least-once + idempotency = exactly-once في الأثر النهائي.**

### 2.8 Day 07: الـ parsing والـ pipeline بالمراحل — [ADR-007](../adr/007-ingestion-job-lifecycle.md)

**الـ parsing**
- كل مستند بيتحول لـ blocks، وكل block عندو نوع (heading أو paragraph أو table) و `section_path` و `page_number`.
- ليه ما نطلّع نص خام وخلاص؟ لأنو الـ **chunking** محتاج يعرف حدود الأقسام، والـ **citations** محتاجة "قسم كذا، صفحة كذا".

**الـ normalization المحافظ**
- NFC، وتوحيد الـ whitespace، وشيل الحروف المخفية: zero-width space و soft hyphen و BOM.
- **ما بنشيل التشكيل، وما بنوحّد الهمزات والألف.** دي قرارات بتأثر على الـ retrieval، وحنعملها بعد ما نقيس أثرها.
- كل الـ normalization ليها version (`NORMALIZATION_VERSION`)، عشان نعرف كل artifact اتعمل بأي قواعد.

**المشكلة الحليناها اليوم**
- الـ job كان بيبقى `completed` بعد الـ parse، والـ version بيفضل `pending`.
- لما نضيف الـ indexing بعدين، ما حيكون في jobs نشغّلها، إلا لو عدّلنا الـ DB يدوي.

**الحل: state machines اتنين**

| | بيمثل شنو | الحالات |
|---|---|---|
| `job.status` | **طلب التنفيذ** | pending → running → completed / retrying / failed |
| `job.target_stage` | المرحلة الـ job المفروض يوصلها، ومثبتة من لحظة ما الـ job اتعمل | `parsed` (و `indexed` قدام) |
| `version.processing_status` | **البيانات نفسها**: أبعد مرحلة وصلتها | pending → parsed → indexed، أو failed |

- **Checkpoint:** لو `parser_name` و `parser_version` و `normalization_version` متطابقين والـ artifact بيتقري، بنتخطى الـ parse. ولو غيّرت نسخة الـ parser، الـ parse بيتعاد براهو.
- **Backfill:** `enqueue_backfill --target indexed` بيعمل jobs لكل version لسه ما وصل المرحلة دي. ودي نفس الطريقة البنعمل بيها **re-embed** لما نغيّر الـ embedding model.
- **Partial unique index:** job **نشط** واحد بس لكل version. الـ backfill بيستخدم `ON CONFLICT DO NOTHING`، فلو اتشغّل مرتين في نفس الوقت ما بيحصل تكرار.
  > **ملاحظة Codex:** الشرط بتاع الـ index كان مكتوب بـ parameters. PostgreSQL ما بتقدر تربط الـ conflict بـ partial index إلا لو الشرط **ظاهر وقت الـ planning**، فلازم يكون literal. ودي معلومة PostgreSQL عميقة، وممتازة لو ذكرتها في الإنترفيو.
- **Permanent ولا transient:**
  - الـ parsing دالة **deterministic** على بايتات **immutable** بـ parser نسختو **ثابتة**. فلو فشل مرة حيفشل في كل مرة، ومافي فايدة نعيدو.
  - الملف المفقود ممكن يكون سببو إنو الـ storage ما اتركّب لسه، فبنعيد المحاولة.
  - الـ `MemoryError` بنعيدو، لأنو worker تاني ممكن تكون عندو موارد أكتر.

---

## 3. القرارات والـ trade-offs (جدول للمذاكرة السريعة)

| القرار | البديل | ليه اخترناهو | متين نغيّرو |
|---|---|---|---|
| Postgres كـ queue | RabbitMQ / Azure Service Bus | الـ DB أصلاً موجودة، والـ version والـ job بيتسجلوا في **نفس الـ transaction** (ودا بيوفّر علينا transactional outbox) | throughput عالي (آلاف الـ jobs في الثانية)، أو مستهلكين كتار لنفس الحدث، أو الـ polling بقى بيضغط على الـ DB |
| Local CAS | S3 / Azure Blob | بسيط ومجاني ومناسب للتطوير | لما يكون في workers على أكتر من جهاز، أو محتاجين backup و lifecycle policies |
| Job واحد بمراحل | job لكل مرحلة | حجمنا من 200 لـ 500 مستند، فما محتاجين scaling منفصل لكل مرحلة | لما الـ embedding (GPU) والـ parsing (CPU) يحتاجوا يعملوا scale كل واحد براهو |
| Pre-filter بالصلاحيات | post-filter | البيانات الما مسموحة **ما بتدخل context الـ LLM أصلاً** | ما نغيّرو. الـ post-filter ممكن نضيفو كطبقة حماية تانية فوقو |
| فشل الـ parse دائم | نعيد كل حاجة | ما نضيّع محاولات في حاجة ما حتنجح، ونعرّفها بسرعة | لو parser طلع non-deterministic، مثلاً OCR شغال بـ timeout |

**سؤال فخ:** "ليه كل التعقيد دا لـ 500 موظف؟"
- إجابة **قوية:** "الـ versioning والـ immutability ما معمولين عشان الـ scale. معمولين عشان **الصحة والمراجعة (auditability)**. لو موظف اشتكى إنو النظام أداهو سياسة قديمة، لازم أقدر أثبت أي version اتستخدم. لكن الـ Postgres queue نفسو أبسط من broker، والـ monolith أبسط من microservices، يعني بسّطت في المكان الما محتاج تعقيد."
- إجابة **ضعيفة:** "عشان دي الـ best practice."

---

## 4. حاجات **ما تدّعيها** في الإنترفيو

- النظام **لسه ما permission-aware**. الـ access groups ما اتخزنت وما بتتفرض في أي مكان.
- **مافي retrieval ولا generation حتى هسي.** الموجود ingestion بس.
- الـ tests بتثبت إنو **السلوك صحيح**، لكن ما بتثبت **جودة الـ RAG**.
- الـ corpus الحالي صغير جداً: 65 block وحوالي 5,000 حرف. ما بنفع نطلع منو أرقام retrieval لها معنى.
- قول بوضوح شنو **أنت** عملتو. مثلاً: "the mentor proposed X, I validated it by Y, and I changed Z". الأمانة دي بتكسب ثقة الـ interviewer.

---

## 5. أسئلة الإنترفيو (اكتب إجابتك قبل ما تشوف الإجابة النموذجية)

<details><summary><b>Q1. When would you choose RAG over fine-tuning?</b></summary>

When knowledge changes often, answers need citations, and access must be enforced per document. Fine-tuning bakes knowledge into weights: there is no citation, no per-user access control, no way to delete one fact, and every update needs retraining. Fine-tuning fits behavior, format or domain style, and it can be combined with RAG.
</details>

<details><summary><b>Q2. Why separate ingestion from query processing?</b></summary>

They have different latency and resource profiles. Ingestion is slow, batchy, GPU and CPU heavy, and can fail on bad documents. Queries are latency-sensitive. Separating them isolates failures, so a bad PDF can't crash the API, and lets each scale independently.
</details>

<details><summary><b>Q3. Which store is the source of truth, and how do you keep PostgreSQL and Qdrant consistent?</b></summary>

PostgreSQL is the source of truth. Qdrant is a derived index that can be rebuilt from parsed artifacts. There is no distributed transaction, so: write vectors first (staged, tagged with the version id), then atomically flip `active_version_id` in Postgres, and filter queries by active version. A failure before the flip leaves invisible orphans that get garbage-collected. Periodic reconciliation compares both stores. (Day 15 implements this.)
</details>

<details><summary><b>Q4. How do you detect updates without reprocessing unchanged files?</b></summary>

SHA-256 of the content, compared with the latest version's hash. Same hash means `unchanged`: no version, no job. Unlike mtime, it is tied to the content itself.
</details>

<details><summary><b>Q5. What is idempotency, and where does your pipeline rely on it?</b></summary>

Same operation, same result, no extra side effects when repeated. Sync (hash comparison), artifact puts (content-addressed), parse stage (checkpoint reuse), backfill (`ON CONFLICT DO NOTHING`). It is required because delivery is at-least-once.
</details>

<details><summary><b>Q6. Why immutable raw artifacts?</b></summary>

The worker must process exactly the snapshot that was registered, even if the source changes in the meantime. Immutability also gives reproducibility (re-parse old versions), auditability, integrity checks and deduplication.
</details>

<details><summary><b>Q7. Artifact write succeeds but the DB transaction fails. What happens?</b></summary>

An orphan file: harmless but wasted space, and later GC removes unreferenced files. The opposite order (commit first, then write) is worse, because the DB would point at a file that doesn't exist. Rule: write the data, then the pointer.
</details>

<details><summary><b>Q8. flush vs commit vs rollback?</b></summary>

`flush` sends SQL inside the open transaction (constraints checked, IDs generated, invisible to others). `commit` makes it durable and visible. `rollback` discards everything since the transaction began, including flushed changes. Services flush so the caller controls the transaction boundary.
</details>

<details><summary><b>Q9. How do you prevent two workers from claiming the same job? What does SKIP LOCKED guarantee?</b></summary>

`SELECT ... FOR UPDATE SKIP LOCKED LIMIT 1`. The row lock is held until the claim commits, and other workers skip locked rows instead of blocking. It guarantees no two concurrent claim transactions get the same row. It does **not** guarantee strict FIFO order or exactly-once processing.
</details>

<details><summary><b>Q10. A worker crashes right after committing its claim. What happens?</b></summary>

The job stays `running`. After the timeout, `recover_stale_jobs` moves it to `retrying`, or `failed` if attempts are exhausted, and another worker reprocesses it. That makes delivery at-least-once.
</details>

<details><summary><b>Q11. What is a fencing token, and why do you need it?</b></summary>

A monotonically increasing number that identifies the current owner; here it is `attempt_count`. A slow worker from attempt 1 that wakes up after recovery can't finalize, because the DB now says attempt 2. Without it, a stale worker could overwrite newer results or complete a job someone else is processing.
</details>

<details><summary><b>Q12. Can you guarantee exactly-once processing?</b></summary>

No. A crash can always happen between the side effect and recording it. I guarantee at-least-once delivery plus idempotent, fenced stages, which gives an exactly-once *effect* on the state that matters.
</details>

<details><summary><b>Q13. Which failures should be retried?</b></summary>

Transient ones: network, storage unavailable, DB blips, OOM. Not permanent ones: unsupported format, corrupted snapshot, unparseable file, because parsing is deterministic on immutable bytes with a pinned parser. Permanent failures fail immediately and are excluded from automatic backfills.
</details>

<details><summary><b>Q14. You add an indexing stage. How do already-parsed documents get indexed?</b></summary>

Jobs pin their target stage, and versions track the furthest stage reached. Deploy, then run `enqueue_backfill --target indexed`. The parse checkpoint is reused, so only the new stage runs. Re-embedding with a new model works the same way.
</details>

<details><summary><b>Q15. Why preserve headings, sections and tables when parsing?</b></summary>

Structure-aware chunking (don't split mid-section, keep tables whole), better retrieval context (prefix chunks with their section path) and precise citations (section and page).
</details>

<details><summary><b>Q16. Limits of PDF extraction, especially for Arabic?</b></summary>

PDFs store glyphs and positions, not semantics. Expect broken reading order (RTL and mixed bidi text), detached diacritics, ligature and presentation-form characters, multi-column and table layouts, and headers or footers mixed into the text. Scanned PDFs have no text at all and need OCR.
</details>

<details><summary><b>Q17. How did you choose the normalization strategy?</b></summary>

Conservative and versioned: NFC, whitespace cleanup, removing invisible characters, keeping diacritics, hamza and alef variants and digits. Aggressive Arabic normalization can help recall but changes meaning and citations, so it is a retrieval-time decision to be measured, not assumed.
</details>

<details><summary><b>Q18. Unit vs integration tests, and when do you mock?</b></summary>

Unit tests check logic in isolation (normalization, hashing). Integration tests run against real components (Postgres locking, constraints). SKIP LOCKED, constraints and transactions **can't** be meaningfully mocked, so I use a real test DB. I mock to simulate rare events (a crash during finalization, a stale worker) or slow external services.
</details>

<details><summary><b>Q19. You have 140 passing tests. Is the RAG accurate?</b></summary>

No. Tests verify software behavior. RAG quality needs a labeled evaluation set and metrics: Recall@K and MRR for retrieval, faithfulness and correctness for answers. Story: one of our tests was passing **without testing anything**, because its branches were inverted. Passing tests prove only what they actually assert.
</details>

<details><summary><b>Q20. Modular monolith vs microservices?</b></summary>

See section 2.2. Team size and load don't justify distributed complexity. Module boundaries keep a future split possible, and the worker and model runtime are already separate processes.
</details>

---

## 6. تمارين عملية (براك، وبدون AI)

> الغرض منها يقفل **Gap 6** في التقرير: إنك تحل وتدبق براك.

1. **ارسم الـ architecture من ذاكرتك** على ورقة، وبعدين قارنها بالرسم في قسم 1. اكتب **3 failure modes** وكيف النظام بيتعامل مع كل واحد.

2. **توقّع وبعدين اتأكد.** قبل ما تشغّل أي حاجة، اكتب توقعك: لو مسحت ملف الـ raw artifact بتاع version، وبعدين شغّلت الـ worker 4 مرات، الـ return values حتكون شنو؟ وحالة الـ job والـ version في الآخر حتكون شنو؟ بعدين قارن توقعك بـ `test_worker_exhausts_retry_limit` في [test_worker.py](../../tests/test_worker.py).

3. **اكتب test براك:** PDF ما فيهو نص، يعني صفحة فاضية، لازم يفشل `failed` من **أول محاولة** وما يتعاد. ممكن تستعين بـ `test_worker_fails_malformed_docx_permanently`. ولتعمل PDF فاضي: `pymupdf.open()` ثم `new_page()` ثم `tobytes()`.

4. **اصطاد الـ bug.** دا الكود القديم بتاع test الـ fencing:
   ```python
   if processing_fails:
       return worker.processor.process(content, mime_type, language)
       raise RuntimeError("Old worker processing failed")
   ```
   اشرح: ليه الـ test كان بينجح في الحالتين؟ وأي سلوك كان **ما متختبر**؟

5. **SQL براك:** اكتب query بتطلع لكل مستند: `external_id`، وآخر version number، و `processing_status` بتاعو، وحالة آخر job اتعمل ليهو. ركّز على الـ join بين `documents` و `document_versions`، لأنو في foreign key اتنين بيناتهم.

6. **تصميم:** مستند اتسحبت صلاحيتو من HR. **ما عدّلنا المحتوى**، اتغيّر الـ access group بس. حالياً sync ما بيكتشف التغيير دا. صمم الحل في نص صفحة: محتاج تخزّن شنو؟ ومتين؟ وكيف الـ index يتحدّث؟

---

## 7. شنو الجاي بعد المراجعة

حسب التقرير وحسب الحالة الحقيقية للنظام:
1. **Corpus أكبر:** مستندات أطول، وجداول، وسياسات متضاربة، و versions قديمة، و PDF و DOCX حقيقيين، و **eval set فيهو أسئلة ومعاها إجاباتها الصاح**. بدون دا أي رقم retrieval ما ليهو معنى.
2. **Vertical slice كامل:** chunking، ثم embeddings، ثم Qdrant، ثم retrieval، ثم LLM، ثم إجابة فيها citations، ثم قياس الجودة.
3. بعدها نضيف: hybrid search، و reranking، و version activation، و permissions.
