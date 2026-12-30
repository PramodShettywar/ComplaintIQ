"""Score the configured LLM on the hand-written gold set and add the result to the evaluation file.

  CIQ_LLM_PROVIDER=openai_compatible CIQ_LLM_MODEL=llama3.1 PYTHONPATH=backend python scripts/eval_llm.py

Makes one call per complaint (48 calls), which costs money on a paid provider.
"""
import json
import sys

from complaintiq.config import ROOT, get_settings
from complaintiq.nlp import llm
from complaintiq.taxonomy import ISSUES


def main() -> None:
    if not llm.enabled():
        sys.exit("Set CIQ_LLM_PROVIDER first. See .env.example.")
    art = get_settings().artifacts_dir
    gold = json.loads((ROOT / "tests" / "gold_complaints.json").read_text())
    issue = cat = failed = 0
    for g in gold:
        try:
            p = llm.classify(g["text"])["issue"]
        except llm.LLMUnavailable as e:
            failed += 1
            print(g["id"], "failed:", e)
            continue
        issue += p == g["issue"]
        cat += ISSUES[p][0] == ISSUES[g["issue"]][0]
    n = len(gold)
    if failed == n:
        sys.exit("Every call failed, so nothing was saved.")
    res = f"{get_settings().llm_model or get_settings().llm_provider}, gold set: {issue}/{n} issues and {cat}/{n} categories correct, {failed} failed calls counted as wrong."
    f = art / "classification_synthetic.json"
    f.write_text(json.dumps(json.loads(f.read_text()) | {"llm": res}, indent=1))
    print(res)


if __name__ == "__main__":
    main()
