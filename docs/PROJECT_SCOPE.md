# Muqran Knowledge Hub — Project Scope

**Version:** 1.0 | **Status:** Approved scope; proposed numerical targets | **Project:** `muqran-enterprise-rag`

## 1. Business context

Muqran Technologies (شركة مقرن للتقنية) is a fictional Riyadh-based technology and consulting company with 500 employees. Its HR, IT, and Operations & Administration departments maintain Arabic and English knowledge across policies, procedures, manuals, and existing enterprise systems. Employees struggle to locate current, authoritative information efficiently.

The proposed solution is a bilingual, permission-aware enterprise knowledge assistant that answers questions with verifiable evidence. It complements existing systems rather than replacing them. The 30-day engineering project prioritizes retrieval quality, reliability, security, measurable performance, and reproducibility using an open-source-first approach. It is a production-oriented prototype, not a claim of certified production readiness.

## 2. Users and use cases

| Role | Responsibility |
|---|---|
| Employee | Query authorized enterprise knowledge |
| Department Manager | Query general and authorized departmental knowledge |
| Knowledge Admin | Manage knowledge, versions, and access metadata |
| AI System Engineer | Evaluate, monitor, and improve the system |

| ID | Use case | Expected behavior |
|---|---|---|
| UC-01 | Direct question answering | Answer a policy question with supporting citations |
| UC-02 | Cross-lingual retrieval | Retrieve relevant evidence across Arabic and English |
| UC-03 | Multi-document reasoning | Combine evidence from multiple authorized documents |
| UC-04 | Permission-aware retrieval | Exclude unauthorized content from retrieval and responses |
| UC-05 | Unanswerable questions | Abstain when sufficient evidence is unavailable |
| UC-06 | Conflicting and outdated information | Prefer applicable current policies; disclose unresolved conflicts |
| UC-07 | Knowledge update | Reflect updated content and prevent superseded content from being treated as current |

The assistant is read-only with respect to business transactions. It does not submit leave requests, create support tickets, or query personal operational balances as part of this release.

## 3. Knowledge and source assumptions

Knowledge will be synthetic, clearly labeled, and modeled on realistic corporate documents. No confidential company data is required. Source systems remain authoritative; the RAG index is a derived representation. Local document sources are the initial baseline; a live external connector is optional, not a prerequisite.

The corpus will include bilingual content, policy versions, overlapping information, permission boundaries, tables, and deliberately unanswerable questions. Initial planning estimates are 30–50 documents, expanding toward 200–500 documents, with a target of 300 or more evaluation cases if feasible. These counts are planning assumptions, not release gates. Evaluation data must be separately maintained and independently reviewed; synthetic documents must not be represented as real company policies.

## 4. Functional requirements

Priority: M = Must have; S = Should have. Optional extensions are listed in Section 7.

| ID | Requirement | Priority |
|---|---|---|
| FR-01 | Ingest PDF and DOCX; support XLSX as an extension | M (PDF/DOCX), S (XLSX) |
| FR-02 | Extract Arabic and English text and supported tables | M (text), S (complex tables) |
| FR-03 | Preserve department, version, dates, source identity, and permissions metadata | M |
| FR-04 | Detect duplicate documents | M |
| FR-05 | Expose ingestion status and failure reasons | S |
| FR-06 | Support semantic and keyword retrieval (hybrid search) | M |
| FR-07 | Support cross-lingual retrieval | M |
| FR-08 | Retrieve evidence from multiple documents | M |
| FR-09 | Rank retrieved evidence by relevance | M |
| FR-10 | Apply authorization and applicable-version filters during retrieval | M |
| FR-11 | Respond in the user's Arabic or English language | M |
| FR-12 | Ground factual claims in retrieved evidence | M |
| FR-13 | Cite sources and relevant pages or sections where available | M |
| FR-14 | Abstain when evidence is insufficient | M |
| FR-15 | Handle conflicting information without inventing a resolution | M |
| FR-16 | Support contextual follow-up questions | S |
| FR-17 | Add, update, and delete knowledge documents | M |
| FR-18 | Manage document versions and applicable status | M |
| FR-19 | Update indexes incrementally without a full rebuild | S |
| FR-20 | Identify the authenticated user and role | M |
| FR-21 | Enforce document-level access permissions | M |
| FR-22 | Prevent unauthorized disclosure via answers and citations | M |
| FR-23 | Evaluate retrieval and answer quality | M |
| FR-24 | Compare experiments against a baseline | M |
| FR-25 | Trace request processing stages | M |
| FR-26 | Expose performance and error metrics | M |
| FR-27 | Collect user feedback | S |

Required update and deletion behavior (FR-17/18) is independent of whether incremental indexing (FR-19) is implemented. Evaluation and automated testing begin during development rather than after implementation.

## 5. Non-functional requirements

### 5.1 Target workload assumptions

| Parameter | Target assumption |
|---|---:|
| Employees | 500 |
| Daily active users | 200 |
| Questions per active user per day | 5 |
| Requests per day | 1,000 |
| Peak concurrent requests | 10 |
| Target corpus | 200–500 documents |
| Main usage window | 8 hours/day |

### 5.2 Quality and performance targets

| Metric | Preliminary target |
|---|---:|
| Retrieval Recall@5 | >= 90% |
| Answer correctness | >= 85% |
| Faithfulness | >= 95% |
| Citation accuracy | >= 95% |
| Correct abstention | >= 90% |
| Retrieval latency (p95) | <= 1 s |
| Time to first token (p95) | <= 3 s |
| End-to-end latency (p95) | <= 15 s |
| Concurrent requests | 10 |
| Unauthorized disclosure in defined security tests | 0 observed cases |

Metric definitions, evaluation denominators, reference evidence, dataset splits, and benchmark conditions (input/output lengths, context size, concurrency, cache state, and hardware) will be specified before formal evaluation. These targets are not measured results or service guarantees. Report performance by workload and language where appropriate.

### 5.3 Security, reliability, maintainability, and observability

- Enforce authorization using trusted identity and permissions, not user-provided instructions or model judgment alone.
- Protect sensitive information in answers, citations, and telemetry; test prompt-injection resistance; keep credentials out of source control.
- Handle model, storage, and ingestion failures explicitly without misleading answers or loss of indexed knowledge.
- Keep model and retrieval components replaceable through clear interfaces, configuration, automated tests, and documentation.
- Capture stage timings, retrieval diagnostics, resource usage where available, and errors with appropriate access restrictions and redaction.
- Provide reproducible deployment and restart procedures.

### 5.4 Development versus target environment

Development hardware: Windows 11, WSL Ubuntu, Docker, RTX 3060 (12 GB VRAM), 16 GB RAM. Distinguish target institutional requirements, actual measured local performance, and evidence-based capacity planning. Do not claim that the institutional workload is supported unless validated.

## 6. Success and acceptance criteria

### Product

All seven core use cases work in the defined test environment. Answers are bilingual, grounded, permission-aware, and cite evidence. Updated and conflicting documents and insufficient-evidence cases are handled correctly.

### Engineering

- Establish a reproducible baseline and independently reviewed evaluation dataset.
- Compare improvements using controlled experiments and documented metrics.
- Pass required automated functional and security acceptance tests.
- Demonstrate reproducible deployment in a clean environment and observable request processing.
- Document architecture, decisions, benchmark results, limitations, and trade-offs.

Report every unmet numerical target as a gap, with evidence and proposed remediation. A documented gap is not a passed target. Unresolved security failures or missing required functionality prevent declaring the corresponding acceptance criteria satisfied.

### Learning and interview readiness

The engineer can independently explain and draw the architecture, defend major decisions, diagnose retrieval and generation failures, modify the code, and reason about scaling from measured evidence.

## 7. Scope boundaries

**In scope:** single-organization enterprise RAG; Arabic and English; document lifecycle; permission-aware retrieval; evaluation, testing, deployment, and observability; minimal employee and administration interfaces as needed.

**Optional (Could have):** one external knowledge-source connector, advanced knowledge-management dashboard, Azure integration.

**Out of scope:** autonomous agents, business transactions in ERP/HRMS, fine-tuning, full enterprise IAM implementation, multi-tenancy, additional languages, and mandatory cloud dependency.

## 8. Working agreement and daily definition of done

Each day produces a concrete deliverable, validation evidence, concise documentation, and a Git commit. Implementation days include code written and understood by the engineer. Review two or three interview questions tied to the day's work. Architectural and technology choices will be discussed before adoption, with significant decisions recorded as ADRs.

The Day 01 deliverable is this scope document. The next stage is system design; no implementation stack or detailed 30-day schedule is approved by this document.
