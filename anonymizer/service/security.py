"""Mots de passe (Argon2), jetons JWT courts et frein à la force brute (EF9)."""

import threading
import time
from collections import defaultdict, deque
from datetime import UTC, datetime, timedelta

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerificationError

_hasher = PasswordHasher()
# Hachage factice : un email inconnu coûte le même temps qu'un mauvais mot de passe.
_DUMMY_HASH = _hasher.hash("dummy-password-for-timing")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password: str, password_hash: str | None) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except VerificationError:
        return False


def make_token(user_id: int, secret: str, minutes: int) -> str:
    exp = datetime.now(UTC) + timedelta(minutes=minutes)
    return jwt.encode({"sub": str(user_id), "exp": exp}, secret, algorithm="HS256")


def read_token(token: str, secret: str) -> int | None:
    try:
        return int(jwt.decode(token, secret, algorithms=["HS256"])["sub"])
    except (jwt.PyJWTError, KeyError, ValueError):
        return None


class LoginThrottle:
    """Freine la force brute : au-delà de `max_failures` échecs dans la fenêtre, refus (429).

    Deux compteurs : par compte (un mot de passe attaqué) et par adresse IP (un attaquant qui essaie
    un mot de passe courant sur beaucoup de comptes).
    shortcut: compteurs en mémoire, propres à chaque processus API ; avec plusieurs instances,
    les mettre dans Redis.
    """

    def __init__(self, max_failures: int = 5, max_ip_failures: int = 20, window_s: float = 900):
        self.limits = {"user": max_failures, "ip": max_ip_failures}
        self.window = window_s
        self._fails: dict[str, deque] = defaultdict(deque)
        self._lock = threading.Lock()

    def _recent(self, key: str, now: float) -> deque:
        q = self._fails[key]
        while q and q[0] <= now - self.window:
            q.popleft()
        return q

    def retry_after(self, email: str, ip: str, now: float | None = None) -> int:
        """0 si la tentative est permise, sinon le nombre de secondes à attendre."""
        now = time.monotonic() if now is None else now
        with self._lock:
            waits = [
                q[0] + self.window - now
                for kind, key in (("user", email), ("ip", ip))
                if len(q := self._recent(f"{kind}:{key}", now)) >= self.limits[kind]
            ]
        return max(1, int(max(waits))) if waits else 0

    def failed(self, email: str, ip: str, now: float | None = None) -> None:
        now = time.monotonic() if now is None else now
        with self._lock:
            self._fails[f"user:{email}"].append(now)
            self._fails[f"ip:{ip}"].append(now)

    def succeeded(self, email: str) -> None:
        with self._lock:
            self._fails.pop(f"user:{email}", None)
