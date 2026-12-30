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
