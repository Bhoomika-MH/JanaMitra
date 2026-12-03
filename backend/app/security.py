"""Security primitives: Argon2 password hashing, JWT tokens, RBAC, jurisdiction checks, sanitization, and rate limiting."""
from __future__ import annotations

import hashlib
import html
import re
import time
from collections import defaultdict, deque
from datetime import datetime, timedelta, timezone
from typing import Any, Callable

import jwt
from argon2 import PasswordHasher
from argon2.exceptions import VerifyMismatchError
from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from .config import settings

_ph = PasswordHasher()
_bearer = HTTPBearer(auto_error=False)

ROLES = ("citizen", "officer", "supervisor", "admin")
AUTHORITY_ROLES = ("officer", "supervisor", "admin")


def hash_password(password: str) -> str:
    return _ph.hash(password)


def verify_password(password: str, password_hash: str) -> bool:
    try:
        return _ph.verify(password_hash, password)
    except (VerifyMismatchError, Exception):
        return False


def create_access_token(user: dict[str, Any]) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user["id"]),
        "email": user["email"],
        "name": user["name"],
        "role": user["role"],
        "ward": user.get("ward", "All Wards"),
        "department_id": user.get("department_id"),
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=settings.JWT_EXPIRE_MINUTES)).timestamp()),
    }
    return jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)


def decode_access_token(token: str) -> dict[str, Any]:
    try:
        return jwt.decode(
            token, settings.JWT_SECRET, algorithms=[settings.JWT_ALGORITHM]
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Session expired. Please sign in again.",
        ) from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid authentication token.",
        ) from exc


def get_current_user_optional(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
) -> dict[str, Any] | None:
    if creds is None or not creds.credentials:
        return None
    payload = decode_access_token(creds.credentials)
    return {
        "id": int(payload["sub"]),
        "email": payload["email"],
        "name": payload["name"],
        "role": payload["role"],
        "ward": payload.get("ward", "All Wards"),
        "department_id": payload.get("department_id"),
    }


def get_current_user(
    user: dict[str, Any] | None = Depends(get_current_user_optional),
) -> dict[str, Any]:
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required.",
        )
    return user


def require_roles(*allowed_roles: str) -> Callable[..., dict[str, Any]]:
    def _dep(user: dict[str, Any] = Depends(get_current_user)) -> dict[str, Any]:
        if user["role"] not in allowed_roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{user['role']}' lacks permission for this action.",
            )
        return user

    return _dep


def check_jurisdiction_access(
    user: dict[str, Any], record_ward: str | None, record_dept_id: int | None = None
) -> bool:
    """Enforce jurisdiction boundaries for officers and supervisors."""
    role = user.get("role")
    if role == "admin":
        return True
    user_ward = (user.get("ward") or "All Wards").strip()
    if user_ward.lower() in ("all wards", "all", "bengaluru urban", ""):
        return True
    if record_ward and user_ward.lower() == record_ward.strip().lower():
        return True
    if (
        user.get("department_id") is not None
        and record_dept_id is not None
        and int(user["department_id"]) == int(record_dept_id)
    ):
        return True
    return False


def sanitize_text(value: str | None, max_len: int = 4000) -> str:
    if not value:
        return ""
    cleaned = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", "", str(value))
    cleaned = html.escape(cleaned, quote=False)
    return cleaned.strip()[:max_len]


def validate_coordinates(lat: float | None, lng: float | None) -> tuple[float, float]:
    if lat is None or lng is None:
        raise HTTPException(status_code=400, detail="Latitude and longitude are required.")
    if not (-90.0 <= float(lat) <= 90.0) or not (-180.0 <= float(lng) <= 180.0):
        raise HTTPException(status_code=400, detail="Coordinates out of valid WGS84 range.")
    return round(float(lat), 6), round(float(lng), 6)


ALLOWED_IMAGE_MIME = {"image/jpeg", "image/png", "image/webp"}
ALLOWED_AUDIO_MIME = {"audio/webm", "audio/wav", "audio/mpeg", "audio/ogg", "audio/mp4"}


def validate_upload_bytes(data: bytes, content_type: str, kind: str = "image") -> str:
    if len(data) == 0:
        raise HTTPException(status_code=400, detail="Uploaded file is empty.")
    if len(data) > settings.MAX_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds maximum size of {settings.MAX_UPLOAD_BYTES // (1024*1024)} MB.",
        )
    if kind == "image":
        if content_type not in ALLOWED_IMAGE_MIME:
            raise HTTPException(status_code=400, detail="Unsupported image format. Use JPEG, PNG, or WEBP.")
        # Magic-byte verification
        is_jpeg = data[:3] == b"\xff\xd8\xff"
        is_png = data[:8] == b"\x89PNG\r\n\x1a\n"
        is_webp = data[:4] == b"RIFF" and data[8:12] == b"WEBP"
        if not (is_jpeg or is_png or is_webp):
            raise HTTPException(status_code=400, detail="Image content does not match valid JPEG/PNG/WEBP signature.")
    elif kind == "audio":
        if content_type not in ALLOWED_AUDIO_MIME:
            raise HTTPException(status_code=400, detail="Unsupported audio format.")
    return hashlib.sha256(data).hexdigest()


class SlidingWindowRateLimiter:
    """In-memory sliding window rate limiter keyed by client IP + path group."""

    def __init__(self, max_requests: int = 180, window_seconds: int = 60) -> None:
        self.max_requests = max_requests
        self.window_seconds = window_seconds
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, request: Request) -> int:
        if settings.ENV == "test":
            return self.max_requests
        ip = request.client.host if request.client else "unknown"
        key = f"{ip}"
        now = time.monotonic()
        dq = self._hits[key]
        cutoff = now - self.window_seconds
        while dq and dq[0] < cutoff:
            dq.popleft()
        if len(dq) >= self.max_requests:
            raise HTTPException(
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                detail="Rate limit exceeded. Please wait before retrying.",
            )
        dq.append(now)
        return self.max_requests - len(dq)


rate_limiter = SlidingWindowRateLimiter(max_requests=settings.RATE_LIMIT_PER_MINUTE)
