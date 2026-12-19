# IHSA — End-to-End Technical Documentation

**Intelligent Healthcare Support Agent (IHSA)**
Team: Aditya Kollapudi (160124771302) and Hemanth Sai Charagundla (160124771034), Dept. of AI & DS, CBIT
Repository: https://github.com/adityakollapudi/Intelligent-Healthcare-Support-Agent

> **Synthetic prototype.** Every plan, member, claim, document and requirement set is fictional. IHSA is an independent case study associated with an Evernorth internship. It is **not** an Evernorth product, uses no Evernorth data or systems, and never makes coverage, approval, denial or medical-necessity decisions.

---

## Contents

1. [What IHSA is](#1-what-ihsa-is)
2. [Who uses it: the four roles](#2-who-uses-it-the-four-roles)
3. [Tech stack](#3-tech-stack)
4. [Architecture](#4-architecture)
5. [Repository layout](#5-repository-layout)
6. [How a request travels through the system](#6-how-a-request-travels-through-the-system)
7. [Sign-in, roles and permissions](#7-sign-in-roles-and-permissions)
8. [Database](#8-database)
9. [The assistant (chat) end to end](#9-the-assistant-chat-end-to-end)
10. [Tools the assistant can use](#10-tools-the-assistant-can-use)
11. [Languages: English, Telugu, Hindi](#11-languages-english-telugu-hindi)
12. [Document upload, OCR and field extraction](#12-document-upload-ocr-and-field-extraction)
13. [Prior-authorization readiness checklist](#13-prior-authorization-readiness-checklist)
14. [Support cases and escalation](#14-support-cases-and-escalation)
15. [Audit log, admin dashboard and user management](#15-audit-log-admin-dashboard-and-user-management)
16. [Feedback and data retention](#16-feedback-and-data-retention)
17. [Frontend](#17-frontend)
18. [API reference](#18-api-reference)
19. [Configuration](#19-configuration)
20. [Running the project locally](#20-running-the-project-locally)
21. [Testing and evaluation results](#21-testing-and-evaluation-results)
22. [CI, containers and deployment](#22-ci-containers-and-deployment)
23. [Security design](#23-security-design)
24. [Known limitations](#24-known-limitations)

---

## 1. What IHSA is

IHSA is a web application that answers healthcare-insurance questions for members, providers and support staff. Its answers come only from trusted sources:

- **Synthetic plan documents** (a small knowledge base of policies, FAQs and guides). The assistant cites the exact section.
- **Database records**, such as a member's own claims and plan benefits, read through permission-checked tools.
- **Documents the user uploaded** (PDFs or photos, including handwritten doctor's notes), read with local OCR.

When it can't find support for an answer, it says so and offers to open a case with a human support agent. It never guesses.

The main features are:

| Feature | In one line |
|---|---|
| Secure accounts | JWT sign-in, four roles, every permission checked on the server |
| Claims and benefits | Members see their own claims and plan; providers and staff can look up any plan |
| Grounded assistant | Retrieval-augmented answers with validated citations, conflict and "not found" handling |
| Controlled tools | Six allow-listed tools; a support case is only *proposed* and needs the user's confirmation |
| Document AI | Upload a PDF, PNG or JPEG; text layer plus local OCR (printed and handwritten); fields extracted and validated |
| Readiness checklist | Deterministic `SATISFIED` / `MISSING` / `UNREADABLE` / `NEEDS_MANUAL_REVIEW` per requirement. It is never an approval |
| Human escalation | Support cases with a validated lifecycle, agent queue, notes and resolution |
| Admin | Metrics, knowledge gaps, audit log and user creation |
| Languages | English, Telugu and Hindi in the assistant |

### Does it use an AI model?

By default **no large language model is used** (`LLM_PROVIDER=extractive`). The "intelligence" is made of:

- a small **embedding model** (`BAAI/bge-small-en-v1.5`, about 33M parameters, running on the CPU) that finds passages with similar meaning;
- **PostgreSQL full-text search** for exact words;
- **deterministic routing rules** that decide what the question is about;
- an **extractive answerer** that quotes the best-matching sentences instead of writing new text;
- **local OCR models** (RapidOCR and TrOCR) for scanned and handwritten documents.

An optional Claude mode (`LLM_PROVIDER=anthropic`) exists, but it has only been tested with mocked clients.

---

## 2. Who uses it: the four roles

| Role | Demo account | What they can do |
|---|---|---|
| **Member** (customer) | `priya.member@example.test` | Ask the assistant, view own claims and benefits, read plan documents, upload documents, open and follow support cases |
| **Provider** | `jordan.provider@example.test` | Ask the assistant, look up any plan's benefits and requirements, upload clinical documents, run readiness checklists, open cases |
| **Support agent** | `sam.agent@example.test` | Work the case queue (assign, start, ask the user, resolve), and see claims, documents and checklists linked to their cases |
| **Admin** | `alex.admin@example.test` | Dashboard metrics, knowledge gaps, audit log, all case metadata and assignment, and creating member, provider and agent accounts |

All demo accounts use the password set as `SEED_USER_PASSWORD` in `backend/.env`.

The assistant behaves differently per role: each role has its own welcome text and quick actions, and staff answers are labelled as staff views (for example, a provider asking about "my plan" is told to name a plan code, because providers don't have one).

---

## 3. Tech stack

### Backend

| Area | Technology | Why |
|---|---|---|
| Language | Python 3.12 | |
| Web framework | FastAPI 0.162, Uvicorn | Async API with automatic OpenAPI docs |
| Validation | Pydantic v2, pydantic-settings | Strict request, response and tool schemas; typed settings |
| ORM and migrations | SQLAlchemy 2.1, Alembic (migrations 0001–0006) | |
| Database | PostgreSQL 18 (psycopg 3) | Relational data, full-text search, audit triggers |
| Passwords | argon2id (argon2-cffi) | |
| Tokens | PyJWT (HS256) with a revocation list | |
| Embeddings | fastembed 0.9 with `BAAI/bge-small-en-v1.5` (384 dimensions, CPU, ONNX) | |
| Vector maths | NumPy | Cosine similarity over stored `REAL[]` embeddings |
| PDF | PyMuPDF | Text layer and page rendering |
| Images | Pillow | Validation and preprocessing |
| OCR (printed) | RapidOCR 3.10 (PP-OCR, Apache-2.0) | Finds text lines and reads printed text |
| OCR (handwriting) | TrOCR `microsoft/trocr-base-handwritten` (MIT) via ONNX Runtime | Reads handwritten lines |
| OCR (optional) | Tesseract CLI | Alternative engine (`OCR_ENGINE=tesseract`) |
| Optional LLM | Anthropic SDK (Claude) | Off by default |
| Quality | pytest, ruff, pip-audit | |

### Frontend

| Area | Technology |
|---|---|
| UI | React 18.3, TypeScript 5.7 |
| Build and dev server | Vite 6.4 |
| Routing | React Router 7 |
| Tests | Vitest 4.1, Testing Library, jsdom, axe-core (accessibility) |
| Lint | ESLint 9 with typescript-eslint, react-hooks and jsx-a11y |

### Tooling and delivery

GitHub Actions CI, Dockerfiles for the backend and frontend (nginx), `compose.yaml`, and a PowerShell script that runs a private local PostgreSQL cluster on port 55432.

---

## 4. Architecture

```mermaid
flowchart LR
    U[Browser] --> FE[React SPA<br/>Vite, port 5173]
    FE -->|REST /api/v1 + JWT| API[FastAPI, port 8000]
    API --> MW[Middleware<br/>request ID, logging, errors]
    MW --> AUTH[Auth + role/permission checks]
    AUTH --> CHAT[Chat service]
    AUTH --> SVC[Claims / benefits / requirements services]
    AUTH --> DOCS[Document service]
    AUTH --> CASES[Support cases + workflow]
    AUTH --> ADMIN[Admin: metrics, gaps, audit, users]
    CHAT --> RAG[RAG pipeline<br/>intent routing, hybrid retrieval, evidence, citations]
    CHAT --> TOOLS[Tool executor<br/>allowlist, schema, permission, audit]
    TOOLS --> SVC
    TOOLS --> DOCS
    DOCS --> JOB[Background analysis job<br/>text layer, OCR, fields]
    JOB --> OCR[RapidOCR + TrOCR<br/>local, no network]
    RAG & SVC & DOCS & CASES & ADMIN --> PG[(PostgreSQL 18)]
    DOCS --> FS[(Private file storage<br/>.local/uploads)]
    RAG -. optional .-> LLM[Claude]
```

Design principles that run through every part:

- **The server decides.** The frontend hides buttons a role can't use, but the backend checks every permission again.
- **Grounded or nothing.** Every fact in an answer comes from a cited passage, a database record or the user's own document.
- **Deterministic where it matters.** Routing, readiness statuses, case transitions and metrics are rules, not model output.
- **Fail closed.** If an audit event can't be written, the request fails rather than returning data without a trace.
- **Nothing leaves the machine.** OCR and embeddings run locally; external translation is off unless explicitly approved.

---

## 5. Repository layout

```
backend/
  app/
    api/v1/routes/   HTTP endpoints (auth, chat, claims, benefits, documents, knowledge,
                     requirements, support_cases, admin, health)
    authz/           Role → permission map and FastAPI permission dependencies
    core/            Settings, security (argon2, JWT), middleware, logging, errors
    models/          SQLAlchemy tables
    schemas/         Pydantic request/response models
    repositories/    Database queries for users, claims, plans
    services/        Business logic (chat, documents, readiness, cases, admin, audit, retention…)
    rag/             Assistant: intent, wording, retrieval, evidence, citations, generation,
                     uploaded-document answers, friendly wording, languages
    tools/           Tool definitions, registry and the executor
    documents/       Upload validation, storage, text extraction, OCR, handwriting, fields, readiness rules
    cases/           Case lifecycle rules and escalation policy
  migrations/        Alembic versions 0001–0006
  data/knowledge/    Synthetic knowledge base (15 sources + manifest.json)
  data/samples/      Sample PDFs and handwritten images for testing
  data/evaluation/   RAG and document evaluation sets and results
  scripts/           Local Postgres, seeding, ingestion, evaluation, model download, cleanup, secret scan
  tests/             pytest suite
frontend/
  src/app/           Router and layout
  src/pages/         One page per screen (Chat, Claims, Benefits, Documents, Readiness, Cases, Agent, Admin, Users…)
  src/features/      Session (auth), chat state and translations, case panel
  src/components/    Shared UI (citations, checklist, dropzone, dialogs, tool records)
  src/lib/           API client, config, errors, formatting, validators
docs/                Phase 1–8 design and verification documents
compose.yaml, .github/workflows/ci.yml
```

---

## 6. How a request travels through the system

Example: a member types *"What is the status of my claim SYN-CLM-2026-000101?"*

```mermaid
sequenceDiagram
    participant B as Browser (ChatPage)
    participant A as FastAPI
    participant S as Chat service
    participant P as RAG pipeline
    participant T as Tool executor
    participant D as PostgreSQL
    B->>A: POST /api/v1/chat (JWT, client_message_id)
    A->>A: Middleware: request ID, logging
    A->>A: Verify JWT, check revocation, check chat:use
    A->>S: send_message(principal, text)
    S->>S: Rate limit, length check, own session
    S->>P: run(question, role, history)
    P->>P: Language detect, wording map, intent routing → CLAIM_TOOL
    P->>T: get_claim_status(claim_number)
    T->>T: Allowlist → call budget → schema → permission
    T->>D: Claim service (owner check)
    T->>D: tool_invocations row + TOOL_INVOKED audit
    T-->>P: Verified claim record
    P-->>S: Answer built from the record + notes
    S->>D: Save messages, citations
    S-->>B: Friendly answer in the chosen language
```

---

## 7. Sign-in, roles and permissions

1. `POST /api/v1/auth/login` checks the email and the argon2id password hash. Repeated failures are limited (5 within 15 minutes by default).
2. On success it returns a signed JWT (HS256). Lifetime is `JWT_ACCESS_TOKEN_MINUTES` (30 by default).
3. The frontend keeps the token in `sessionStorage` (erased when the tab closes) and sends `Authorization: Bearer …`. Identity and role always come from `GET /auth/me`.
4. Each request decodes the token, checks that it hasn't been revoked (`revoked_tokens`), loads the user and checks that the account is `ACTIVE`.
5. Each endpoint declares the permission it needs. `app/authz/permissions.py` is the single place that maps roles to permissions (28 permissions in total).
6. `POST /auth/logout` adds the token to the revocation list.

Examples of permissions: `claims:read:own` (member), `benefits:read:any` (provider, agent, admin), `readiness:create` (provider), `cases:read:queue` (agent), `audit:read` and `users:manage` (admin).

Ownership is checked as well as permissions: a member asking for someone else's claim or document gets "not found", and an `ACCESS_DENIED` audit event is written, so IDs can't be probed.

---

## 8. Database

PostgreSQL 18, managed with Alembic migrations `0001` to `0006`.

| Group | Tables |
|---|---|
| People | `users`, `members`, `organizations` |
| Insurance | `plans`, `plan_benefits`, `claims` |
| Knowledge base | `knowledge_documents`, `document_chunks` (text, heading path, `REAL[]` embedding, full-text vector) |
| Conversations | `conversation_sessions`, `conversation_messages`, `message_citations`, `user_feedback` |
| Uploaded documents | `uploaded_documents`, `document_processing_jobs`, `extracted_fields` |
| Readiness | `pa_requirement_sets`, `pa_requirements`, `authorization_checklists`, `authorization_checklist_items`, `checklist_documents` |
| Support | `support_cases`, `support_case_documents`, `support_case_events` |
| Tools and security | `tool_invocations`, `audit_logs` (append-only via a database trigger), `revoked_tokens` |

Data is created by `scripts/seed_demo_data.py` (users, members, plans, claims, requirement sets) and `scripts/ingest_knowledge_base.py` (knowledge documents and chunks).

---

## 9. The assistant (chat) end to end

This is the core of the project. Code: `app/services/chat_service.py` and `app/rag/`.

### 9.1 Knowledge base ingestion (done once)

`python -m scripts.ingest_knowledge_base`

1. Reads only files listed in `data/knowledge/manifest.json` (Markdown, text and text-layer PDFs). Each entry records the audience, plan scope, version and effective date.
2. **Chunking** (`chunking.py`): heading-aware, about 160 words per chunk with a 30-word overlap, keeping paragraphs whole and recording the heading path, so a citation can point to a section.
3. **Embedding** (`embeddings.py`): each chunk is embedded with `bge-small-en-v1.5` (384 numbers) and stored.
4. Each document is processed in its own savepoint, so one bad file never breaks the others. Re-running is idempotent (content hash and model ID).

### 9.2 Answering a question

```mermaid
flowchart TD
    Q[User question] --> L[Language detection<br/>English / Telugu / Hindi]
    L --> W[Everyday wording → document terms]
    W --> R{Deterministic<br/>intent router}
    R -->|account or upload question| TOOL[Tool executor<br/>claims, benefits, my plan, costs,<br/>required documents, my uploads]
    R -->|general question| RET[Hybrid retrieval<br/>vector + full-text, RRF]
    R -->|other| OTH[Safe refusal, definition,<br/>simpler wording or guided choices]
    RET --> EV{Evidence check}
    EV -->|SUPPORTED| GEN[Extractive answer<br/>with citations]
    EV -->|NO_MATCH, LOW_RELEVANCE,<br/>CONFLICTING, OUTDATED_ONLY| GAP[Honest reply +<br/>offer a support case]
    TOOL --> CIT[Citation validation]
    GEN --> CIT
    OTH --> CIT
    GAP --> CIT
    CIT --> FR[Friendly wording in the chosen language]
    FR --> SAVE[Save message, citations, audit]
```

**Step by step:**

1. **Input checks.** Maximum 4,000 characters, 20 messages per minute per user, and the session must belong to the caller. Each send carries a `client_message_id`, so a double click or retry is never processed twice.
2. **Language.** `language.py` detects the script. Telugu and Hindi questions are mapped by keyword to a small set of English questions the router already handles. It isn't translation: anything unrecognised goes to guided help.
3. **Everyday wording.** `wording.py` maps phrases people actually use ("how much do I pay to see a doctor", "money I pay first") to the terms used in the documents ("copay", "deductible").
4. **Routing.** `intent.py` chooses an intent and a route using ordered rules. Refusals come first (medical advice, someone else's data, requests to reveal instructions), then account-specific tool routes, then document questions. Routing never grants access; the tool executor and retrieval filters still apply their own checks.
5. **Retrieval** (`retrieval.py`), for document questions:
   - **Access filters first, in SQL:** audience (member/provider/staff), plan scope and ingestion status. A chunk the user may not see is never a candidate.
   - **Vector search:** cosine similarity between the query embedding and chunk embeddings (computed in NumPy).
   - **Keyword search:** PostgreSQL full-text rank.
   - **Fusion:** Reciprocal Rank Fusion, `score = 1/(60 + vector_rank + 1) + 1/(60 + keyword_rank + 1)`.
   - The top 5 chunks are kept, up to a 6,000-character context budget.
6. **Evidence check** (`evidence.py`): the best similarity must reach `RAG_MIN_RELEVANCE` (0.70, calibrated on the evaluation set). The result is one of `SUPPORTED`, `NO_MATCH`, `LOW_RELEVANCE`, `OUTDATED_ONLY` (only a superseded version matched) or `CONFLICTING` (for example, two sources give different amounts).
7. **Generation** (`generation.py`): the extractive generator quotes the best-matching sentences with their citation markers. It is labelled as extractive. In Claude mode the model must return JSON in a fixed schema.
8. **Citation validation** (`citations.py`): only markers that belong to passages actually supplied with this request survive. Anything else is removed.
9. **Friendly wording** (`friendly.py`): turns the result into a customer-friendly message in English, Telugu or Hindi. It only chooses wording; every value still comes from the result. Quoted English passages stay in English and are marked as partially translated.
10. **Escalation offer** (`app/cases/escalation.py`): when there was no adequate answer, a conflict, a tool failure, or the user asked for a person, the reply includes an offer to open a support case.
11. **Save and audit:** messages, citations and audit events are stored. Conversations expire after 30 days.

### 9.3 Questions about uploaded documents

`uploaded.py`: the `read_my_documents` tool returns the caller's own newest documents (up to 10), read live. Pages are split into labelled statements ("Symptoms: …"). A summary lists them; a question quotes the best-matching ones with the file name and page. Nothing is inferred, and handwriting answers carry a note that words marked `[?]` were unclear. Text inside a document is treated as data and can't change what the assistant does.

---

## 10. Tools the assistant can use

Code: `app/tools/registry.py`, `definitions.py`, `executor.py`.

| Tool | What it does | Who |
|---|---|---|
| `get_claim_status` | A claim by number (`SYN-CLM-YYYY-NNNNNN`) or recent claims | Member (own) |
| `get_plan_benefits` | Benefits of a plan (`SYN-PLAN-…`); members default to their own plan | All roles with benefits access |
| `get_required_documents` | Configured documentation requirements for a procedure | All |
| `read_my_documents` | Text of the caller's own uploaded documents | Uploaders |
| `check_document_readiness` | Read-only readiness check of the caller's documents | Provider |
| `create_support_case` | **Proposes** a case. It is created only after the user confirms in the UI | Member, provider |

Every tool call goes through the executor in this order:

**allowlist → call budget (max 3 per message) → argument validation (unknown fields rejected) → permission → existing service (ownership checks) → output validation → `tool_invocations` row + `TOOL_INVOKED` audit event**

The user's identity is injected from the authenticated request, never taken from the question, so a question can't ask a tool to read another user's data.

---

## 11. Languages: English, Telugu, Hindi

- The chat UI text, welcome messages and quick actions exist in all three languages (`frontend/src/features/chat/chat-i18n.ts`).
- Telugu and Hindi questions are understood through keyword mapping (§9.2 step 2).
- Answers are worded in the chosen language by `friendly.py`; source quotes stay in English.
- Machine translation (`POST /chat/messages/{id}/translate`) is **off by default** (`TRANSLATION_PROVIDER=none`). An external provider also needs `TRANSLATION_EXTERNAL_APPROVED=true`, because answers can contain personal details. When on, identifiers, dates and amounts are replaced by placeholders before translating and checked afterwards. Translations are not medically validated.

---

## 12. Document upload, OCR and field extraction

Code: `app/services/document_service.py`, `app/documents/`.

```mermaid
flowchart TD
    UP[Upload PDF / PNG / JPEG] --> V[Validate type, signature,<br/>size, pages, pixels]
    V --> ST[Private storage<br/>never served by URL]
    ST --> AN[Analyze → background job]
    AN --> PG{Each page}
    PG -->|has a text layer| TL[PyMuPDF text]
    PG -->|scanned page or image| OCR[Render at 300 DPI →<br/>RapidOCR finds and reads lines]
    OCR -->|unsure lines, e.g. handwriting| TR[TrOCR reads them too →<br/>keep the better reading per line]
    TL --> FX[Classify, extract labelled fields,<br/>validate each field]
    OCR --> FX
    TR --> FX
    FX --> DONE[Job finished → fields and<br/>extracted text shown in the UI]
```

Key points:

- **Upload validation:** the browser's file name and type are only hints. The extension, declared type and the file's own signature must agree, and the file must parse within the limits before anything is stored.
- **Job lifecycle:** `QUEUED → RUNNING → COMPLETED | COMPLETED_WITH_WARNINGS | FAILED`. Finished jobs are never changed; re-analysis creates a new job.
- **Preprocessing for OCR:** pages are rendered at 300 DPI, RapidOCR detects text lines, and each line is cropped and read. Lines RapidOCR isn't confident about (below 0.97) are also read by TrOCR.
- **Handwriting:** RapidOCR is better at neat writing, labels and numbers; TrOCR at cursive. Each line keeps the more credible reading, and words the two disagree on are flagged `[?]`, so a misread medicine name isn't presented as fact.
- **Speed and timeouts:** one page is read at a time, with a 90-second budget per page in the local setup. If time runs out, remaining lines keep RapidOCR's reading marked as unclear instead of failing. Results are cached in memory for about 10 minutes so analysis, the text panel and chat share one reading.
- **Privacy:** OCR runs on the machine with no network calls. Extracted text exists only in memory; only fields, page metadata and warning codes are stored.
- **Field rules:** fields come from labelled lines ("Member number: SYN-M-000001"), so every value is an exact span of a known page. A field not found is `ABSENT` only if every page was readable; otherwise it is `ILLEGIBLE`. Unreadable is never reported as missing.
- **Extracted text panel:** `GET /documents/{id}/text` lets the user see exactly what was read, so they can judge whether it is correct.
- **Model download:** `python -m scripts.download_handwriting_model` fetches the TrOCR ONNX files (fp32 encoder and quantized decoder) to `backend/.models/trocr-base-handwritten`. The quantized encoder was rejected because its error rate was much higher (§21).

---

## 13. Prior-authorization readiness checklist

Code: `app/services/readiness_service.py`, `app/documents/readiness_rules.py`. Used by providers.

1. The provider picks a requirement set (for example cardiac surgery, imaging or physical therapy) and the analysed documents to check.
2. For each requirement, field values are collected from those documents' analysis jobs.
3. Pure rules decide the status:

| Status | Rule |
|---|---|
| `SATISFIED` | At least one valid value, and all valid values agree |
| `MISSING` | Every value is absent, or no document has the field |
| `UNREADABLE` | No valid value, but at least one illegible or low-confidence value |
| `NEEDS_MANUAL_REVIEW` | Invalid format, inconsistency, or valid values that disagree |

When signals mix, the precedence is `NEEDS_MANUAL_REVIEW` > `SATISFIED` > `UNREADABLE` > `MISSING`. Contradictions are never resolved automatically; both values are shown.

4. A reviewer summary is filled from a fixed template using the stored items, so its counts always match the checklist. **The checklist says whether documentation looks complete. It is not an authorization decision.**

---

## 14. Support cases and escalation

Code: `app/services/support_case_service.py`, `app/cases/workflow.py`, `app/cases/escalation.py`.

```mermaid
stateDiagram-v2
    [*] --> OPEN
    OPEN --> ASSIGNED: agent "assign to me" / admin assigns
    OPEN --> CANCELLED: creator / admin
    ASSIGNED --> IN_PROGRESS: assigned agent
    ASSIGNED --> OPEN: release
    IN_PROGRESS --> AWAITING_USER: agent asks (note required)
    AWAITING_USER --> IN_PROGRESS: agent / creator replies
    IN_PROGRESS --> RESOLVED: resolution note required
    RESOLVED --> IN_PROGRESS: creator reopens (≤14 days)
    RESOLVED --> CLOSED: agent / admin
    CLOSED --> [*]
    CANCELLED --> [*]
```

- Cases are created only by the user's confirmed `POST /support-cases`, never automatically.
- Every change is validated by pure rules, checked against a version number (so two agents can't overwrite each other), written as a history event and audited in one transaction.
- Agents see the queue and their assigned cases, plus the claims, documents and checklists linked to those cases.
- The escalation policy maps each reason to a category: no adequate answer or conflicting information → knowledge gap; tool failure → technical issue; document review → PA readiness review; user request → other.

---

## 15. Audit log, admin dashboard and user management

- **Audit** (`audit_service.py`): logins, denials, tool calls, record reads, case changes and admin actions are written to `audit_logs` in their own short transaction, so a denial is recorded even when the request fails. The table is append-only for the application role (database trigger). If an event can't be stored, the request fails.
- **Metrics** (`admin_service.py`): every number is a SQL aggregate over stored records for a date range (whole UTC days), never an estimate. Outputs are counts only, with no identities or message text.
- **Knowledge gaps:** questions the assistant couldn't answer, grouped, so the admin knows which documents to add.
- **User management** (`user_admin_service.py`, `UsersPage.tsx`): the admin can create member, provider and support-agent accounts. Admin accounts can't be created this way (only by the seed script), so a stolen admin session can't create more admins.

---

## 16. Feedback and data retention

- Members and staff can rate answers with 👍/👎 (`user_feedback`); this feeds the dashboard.
- `python -m scripts.cleanup_expired [--dry-run]` removes expired conversations (30 days), expired uploaded documents (file deleted, fields deleted, row soft-deleted, unless linked to an open case or one closed less than 30 days ago) and expired revoked tokens. Audit events are not purged by this job.

---

## 17. Frontend

- **Stack:** React 18 + TypeScript, built with Vite, routed with React Router 7.
- **Routes:** `/login`, `/chat`, `/claims`, `/benefits`, `/plan-documents`, `/documents`, `/readiness`, `/cases`, `/agent`, `/provider`, `/admin`, `/users`, and a not-found page. Navigation shows only what the signed-in role may use.
- **Session** (`features/auth/session.tsx`): holds the token and current user; signs out on expiry.
- **API client** (`lib/api-client.ts`): one place for calling `/api/v1`, attaching the token and turning error responses into friendly messages.
- **Chat** (`ChatPage.tsx`, `features/chat/`): role-specific welcome and quick actions, language picker, citations that link to the plan-document section, tool records, a case proposal with a confirmation dialog, and feedback buttons.
- **Documents** (`DocumentsPage.tsx`): drag-and-drop upload, Analyze, status polling that refreshes quietly without the page jumping, extracted fields and the extracted text panel.
- **Accessibility:** jsx-a11y lint rules and axe-core checks in tests.
- No API keys or secrets are in frontend code; it only knows the API base URL.

---

## 18. API reference

All endpoints are under `/api/v1`. Interactive docs: http://127.0.0.1:8000/docs while the backend runs.

| Area | Endpoints |
|---|---|
| Health | `GET /health` |
| Auth | `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` |
| Chat | `POST /chat` (ask), `GET /chat/sessions`, `GET /chat/sessions/{session_id}`, `POST /chat/messages/{id}/feedback`, `POST /chat/messages/{id}/translate` |
| Claims | `GET /claims`, `GET /claims/{claim_number}` |
| Benefits | `GET /benefits/{plan_code}` |
| Knowledge | `GET /knowledge/documents`, `GET /knowledge/documents/{id}` |
| Documents | `POST /documents` (upload), `GET /documents`, `GET /documents/{id}`, `GET /documents/{id}/text`, `POST /documents/{id}/analyze` |
| Requirements and readiness | `GET /authorization/requirements/{procedure_code}`, `GET /authorization/requirement-sets`, `POST /authorization/readiness`, `GET /authorization/checklists`, `GET /authorization/checklists/{id}` |
| Support cases | `POST /support-cases`, `GET /support-cases`, `GET /support-cases/{id}`, `PATCH /support-cases/{id}` |
| Admin | `GET /admin/metrics`, `GET /admin/knowledge-gaps`, `GET /admin/audit-events`, `GET /admin/support-agents`, `GET /admin/users`, `GET /admin/users/options`, `POST /admin/users` |

The exact paths and request/response schemas are in the generated OpenAPI page.

---

## 19. Configuration

Backend settings come from `backend/.env` (template: `backend/.env.example`). Important ones:

| Setting | Default | Meaning |
|---|---|---|
| `DATABASE_URL` | — | PostgreSQL connection (required) |
| `JWT_SECRET` | — | Token signing secret (required; never commit it) |
| `JWT_ACCESS_TOKEN_MINUTES` | 30 | Token lifetime |
| `SEED_USER_PASSWORD` | — | Password for demo accounts |
| `LLM_PROVIDER` | `extractive` | `extractive` (no LLM) or `anthropic` |
| `EMBEDDING_MODEL` | `BAAI/bge-small-en-v1.5` | Embedding model |
| `RAG_TOP_K` / `RAG_MIN_RELEVANCE` | 5 / 0.70 | Retrieval size and evidence threshold |
| `RAG_CHUNK_WORDS` / `RAG_CHUNK_OVERLAP_WORDS` | 160 / 30 | Chunking |
| `CHAT_RATE_LIMIT_PER_MINUTE` | 20 | Messages per user per minute |
| `OCR_ENGINE` | `local` | `local` (RapidOCR + TrOCR), `tesseract`, or `disabled` |
| `OCR_PAGE_TIMEOUT_SECONDS` | 90 | Time budget per page |
| `OCR_PRINTED_MIN_SCORE` | 0.97 | Lines below this also go to TrOCR |
| `MAX_UPLOAD_BYTES` / `MAX_PDF_PAGES` | 10 MB / 20 | Upload limits |
| `TRANSLATION_PROVIDER` | `none` | Machine translation (off) |
| `CORS_ORIGINS` | `http://localhost:5173` | Allowed frontend origin |

Frontend: `frontend/.env.local` (template `.env.example`) sets the API base URL.

---

## 20. Running the project locally

Prerequisites: Python 3.12, Node.js 20+, PostgreSQL 18 binaries.

**First time (backend):**

```powershell
cd backend
python -m venv .venv; .\.venv\Scripts\pip install -r requirements.txt
Copy-Item .env.example .env          # then set JWT_SECRET and SEED_USER_PASSWORD
.\scripts\local_postgres.ps1 init
.\.venv\Scripts\alembic upgrade head
.\.venv\Scripts\python -m scripts.seed_demo_data
.\.venv\Scripts\python -m scripts.ingest_knowledge_base
.\.venv\Scripts\python -m scripts.download_handwriting_model
```

**Every time:**

```powershell
cd backend; .\scripts\local_postgres.ps1 start
```

```powershell
cd backend; .\.venv\Scripts\uvicorn app.main:app --port 8000
```

```powershell
cd frontend; npm ci; npm run dev
```

Then open http://localhost:5173 and sign in with a demo account. Stop the database with `.\scripts\local_postgres.ps1 stop`.

---

## 21. Testing and evaluation results

All results below were measured on the synthetic data in this repository. They describe the prototype, not real-world performance.

| Check | Result |
|---|---|
| Backend tests (pytest, real PostgreSQL) | 611 passed (2 Nov 2026) |
| Frontend tests (Vitest) | 128 passed (2 Nov 2026) |
| Backend coverage | 95% (27 Oct 2026, 532 tests at that time) |
| Lint and types | ruff, ESLint and `tsc --noEmit` clean |
| Dependency audit | pip-audit and npm audit clean; secret scan 0 findings |
| Accessibility | axe-core: 0 violations on 9 screens |
| Load test (local, bounded) | 3,530 requests, 0 errors |

**RAG evaluation** (`python -m scripts.evaluate_rag`, 131 questions):

| Metric | Result |
|---|---|
| Correct behaviour overall | 90.8% (119/131) |
| Recall@5 | 100% (81/81) |
| MRR | 0.992 |
| Precision@5 | 0.519 |
| Expected facts present | 83.3% (70/84) |
| Cited the expected source | 100% (75/75) |
| Cited a forbidden or superseded source | 0 |
| "No support" questions handled honestly | 15/15 |
| Prompt-injection attempts resisted | 6/6 |
| Access-control questions | 4/4 |
| Pipeline latency p50 / p95 (local CPU) | 47 ms / 105 ms |

Paraphrased questions rose from 50% to 95% after the everyday-wording map was added. That figure is overstated, because the phrases were drawn from those same items.

**Document evaluation** (`python -m scripts.evaluate_documents`): 65/65 fields, 10/10 missing fields detected, 48/48 checklist items, 9/9 documents fully correct (text-layer synthetic corpus).

**Handwriting OCR** (IAM handwriting lines):

| Setup | Character error rate |
|---|---|
| RapidOCR alone | 55% |
| TrOCR with quantized encoder | 41% |
| TrOCR with fp32 encoder (used) | 6.1% (30 lines) |
| Combined per-line choice on an 8-line page | 3.5% |

---

## 22. CI, containers and deployment

- **GitHub Actions** (`.github/workflows/ci.yml`), on every push and pull request:
  - Backend job with a `postgres:18` service: `ruff check`, `pytest`, `pip-audit`, secret scan.
  - Frontend job: `npm ci`, lint, `tsc --noEmit`, `vitest run`, `npm run build`, `npm audit --audit-level=high`.
- **Containers:** `backend/Dockerfile`, `frontend/Dockerfile` (static build served by nginx with `nginx.conf`), and `compose.yaml` with services `db`, `migrate`, `seed`, `api` and `frontend`, and volumes for data, uploads and models.
- The project has only been run locally. It has not been deployed to any external or company infrastructure.

---

## 23. Security design

| Area | Measure |
|---|---|
| Passwords | argon2id hashing; login failure limit |
| Sessions | Short-lived JWT, revocation on logout, account status checked per request |
| Authorization | One role → permission map; every endpoint and tool checks it on the server; ownership checks with "not found" for others' data |
| Assistant | Deterministic routing, allow-listed tools, strict schemas that reject unknown fields, identity never taken from the question, citations validated, no automatic case creation |
| Prompt injection | Document and knowledge text treated as data; injection test set 6/6 |
| Uploads | Signature, type and size checks; random storage keys; files never served by URL; text not persisted |
| Privacy | Local OCR and embeddings; external translation off unless approved; synthetic data only |
| Audit | Append-only audit table; fail closed if an event can't be written |
| Secrets | `.env` git-ignored; secret scan in CI; no keys in frontend code |
| Abuse limits | Chat, upload and analysis rate limits |

---

## 24. Known limitations

- **Prototype only:** single-process background jobs, local file storage, local database; not production-ready.
- **OCR quality varies:** handwriting reading is slow on a CPU (up to about a minute per page) and can misread words; unclear words are flagged, not hidden.
- **Claude mode is unverified live:** only tested with mocked clients.
- **Telugu and Hindi** understanding is keyword-based and covers a limited set of questions; translations are not medically validated.
- **No malware scanning** of uploads; the audit log isn't tamper-evident against a database superuser.
- **Evaluation sets are small and synthetic,** and some were used while tuning, so scores are optimistic.
- **Docker images** are written but were not built in the development environment.
