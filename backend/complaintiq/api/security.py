"""API keys, roles, rate limiting, security headers and audit logging."""
import hmac
import logging
import threading
import time
from collections import defaultdict, deque
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request
from fastapi.responses import JSONResponse

from ..config import get_settings
from ..db import AuditLog, session

log = logging.getLogger(__name__)
ROLES = ["viewer", "analyst", "supervisor", "admin"]


@dataclass(frozen=True)
class Actor:
    name: str
    role: str


def _keys() -> dict[str, str]:
    out = {}
    for part in get_settings().api_keys.split(","):
        key, _, role = part.strip().rpartition(":")
        if key and role in ROLES:
            out[key] = role
    return out


def current_actor(x_api_key: str | None = Header(default=None)) -> Actor:
    s = get_settings()
    if not s.auth_enabled:
        return Actor("demo-user", s.demo_role)
    for k, role in _keys().items():
        if x_api_key and hmac.compare_digest(k.encode(), x_api_key.encode()):
            return Actor(f"{role}-key", role)
    raise HTTPException(401, "A valid X-API-Key header is required")


def require(role: str):
    """Dependency that needs at least this role."""
    def dep(actor: Actor = Depends(current_actor)) -> Actor:
        if ROLES.index(actor.role) < ROLES.index(role):
            raise HTTPException(403, f"This action needs the {role} role")
        return actor
    return dep


def audit(actor: Actor, action: str, target: str | None = None, **detail) -> None:
    """Record who did what. Never pass complaint text or PII in detail."""
    with session() as s:
        s.add(AuditLog(actor=actor.name, role=actor.role, action=action, target=target, detail=detail))
        s.commit()


class RateLimiter:
    """Sliding one-minute window per client. In-memory, so use a shared store when running several replicas."""

    def __init__(self):
        self.hits: dict[str, deque] = defaultdict(deque)
        self.lock = threading.Lock()

    def allow(self, key: str, limit: int) -> bool:
        t = time.monotonic()
        with self.lock:
            if len(self.hits) > 10000:
                self.hits = defaultdict(deque, {k: v for k, v in self.hits.items() if v and t - v[-1] < 60})
            q = self.hits[key]
            while q and t - q[0] > 60:
                q.popleft()
            if len(q) >= limit:
                return False
            q.append(t)
            return True


limiter = RateLimiter()
_AI = ("/api/analyze", "/api/assistant")
MAX_BODY = 10 * 1024 * 1024


async def guard(request: Request, call_next):
    """Rate limits, body-size cap and security headers for every request."""
    s, path = get_settings(), request.url.path
    if path.startswith("/api/") and path != "/api/health":
        who = request.client.host if request.client else "unknown"
        ai = path in _AI or (request.method == "POST" and path.startswith("/api/complaints"))
        if not limiter.allow(f"{who}:all", s.rate_limit_per_minute) or (ai and not limiter.allow(f"{who}:ai", s.ai_rate_limit_per_minute)):
            return JSONResponse({"detail": "Too many requests. Wait a minute and try again."}, 429, {"Retry-After": "60"})
        n = request.headers.get("content-length", "0")
        if not n.isdigit() or int(n) > MAX_BODY:
            return JSONResponse({"detail": "Request body is too large"}, 413)
    r = await call_next(request)
    r.headers.update({"X-Content-Type-Options": "nosniff", "X-Frame-Options": "DENY", "Referrer-Policy": "no-referrer", "Permissions-Policy": "camera=(), microphone=(), geolocation=()"})
    if path.startswith("/api/"):
        r.headers["Cache-Control"] = "no-store"
    elif not path.startswith(("/docs", "/redoc")):
        r.headers["Content-Security-Policy"] = "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'"
    return r
