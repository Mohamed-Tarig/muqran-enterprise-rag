# مراجعة 04 — الـ Generation والـ Citations وتقييم الإجابات (Milestone 04)

> **الهدف:** إنك تقدر تشرح كيف بيتحوّل الـ retrieval لإجابة موظف يقدر يعتمد عليها، وتدافع عن كل ضمان: ليه الإجابة من غير citation بتتلغي، وكيف بنكشف رقم مخترع، وليه الـ LLM judge لوحده ما كفاية، وكيف بتعرف إنو 8B أحسن من 4B فعلاً.
>
> **طريقة الاستخدام:** زي المراجعات القبلها. اقرأ من 1 لـ 4، وحل التمارين في 6 براك، وبعدين خلّي الـ AI يسألك أسئلة 5.
>
> **المطلوب:** مستوى 3 أو أكتر في 2.2 و 2.3 و 2.5 و 2.6، ومستوى 2 أو أكتر في الباقي.

---

## 1. الصورة الكبيرة

```mermaid
flowchart LR
    Q[سؤال + groups] --> R[Retriever<br/>ACL + guard]
    R -->|ما في نتائج| NF[not found ثابت<br/>بدون LLM]
    R -->|top 6| C[Context<br/>header فيهو النوع والسلطة والتاريخ]
    C --> L[qwen3:8b<br/>JSON schema]
    L --> V[Validation في الكود<br/>citations, أرقام, uncited]
    V --> A[إجابة + citations + warnings]
    A --> E[Eval: 128 سؤال<br/>key facts, abstention, stale, leaks, judge]
```

### الـ pitch في دقيقتين

> "On top of permission-aware retrieval, I built the answer layer of the RAG system around one principle: **guarantees live in code, not in the prompt**. The local model, qwen3 8B on a 12 GB GPU, returns schema-constrained JSON: a status, an answer and the numbers of the passages it cites. Every passage is labelled with its document type and authority, so the model can prefer a policy over an outdated FAQ. Then the service validates the output: citations must refer to passages it was shown, an answer without a valid citation is replaced by 'not found', every number in the answer must appear in a cited passage or the answer is withheld, and an abstention always uses a fixed message. If retrieval returns nothing, the LLM is never called.
> I evaluated end to end on 128 questions, with deterministic metrics first — key facts, stale values, grounding, leaks — and an LLM judge for what strings can't check. I validated the judge by hand on a sample. 8B beat 4B on judged correctness, 83% vs 59%, and a paired test says that gap is real, p < 0.001. It abstained correctly on every unanswerable and restricted question, with zero leaks and zero unauthorized citations, at about 1.9 seconds. The remaining failures are mostly retrieval, not generation, which sets up hybrid search as the next step."

---

## 2. المفاهيم

### 2.1 الـ Structured output — [llm.py](../../app/generation/llm.py) و [prompts.py](../../app/generation/prompts.py)

بدل ما الموديل يكتب نص حر وجواهو `[1]`، بنديهو **JSON schema** عن طريق `format` في Ollama:

```json
{"status": "answered | conflict | insufficient_evidence", "answer": "...", "citations": [2, 5]}
```

- الـ citations **حقل منفصل**، فما بتضيع وسط الكلام، وما محتاجين regex.
- الـ status **قرار صريح**. الموديل لازم يقول "ما لقيت" بدل ما يلف ويدور.
- الـ decoding نفسو مقيّد بالـ schema (constrained decoding)، فالـ JSON دايماً صالح.

**التحدي الحقيقي:** الـ qwen3:4b مرة دخل في loop وفضل يكتب JSON لغاية الـ timeout (180 ثانية). الحل: `num_predict` (حد أقصى للـ tokens)، و timeout 120 ثانية، وأي `GenerationError` بيرجع "not found" بدل error page. **الفشل الآمن أحسن من الفشل المزعج.**

### 2.2 الـ Authority labels — [context.py](../../app/generation/context.py)

كل passage عندو header:

```text
[1] سياسة الإجازات | HR-POL-001 v2 | type: policy (official) | effective: 2026-10-01
```

- **official** = policy, procedure, authority_matrix, …
- **guidance** = guide, runbook, knowledge_article
- **summary** = handbook, faq

الـ `document_type` **metadata من المصدر** (زي content type في SharePoint). بيتخزّن في Postgres وبيتنسخ للـ Qdrant payload.

**التجربة اللي برّرت القرار:** نفس الموديل، نفس السؤال عن أيام الإجازة. من غير labels جاوب **22** (الـ handbook القديم)، ومع الـ labels جاوب **25** (السياسة). الموديل ما بيقدر يحترم السلطة لو إنت ما قلت ليهو منو السلطة.

**الـ conflict** = مستندين **official** ساريين بيقولو حاجتين مختلفات. هنا الموديل ما بيختار، بيعرض الاتنين. (FAQ ضد policy ما conflict، دا stale source، والـ policy بتغلب.)

### 2.3 الضمانات في الكود — [service.py](../../app/generation/service.py)

| الضمان | كيف |
|---|---|
| ما في دليل؟ ما في LLM | retrieval فاضي (حتى لو بسبب الصلاحيات) → "not found" ثابت |
| الـ citations حقيقية | الرقم لازم يكون من الـ passages المعروضة، والغلط بيتشال ويتسجل |
| ما في إجابة بدون مصدر | `answered` بدون citation صالحة → "not found" (`uncited_answer_suppressed`) |
| الأرقام ليها أصل | كل رقم في الإجابة لازم يكون في passage **مستشهد بيهو** (بدون رقم النسخة) أو في السؤال، وإلا الإجابة **ما بتطلع** (`ungrounded_numbers`) |
| الامتناع ثابت | `insufficient_evidence` دايماً بالرسالة الثابتة، ما بنعدّي كلام الموديل |
| التعارض مثبت | `conflict` لازم يستشهد بمستندين official مختلفين |
| الصلاحية لحظة الإطلاق | بعد الـ generation بنراجع صلاحية الـ passages المستشهد بيها تاني |
| اللغة | بنكشف لغة السؤال ونطلب الإجابة بيها |

**ليه الأرقام بالذات؟** في سياسات الشركات، الغلط الأخطر هو مبلغ أو مدة غلط: "تقدر ترحّل 5 أيام" بدل 10. الـ check دا deterministic وببلاش (ما محتاج LLM تاني).

**درس من الشغل:** في البداية "HR-POL-005" طلع كرقم ungrounded لأنو الموديل نقل الـ ID من الـ header. الحل: نتحقق ضد الـ passage **المعروض كامل** (header + نص)، مش النص بس. والأرقام الملصوقة في حروف لاتينية (زي `E-403`) ما بتتحسب أرقام.

**القيود:** الـ check دا **ما برهان**. رقم صحيح من صف غلط في جدول بيعدّي. لكن في التقييم كشف حالات حقيقية: 4B نقل رقم من chunk واستشهد بـ chunk تاني من نفس المستند.

### 2.4 النص في الـ passages بيانات، مش أوامر

الـ passages بتتبعت للموديل كـ **JSON** (`json.dumps`)، فمستند ما بيقدر يزوّر بداية passage تاني أو header رسمي، لأنو الـ quotes والأسطر جواهو بتتعمل ليها escape. والـ prompt بيقول للموديل: أي تعليمات جوة الـ passages تجاهلها. دا **طبقة أولى بس** ضد الـ prompt injection، لأنو الموديل لسه ممكن يتأثر بالمعنى. القياس الحقيقي في milestone الأمان. ما تقول في الإنترفيو إنو الـ system محمي من الـ injection.

### 2.5 تقييم الإجابات — [metrics.py](../../eval/answers/metrics.py)

القاعدة: **deterministic أول، والـ LLM judge للباقي بس.**

| المقياس | الفكرة |
|---|---|
| Key facts | أرقام الإجابة المرجعية ∩ أرقام الـ evidence − أرقام السؤال. لازم كلها تكون في الإجابة |
| Stale values | أرقام موجودة في الـ distractor بس (FAQ قديم، version قديم). لو ظهرت = الموديل أخد من المصدر الغلط |
| Abstention | الأسئلة اللي ما ليها إجابة (أو ممنوعة على المستخدم) لازم `insufficient_evidence` |
| False abstention | الثمن بتاع الحذر: كم سؤال ليهو إجابة قلنا فيهو "ما لقيت" |
| Leaks | أرقام من مستندات ممنوعة على المستخدم ظهرت في الإجابة |
| Judge | `correct / partially_correct / incorrect`. الـ judge بيكتب السبب **قبل** الحكم |

**bug اتكشف في الـ metric نفسو:** الإجابة المرجعية لـ Q102 كانت بتقول "(الـ FAQ لسه بيقول 5 أيام)". الكود كان بيعتبر أي رقم في المرجع مسموح، فالـ 5 بقت "مسموحة"، و 4B جاوب 5 أيام وما اتحسب stale. الحل: الـ stale values ما بتستخدم المرجع كـ allow-list. **المرجع البيشرح الغلط ممكن يخفي الغلط.** و test جديد بيثبت دا.

**bug تاني:** run بدون judge كان بيطلع "correct (judge): 0.0". رقم صفر وهمي أخطر من "ما اتقاس". هسي بيطلع `null`.

### 2.6 هل الـ judge ينفع يتصدّق؟ — [judge.py](../../eval/answers/judge.py)

مشاكل الـ LLM judge المعروفة:

1. **Self-preference:** هنا الـ judge هو نفسو qwen3:8b، الـ generator. ممكن يفضّل أسلوبو.
2. **Verbosity bias:** بيحب الإجابات الطويلة. شفناها: "SAR 450" لوحدها اتحكم عليها `partially_correct`، والـ 4B بيجاوب باختصار.
3. **الـ judge ما بيشوف الـ passages**، بس السؤال والمرجع والإجابة. فهو بيقيس الصحة مش الـ faithfulness.

كيف خففنا:

- **فحص يدوي:** 20 حكم عشوائي (10 لكل موديل)، والـ 20 كلهم صاح.
- **المقاييس الـ deterministic ماشة في نفس الاتجاه:** key facts و stale و grounding كلهم بيقولو 8B أحسن.
- **McNemar** على مستوى السؤال: في الـ run الأخير 28 سؤال 8B بس جابو صاح، و 2 بس 4B، و p < 0.001 (قبل مراجعة Codex كانت 16 مقابل 4، و p = 0.012).

---

## 3. القرارات والـ trade-offs

| القرار | البديل | ليه | التكلفة |
|---|---|---|---|
| JSON schema | نص حر مع `[1]` | الـ citations ما بتضيع، والـ status صريح | أي سؤال محتاج إجابة طويلة منسقة أصعب |
| Authority labels في الـ prompt | نشيل الـ FAQ لو في policy | ما بنخفي معلومات. الـ FAQ ممكن يغطي حالات ما في السياسة | بنعتمد على إنو الموديل يحترم الـ labels (8B عمل كدا، 4B مرة لا) |
| Uncited → not found | نعرض الإجابة مع تحذير | الموظف ما بيقدر يتأكد من كلام بدون مصدر | false abstention (0.9% في 8B، 15% في 4B) |
| Number grounding في الكود | LLM تاني يتحقق | ببلاش، وبيغطي أخطر نوع غلط | ما بيكشف رقم صح من مكان غلط |
| موديل محلي | GPT-4 أو Claude | مستندات الشركة ما بتطلع برة الشبكة | الجودة محدودة بالـ GPU. الـ interface (`ChatModel`) بيسمح بالتبديل بعد قرار data classification |
| qwen3:8b | qwen3:4b | أصح بشكل significant، وأحسن بكتير في العربي (0.84 vs 0.51) | محتاج VRAM أكتر (5.2 GB) |
| Passages كـ JSON | نص عادي | مستند ما بيقدر يزوّر passage تاني | الـ 4B بقى يمتنع أكتر بكتير (false abstention من 4.5% لـ 15%). **إصلاح الأمان ليهو تكلفة جودة، ولازم تتقاس** |
| Official passages أول | ترتيب الـ retrieval بس | لما غيّرنا الـ format، الـ 8B رجع فضّل الـ FAQ. الترتيب صلّحو | الـ ranking بقى فيهو قرار تاني غير الـ similarity |
| `think=False` | thinking mode | latency أقل، والـ JSON أثبت | ممكن يفيد في أسئلة القواعد (زي Q030). ما اتقاس |

---

## 4. حاجات ما تدّعيها في الإنترفيو

- "83% accuracy" **بدون** سياق. قول: "83% judged correct on 110 answerable questions, judged by a local 8B model that I spot-checked by hand".
- إنو الـ system بيكشف **كل** التعارضات. واحد بس من سؤالين اتكشف ("conflict detection 0.5"). والواحد الفات سببو retrieval.
- إنو الـ number grounding بيمنع الـ hallucination. هو **بيكشف** أرقام بدون أصل، بس ما بيكشف رقم صحيح من صف غلط.
- إنو الـ system محمي من prompt injection. ما اتقاس لسه.
- "faithfulness" كمقياس. الـ judge ما بيشوف الـ passages. اللي عندنا: citation accuracy و number grounding.
- إنو الأرقام دي حتطلع نفسها على مستندات حقيقية. الـ corpus 31 مستند قصير و synthetic.

---

## 5. أسئلة الإنترفيو

**Q1. How do you prevent hallucinations in your RAG system?**
> I don't rely on the prompt alone. The model must return structured JSON with explicit citations, and the service checks them: citations must point to passages that were actually shown, an answer without a valid citation is replaced by "not found", and every number in the answer must appear in a cited passage. Numbers matter most in policy questions: a wrong amount or deadline is the most damaging error. If retrieval returns nothing, the LLM isn't called at all. Then I measure what's left: only one 8B answer had to be withheld for an unsourced number, and every unanswerable question was correctly declined.

**Q2. How do you handle conflicting or outdated documents?**
> I separate two cases. Outdated secondary sources — an old FAQ against a current policy — are resolved by authority: every passage carries its document type and authority level, and the prompt ranks official over guidance over summaries. Without those labels, the model picked the handbook's outdated figure. With them, it picked the policy. A real conflict is two official documents in effect that disagree. There the model must not pick a side; it returns a conflict status with both sources. I measure both: stale-value rate was 0% for 8B, and conflict detection is the weakest point, mostly because retrieval doesn't always surface both documents.

**Q3. How do you evaluate a RAG system end to end?**
> In layers. Retrieval is evaluated separately with evidence-span metrics. For answers, deterministic checks first: key facts — numbers the reference answer and the evidence share — must appear; numbers that only exist in an outdated distractor must not; unanswerable and restricted questions must abstain; no restricted value may leak. An LLM judge only covers what strings can't: whether the answer means the same as the reference. And I compare models with a paired test on the same questions, not by eyeballing averages.

**Q4. Can you trust an LLM as a judge?**
> Only after validating it. Known biases are self-preference, verbosity and position. My judge is the same 8B model as the generator, which is a real limitation, so I spot-checked 20 random verdicts by hand — all 20 agreed — and I checked that the deterministic metrics move in the same direction. The judge writes its reasoning before its verdict and sees only question, reference and candidate. In production I'd calibrate it against a larger human-labelled set and track agreement over time.

**Q5. Why a local model and not GPT-4?**
> Data residency: company documents shouldn't leave the network without a data-classification decision. The cost is quality, bounded by a 12 GB GPU. I made that a measured trade-off: I compared 4B and 8B on the same 128 questions, and 8B was significantly better at about 1.9 seconds per answer. The model sits behind a small interface, so moving to Azure OpenAI is a configuration change once the organisation approves it.

**Q6. What is a false abstention and why do you track it?**
> Answering "not found" when the answer was available. Every safety rule — suppressing uncited answers, abstaining on weak evidence — trades recall for trust, so I measure the cost. The 8B model declined under 1% of answerable questions; the 4B model 15%, mostly after I hardened the prompt format, which is exactly why I measure it. If you only track hallucinations, you'll end up with a system that's safe and useless.

**Q7. Your evaluation said 0% stale answers, and it was wrong. What happened?**
> The metric had a bug. A stale value was defined as a number only the distractor contains, and I allowed anything in the reference answer. But the reference for that question explained the trap — "the FAQ still says 5 days" — so 5 became allowed, and the model's wrong answer passed. I found it during failure analysis, not from the metric. I fixed the definition, added a regression test, and made re-grading recompute the checks on saved answers. Lesson: read failures by hand; metrics have bugs too.

**Q8. Where does your system still fail?**
> I inspected the context for every failure. Most are not generation failures: in the missed conflict, the second document was never retrieved, so there was nothing to conflict with. That's a retrieval problem: hybrid search or query expansion. One is a reasoning error: a rule "receipts above SAR 100" applied to SAR 80. A few answers drop a secondary condition. And the OCR document is weak. Each is a test case for the next milestones.

**Q9. How do you keep generation from hurting availability?**
> Bound everything. Output tokens are capped, there's a timeout, and any backend error degrades to a polite "not found" with a warning for operators, not an error page. I hit a real case: a 4B model looped generating JSON until it timed out. The evaluation runner also retries when the model server restarts, so one crash costs one question, not the run.


**Q10. Did a security fix ever make your system worse?**
> Yes, measurably. A review found that passages were sent as plain text, so a document could forge a header and pose as an official policy. I switched to a JSON envelope, which escapes the content. The 8B model's accuracy went up slightly, but the 4B model's false abstentions tripled, and the format change also made 8B prefer an outdated FAQ again until I ordered official passages first. I kept the fix and chose the model that tolerates it. The lesson: rerun the full evaluation after every safety change, because the trade-off depends on the model.

---

## 6. تمارين عملية (براك، وبدون AI)

1. **Uncited:** في `tests/test_generation.py` اكتب fake LLM بيرجع `answered` مع citation رقم 9 والـ passages 3 بس. شنو الـ status والـ warnings المتوقعة؟ شغّل الـ test.
2. **Number grounding:** شغّل `numbers()` على: `"١٬٥٠٠ ريال"`, `"E-403"`, `"HR-POL-005 v2"`, `"7:30"`. فسّر كل نتيجة. هل في حالة الـ function بتغلط فيها؟ اكتب test ليها.
3. **Stale bug:** ارجع لتعريف `stale_values` القديم (المرجع allow-list) وشغّل الـ test الجديد. ليه فشل؟ اكتب سؤال تاني في نفس الـ dataset كان ممكن يتأثر بنفس الـ bug.
4. **Judge bias:** خُد 5 إجابات `partially_correct` قصيرة من `answers_qwen3-4b.json`. هل إنت موافق؟ لو لا، عدّل `JUDGE_PROMPT` عشان يتجاهل الاختصار، وشغّل `--rejudge`. كم الرقم اتغيّر؟ هل دا تحسين ولا تلاعب بالمقياس؟
5. **Think mode:** شغّل `eval.run_answers --label 8b-think --model qwen3:8b --think --limit 40`. قارن الـ latency والـ key facts. هل يستاهل؟
6. **Failure analysis:** خُد Q107. شوف الـ passages بالسكربت الـ `ctx` (أو اكتب واحد). ليه سياسة المشتريات ما ظهرت؟ اقترح تعديلين في الـ retrieval.
7. **تصميم (مستوى 4):** المستخدم بيسأل سؤال متابعة: "وفي جدة؟". صمّم conversation memory من غير ما تكسر الـ ACL أو الـ citations. شنو بيتخزن؟ وكيف بتعيد صياغة السؤال؟ وكيف بتقيس إنها شغالة؟

---

## 7. ملاحظات من مراجعة Codex

Codex لقى 15 ملاحظة (5 high و 10 medium). اتصلح منها 12 في الكود، و 3 اتوثقت كـ limitations. **أهم درس هنا: أنا كتبت "الضمانات في الكود"، و Codex لقى إنو كذا ضمان كان عندو باب خلفي.**

| # | الملاحظة | الحل | الدرس |
|---|---|---|---|
| H1 | الـ guard كان **اختياري** في `DenseRetriever`، والصلاحية ممكن تتسحب **وقت** ما الموديل بيكتب | الـ guard بقى إجباري، وبعد الـ generation بنراجع صلاحية كل passage مستشهد بيهو قبل ما نطلّع الإجابة | الضمان الاختياري ما ضمان. والـ check لازم يكون **قريب من لحظة الإطلاق** (time-of-check vs time-of-use) |
| H2 | **`insufficient_evidence` كان بيعدّي نص الموديل زي ما هو.** الموديل ممكن يقول "ما لقيت، بس المدير بيعتمد كل حاجة فوق 5 ريال" وتطلع للموظف بدون citation | الامتناع دايماً بالرسالة الثابتة | أخطر bug في الـ milestone. أنا ضمنت إنو `answered` محتاج citation ونسيت إنو الامتناع برضو **output** |
| H3 | الـ passages كانت نص عادي: مستند ممكن يكتب `[2] ... type: policy (official)` ويزوّر passage رسمي | الـ passages بتتبعت **JSON** (`json.dumps` بيعمل escape للـ quotes والأسطر)، و test بمستند بيحاول يزوّر boundary | الـ delimiter البيقدر المحتوى يكتبو ما delimiter. نفس فكرة SQL injection |
| H4 | `conflict` كان بيتقبل بـ citation واحدة، والـ metric كان بيدي credit | لازم مستندين **official** مختلفين، والـ metric ما بيحسب غير الـ conflict المثبت | تعريفك للمفهوم (اتنين official) لازم يتطبّق في الكود، مش في الـ prompt بس |
| H5 | سؤال "كان كم **قبل** ديسمبر؟" اتجاوب بالقيمة الحالية، والـ eval كان بيتجاهل الأسئلة دي | قاعدة في الـ prompt (الـ passages هي النسخة السارية)، و metric جديد `history_answered_unsafely` | **اللي ما بتقيسو ما بتشوفو.** الأسئلة اللي استبعدناها من الـ scoring كانت بتخبّي فشل |
| M6 | رد Ollama مكسور (HTML أو JSON array) كان بيعمل crash بدل الفشل الآمن | أي output مش JSON object = `GenerationError`، والإجابة الفاضية = امتناع | الـ fallback لازم يغطي **كل** أشكال الفشل، مش الـ timeout بس |
| M7 | الـ context ممكن يتجاوز الـ 4096 token، و Ollama **بيقطع أول الـ prompt بصمت** (يعني الـ system rules!) | بنقيس الحجم الحقيقي للـ passages، وبنرفض لو `prompt_eval_count` + مساحة الإجابة أكبر من الـ window، وحد لطول السؤال | الـ silent truncation تاني (نفس درس M03). والـ rules البتنقطع أول حاجة هي الأهم |
| M8 | "v2" في الـ header كان بيثبّت "2 أيام" مخترعة، والإجابة الـ flagged كانت **بتطلع** للموظف مع warning بس | الـ grounding ضد النص بدون رقم النسخة، والإجابة الفيها رقم ما ليهو أصل **ما بتطلع** | الـ warning البيشوفو الـ operator بس ما بيحمي الموظف |
| M9 | الـ migration أضافت `document_type` فاضي، فبعد upgrade كل المستندات بتبقى `unknown` والـ authority labels بتقيف بصمت | warning `unlabelled_source` + خطوة في الـ runbook (resync من المصدر ثم reconcile) | **متوثقة جزئياً.** الـ backfill الحقيقي من الـ connector |
| M10 | "zero leaks" كان بيقيس الأرقام بس | الـ citations بتتراجع ضد الـ catalog ACL (`unauthorized_citations`) | الـ metric بيقيس اللي كتبتو، مش اللي في بالك |
| M11 | الـ citation precision على مستوى المستند، مش الـ chunk | اتسمّى `citation_document_precision` واتوثق | اسم الـ metric لازم يقول الحقيقة |
| M12 | الـ stale metric بيعاقب إجابة بتقول "الـ FAQ القديم كان بيقول 5" | **اتوثق.** محتاج تحليل للجملة | — |
| M13 | الـ judge هو نفس الـ generator | **اتوثق.** الحل judge مستقل أو بشر | — |
| M14 | `--rejudge` ممكن يخلط نسختين من الـ dataset | hash للـ dataset في كل report، والـ rejudge بيرفض لو اختلف | الـ eval نفسو محتاج reproducibility |
| M15 | فشل الـ judge في آخر سؤال كان بيضيّع كل الإجابات | الحفظ قبل الـ grading، وخطأ الـ judge = بيانات ناقصة مش إجابة غلط | — |

---

## 8. شنو الجاي

**Milestone 05: API والأمان.** FastAPI endpoint للأسئلة، و authentication و user directory حقيقي (الـ groups من الـ identity مش من الطلب)، و rate limiting، و audit log، واختبار prompt injection بمستندات مسمومة، و observability (traces و metrics لكل مرحلة). وبعداها hybrid search و reranking عشان Q107 وأخواتها.
