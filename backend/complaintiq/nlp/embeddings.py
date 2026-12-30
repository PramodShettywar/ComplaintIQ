"""Sentence embeddings: all-MiniLM-L6-v2, with an offline LSA (TF-IDF + SVD) fallback."""
import json
import logging
import shutil
import tarfile
import urllib.request
from functools import lru_cache
from pathlib import Path

import joblib
import numpy as np

from ..config import get_settings

log = logging.getLogger(__name__)
# Public ONNX export of sentence-transformers/all-MiniLM-L6-v2 published by the Chroma project (Apache-2.0)
MINILM_URL = "https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz"


def minilm_dir() -> Path:
    return get_settings().models_dir / "minilm"


def _from_onnx(dst: Path) -> None:
    """Rebuild trainable PyTorch weights from the ONNX initialisers."""
    import onnx
    import torch
    from onnx import numpy_helper
    from transformers import AutoTokenizer, BertConfig, BertModel

    tmp = dst.with_suffix(".tmp")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    tgz = tmp / "onnx.tgz"
    urllib.request.urlretrieve(MINILM_URL, tgz)
    with tarfile.open(tgz) as t:
        t.extractall(tmp, filter="data")
    src = tmp / "onnx"
    graph = onnx.load(str(src / "model.onnx")).graph
    init = {i.name: numpy_helper.to_array(i) for i in graph.initializer}
    # Linear weights are stored transposed under anonymous names; recover them from the MatMul nodes
    for node in graph.node:
        if node.op_type == "MatMul":
            for name in node.input:
                if name in init and "." not in name:
                    path = node.name.strip("/").replace("/", ".").removesuffix(".MatMul")
                    init[path + ".weight"] = init[name].T
    cfg = BertConfig(**{k: v for k, v in json.loads((src / "config.json").read_text()).items() if not k.startswith("_") and k != "transformers_version"})
    model = BertModel(cfg, add_pooling_layer=False)
    state = {}
    for k, ref in model.state_dict().items():
        if k not in init:
            raise RuntimeError(f"weight {k} missing in ONNX export")
        if tuple(init[k].shape) != tuple(ref.shape):
            raise RuntimeError(f"shape mismatch for {k}")
        state[k] = torch.tensor(np.array(init[k]), dtype=ref.dtype)
    model.load_state_dict(state)
    out = tmp / "out"
    model.save_pretrained(out)
    AutoTokenizer.from_pretrained(str(src)).save_pretrained(out)
    shutil.rmtree(dst, ignore_errors=True)
    out.rename(dst)
    shutil.rmtree(tmp, ignore_errors=True)


def ensure_minilm() -> bool:
    d = minilm_dir()
    if (d / "config.json").exists():
        return True
    try:
        _from_onnx(d)
        return True
    except Exception as e:
        log.warning("MiniLM unavailable (%s); using the LSA fallback", e)
        return False


class Embedder:
    """encode(list[str]) -> L2-normalised float32 matrix."""

    def __init__(self) -> None:
        s = get_settings()
        self.kind = "lsa"
        if (minilm_dir() / "config.json").exists():
            import torch
            from transformers import AutoModel, AutoTokenizer
            self.kind, self._torch = "minilm", torch
            self._tok = AutoTokenizer.from_pretrained(str(minilm_dir()))
            self._model = AutoModel.from_pretrained(str(minilm_dir()), add_pooling_layer=False).eval()
        elif (s.models_dir / "lsa.joblib").exists():
            self._lsa = joblib.load(s.models_dir / "lsa.joblib")
        else:
            raise RuntimeError("No embedding model. Run: python -m complaintiq.bootstrap")

    def encode(self, texts: list[str], batch: int = 128, max_len: int = 96) -> np.ndarray:
        if self.kind == "lsa":
            x = self._lsa.transform(texts).astype(np.float32)
        else:
            t, order = self._torch, np.argsort([len(x) for x in texts])
            x = np.zeros((len(texts), 384), np.float32)
            with t.inference_mode():
                for i in range(0, len(order), batch):
                    idx = order[i:i + batch]
                    enc = self._tok([texts[j] for j in idx], padding=True, truncation=True, max_length=max_len, return_tensors="pt")
                    h = self._model(**enc).last_hidden_state
                    m = enc["attention_mask"].unsqueeze(-1).float()
                    x[idx] = ((h * m).sum(1) / m.sum(1)).numpy()
        return x / np.maximum(np.linalg.norm(x, axis=1, keepdims=True), 1e-9)


def fit_lsa(texts: list[str]) -> None:
    from sklearn.decomposition import TruncatedSVD
    from sklearn.feature_extraction.text import TfidfVectorizer
    from sklearn.pipeline import make_pipeline
    s = get_settings()
    s.models_dir.mkdir(exist_ok=True)
    p = make_pipeline(TfidfVectorizer(sublinear_tf=True, ngram_range=(1, 2), min_df=1, max_features=60000), TruncatedSVD(min(128, max(2, len(texts) // 4)), random_state=0))
    joblib.dump(p.fit(texts), s.models_dir / "lsa.joblib")


@lru_cache
def get_embedder() -> Embedder:
    return Embedder()
