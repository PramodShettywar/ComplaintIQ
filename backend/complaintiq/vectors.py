"""Similarity search over complaint embeddings (brute-force cosine: about 10 ms for 60k vectors)."""
import threading
from functools import lru_cache

import joblib
import numpy as np

from .config import get_settings


def _path():
    return get_settings().data_dir / "processed" / "vectors.npz"


class VectorStore:
    def __init__(self):
        self._lock = threading.Lock()
        if _path().exists():
            z = np.load(_path(), allow_pickle=False)
            self.ids, self.x = z["ids"].astype(str), z["x"].astype(np.float32)
        else:
            self.ids, self.x = np.array([], dtype=str), np.zeros((0, 1), np.float32)

    def add(self, cid: str, v: np.ndarray) -> None:
        with self._lock:
            self.x = np.vstack([self.x, v[None]]) if len(self.ids) else v[None].astype(np.float32)
            self.ids = np.append(self.ids, cid)
            save(self.ids, self.x)

    def search(self, v: np.ndarray, k: int = 10, exclude: str | None = None) -> list[tuple[str, float]]:
        ids, x = self.ids, self.x
        if not len(ids):
            return []
        s = x @ v
        top = np.argpartition(-s, min(k + 1, len(s) - 1))[:k + 1]
        return [(str(ids[i]), round(float(s[i]), 4)) for i in top[np.argsort(-s[top])] if ids[i] != exclude][:k]

    def get(self, cid: str) -> np.ndarray | None:
        i = np.nonzero(self.ids == cid)[0]
        return self.x[i[0]] if len(i) else None


def save(ids, x) -> None:
    p = _path()
    tmp = p.with_name("vectors_tmp.npz")
    np.savez(tmp, ids=np.asarray(ids, dtype=str), x=np.asarray(x, dtype=np.float16))
    tmp.replace(p)


@lru_cache
def get_store() -> VectorStore:
    return VectorStore()


def save_centroids(c: dict[int, np.ndarray], cats: dict[int, str]) -> None:
    joblib.dump((c, cats), get_settings().models_dir / "centroids.joblib")


def nearest_cluster(v: np.ndarray, category: str) -> tuple[int, float] | None:
    p = get_settings().models_dir / "centroids.joblib"
    if not p.exists():
        return None
    c, cats = joblib.load(p)
    s = [(k, float(c[k] @ v)) for k in c if cats[k] == category]
    return max(s, key=lambda t: t[1]) if s else None
