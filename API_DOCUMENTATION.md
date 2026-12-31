# API documentation

- Base URL: `http://localhost:8000`
- Interactive docs: `/docs`. OpenAPI file: `/openapi.json`
- All bodies and replies are JSON unless noted. Times have no zone and follow the dataset clock.

## Sign-in and limits

| Topic | Rule |
|---|---|
| Header | `X-API-Key: <key>` when `CIQ_AUTH_ENABLED=true` |
| Keys | `CIQ_API_KEYS=key1:analyst,key2:supervisor` |
| Roles, lowest first | viewer, analyst, supervisor, admin. Each role can do everything below it |
| Demo mode | Sign-in is off and every caller acts as supervisor |
| Rate limit | 240 requests a minute per client; 30 a minute for AI calls and new complaints |
| Body limit | 10 MB. Complaint text: 5 to 5,000 characters |

| Status | Meaning |
|---|---|
| 401 / 403 | No valid key / role too low |
| 404 | Not found |
| 409 | Not allowed in the current state, such as resolving a case with a pending review |
| 413 / 422 | Too large / invalid input |
| 429 | Too many requests. Wait for `Retry-After` seconds |

## Endpoints

| Method and path | Role | Purpose |
|---|---|---|
| `GET /api/health` | none | Status, row count, database type |
| `GET /api/meta` | viewer | Role, categories, issues, policy, active classifier |
| `GET /api/models` | viewer | Measured evaluation results |
| `GET /api/overview?days=90&source=ops` | viewer | KPIs, volume, categories, priorities. `source` is `ops` or `cfpb_us` |
| `GET /api/sla?days=90` | viewer | Pending, at risk, overdue, breach risk, by category |
| `GET /api/root-causes?category=` | viewer | Pattern groups and hypotheses |
| `PATCH /api/clusters/{id}` | supervisor | Confirm, reject or reopen a cause |
| `GET /api/analytics/{key}` | viewer | `forecast`, `anomalies`, `topics`, `dissatisfaction`, `emerging`, `resolution_model` |
| `GET /api/complaints` | viewer | Search and filter |
| `GET /api/complaints/{id}` | viewer | One complaint with priority factors and history |
| `POST /api/complaints` | analyst | Register a complaint and analyse it |
| `POST /api/complaints/ingest` | supervisor | Upload a CSV, up to 5,000 rows |
| `PATCH /api/complaints/{id}/status` | analyst | Change status, with a reason |
| `POST /api/analyze` | analyst | Analyse text without storing the complaint |
| `POST /api/complaints/{id}/analyze` | analyst | Analyse a stored complaint |
| `GET /api/reviews?status=pending` | analyst | Human review queue |
| `POST /api/reviews/{id}` | analyst | Approve or correct. Critical cases need a supervisor |
| `POST /api/assistant` | viewer | Ask a question about the data or the policies |
| `GET /api/knowledge/documents` | viewer | Knowledge base list with sources |
| `GET /api/knowledge/search?q=` | viewer | Search passages |
| `GET /api/reports/{kind}.{fmt}?days=30` | analyst | `complaints`, `root-cause` or `escalations`, as `csv` or `pdf` |
| `GET /api/runs/{run_id}` | analyst | Stored agent trace |
| `GET /api/runs/{run_id}/report.pdf` | analyst | Investigation report |
| `GET /api/audit` | supervisor | Audit log |

### Filters for `GET /api/complaints`

`q`, `category`, `issue`, `sentiment`, `urgency`, `priority`, `status`, `source`, `repeat`, `cluster_id`, `sort` (`newest`, `oldest`, `priority`), `page`, `size` (up to 100).

## Examples

```bash
# Analyse a complaint without storing it
curl -s http://localhost:8000/api/analyze -H 'Content-Type: application/json' \
  -d '{"text":"Rs 4,500 was debited by UPI but the shop did not get it. It has been 6 days."}'
```

The reply has `classification`, `sentiment`, `root_cause`, `priority`, `resolution`, `report`, `human_review`, `trace` and `errors`.

```bash
# Register a complaint. The reply has the new ID and the same analysis
curl -s http://localhost:8000/api/complaints -H 'Content-Type: application/json' \
  -d '{"text":"My card was charged twice for one purchase","channel":"Email","customer_id":"CUST0001234"}'
```

```bash
# Correct a review item. Send "approve" to accept the suggestion
curl -s http://localhost:8000/api/reviews/1 -H 'Content-Type: application/json' \
  -d '{"decision":"correct","issue":"Incorrect credit card billing","note":"Duplicate charge"}'
```

```bash
# Ask the assistant
curl -s http://localhost:8000/api/assistant -H 'Content-Type: application/json' \
  -d '{"question":"Which issues are rising right now?"}'
```

```bash
# Upload a CSV. Required columns: complaint_text, submitted_at
# Optional: complaint_id, customer_id, channel, category, issue
curl -s http://localhost:8000/api/complaints/ingest -F file=@complaints.csv
```

```bash
# Download a PDF report for the last 30 days
curl -s -o complaints.pdf 'http://localhost:8000/api/reports/complaints.pdf?days=30'
```

## What the API will not do

- Resolve a case by itself. Only a person can change a status, and a reason is required.
- Send anything to a customer, issue a refund or deny a claim.
- Return unmasked PII. The original text is not stored.
