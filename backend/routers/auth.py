"""Auth endpoints (/auth/login, /auth/guest, /auth/me)."""

from __future__ import annotations

import uuid

from fastapi import APIRouter, Body, Depends, HTTPException, Request, status

from backend.auth import (
    AuthPrincipal,
    create_access_token,
    generate_guest_display_name,
    get_current_principal,
    normalize_role,
    verify_password,
)
from backend.models import AuthMeResponse, DriverAssignment, GuestLoginRequest, LoginRequest, LoginResponse
from backend.state import RuntimeState, format_iso_dt

router = APIRouter(prefix="/auth", tags=["Auth"])


def _assignment_to_model(a) -> DriverAssignment | None:
    if a is None:
        return None
    return DriverAssignment(
        assignment_id=a.assignment_id,
        driver_id=a.driver_id,
        bus_id=a.bus_id,
        route_id=a.route_id,
        trip_id=a.trip_id,
        valid_from=format_iso_dt(a.valid_from),
        valid_to=format_iso_dt(a.valid_to) if a.valid_to else None,
    )


@router.post("/guest", response_model=LoginResponse)
def guest_login(
    request: Request,
    body: GuestLoginRequest | None = Body(default=None),
) -> LoginResponse:
    """Issue a zero-credential anonymous passenger guest JWT with a random display name."""
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    settings = request.app.state.settings

    priority_class = body.priority_class if body is not None else "general"
    pid = str(uuid.uuid4())
    display_name = generate_guest_display_name()

    with state.lock:
        state.passengers[pid] = priority_class
    db.create_passenger(pid, priority_class)

    principal = AuthPrincipal(
        role="passenger",
        subject_id=pid,
        display_name=display_name,
        priority_class=priority_class,
    )
    token = create_access_token(principal, settings.jwt_secret, settings.jwt_exp_minutes)
    return LoginResponse(
        access_token=token,
        role="passenger",
        subject_id=pid,
        display_name=display_name,
    )


@router.post("/login", response_model=LoginResponse)
def login(body: LoginRequest, request: Request) -> LoginResponse:
    state: RuntimeState = request.app.state.state
    db = request.app.state.db
    settings = request.app.state.settings

    role = normalize_role(body.role)
    if role == "user":
        pid = body.passenger_id or str(uuid.uuid4())
        with state.lock:
            state.passengers[pid] = body.priority_class
        db.create_passenger(pid, body.priority_class)
        principal = AuthPrincipal(
            role="user",
            subject_id=pid,
            display_name="Anonymous Passenger",
            priority_class=body.priority_class,
        )
        token = create_access_token(principal, settings.jwt_secret, settings.jwt_exp_minutes)
        return LoginResponse(
            access_token=token,
            role="user",
            subject_id=pid,
            display_name="Anonymous Passenger",
        )

    if not body.username or not body.password:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="username and password are required",
        )

    with state.lock:
        acc = state.accounts_by_username.get(body.username.strip())

    if acc is None or not acc.is_active or acc.role != role or not verify_password(body.password, acc.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid username, password, or role",
        )

    assignment = state.active_assignment_for_driver(acc.id) if role == "driver" else None
    bus_id = assignment.bus_id if assignment else None

    principal = AuthPrincipal(
        role=role,
        subject_id=acc.id,
        display_name=acc.display_name,
        bus_id=bus_id,
    )
    token = create_access_token(principal, settings.jwt_secret, settings.jwt_exp_minutes)
    return LoginResponse(
        access_token=token,
        role=role,
        subject_id=acc.id,
        display_name=acc.display_name,
        bus_id=bus_id,
        assignment=_assignment_to_model(assignment),
    )


@router.get("/me", response_model=AuthMeResponse)
def auth_me(request: Request, principal: AuthPrincipal = Depends(get_current_principal)) -> AuthMeResponse:
    state: RuntimeState = request.app.state.state
    assignment = state.active_assignment_for_driver(principal.subject_id) if principal.role == "driver" else None
    return AuthMeResponse(
        role=principal.role,
        subject_id=principal.subject_id,
        display_name=principal.display_name,
        priority_class=principal.priority_class,  # type: ignore[arg-type]
        bus_id=assignment.bus_id if assignment else principal.bus_id,
        assignment=_assignment_to_model(assignment),
    )
