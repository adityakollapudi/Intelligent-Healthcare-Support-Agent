# Intelligent Healthcare Support Agent (IHSA)

An AI assistant for healthcare-insurance support. It answers plan and claim questions from cited sources, reads
uploaded documents, checks whether a prior-authorization packet is complete, and hands anything uncertain to a person.
Built as an **independent case study associated with an Evernorth internship** by **Aditya Kollapudi** and
**Hemanth Sai Charagundla** (CBIT, AI & DS).

> **Synthetic prototype.** Every plan, member, claim, document and requirement set is fictional. IHSA is **not** an
> Evernorth product, uses no Evernorth data or systems, and makes **no** coverage, approval, denial or
> medical-necessity decisions. Do not upload real personal or health information.

---

## Contents

1. [The problem](#1-the-problem)
2. [What IHSA does](#2-what-ihsa-does)
3. [How it works](#3-how-it-works)
4. [Tech stack](#4-tech-stack)
5. [Repository layout](#5-repository-layout)
6. [How to run it](#6-how-to-run-it)
7. [Try the flagship demo](#7-try-the-flagship-demo)
8. [Tests and evaluation](#8-tests-and-evaluation)
9. [Documentation](#9-documentation)
10. [Limitations and responsible use](#10-limitations-and-responsible-use)

---

## 1. The problem

Members ask "Why is my claim still pending, and what is missing?" Providers ask "What do I need to send for this
MRI authorization?" Both answers are spread across claim records, plan documents, policy versions and uploaded
files. Support staff then rebuild the same context by hand before they can help.

IHSA puts that work in one place. It gives answers backed by evidence and points to the exact source of every fact.
It says plainly what is missing or uncertain, and it escalates to a human instead of guessing.

## 2. What IHSA does

IHSA has four roles. The backend enforces every permission. The interface only hides what a role can't use.

| Role | What they can do |
|---|---|
| **Member** | Chat with the assistant about their own claims, benefits and plan documents. Upload documents and ask questions about them. Ask for a support agent (a case is created only after they confirm) |
| **Provider** | Look up plan benefits and authorization requirements. Upload request forms, referral letters and clinical notes. Build a prior-authorization **readiness checklist** that links each requirement to evidence |
| **Support agent** | Work a case queue: assign, add notes, request information, resolve. Review document fields and checklist items marked for a person, with the conversation, claim status and evidence in front of them. Read a source-linked handoff summary and see possibly related cases |
| **Admin** | Audit log, operational metrics (latency, job queue, errors, unanswered questions), support operations (backlog ageing, workload per agent, time to resolution, document and rework rates), knowledge-gap reports, user management, policy-change comparison |

Main capabilities:

| Capability | What it means |
|---|---|
| **Agentic assistant** | A supervisor classifies each question and routes it to specialists (claims, benefits, policy, documents, readiness, cases). They run multi-step workflows, and each step only uses the verified output of the step before. The answer shows which steps ran |
| **Cited answers (RAG)** | Answers come from a versioned synthetic knowledge base. Every fact is cited by document title, version and passage. Superseded policy versions are never cited. Conflicting sources are flagged. When nothing supports an answer, it says "I couldn't find this" |
| **Permissioned tools** | Six tools (claim status, plan benefits, required documents, my documents, document readiness, create support case). Each call is checked on the server for schema, role, ownership and allowed action, and is audited. Any change to data needs the user's confirmation |
| **Document AI** | PDF, PNG and JPEG uploads. Text-layer extraction plus local OCR for scans and handwriting. Classification into 10 document types, field extraction with page and character offsets, confidence, quality checks (unreadable pages, near-duplicates) and a staff review queue |
| **Prior-authorization readiness** | A deterministic checklist against requirement sets. Each item is `SATISFIED`, `MISSING`, `UNREADABLE` or `NEEDS_MANUAL_REVIEW`, linked to document, value and page. It also lists contradictions across the packet and one concrete next step per open item. It **never approves or denies** |
| **Escalation and human review** | Support cases follow a validated lifecycle with optimistic locking. Agents get a handoff summary built only from records, with a source on every statement, plus possibly related cases for review (never merged or decided automatically) |
| **Security and monitoring** | JWT authentication, Argon2id passwords, login lockout, rate limits, upload validation and a malware-scan hook with quarantine. A hash-chained (tamper-evident) audit log, Prometheus `/metrics`, health checks and an Operations dashboard |
| **Explainability** | "Why this answer?" shows how a question was read, the steps that ran, what each search considered and why each passage was or wasn't used. "Why this status?" shows the rule behind a checklist item and what it found in each document. Both come from stored provenance; nothing is re-run |
| **Private storage and privacy helpers** | Files stay on a private volume or a private S3-compatible bucket. Downloads use short-lived signed links to the API, checked and audited on every use. A rule-based PII helper masks SSNs and card numbers in chat and personal details in feedback comments (a helper, not a guarantee) |
| **Voice** | Ask by voice: speech is turned into text on the IHSA server by a local Whisper model (audio is never stored or sent to another service), and the person checks the text before sending. Answers can be read aloud with on-device browser voices only |
| **Languages** | Assistant wording in English, Telugu and Hindi. Interface text only; not medically validated |

## 3. How it works

### Architecture

```mermaid
flowchart LR
    UI["React + TypeScript SPA (Vite)"] -->|"REST /api/v1 + JWT"| API[FastAPI]
    API --> AUTHZ["AuthN / AuthZ<br/>roles, ownership, rate limits"]
    API --> SUP["Supervisor agent"]
    SUP --> SPEC["Specialists<br/>claims · benefits · policy · documents · readiness · cases"]
    SPEC --> TOOLS["Tool executor<br/>allowlist · schema · permission · audit"]
    SPEC --> RAG["RAG pipeline<br/>query rewrite · hybrid search · version-aware · citations"]
    API --> DOCS["Document pipeline<br/>PyMuPDF · RapidOCR/TrOCR · classifier · field rules"]
    API --> READY["Readiness rules<br/>evidence links · consistency · next steps"]
    API --> CASES["Case workflow + escalation policy"]
    DOCS -. jobs .-> Q["PostgreSQL job queue"] --> W["Worker process"]
    TOOLS & RAG & DOCS & READY & CASES & Q --> PG[("PostgreSQL<br/>data · vectors · full text · audit chain")]
    DOCS --> FS[("Private file storage<br/>+ quarantine")]
    RAG -. optional .-> LLM["Claude via Anthropic SDK"]
```

### What happens when someone asks a question

Take a member asking *"Why is my request still pending, and what information is missing?"*:

1. **Authenticate and authorize.** The JWT identifies the user and their role. Rate limits and permissions are checked
   on the server.
2. **Classify and route.** The supervisor classifies the intent (here, claim status). If the question is too vague
   for the role, it asks a clarifying question; a provider would be asked "Which procedure?". Otherwise it picks the
   specialists to run.
3. **Run tools.** The claims specialist calls `get_claim_status`. The executor checks the tool is allowed for the
   role, validates the arguments and returns only the member's own records. Every call is audited.
4. **Retrieve policy.** The policy specialist rewrites the query (follow-ups, abbreviations, spelling). It then runs a
   hybrid search (vectors plus PostgreSQL full text) over documents the user may read, preferring the current
   version.
5. **Check documents.** The documents specialist looks for the missing item among the member's uploads, with the
   file name and page.
6. **Compose the answer.** The default composer is extractive (no LLM): it builds the answer only from verified
   records and cited passages. If you set `LLM_PROVIDER=anthropic`, Claude phrases the answer, but citations are
   still validated and Claude never decides anything.
7. **Offer the next step.** For example "Ask a support agent", pre-filled. Nothing is created until the user reviews
   it and confirms. An idempotency key stops duplicates.

### Document and readiness flow

```
upload ─► validate (type, size, pages, encryption, magic bytes) ─► malware scan / quarantine
       ─► job queue ─► worker: text layer or local OCR ─► classify ─► extract + validate fields
       ─► quality checks (unreadable, near-duplicate) ─► review queue for low-confidence items
checklist ─► requirement set (versioned) ─► match evidence per item ─► packet consistency
          ─► SATISFIED / MISSING / UNREADABLE / NEEDS_MANUAL_REVIEW + next step ─► human reviewer decides
```

Design rules that apply everywhere:
- Approvals and denials are left to humans.
- Every important fact is traceable to a source.
- Uncertainty is a valid answer.
- Authorization is enforced on the server, never in the UI.

## 4. Tech stack

| Layer | Technology | Used for |
|---|---|---|
| **Backend** | Python 3.12, **FastAPI**, Uvicorn, Pydantic v2, pydantic-settings | REST API, validation, configuration |
| **Database** | **PostgreSQL 18**, SQLAlchemy 2.1, Alembic, psycopg 3 | Data, vector search, full-text search, job queue, hash-chained audit log; 10 migrations |
| **Security** | argon2-cffi (Argon2id), PyJWT | Password hashing, signed access tokens |
| **AI: retrieval** | fastembed with `BAAI/bge-small-en-v1.5` (ONNX, CPU) | Local embeddings for hybrid retrieval. Optional cross-encoder reranker `ms-marco-MiniLM-L-6-v2` |
| **AI: generation** | Extractive answer composer (default); **Claude** via the official `anthropic` SDK (optional) | Grounded answers. Claude only phrases verified content |
| **AI: documents** | PyMuPDF, Pillow, **RapidOCR** (PP-OCR), **TrOCR** (`microsoft/trocr-base-handwritten`) via ONNX Runtime, tokenizers | PDF text, local OCR for print and handwriting (pages never leave the machine), rule-based classification and extraction |
| **AI: speech** | **faster-whisper** (`Systran/faster-whisper-small`, CTranslate2, CPU, int8), PyAV; browser MediaRecorder and on-device speech synthesis | Voice questions turned into text on the server; answers read aloud in the browser |
| **Background work** | PostgreSQL job queue (`SKIP LOCKED`, retries, dead letter) and a worker process | OCR and analysis off the request path |
| **Frontend** | **React 18**, **TypeScript**, **Vite**, React Router 7 | Single-page app for all four roles |
| **Frontend quality** | Vitest, Testing Library, jsdom, ESLint (+ jsx-a11y), axe-core | Unit and component tests, accessibility checks |
| **Backend quality** | pytest, pytest-cov, ruff, mypy (informational), pip-audit, a custom secret scanner | Tests, lint, dependency and secret scanning |
| **Delivery** | Docker, Docker Compose (api, worker, db, frontend, optional ClamAV), GitHub Actions CI | Containers and CI on every push |

## 5. Repository layout

```
backend/
  app/
    agent/        supervisor, specialists, multi-step workflows, traces
    api/v1/       REST routes (auth, chat, claims, benefits, documents, readiness, cases, admin, metrics…)
    authz/        roles, permissions, ownership checks
    cases/        case lifecycle and escalation policy
    documents/    validation, OCR, classifier, field rules, readiness rules, packet consistency, scanning
    jobs/         PostgreSQL job queue and worker
    rag/          ingestion, query rewriting, hybrid retrieval, reranker, answer composition, languages
    tools/        tool registry and permissioned executor
    services/     business logic; models/, schemas/, repositories/, core/ (config, security, metrics)
  migrations/     Alembic migrations 0001–0010
  data/
    knowledge/    synthetic plan and policy documents (versioned) + manifest
    samples/      synthetic sample documents for upload
    evaluation/   evaluation sets (incl. the frozen held-out sets final_v1, final_v2, final_v3) and results
  scripts/        seed, ingest, evaluation, benchmark, flagship demo, audit-chain check, local Postgres
  tests/          unit, integration and API tests
frontend/         React app (src/pages, components, features, services) and tests
docs/             design and phase documentation (phase-1 … phase-8, ihsa-2.0/)
compose.yaml      container setup; .github/workflows/ci.yml: CI
```

## 6. How to run it

### Prerequisites

- **Python 3.12** and **Node.js 20+**.
- **PostgreSQL 18** binaries. `backend/scripts/local_postgres.ps1` creates a private local server on port 55432.
- About 1 GB of disk for local models. The embedding model (~130 MB) downloads on the first ingest. The handwriting
  OCR model (~600 MB) is optional: without it, scanned pages are reported as unreadable rather than guessed.

### Option A: local development (Windows PowerShell)

**Backend** (from `backend/`):

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
Copy-Item .env.example .env
```

Edit `.env` and set `JWT_SECRET` (32+ random characters) and `SEED_USER_PASSWORD`. Then:

```powershell
.\scripts\local_postgres.ps1 init
```

`init` is for the first run only. Later, start the server with `.\scripts\local_postgres.ps1 start`.

```powershell
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m scripts.seed_demo_data
.\.venv\Scripts\python -m scripts.ingest_knowledge_base
.\.venv\Scripts\python -m scripts.download_handwriting_model
.\.venv\Scripts\uvicorn app.main:app --port 8000
```

`download_handwriting_model` is optional: it enables OCR for scanned and handwritten pages.

The API is now at `http://127.0.0.1:8000/api/v1`, with interactive docs at `http://127.0.0.1:8000/docs`.
Documents are analysed inside the API process by default (`JOB_RUNNER=in_process`). To run analysis in a separate
worker instead, set `JOB_RUNNER=worker` and start the worker:

```powershell
.\.venv\Scripts\python -m app.jobs.worker
```

**Frontend** (new terminal, from `frontend/`):

```powershell
npm ci
Copy-Item .env.example .env.local
npm run dev
```

Open http://localhost:5173. `.env.local` points the app at `http://localhost:8000/api/v1`.

**Optional: voice input.** Download the speech model once (about 464 MB, from `backend/`):

```powershell
.\.venv\Scripts\python -c "from huggingface_hub import snapshot_download; snapshot_download('Systran/faster-whisper-small', local_dir='.local/models/faster-whisper-small')"
```

Restart the API and a **Speak** button appears next to **Send**. Without the model, voice input is hidden and
typing works as before.

**Optional: Claude.** Set `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` in `backend/.env`. The key stays on the
server and is never sent to the browser. Without it, IHSA runs fully offline with the extractive composer.

### Option B: Docker Compose

From the repository root, after copying `.env.example` to `.env` and filling it in:

```powershell
docker compose build
docker compose up -d db
docker compose run --rm migrate
docker compose --profile demo run --rm seed
docker compose up -d api worker frontend
```

Add `--profile scan` to also start ClamAV for upload scanning. See
[docs/phase-8/deployment-guide.md](docs/phase-8/deployment-guide.md).

### Demo accounts (synthetic)

All accounts use the `SEED_USER_PASSWORD` from `backend/.env`.

| Role | Email | Try this |
|---|---|---|
| Member | `priya.member@example.test` | "Why is my request still pending, and what information is missing?" · "What's my specialist copay?" · "Does my plan cover acupuncture?" (→ insufficient evidence, offer a support agent) |
| Member | `lee.member@example.test` | "How much will a telehealth visit cost me?" (conflicting sources are shown) |
| Provider | `jordan.provider@example.test` | Documents → upload `backend/data/samples/documents/pa_request_mri_complete.pdf` and `referral_letter_mri.pdf` → Analyze → Prior authorization readiness |
| Support agent | `sam.agent@example.test` | Case queue → open a case → Assign to me → review evidence → Resolve |
| Admin | `alex.admin@example.test` | Admin dashboard (audit log, metrics, knowledge gaps), Operations, Users |

## 7. Try the flagship demo

The end-to-end scenario goes from a member's question to claim lookup, a cited policy, document analysis, an
evidence-linked checklist, confirmed escalation and the staff view with its audit trail. It is scripted with 36
checks. From `backend/`, this builds an isolated demo database and API, then runs the script:

```powershell
.\.venv\Scripts\python -m scripts.benchmark_final prepare --name demo --port 8103
.\.venv\Scripts\python -m scripts.demo_flagship --base http://127.0.0.1:8103/api/v1
.\.venv\Scripts\python -m scripts.benchmark_final stop --name demo
```

The same demo also runs in a real browser (Chrome) as a Playwright suite, with an axe-core accessibility scan on
each screen. Prepare a backend on port 8720 with `--cors-origin http://localhost:5173`, then run `npm run e2e` from
`frontend/`. See [frontend/e2e/README.md](frontend/e2e/README.md).

For the click-by-click live version and presentation notes, see
[docs/ihsa-2.0/phase-7-integration-and-evaluation.md](docs/ihsa-2.0/phase-7-integration-and-evaluation.md).

## 8. Tests and evaluation

```powershell
# backend (needs the local PostgreSQL running)
cd backend
.\.venv\Scripts\python -m pytest -q --cov=app
.\.venv\Scripts\python -m ruff check app tests scripts
.\.venv\Scripts\alembic check
```

```powershell
# frontend
cd frontend
npx tsc --noEmit
npm run lint
npx vitest run
npm run build
```

CI (GitHub Actions) runs all of this on every push. It also runs dependency audits (pip-audit, npm audit) and a
secret scan.

**Latest recorded results (2026-12-17, commit `5caa6d3`):**

| Check | Result |
|---|---|
| Backend tests | 791 passed in CI, about 94% coverage |
| Frontend tests | 143 passed; type check, lint and build clean |
| pip-audit / npm audit / secret scan | no known vulnerabilities / 0 vulnerabilities / no secrets |
| Accessibility (axe-core, WCAG 2.1 A/AA) | 0 violations on 8 key screens (automated only) |
| Flagship demo | 36/36 checks on a new database |

**IHSA 1.0 vs IHSA 2.0** on a frozen held-out synthetic set, same protocol, same machine
([full report](docs/ihsa-2.0/phase-7-benchmark-report.md)):

| Metric | IHSA 1.0 | IHSA 2.0 |
|---|---|---|
| Agent task completion (18 scenarios) | 9/18 | 14/18 |
| Document classification (14 documents) | 8/14 | 14/14 |
| Field extraction F1 | 0.74 | 0.99 |
| Planted packet contradictions caught | 1/3 | 3/3 |
| Security checks | 12/12 | 12/12 |
| RAG expected behaviour (44 questions) | 34/44 | 34/44 |

These describe behaviour on small synthetic data written by the team. They are not clinical or real-world accuracy.
The report lists the failures found and the limits of the evaluation.

**Phase 8 fixes** on a second held-out set (`final_v2`), frozen before the fixes, same protocol
([report](docs/ihsa-2.0/phase-8-benchmark-fixes.md)):

| Metric | Before Phase 8 | After Phase 8 |
|---|---|---|
| RAG expected behaviour (45 questions) | 35/45 | 42/45 |
| Agent task completion (20 scenarios) | 14/20 | 19/20 |
| Escalation offered when expected | 2/3 | 3/3 |
| Document classification (11 documents, new label styles) | 8/11 | 8/11 |
| Readiness overall status (5 packets) | 2/5 | 2/5 |

`final_v2` was written by the same team that made the fixes, knowing the kinds of failure; the remaining failures
are listed in the report. `final_v1` was used to develop the fixes and is no longer held out.

**Phase 11 fixes** (evaluation round 3) on a third held-out set (`final_v3`), frozen before the fixes, same
protocol ([report](docs/ihsa-2.0/phase-11-evaluation-round-3.md)):

| Metric | Before Phase 11 | After Phase 11 |
|---|---|---|
| RAG expected behaviour (48 questions) | 40/48 | 43/48 |
| Agent task completion (20 scenarios) | 17/20 | 17/20 |
| Document classification (13 documents, new label styles) | 5/13 | 5/13 |
| Readiness overall status (6 packets) | 3/6 | 3/6 |

The question fixes carried over to new wordings; the document label rules did not carry over to label styles they
were not written for. The remaining failures are listed in the report.

**Phase 13** (document classification by similarity, when the rules can't decide) on a fourth held-out set
(`final_v4`, every title worded differently), frozen before the change
([report](docs/ihsa-2.0/phase-13-document-classification.md)):

| Metric | Before Phase 13 | After Phase 13 |
|---|---|---|
| Document classification (16 documents) | 1/16 | 10/16 |
| Field F1 (exact match) | n/a (0 found) | 0.735 (precision 0.923) |
| Checklist item accuracy (40 items) | 7/40 | 25/40 |
| Readiness overall status (7 packets) | 3/7 | 3/7 |

Overall status did not improve because the provider NPI is still missed under the new labels; 6 documents are
still mistyped or left for a person. Details in the report.

**Phase 14** (fields found by elimination, so readiness works under new labels) on a fifth held-out set
(`final_v5`, new titles and identifier labels), frozen before the change
([report](docs/ihsa-2.0/phase-14-readiness-new-wordings.md)):

| Metric | Before Phase 14 | After Phase 14 |
|---|---|---|
| Field precision / recall (exact match) | 1.0 / 0.657 | 1.0 / 0.714 |
| Checklist item accuracy (57 items) | 49/57 | 49/57 |
| Readiness overall status (10 packets) | 6/10 | 6/10 |

Readiness did not improve on `final_v5`: its remaining misses come from documents whose type was not recognised
or was wrong, not from fields. On the development set `final_v4` overall status went from 3/7 to 6/7 (in-sample).

**Phase 15** (document type under new titles: rule labels, name lines, heading comparison) on a sixth held-out
set (`final_v6`), frozen before the change ([report](docs/ihsa-2.0/phase-15-document-type.md)):

| Metric | Before Phase 15 | After Phase 15 |
|---|---|---|
| Classification, leave-one-set-out on development sets `final_v4` + `final_v5` (40 documents) | 31/40, 5 wrong types | 34/40, 0 wrong types |
| Classification on held-out `final_v6` (19 documents) | 18/19, 1 wrong type | 18/19, 0 wrong types |
| Readiness overall status on `final_v6` (8 packets) | 8/8 | 8/8 |

`final_v6` turned out too easy to show the change (most of it is typed by rules); the evidence is the
leave-one-set-out test on development data. Details in the report.

Other evaluation scripts in `backend/scripts/`:
- `evaluate_rag.py`
- `evaluate_document_ai.py`
- `evaluate_readiness_packets.py`
- `benchmark_retrieval.py`
- `perf_smoke.py`
- `verify_audit_chain.py`

## 9. Documentation

| Topic | Where |
|---|---|
| Requirements, roles, architecture, data model, API contract, AI design, security | [docs/phase-1/](docs/phase-1/README.md) |
| Backend setup, environment variables, API overview, troubleshooting | [backend/README.md](backend/README.md) |
| Frontend | [frontend/README.md](frontend/README.md), [docs/phase-3/](docs/phase-3/) |
| IHSA 1.0 phases: RAG, tools, Document AI, escalation and audit, verification and deployment | [docs/phase-4/](docs/phase-4/) … [docs/phase-8/](docs/phase-8/) |
| IHSA 2.0 upgrade plan and phases 1–15 | [docs/ihsa-2.0/upgrade-plan.md](docs/ihsa-2.0/upgrade-plan.md) |
| Final benchmark and release checklist | [docs/ihsa-2.0/phase-7-benchmark-report.md](docs/ihsa-2.0/phase-7-benchmark-report.md), [docs/ihsa-2.0/phase-7-integration-and-evaluation.md](docs/ihsa-2.0/phase-7-integration-and-evaluation.md) |
| Phase 8 fixes, second held-out set, browser suite | [docs/ihsa-2.0/phase-8-benchmark-fixes.md](docs/ihsa-2.0/phase-8-benchmark-fixes.md), [frontend/e2e/README.md](frontend/e2e/README.md) |
| Phase 9 staff aids: handoff summaries, similar cases, operations analytics | [docs/ihsa-2.0/phase-9-staff-operations.md](docs/ihsa-2.0/phase-9-staff-operations.md) |
| Phase 10 explainability, private storage and download links, PII helper, CI checks | [docs/ihsa-2.0/phase-10-explainability-storage-pii-ci.md](docs/ihsa-2.0/phase-10-explainability-storage-pii-ci.md) |
| Phase 11 evaluation round 3 (fixes, third held-out set `final_v3`) | [docs/ihsa-2.0/phase-11-evaluation-round-3.md](docs/ihsa-2.0/phase-11-evaluation-round-3.md) |
| Phase 12 voice input and read-aloud | [docs/ihsa-2.0/phase-12-voice-input.md](docs/ihsa-2.0/phase-12-voice-input.md) |
| Phase 13 document classification by similarity (fourth held-out set `final_v4`) | [docs/ihsa-2.0/phase-13-document-classification.md](docs/ihsa-2.0/phase-13-document-classification.md) |
| Phase 14 readiness under new labels: fields by elimination (fifth held-out set `final_v5`) | [docs/ihsa-2.0/phase-14-readiness-new-wordings.md](docs/ihsa-2.0/phase-14-readiness-new-wordings.md) |
| Phase 15 document type under new titles (sixth held-out set `final_v6`) | [docs/ihsa-2.0/phase-15-document-type.md](docs/ihsa-2.0/phase-15-document-type.md) |
| Phase 16 kit for writing the end-to-end held-out set `final_v7` | [docs/ihsa-2.0/final-v7-kit/README.md](docs/ihsa-2.0/final-v7-kit/README.md) |

## 10. Limitations and responsible use

- **Synthetic and non-production.** It runs on a local database and local file storage, and the evaluation sets are
  small and team-written. It is not integrated with any real claims or authorization system.
- **OCR is imperfect.** Handwriting recognition is experimental, and uncertain words are marked for the reader to
  check.
- **Languages are not medically validated.** Telugu and Hindi wording is for the interface only.
- **Voice input is a smoke-tested convenience.** English was measured only with synthesized voices (6.2% word
  error rate on 36 clips; claim numbers were misheard every time). Hindi and Telugu speech, real microphones and
  noisy rooms were not measured. The person always checks the text before it is sent.
- **Claude mode is tested with mocked clients.** The default, offline mode is the one that was measured.
- **Security is behaviour-tested, not certified.** The malware scanner was exercised with a test engine; ClamAV
  wasn't run here. The audit chain detects tampering after the fact but can't stop a database superuser. No
  penetration test or usability study was done.
- **No decisions.** Readiness checklists review documentation completeness only. They are not authorization
  approvals, denials, medical-necessity determinations or guarantees of coverage. Every decision that needs
  judgement belongs to an authorized human reviewer.
