"""JWT authentication, password hashing, and role-based access control."""

from __future__ import annotations

import hashlib
import hmac
import os
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

import jwt
from fastapi import Depends, HTTPException, Request, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.models import Role

_BEARER = HTTPBearer(auto_error=False)

DEMO_ACCOUNTS: list[tuple[str, str, str, str, str]] = [
    # (id, role, display_name, username, plain_password)
    ("admin-01", "admin", "BMTC Control Admin", "admin", "admin123"),
    ("sim-01", "simulator", "TransitPulse Simulator", "simulator", "sim123"),
    ("drv-01", "driver", "Driver 1 (500-D)", "driver1", "driver123"),
    ("drv-02", "driver", "Driver 2 (401-K)", "driver2", "driver123"),
    ("drv-03", "driver", "Driver 3 (143)", "driver3", "driver123"),
    ("drv-04", "driver", "Driver 4 (215)", "driver4", "driver123"),
    ("drv-05", "driver", "Driver 5 (12)", "driver5", "driver123"),
]


def hash_password(password: str, salt: str | None = None) -> str:
    salt_hex = salt or os.urandom(16).hex()
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_hex.encode("utf-8"), 100_000)
    return f"pbkdf2_sha256${salt_hex}${dk.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    if stored_hash.startswith("pbkdf2_sha256$"):
        parts = stored_hash.split("$", 2)
        if len(parts) != 3:
            return False
        _, salt_hex, expected_hex = parts
        dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt_hex.encode("utf-8"), 100_000)
        return hmac.compare_digest(dk.hex(), expected_hex)
    return hmac.compare_digest(password, stored_hash)


def normalize_role(role: str) -> Role:
    r = role.strip().lower()
    if r == "passenger":
        return "user"
    if r in {"user", "driver", "admin", "simulator"}:
        return r  # type: ignore[return-value]
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=f"Invalid role: {role!r}")


@dataclass(frozen=True)
class AuthPrincipal:
    role: Role
    subject_id: str
    display_name: str | None = None
    priority_class: str | None = None
    bus_id: str | None = None


def create_access_token(
    principal: AuthPrincipal,
    secret: str,
    exp_minutes: int = 720,
) -> str:
    now = datetime.now(timezone.utc)
    payload = {
        "sub": principal.subject_id,
        "role": principal.role,
        "name": principal.display_name,
        "priority_class": principal.priority_class,
        "bus_id": principal.bus_id,
        "iat": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=exp_minutes)).timestamp()),
    }
    return jwt.encode(payload, secret, algorithm="HS256")


def decode_access_token(token: str, secret: str) -> AuthPrincipal:
    try:
        data = jwt.decode(token, secret, algorithms=["HS256"])
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired authentication token",
        ) from exc

    role = data.get("role")
    sub = data.get("sub")
    if role not in {"user", "driver", "admin", "simulator"} or not sub:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Malformed token claims",
        )
    return AuthPrincipal(
        role=role,
        subject_id=str(sub),
        display_name=data.get("name"),
        priority_class=data.get("priority_class"),
        bus_id=data.get("bus_id"),
    )


def get_current_principal(
    request: Request,
    creds: HTTPAuthorizationCredentials | None = Depends(_BEARER),
) -> AuthPrincipal:
    if creds is None or not creds.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Missing bearer token",
        )
    settings = request.app.state.settings
    return decode_access_token(creds.credentials, settings.jwt_secret)


def require_roles(*allowed_roles: Role):
    allowed: set[Role] = set(allowed_roles)

    def _dependency(principal: AuthPrincipal = Depends(get_current_principal)) -> AuthPrincipal:
        if principal.role not in allowed:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Role '{principal.role}' is not permitted for this endpoint",
            )
        return principal

    return _dependency


def extract_ws_principal(websocket: WebSocket, allowed_roles: Iterable[Role]) -> AuthPrincipal | None:
    token = websocket.query_params.get("token")
    if not token:
        auth_header = websocket.headers.get("authorization", "")
        if auth_header.lower().startswith("bearer "):
            token = auth_header[7:].strip()
    if not token:
        return None
    settings = websocket.app.state.settings
    try:
        principal = decode_access_token(token, settings.jwt_secret)
    except HTTPException:
        return None
    if principal.role not in set(allowed_roles):
        return None
    return principal
