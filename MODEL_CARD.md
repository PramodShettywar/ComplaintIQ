# Model card

Every number here comes from a file in `artifacts/`, written by the training code. The same numbers are on the **Model evaluation** page.

**Read this first**

- Results on Indian complaints are measured on **synthetic text**. They show that the method works. They do not predict accuracy at a real bank.
- The 48 hand-written test complaints share an author with the generator, so they are easier than real ones.
- The CFPB results use real complaints, but from the US and from 2015 and 2016.

## 1. Complaint classifier

**In use:** MiniLM (a small sentence transformer, 384 dimensions) fine-tuned to predict 44 issues. The category is the sum of its issue probabilities.

### Synthetic Indian complaints: wording never seen in training

| Approach | Category macro F1 | Issue macro F1 | Category accuracy | Hand-written set: category / issue |
|---|---|---|---|---|
| TF-IDF + logistic regression | 0.576 | 0.300 | 62.6% | 91.7% / 87.5% |
| TF-IDF + linear SVM | 0.577 | 0.323 | 61.6% | 91.7% / 85.4% |
| MiniLM, no training | 0.607 | 0.437 | 62.6% | 85.4% / 68.8% |
| MiniLM embeddings + logistic regression | 0.712 | 0.510 | 75.6% | 95.8% / 89.6% |
| **MiniLM fine-tuned (selected)** | **0.788** | **0.585** | **80.7%** | **97.9% / 95.8%** |

- The split is by phrasing. Each issue has only 9 core phrasings, so the test asks whether a model understands new wording. A random split would score far higher and would be misleading.
- The winner was chosen on validation data only. The test set and hand-written set were not used to choose.
- The baselines trained on 31,139 rows; the two trained MiniLM models used a 12,000-row sample.
- After selection, the model was trained again on 16,000 rows covering all phrasings. **That shipped version scores 95.8% on both category and issue** on the hand-written set.
- The simple baselines were also checked with grouped cross-validation. Category macro F1 averaged 0.497 for logistic regression and 0.475 for the SVM, so the single split above slightly flatters them.
- A separate wording check flags fraud the classifier misses, such as a customer who handed over an OTP.

**Weakest categories** (F1): Charges & Fees 0.65, Net & Mobile Banking 0.66, Insurance & Disputes 0.67. **Strongest:** Account Opening & KYC 0.91, ATM Services 0.91.

### When to ask a person

| Minimum confidence | Handled automatically | Accuracy of those |
|---|---|---|
| None | 100% | 80.7% |
| **0.6 (default)** | **86.3%** | **87.9%** |
| 0.8 | 74.0% | 91.9% |
| 0.9 | 63.7% | 94.8% |

A case goes to review when category confidence is below 0.60, issue confidence is below 0.45, or priority is Critical. Calibration error is 0.05.

### Real CFPB complaints: trained on older ones, tested on newer ones

| Approach | Training rows | Macro F1 | Accuracy |
|---|---|---|---|
| **TF-IDF + logistic regression** | 45,952 | **0.734** | 84.5% |
| TF-IDF + linear SVM | 45,952 | 0.713 | **85.0%** |
| MiniLM fine-tuned | 8,000 | 0.688 | 83.2% |
| MiniLM embeddings + logistic regression | 8,000 | 0.620 | 77.9% |
| MiniLM, no training | none | 0.406 | 54.6% |

- **The simple models win here.** They used almost six times more data, because fine-tuning on the full set was too slow without a GPU. This is not a fair test of which method is best.
- Small classes are weak. "Other financial service" has 13 test rows and an F1 of 0.24.
- These models are for comparison only. The app does not use them.

### Not tested

**No LLM was run**, because none was configured. "MiniLM, no training" is the nearest free stand-in. To compare one, set `CIQ_LLM_PROVIDER` and run `python scripts/eval_llm.py`.

## 2. Sentiment, emotion and urgency

A public word list (VADER) extended with banking words and rules.

| Approach | Macro F1, synthetic | Accuracy, hand-written set |
|---|---|---|
| VADER alone | 0.373 | 35.4% |
| **Extended word list (in use)** | **0.625** | **54.2%** |
| TF-IDF + logistic regression | 0.281 | 50.0% |

- **This is the weakest model in the project.** On the hand-written set it gets about half right, mostly by mixing up neutral and negative.
- That is why sentiment can add at most 5 priority points.
- Anger (F1 0.99), frustration (0.92) and repeat wording (0.95) look strong only because the rules and the synthetic phrases share an author. Expect much lower scores on real text.
- Next step: label a few thousand real complaints and train a sentiment model.

## 3. Pattern and trend detection

Checked against answers built into the synthetic data.

| Task | Method | Result |
|---|---|---|
| Grouping similar complaints | K-means on embeddings, inside each category | 114 groups, purity 0.777, NMI 0.773, ARI 0.480 |
| Topics | NMF on TF-IDF | 20 topics, coherence (NPMI) 0.156, which is modest |
| Repeat complaints | Same customer, similar meaning, within 45 days | Precision 0.854, recall 0.732 |
| Unusual spikes | Daily count against the past 28 days | All 7 incidents found, day precision 0.88, recall 1.00 |
| Emerging issues | Recent 28 days against the previous 84 | Found the one planted trend, with no false alarms |

- Silhouette is 0.098, so groups overlap. Treat them as leads.
- Spikes were injected with multipliers from 9 to 25. Smaller real incidents will be harder to find.
- A group or trend is a **detected pattern**. A cause is confirmed only when a person records it.

## 4. Volume forecast

Daily totals, six rolling 30-day backtests.

| Model | Average error per day | Share of volume |
|---|---|---|
| Same day last week | 12.6 | 16.3% |
| Holt-Winters | 10.7 | 13.7% |
| **Ridge with calendar features (selected)** | **10.1** | **13.0%** |

The generator creates a smooth trend, so real volumes will be harder to forecast.

## 5. Resolution time and SLA breach risk

Trained on the oldest 80% of closed cases and tested on the newest 20% (8,114 rows).

| Model | Average error | Breach AUC |
|---|---|---|
| Overall median | 110.2 h | 0.750 |
| Median by priority | 99.4 h | 0.750 |
| Ridge | 95.1 h | 0.796 |
| **Gradient boosting (in use)** | 95.2 h | **0.797** |

- Errors of about four days are large. Use the model to **rank** cases by risk, not to promise a date.
- Gradient boosting is no better than ridge here. It was kept for its SHAP explanations.
- The strongest driver by far is the issue type.

## 6. Policy retrieval

| Check | Result |
|---|---|
| Right document first / in the top 3 | 97% / 100% of 30 questions |
| Answers with valid citations | 97% |
| Off-topic questions refused | 5 of 6 |
| Recommended sentences missing from the cited source | 0 of 497 |

- It wrongly answered "What is the home loan interest rate at my bank today?" with a loan passage.
- The questions share an author with the documents, so real questions will do worse.

## Use and misuse

| Fine | Not fine |
|---|---|
| Sorting and ordering complaints for staff | Closing, denying or refunding without a person |
| Finding patterns worth investigating | Reporting a detected pattern as a proven cause |
| Showing staff the relevant rule and its source | Giving customers legal advice or quoting a rule unchecked |

**Fairness:** the synthetic text is English with some Hinglish. The app has not been tested on Hindi or other Indian languages, on dictated complaints, or for differences between customer groups. Do that before real use.
