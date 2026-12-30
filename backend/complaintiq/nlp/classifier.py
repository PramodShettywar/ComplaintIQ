"""Issue and category classifiers.

One issue-level model gives P(issue); P(category) is the sum over that category's issues, so the two can never disagree.
"""
import json
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np

from ..config import get_settings
from ..taxonomy import CATEGORIES, TAXONOMY, issue_category
from .preprocess import normalise


def make_tfidf_lr(c: float = 4.0):
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.linear_model import LogisticRegression
    from sklearn.pipeline import make_pipeline
    return make_pipeline(TfidfVectorizer(preprocessor=normalise, ngram_range=(1, 2), min_df=3, max_features=60000, sublinear_tf=True),
                         LogisticRegression(C=c, class_weight="balanced", max_iter=400))


def make_tfidf_svm(c: float = .3):
    from sklearn.calibration import CalibratedClassifierCV
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import make_pipeline
    from sklearn.svm import LinearSVC
    return make_pipeline(TfidfVectorizer(preprocessor=normalise, ngram_range=(1, 2), min_df=3, max_features=60000, sublinear_tf=True),
                         CalibratedClassifierCV(LinearSVC(C=c, class_weight="balanced"), cv=3, n_jobs=3))


_FILLER = set(" a an the i my me we our you your he she it is was were be been am are has have had do did to of in on at by for from and or but that this with as so if got not no any some".split(" "))


class TransformerClassifier:
    """MiniLM encoder fine-tuned with a linear head (mean pooling, class-weighted loss)."""

    def __init__(self, base: Path, classes: list[str] | None = None, max_len: int = 80):
        self.base, self.classes_, self.max_len = Path(base), classes, max_len
        self._net = self._tok = None

    def _build(self, n: int, pretrained: bool = True):
        import torch
        from transformers import AutoConfig, AutoModel, AutoTokenizer

        class Net(torch.nn.Module):
            def __init__(s, base):
                super().__init__()
                s.enc = (AutoModel.from_pretrained(str(base), add_pooling_layer=False) if pretrained
                         else AutoModel.from_config(AutoConfig.from_pretrained(str(base)), add_pooling_layer=False))
                s.drop, s.head = torch.nn.Dropout(.1), torch.nn.Linear(s.enc.config.hidden_size, n)

            def forward(s, enc):
                h, m = s.enc(**enc).last_hidden_state, enc["attention_mask"].unsqueeze(-1).float()
                return s.head(s.drop((h * m).sum(1) / m.sum(1)))

        self._tok, self._net = AutoTokenizer.from_pretrained(str(self.base)), Net(self.base)

    def fit(self, texts, y, epochs: int = 2, batch: int = 32, lr: float = 1e-4, seed: int = 0, log=print):
        import torch
        torch.manual_seed(seed)
        self.classes_ = sorted(set(y))
        ids = {c: i for i, c in enumerate(self.classes_)}
        t = np.array([ids[v] for v in y])
        self._build(len(self.classes_))
        w = np.sqrt(len(t) / (len(self.classes_) * np.bincount(t, minlength=len(self.classes_))))
        loss_fn = torch.nn.CrossEntropyLoss(weight=torch.tensor(w, dtype=torch.float32))
        opt = torch.optim.AdamW([{"params": self._net.enc.parameters(), "lr": lr}, {"params": self._net.head.parameters(), "lr": 2e-3}])
        steps = epochs * (len(t) // batch + 1)
        sched = torch.optim.lr_scheduler.OneCycleLR(opt, [lr, 2e-3], total_steps=steps, pct_start=.1)
        rng, step = np.random.default_rng(seed), 0
        self._net.train()
        for _ in range(epochs):
            order = rng.permutation(len(t))
            for i in range(0, len(t), batch):
                j = order[i:i + batch]
                enc = self._tok([texts[k] for k in j], padding=True, truncation=True, max_length=self.max_len, return_tensors="pt")
                loss = loss_fn(self._net(enc), torch.tensor(t[j]))
                opt.zero_grad()
                loss.backward()
                torch.nn.utils.clip_grad_norm_(self._net.parameters(), 1.0)
                opt.step()
                sched.step()
                step += 1
                if step % 100 == 0:
                    log(f"step {step}/{steps} loss {loss.item():.3f}", flush=True)
        self._net.eval()
        return self

    def predict_proba(self, texts, batch: int = 128) -> np.ndarray:
        import torch
        texts = list(texts)
        out = np.zeros((len(texts), len(self.classes_)), np.float32)
        order = np.argsort([len(x) for x in texts])
        with torch.inference_mode():
            for i in range(0, len(texts), batch):
                j = order[i:i + batch]
                enc = self._tok([texts[k] for k in j], padding=True, truncation=True, max_length=self.max_len, return_tensors="pt")
                out[j] = torch.softmax(self._net(enc), 1).numpy()
        return out

    def save(self, d: Path):
        import torch
        d.mkdir(parents=True, exist_ok=True)
        # Half precision halves the file size; weights return to 32-bit on load. Config and tokenizer make the folder self-contained.
        torch.save({k: v.half() if v.is_floating_point() else v for k, v in self._net.state_dict().items()}, d / "model.pt")
        self._net.enc.config.save_pretrained(d)
        self._tok.save_pretrained(d)
        (d / "meta.json").write_text(json.dumps({"classes": self.classes_, "max_len": self.max_len}))

    @classmethod
    def load(cls, d: Path):
        import torch
        meta = json.loads((d / "meta.json").read_text())
        m = cls(d, meta["classes"], meta["max_len"])
        m._build(len(meta["classes"]), pretrained=False)
        m._net.load_state_dict(torch.load(d / "model.pt", weights_only=True))
        m._net.eval()
        return m


def to_category_proba(proba: np.ndarray, classes: list[str]) -> np.ndarray:
    out = np.zeros((len(proba), len(CATEGORIES)))
    for j, c in enumerate(classes):
        out[:, CATEGORIES.index(issue_category(c))] += proba[:, j]
    return out


class ComplaintClassifier:
    """Production wrapper: loads the selected model and applies confidence thresholds."""

    def __init__(self):
        s = get_settings()
        sel = s.models_dir / "production.json"
        if not sel.exists():
            raise RuntimeError("No trained model. Run: python -m complaintiq.bootstrap")
        self.info = json.loads(sel.read_text())
        self.name = self.info["model"]
        if self.name == "minilm_finetuned":
            self.model = TransformerClassifier.load(s.models_dir / "issue_minilm")
        else:
            self.model = joblib.load(s.models_dir / f"issue_{self.name}.joblib")
        self.classes = list(self.model.classes_)

    def proba(self, texts: list[str]) -> np.ndarray:
        return self.model.predict_proba(texts)

    def predict(self, texts: list[str]) -> list[dict]:
        s, p = get_settings(), self.proba(texts)
        cp, out = to_category_proba(p, self.classes), []
        for row, crow in zip(p, cp):
            cat = CATEGORIES[int(crow.argmax())]
            idx = [self.classes.index(i.name) for i in TAXONOMY[cat]["issues"] if i.name in self.classes]
            best = max(idx, key=lambda j: row[j])
            cc, ic = float(crow.max()), float(row[best])
            out.append({"category": cat, "category_confidence": round(cc, 4), "issue": self.classes[best], "issue_confidence": round(ic, 4),
                        "needs_review": cc < s.category_confidence_threshold or ic < s.issue_confidence_threshold,
                        "alternatives": [{"issue": self.classes[j], "category": issue_category(self.classes[j]), "confidence": round(float(row[j]), 4)}
                                         for j in np.argsort(-row)[:4] if j != best][:3]})
        return out

    def explain(self, text: str, issue: str, top: int = 8) -> list[dict]:
        """Word-occlusion explanation: how much P(issue) drops when a word is removed. Works for any model."""
        words = text.split()[:70]
        if len(words) < 2:
            return []
        j = self.classes.index(issue)
        p = self.proba([" ".join(words)] + [" ".join(words[:i] + words[i + 1:]) for i in range(len(words))])[:, j]
        seen, out = set(), []
        for i in np.argsort(-(p[0] - p[1:])):
            w, d = words[i].strip(".,!?'\"").lower(), float(p[0] - p[1 + i])
            if d > .002 and w not in _FILLER and w not in seen:
                seen.add(w)
                out.append({"word": w, "impact": round(d, 4)})
        return out[:top]


@lru_cache
def get_classifier() -> ComplaintClassifier:
    return ComplaintClassifier()


