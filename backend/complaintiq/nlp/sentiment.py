"""Sentiment, emotion, urgency and repeat-complaint detection.

Hybrid of the public VADER lexicon and a banking lexicon. Sentiment is a customer-experience signal; the priority
engine caps its weight so a politely worded fraud report still outranks an angry reward-points query.
"""
import re
from functools import lru_cache

from vaderSentiment.vaderSentiment import SentimentIntensityAnalyzer

_BANK_LEX = {  # valence on VADER's -4..4 scale; banking nouns that VADER scores wrongly are neutralised
    "credit": 0, "credited": 0, "interest": 0, "balance": 0, "security": 0, "secure": 0, "debit": 0, "please": 0, "kindly": 0, "number": 0,
    "reward": 0, "rewards": 0, "benefit": 0, "benefits": 0, "approved": 0, "like": 0, "help": 0, "pay": 0, "dear": 0, "respected": 0, "sufficient": 0,
    "promised": -.4, "share": 0, "shared": 0, "united": 0, "accept": 0, "fine": 0, "free": 0, "failed": -1.2, "fails": -1.0, "declined": -1.0, "deducted": -.5, "pending": -.7, "delayed": -1.2,
    "stuck": -1.3, "unauthorised": -2.2, "harassment": -3, "harassing": -3, "fed": -.6, "pathetic": -3.2, "robbery": -3.2, "shameful": -3, "unacceptable": -2.6,
    "nonsense": -2.4, "disgusted": -3, "furious": -3.4, "hidden": -1.0, "refused": -1.4, "ignored": -1.6, "abused": -3, "rude": -2.3, "rudely": -2.3, "tense": -1.6, "annoying": -2,
    "scam": -2.6, "scammed": -2.8, "useless": -2.2}
_RX = {
    "anger": r"furious|unacceptable|worst|cheat(?:ing|ers)?\b|robbery|shameful|disgust|nonsense|pathetic|useless|liars?|thie(?:f|ves)|ridiculous|outrageous|fed up with your",
    "frustration": r"frustrat|fed up|tired of|again and again|many times|nobody (?:is )?(?:help|repl|pick)|pillar to post|had enough|every time|annoying|no use|copy paste|disappointed|endlessly|goes nowhere|keeps? (?:sending|giving|postpon|saying|offering)",
    "worry": r"worried|scared|tense|hard earned|afraid|not slept|anxious|treatment|poor person",
}
_RX = {k: re.compile(v, re.I) for k, v in _RX.items()}
_URG_HIGH = re.compile(r"(?i)urgent|emergency|immediately|asap|right now|today itself|hospital|block (?:it|my|the)|last date|deadline|tomorrow|transfers continue|cannot even buy|salary is stuck|locked out")
_URG_MED = re.compile(r"(?i)\bsoon\b|as early|pending (?:for|since)|even after|waiting|still (?:not|pending|waiting)|stuck|bounced")
_REPEAT = re.compile(r"(?i)already complained|complained (?:before|many|earlier|again)|(?:second|third|2nd|3rd|\d+) (?:complaint|reminder|time)|\d+ complaint on the same|raising this again|earlier ticket|same (?:issue|problem) again|previous complaint|marked resolved|closed without")
_ESCALATE = re.compile(r"(?i)ombudsman|consumer (?:court|forum)|\brbi portal|approach rbi|complain(?:t)? (?:to|on) (?:the )?rbi|lawyer|legal (?:action|notice)|police|cyber ?cell")


@lru_cache
def _vader() -> SentimentIntensityAnalyzer:
    a = SentimentIntensityAnalyzer()
    a.lexicon.update(_BANK_LEX)
    return a


def analyse(text: str) -> dict:
    """Return sentiment label and score, emotion scores (0-1), urgency, and repeat/escalation language flags."""
    # Casing is shouting, handled as a separate anger cue, so VADER sees normalised case
    letters = [c for c in text if c.isalpha()]
    shouting = len(letters) > 25 and sum(c.isupper() for c in letters) / len(letters) > .6
    score = _vader().polarity_scores(text.lower())["compound"]
    hits = {k: len(rx.findall(text)) for k, rx in _RX.items()}
    emo = {k: min(1.0, .5 * n + (.1 if n else 0)) for k, n in hits.items()}
    if shouting:
        emo["anger"] = min(1.0, emo["anger"] + .4)
    if emo["anger"] >= .5 or emo["frustration"] >= .5:
        score = min(score, -.35)
    label = "negative" if score <= -.25 else "positive" if score >= .35 else "neutral"
    urgency = "High" if _URG_HIGH.search(text) else "Medium" if _URG_MED.search(text) or emo["worry"] >= .5 else "Low"
    return {"sentiment": label, "sentiment_score": round(score, 3), "anger": round(emo["anger"], 2), "frustration": round(emo["frustration"], 2),
            "worry": round(emo["worry"], 2), "dissatisfaction": round(min(1.0, max(0, -score) * .6 + .4 * max(emo["anger"], emo["frustration"])), 2),
            "urgency": urgency, "repeat_language": bool(_REPEAT.search(text)), "escalation_language": bool(_ESCALATE.search(text))}
