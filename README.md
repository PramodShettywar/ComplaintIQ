# ComplaintIQ

An AI assistant for bank complaint teams. It reads complaints, sorts them, scores priority, finds patterns, suggests cited next steps and sends uncertain or serious cases to a person.

> **The Indian complaints in this project are synthetic.** Volumes, trends and incidents are invented, so they show how the tools work, not how any real bank performs. Real US complaints from the CFPB are included and kept separate.

![Executive overview](docs/images/overview.png)

## What it does

- **Classifies** each complaint into 12 categories and 44 issues, with a confidence score and the words that drove the decision.
- **Reads tone** and urgency, and spots repeat complaints. Tone has a small, capped effect on priority.
- **Scores priority** with visible points and tracks internal SLA targets.
- **Finds patterns:** groups of similar complaints, rising issues, unusual spikes, topics, duplicates and forecasts.
- **Recommends next steps** copied from approved sources, with a citation for each sentence.
- **Asks people to decide.** It never closes a complaint, contacts a customer, denies a claim or issues a refund.

It works without a paid LLM key and without a GPU.

## Quick start

You need Python 3.13, Node 22, about 8 GB of RAM and about 8 GB of free disk space.

```bash
# 1. Get the code
git clone https://github.com/PramodShettywar/ComplaintIQ.git
cd ComplaintIQ

# 2. Create a Python environment (Windows: .venv\Scripts\activate)
python3.13 -m venv .venv
source .venv/bin/activate

# 3. Optional on Linux: smaller CPU-only PyTorch
pip install torch==2.16.0 --index-url https://download.pytorch.org/whl/cpu

# 4. Install the Python packages
pip install -r requirements.txt

# 5. Let Python find the code (Windows PowerShell: $env:PYTHONPATH="backend")
export PYTHONPATH=backend

# 6. Build the data, database and analytics
python -m complaintiq.bootstrap

# 7. Build the dashboard
(cd frontend && npm ci && npm run build)

# 8. Start the app, then open http://localhost:8000
uvicorn complaintiq.api.main:app --port 8000
```

- For a quick look, use `python -m complaintiq.bootstrap --rows 4000 --cfpb-rows 500` in step 6.
- Step 6 downloads the CFPB data from Kaggle and a small language model. If a download fails, the app carries on without that part.
- The trained classifier is in the repository, so no training is needed.

## Docker

```bash
# Create your settings file, then set POSTGRES_PASSWORD in it
cp .env.example .env

# Build and start the app with PostgreSQL. The first start also builds the data
docker compose up --build
```

Then open http://localhost:8000. If `download.pytorch.org` is blocked on your network, first run `docker compose build --build-arg TORCH_INDEX=https://pypi.org/simple`. That image is several GB larger.

## Dashboard pages

| Page | Use it to |
|---|---|
| Executive overview | See volumes, pending work, critical cases and SLA results |
| Complaint explorer | Search, filter and open any complaint |
| AI complaint analysis | Paste a complaint and see every agent's result |
| Root cause analytics | Review patterns, trends, spikes, topics and the forecast |
| SLA monitoring | Find overdue cases and cases likely to miss their target |
| Operations assistant | Ask questions about the data and the policies |
| Human review | Approve or correct cases the AI was unsure about |
| Reports | Download PDF and CSV reports |
| Model evaluation | See measured results for every model |

## Results

Measured on the full 50,000-row synthetic dataset, unless stated. Synthetic results show that the method works. They do not predict accuracy at a real bank.

| What | Result |
|---|---|
| Category, wording never seen in training | 80.7% accuracy, macro F1 0.788 (best simple baseline: 0.577) |
| Issue (44 types), wording never seen in training | 62.7% accuracy, macro F1 0.585 |
| 48 hand-written complaints, shipped model | 95.8% category, 95.8% issue, 87.5% priority |
| Real US complaints (CFPB), newest 20% | 84.5% accuracy, macro F1 0.734 with TF-IDF |
| Sentiment on hand-written complaints | **54.2%**, the weakest part |
| Injected incidents found | 7 of 7, with 88% of flagged days correct |
| Repeat complaints | Precision 0.85, recall 0.73 |
| 30-day volume forecast | 13.0% average daily error |
| Policy questions | Right source in the top 3 for all 30; 5 of 6 off-topic questions refused |

No LLM was run, so there is no LLM accuracy figure. See [MODEL_CARD.md](MODEL_CARD.md) for every comparison and [TESTING_REPORT.md](TESTING_REPORT.md) for the tests.

## Settings

Copy `.env.example` to `.env`. Every setting is optional for a local run.

| Setting | Use |
|---|---|
| `CIQ_DATABASE_URL` | PostgreSQL address. Empty means SQLite |
| `CIQ_AUTH_ENABLED`, `CIQ_API_KEYS` | Turn on sign-in and set keys with roles. **Do this before sharing the app** |
| `CIQ_CLOCK` | `dataset` freezes time at the newest complaint. `live` uses real time |
| `CIQ_LLM_PROVIDER` | `none`, `anthropic` or `openai_compatible` (for example, Ollama) |

SLA targets and priority points are in `config/policy.yaml`. They are made-up demo values, not RBI deadlines.

## Tests

```bash
# Python tests: builds a small temporary database, so your data is not touched
python -m pytest tests

# Browser tests: start the app first, then run them against it
cd frontend && npx playwright install chromium && npm run e2e
```

```bash
# Repeat the model comparison (about an hour on 4 CPU cores)
python -m complaintiq.nlp.train synthetic
python -m complaintiq.nlp.train cfpb
python -m complaintiq.nlp.train sentiment

# Repeat the retrieval evaluation
python scripts/eval_rag.py
```

## Documentation

| File | Content |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Design, agents, security and limits |
| [DATA_DICTIONARY.md](DATA_DICTIONARY.md) | Every field, and which data is real or synthetic |
| [MODEL_CARD.md](MODEL_CARD.md) | Models, results and known weaknesses |
| [TESTING_REPORT.md](TESTING_REPORT.md) | What was tested and what was not |
| [API_DOCUMENTATION.md](API_DOCUMENTATION.md) | Endpoints with examples |
| [DEVELOPMENT_LOG.md](DEVELOPMENT_LOG.md) | Build history |
| [knowledge_base/README.md](knowledge_base/README.md) | How the RBI notes and SOPs work |

## Before real use

- Retrain and test on your bank's own complaints. Results on synthetic text will not carry over.
- Have compliance check every RBI note. They were summarised from official pages on 31 December 2026, and rules change.
- Replace the demo SOPs and SLA targets with your approved policy.
- Turn on sign-in, add HTTPS, and review the limits in [ARCHITECTURE.md](ARCHITECTURE.md).
