# Architecture

ComplaintIQ is one FastAPI service, one database and one React dashboard. It runs on a laptop without a GPU or a paid LLM.

```mermaid
flowchart LR
  subgraph Sources
    SYN[Synthetic Indian complaints]
    CFPB[CFPB public complaints]
    LIVE[New complaints: form or CSV]
  end
  SYN --> ING
  CFPB --> ING
  LIVE --> ING[Validate and mask PII]
  ING --> DB[(PostgreSQL or SQLite)]
  DB --> BATCH[Batch analytics]
  BATCH --> DB
  LIVE --> AG[LangGraph agents]
  KB[Knowledge base: RBI notes and synthetic SOPs] --> AG
  DB --> AG
  AG --> REV[Human review queue]
  DB --> API[FastAPI]
  AG --> API
  API --> UI[React dashboard]
  REV --> UI
```

## Code map

| Path | What it does |
|---|---|
| `backend/complaintiq/data/` | Synthetic generator, phrase bank, CFPB loader |
| `backend/complaintiq/nlp/` | PII masking, fact extraction, embeddings, classifiers, sentiment, optional LLM client, training |
| `backend/complaintiq/analytics/` | Clusters and emerging trends, topics, forecast and anomalies, duplicates, resolution time |
| `backend/complaintiq/rag/` | Knowledge base index, retrieval, cited recommendations |
| `backend/complaintiq/agents/` | `graph.py` is the agent workflow, `assistant.py` is the operations assistant |
| `backend/complaintiq/priority.py` | Priority points and SLA rules, read from `config/policy.yaml` |
| `backend/complaintiq/api/` | Routes, request schemas, roles, rate limits, audit log |
| `backend/complaintiq/reports/` | PDF and CSV reports |
| `backend/complaintiq/bootstrap.py` | One command that builds data, models, database and analytics |
| `frontend/src/pages/` | One file per dashboard page |
| `knowledge_base/` | RBI summaries with sources, and synthetic SOPs |
| `artifacts/` | Evaluation results written by the code. The dashboard and docs read these |

## Agent workflow

```mermaid
flowchart LR
  A[Understanding] --> B[Classification]
  A --> C[Sentiment]
  B --> D[Root cause]
  C --> D
  D --> E[Priority and escalation]
  E -->|clear enough| F[Resolution recommendation]
  E -->|too vague| G[Ask for information]
  F --> H[Report]
  G --> H
```

| Agent | Input | Output | Fallback if it fails three times |
|---|---|---|---|
| Understanding | Raw text | Masked text, amount, products, references, embedding | Masked text only |
| Classification | Masked text | Category, issue, confidence, alternatives, explanation | Zero confidence, sent to review |
| Sentiment | Masked text | Sentiment, emotions, urgency, repeat language | Neutral, medium urgency |
| Root cause | Embedding, category | Similar cases, nearest cluster, earlier complaint, trend, hypotheses | Marked unavailable |
| Priority | All of the above | Points per factor, SLA, queue, escalation advice | Treated as High |
| Resolution | Issue, text, date | Cited steps, RBI guidance, uncertainties | Send to a specialist |
| Report | Everything | Structured investigation report | Short notice |

- State is one typed dictionary passed through LangGraph.
- Each agent gets three attempts. A fallback always adds a reason to the human review list.
- Each step records status, attempts, time, confidence and a note. The trace is stored in `agent_runs` and shown in the UI.
- Agents are plain functions, not chat loops. An LLM is only called where it adds something: a second opinion on unsure classifications, a rewrite of the cited recommendation, and a rewrite of assistant answers.
- No agent can close a complaint, contact a customer or move money. The code has no such action.

## Main design decisions

| Decision | Reason |
|---|---|
| Real and synthetic data are kept apart by a `source` column | CFPB is US data. Mixing it into Indian operations figures would mislead |
| Classifier predicts the issue; the category is the sum of its issue probabilities | The two levels can never contradict each other |
| Sentiment is capped at 5 priority points | An angry tone must not outrank a calm fraud report |
| RBI rules are cited only for issues listed in the note's `applies_to` | Similar wording is not enough evidence that a rule applies |
| Each rule has start and end dates | On 1 January 2027 the fraud liability rules change. Retrieval picks the rule for the date |
| Recommendations copy sentences from sources | Every sentence can be checked. An LLM rewrite is rejected if it adds a number or a citation that is not in the sources |
| Vector search is an in-memory NumPy matrix | 50,000 vectors of 384 numbers fit in about 75 MB, so a vector database is not needed |
| SQLite by default, PostgreSQL by setting | Same SQLAlchemy models and the same tests on both |

## Security and privacy

- PII is masked before anything is stored, embedded or sent to an LLM: e-mail, UPI ID, phone, card, account, Aadhaar, PAN, passport, date of birth, and OTP or PIN values.
- Roles are viewer, analyst, supervisor and admin, using API keys. Sign-in is **off by default** for the local demo.
- Critical cases need a supervisor to review and resolve them. Pending reviews block resolution.
- Every change and report export is written to `audit_logs`, without complaint text.
- Requests are validated by Pydantic, size limited and rate limited. CSV exports are protected against formula injection.
- Complaint text is treated as data. LLM prompts tell the model to ignore instructions inside it.

## Limits to know before production

- API keys are a placeholder for single sign-on. There is no user directory.
- The rate limiter and the analytics cache live in memory, so run one worker, or add a shared store.
- Batch analytics are computed at build time. Schedule `bootstrap` parts, or a job queue, to refresh them.
- HTTPS, backups, encryption at rest and data retention need to be set up by the deployer.
- Names and street addresses in free text are not masked, because that needs a trained entity model.
