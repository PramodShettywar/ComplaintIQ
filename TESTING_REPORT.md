# Testing report

Last run: 31 December 2026, on Linux with 4 CPU cores, 16 GB of RAM and no GPU.

## Summary

| Check | Result |
|---|---|
| Python tests (SQLite) | 104 of 104 passed |
| Python tests (PostgreSQL) | 104 of 104 passed in 42 s |
| Browser tests on the full dataset | 9 of 9 passed |
| Hand-written complaints through the live app | Issue 46 of 48, priority 42 of 48, sentiment 26 of 48 |
| Policy questions | 30 of 30 found the right source in the top 3; 5 of 6 off-topic questions refused |
| Docker Compose with PostgreSQL | Passed |
| Docker image with networking off | Passed |
| Fresh clone, following the README | Passed, using Python packages that were already installed |
| Known vulnerabilities in dashboard packages (`npm audit`) | 0 |

**Which model was tested:** the Python tests build a small copy with 3,000 complaints and the fast TF-IDF classifier. The browser tests, hand-written complaints and Docker checks used the final fine-tuned model.

## What the Python tests cover

| File | Covers |
|---|---|
| `tests/test_nlp.py` | Data generator, personal data masking, text cleaning, sentiment, urgency, classifier, fraud wording |
| `tests/test_analytics.py` | Priority rules, SLA states, breach risk, forecast, spikes, clustering |
| `tests/test_rag_agents.py` | Retrieval, rule dates, citations, agent retries and fallbacks, assistant |
| `tests/test_api.py` | Every main endpoint, validation, roles, rate limits, audit log, PDF and CSV reports |

Safety behaviour tested directly:

- Personal data is masked in responses, storage and logs.
- Every recommended sentence appears in the source it cites.
- Repealed rules and rules not yet in force are not cited.
- Invented numbers or citations from an LLM are rejected.
- Instructions hidden in a complaint are treated as plain text.
- No endpoint replies to customers or issues refunds. Analysts cannot resolve Critical cases.

## Browser tests

All pages, filters, search, the full complaint lifecycle (analyse, register, correct, resolve), vague complaints, the assistant, downloads, confirming a root cause, and the phone layout.

## Speed

- Every page request on 60,000 complaints took under 0.25 s in a single-user check.
- Analysing one complaint took 0.325 s (median).
- No load test was run.

## Problems testing found

| Problem | Fix |
|---|---|
| **An OTP scam was confidently labelled a KYC problem and skipped human review** | A wording check now makes it Critical and sends it to a person, whatever the classifier says. It added no false alarms on 50,000 synthetic complaints |
| The 2019 failed-transaction rule had been repealed | The rule is now chosen by date |
| RBI guidance showed exceptions before the main rule | Rules now appear in their original order |
| A browser test failed on the full dataset | The test read the table too early and now waits |
| The confusion matrix hid four columns | It now uses the full page width |

## Hand-written complaints

- These were written by the same author as the generator, so they are easier than real complaints.
- The fraud wording check was added after seeing GOLD-16 fail, so its corrected priority is not an independent result.
- **Known weakness:** all six priority misses were rated too low by the rules, mostly for loans, cards, outages and insurance. The rules were not tuned to fix this, because that would make the score meaningless. Review `config/` with real cases.

Priority shows the app's answer, then the accepted answers in brackets.

| ID | Expected issue | Issue correct | Priority | Priority correct | Sentiment correct | Human review |
|---|---|---|---|---|---|---|
| GOLD-01 | UPI debited but beneficiary not credited | yes | Medium (Medium or High) | yes | yes |  |
| GOLD-02 | UPI debited but beneficiary not credited | yes | High (Medium or High) | yes | no |  |
| GOLD-03 | UPI refund delayed | yes | Medium (Medium or High) | yes | yes |  |
| GOLD-04 | UPI refund delayed | yes | Medium (Medium or High) | yes | no |  |
| GOLD-05 | UPI transaction declined | no: OTP not received | Low (Low or Medium) | yes | no |  |
| GOLD-06 | UPI PIN or registration failure | yes | Low (Low or Medium) | yes | no |  |
| GOLD-07 | NEFT or RTGS credit delayed | yes | High (Medium or High) | yes | yes |  |
| GOLD-08 | NEFT or RTGS credit delayed | yes | Medium (Medium or High) | yes | no |  |
| GOLD-09 | IMPS failed but amount debited | yes | Medium (Medium or High) | yes | no |  |
| GOLD-10 | Transfer sent to wrong account | yes | High (Medium or High) | yes | no |  |
| GOLD-11 | Beneficiary addition failure | yes | Low (Low or Medium) | yes | yes |  |
| GOLD-12 | Unauthorised UPI or online debit | yes | Critical (Critical) | yes | yes | yes |
| GOLD-13 | Unauthorised UPI or online debit | yes | Critical (Critical or High) | yes | no | yes |
| GOLD-14 | Unauthorised card transaction | yes | Critical (Critical) | yes | no | yes |
| GOLD-15 | Unauthorised card transaction | yes | Critical (Critical or High) | yes | yes | yes |
| GOLD-16 | Phishing or OTP fraud | no: Account frozen due to KYC | Critical (Critical) | yes | yes | yes |
| GOLD-17 | Phishing or OTP fraud | yes | Critical (Critical) | yes | no | yes |
| GOLD-18 | Account takeover or SIM swap | yes | Critical (Critical) | yes | no | yes |
| GOLD-19 | Incorrect credit card billing | yes | Low (Low or Medium or High) | yes | yes |  |
| GOLD-20 | Incorrect credit card billing | yes | Medium (Medium or High) | yes | yes |  |
| GOLD-21 | Credit card closure delayed | yes | Low (Medium or High) | no | yes |  |
| GOLD-22 | Credit card rewards or cashback missing | yes | Low (Low or Medium) | yes | yes |  |
| GOLD-23 | Credit card delivery or activation issue | yes | Low (Low or Medium) | yes | yes |  |
| GOLD-24 | Debit card declined at merchant | yes | Low (Low or Medium) | yes | yes | yes |
| GOLD-25 | Debit card blocked or not working | yes | Low (Low or Medium) | yes | no |  |
| GOLD-26 | Debit card replacement delayed | yes | Low (Low or Medium) | yes | yes |  |
| GOLD-27 | Loan disbursement delayed | yes | Low (Medium or High) | no | yes |  |
| GOLD-28 | EMI deducted twice or incorrectly | yes | Medium (Medium or High) | yes | yes |  |
| GOLD-29 | Loan closure or NOC not issued | yes | Low (Medium or High) | no | yes |  |
| GOLD-30 | Loan interest or foreclosure charge dispute | yes | Low (Low or Medium) | yes | yes |  |
| GOLD-31 | Loan recovery agent harassment | yes | Medium (High or Critical) | no | yes |  |
| GOLD-32 | KYC update pending | yes | Low (Low or Medium) | yes | yes |  |
| GOLD-33 | Account frozen due to KYC | yes | High (High or Critical) | yes | no |  |
| GOLD-34 | Account opening delayed | yes | Low (Low or Medium) | yes | no |  |
| GOLD-35 | KYC document rejected | yes | Low (Low or Medium) | yes | yes |  |
| GOLD-36 | Mobile app crash or login failure | yes | Low (Low or Medium) | yes | yes |  |
| GOLD-37 | Net banking outage | yes | Low (Medium or High) | no | no |  |
| GOLD-38 | OTP not received | yes | Low (Low or Medium) | yes | yes |  |
| GOLD-39 | Digital profile or password reset issue | yes | Low (Low or Medium) | yes | yes |  |
| GOLD-40 | ATM cash not dispensed but debited | yes | High (Medium or High) | yes | no |  |
| GOLD-41 | ATM partial cash dispensed | yes | Medium (Medium or High) | yes | no |  |
| GOLD-42 | ATM card captured or out of service | yes | Low (Low or Medium) | yes | no |  |
| GOLD-43 | Minimum balance penalty dispute | yes | Low (Low or Medium) | yes | no |  |
| GOLD-44 | Undisclosed service charge | yes | Low (Low or Medium) | yes | yes |  |
| GOLD-45 | Complaint not resolved or ignored | yes | Medium (Medium or High) | yes | yes |  |
| GOLD-46 | Rude or unhelpful staff | yes | Low (Low or Medium or High) | yes | no |  |
| GOLD-47 | Call centre unreachable | yes | Low (Low or Medium) | yes | no |  |
| GOLD-48 | Insurance mis-sold with bank product | yes | Low (Medium or High) | no | no |  |

## Not tested

- Real Indian bank complaints
- Any LLM provider
- Heavy load or many users at once
- Hindi and other Indian languages
- Independent security testing
- Windows and macOS

## Run the tests

```bash
# Python tests on SQLite
python -m pytest tests

# Browser tests, with the app running on port 8000
(cd frontend && BASE_URL=http://localhost:8000 npm run e2e)

# Hand-written complaints through the running app
python scripts/eval_gold.py http://localhost:8000

# Policy questions
python scripts/eval_rag.py
```
