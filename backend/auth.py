"""JWT authentication, password hashing, guest tokens, and role-based access control."""

from __future__ import annotations

import hashlib
import hmac
import os
import secrets
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Iterable

import jwt
from fastapi import Depends, HTTPException, Request, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.models import Role

_BEARER = HTTPBearer(auto_error=False)

_GUEST_ADJECTIVES = (
    "Swift",
    "Calm",
    "Bright",
    "Steady",
    "Kind",
    "Nimble",
    "Green",
    "Morning",
)
_GUEST_NOUNS = (
    "Rider",
    "Commuter",
    "Traveler",
    "Passenger",
    "Wayfarer",
)


def generate_guest_display_name() -> str:
    adj = secrets.choice(_GUEST_ADJECTIVES)
    noun = secrets.choice(_GUEST_NOUNS)
    tag = secrets.randbelow(9000) + 1000
    return f"{adj} {noun} #{tag}"


def build_demo_accounts(
    admin_password: str,
    driver_password: str,
    simulator_password: str,
) -> list[tuple[str, str, str, str, str]]:
    """Return configured demo accounts using secrets provided via .env/Settings."""
    accounts: list[tuple[str, str, str, str, str]] = []
    if admin_password:
        accounts.append(("admin-01", "admin", "BMTC Control Admin", "admin", admin_password))
    if simulator_password:
        accounts.append(("sim-01", "simulator", "TransitPulse Simulator", "simulator", simulator_password))
    if driver_password:
        accounts.extend(
            [
                ("drv-01", "driver", "Driver 1 (500-D)", "driver1", driver_password),
                ("drv-02", "driver", "Driver 2 (401-K)", "driver2", driver_password),
                ("drv-03", "driver", "Driver 3 (143)", "driver3", driver_password),
                ("drv-04", "driver", "Driver 4 (215)", "driver4", driver_password),
                ("drv-05", "driver", "Driver 5 (12)", "driver5", driver_password),
            ]
        )
    return accounts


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


def _expand_roles(roles: Iterable[Role]) -> set[Role]:
    expanded = set(roles)
    if "user" in expanded or "passenger" in expanded:
        expanded.add("user")
        expanded.add("passenger")
    return expanded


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
    if role not in {"user", "passenger", "driver", "admin", "simulator"} or not sub:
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
    allowed = _expand_roles(allowed_roles)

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
    if principal.role not in _expand_roles(allowed_roles):
        return None
    return principal
