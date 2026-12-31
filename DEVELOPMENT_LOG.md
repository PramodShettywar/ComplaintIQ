# Development log

Newest entries last. Each phase lists what was done, what broke and what is next, so work can resume from the last line.

## Phase 1-2: Setup and data
- Built the taxonomy (12 categories, 44 issues) and a 50,000-row synthetic Indian banking dataset with typos, Hinglish, repeats, seven injected incidents and one slow-rising issue.
- `consumerfinance.gov` was blocked, so real CFPB complaints come from the official Kaggle copy (66,806 narratives, 2015-2016).
- First phrase split was by order and unfair; it is now a fixed-seed random split per issue, so test wording is never seen in training.

## Phase 3-4: NLP and sentiment
- Hugging Face and PyTorch download hosts were blocked. MiniLM weights come from Chroma's public ONNX export and were rebuilt as trainable PyTorch weights.
- TF-IDF generalised poorly to unseen wording, so synonym variation and word dropout were added to the generator.
- A first training run was lost to a time limit; training now runs in the background.

## Phase 5-9: Analytics, priority, agents, RAG, API
- Wrote clustering, topics, forecasting, anomalies, duplicates, resolution-time models, priority/SLA policy, LangGraph workflow, retrieval, assistant, reports and FastAPI service.
- `rbi.org.in` was blocked. RBI notes are search extracts of official pages and are labelled that way in the app.

## Phase 10: Dashboard
- Wrote nine React pages. Type check and production build pass.
- Fixes found by looking at the running app: transaction references were partly masked, topics were dominated by tone words, and explanations highlighted filler words.

## Phase 11: Policy check against official pages (31 Dec 2026)
- `rbi.org.in` became reachable, so every RBI note was rewritten from the official text. This replaces the search extracts mentioned under Phase 5-9.
- Mistakes the check found and fixed:
  - The 2019 failed-transaction circular was repealed on 24 December 2026. The app now picks the rule by date.
  - The internal ombudsman link pointed to the payments-bank version.
  - A NEFT penalty rate that is not on RBI's page was removed.
  - Customer liability limits for fraud were missing and were added.
- The Ombudsman Scheme PDF could not be read, so that note relies on RBI's FAQ page and says so.

## Phase 12: Training and full data run (31 Dec 2026)
- The machine restarted overnight and killed training. Results are now cached per model, so a restart loses one model at most. The rerun gave the same scores.
- Loaded 50,000 synthetic and 10,000 CFPB complaints with none rejected. The whole build took 747 s with training running alongside.
- Fine-tuned MiniLM won on validation data and was refitted for the app.
- Fixes on full data: RBI rules now show the main rule before its exceptions, and topics lost more tone words.

## Phase 13: Testing (31 Dec 2026)
- One browser test failed on 60,000 rows because it read the table before the rows arrived. The test now waits for them.
- An OTP scam was labelled a KYC problem and skipped review. A wording check now catches this whatever the classifier says.
- Ran the Docker Compose stack with PostgreSQL: start, analysis, masking, restart with data kept, and sign-in roles.
- Ran the image with networking off. It started with the fallback embeddings and synthetic data only.

## Phase 14: Documentation and delivery (31 Dec 2026)
- Wrote the README, model card and testing report from measured results. A fresh clone works by following the README.
- Next steps: test on real, consented complaints; train sentiment on real labels; review priority rules for loans and insurance; try an LLM with `scripts/eval_llm.py`.
