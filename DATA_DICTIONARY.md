# Data dictionary

## Sources

| `source` | Real or synthetic | Rows | What it is |
|---|---|---|---|
| `synthetic_in` | **Synthetic** | 50,000 | Invented Indian banking complaints, 1 January 2025 to 30 December 2026 |
| `cfpb_us` | **Real public data** | 10,000 loaded, from 65,646 unique texts | US Consumer Financial Protection Bureau complaints from 2015 and 2016, de-identified by the CFPB |
| `live` | Entered by users | Grows with use | Complaints added through the form, the API or a CSV upload |

- CFPB data is downloaded from the [CFPB dataset on Kaggle](https://www.kaggle.com/datasets/kaggle/us-consumer-finance-complaints), the official copy of the [CFPB complaint database](https://www.consumerfinance.gov/data-research/consumer-complaints/).
- No public Indian complaint dataset with text was used. Indian volumes, trends, incidents and resolution times in the app are invented.
- CFPB rows keep only fields that exist. They have no customer ID, priority, SLA or resolution time.

## `complaints` table

| Field | Type | Meaning | Synthetic rows | CFPB rows |
|---|---|---|---|---|
| `id` | text | Complaint ID | `SYN-000001` | `CFPB-` plus CFPB ID |
| `source` | text | See above | `synthetic_in` | `cfpb_us` |
| `customer_id` | text | Made-up ID such as `CUST0001234` | Generated | Empty |
| `text` | text | Complaint text after PII masking | Generated | Real, masked by CFPB |
| `pii_masked` | JSON | Count of masked items by type | Computed | Computed |
| `category` | text | Product category | 12 categories | CFPB product name |
| `issue` | text | Specific issue | 44 issues | CFPB issue name |
| `label_source` | text | `dataset`, `model` or `human` | `dataset` | `dataset` |
| `category_confidence` | number | Model confidence, 0 to 1 | Empty | Empty |
| `submitted_at` | date and time | When it was received | Generated | Real date, no time |
| `channel` | text | Mobile App, Email, Call Centre, Branch, Web Portal, Social Media | Generated | CFPB submission route |
| `city` | text | City, or US state for CFPB | Generated | Real state |
| `status` | text | Open, In Progress, Awaiting Customer, Escalated, Resolved | Generated | Shown as Resolved |
| `resolved_at`, `resolution_hours` | date, number | When it was resolved and how long it took | Generated | Empty |
| `amount` | number | Rupee amount stated in the text | From text | Empty, unless read from the text |
| `sentiment`, `sentiment_score` | text, number | negative, neutral or positive; score from -1 to 1 | Computed | Computed |
| `anger`, `frustration`, `dissatisfaction` | number | Emotion strength, 0 to 1 | Computed | Computed |
| `urgency` | text | High, Medium or Low, from wording | Computed | Computed |
| `priority`, `priority_score` | text, number | From `config/policy.yaml` points | Computed | Empty |
| `reported_priority` | text | Simulated label from past triage staff, with noise | Generated | Empty |
| `due_at` | date and time | Internal SLA target. Not a regulatory deadline | Computed | Empty |
| `escalated` | yes or no | Whether it was escalated | Generated | No |
| `is_repeat` | yes or no | Follow-up to an earlier complaint, or wording says so | Generated or computed | From wording |
| `duplicate_of` | text | Earlier complaint found by the duplicate detector | Computed | Empty |
| `cluster_id` | number | Pattern group | Computed | Empty |

SLA state (`on_track`, `at_risk`, `overdue`, `met`, `breached`) is worked out when data is read, not stored.

## Other tables

| Table | Content |
|---|---|
| `review_items` | Cases waiting for a person, the suggestion, the decision and the reviewer |
| `clusters` | Pattern groups, their key terms, and whether a person confirmed or rejected a cause |
| `analytics_results` | Saved forecast, anomalies, topics, trends and resolution model results |
| `agent_runs` | Trace and result of each agent workflow run |
| `audit_logs` | Who did what and when. Never holds complaint text |

## How the synthetic data is made

- **Text:** each issue has 8 core phrasings. The generator adds openings, context, tone, urgency, amounts, dates, synonyms, typos, Hinglish and sometimes a second issue. About 3% are deliberately vague.
- **Imbalance:** UPI is about 23.5% of base volume and insurance about 1.5%.
- **Volume:** a slow upward trend, lower weekends, higher first five days of the month, and random noise.
- **Seven injected incidents** give a known answer for testing spike detection. They are listed in `artifacts/synthetic_ground_truth.json`.
- **One emerging issue:** phishing and OTP fraud grows from 20 November 2026.
- **Repeats:** 6% of rows are follow-ups by the same customer within 28 days.
- **Resolution time:** log-normal, and depends on priority, category, channel, repeats and weekday. A few cases get stuck.
- **Seed:** 42, so the same version of the code always makes the same data.

### Extra columns in the generated file, used only for evaluation

| Column | Meaning |
|---|---|
| `split` | `train`, `validation` or `test`. Assigned by phrasing, so test wording never appears in training |
| `phrase_id` | Which core phrasing was used, or -1 for vague text |
| `true_tone`, `tone_id` | The tone the generator used |
| `repeat_of` | The complaint this one follows up |

`data/processed/sample_1000.csv` is a 1,000-row sample you can open without building anything.

## Hand-written test set

`tests/gold_complaints.json` has 48 complaints written separately from the generator, with the expected issue, sentiment and acceptable priorities. They share an author with the generator, so real complaints will be harder. It is used only for checking, never for training or model selection.
