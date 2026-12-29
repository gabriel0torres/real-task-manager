"""FastAPI dependencies: database session, secrets, settings, authentication."""

from __future__ import annotations

from collections.abc import Callable, Iterator
from datetime import timedelta
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPBearer
from sqlalchemy.orm import Session

from rts.config import Settings
from rts.db import is_locked_error
from rts.models import User
from rts.security.crypto import SecretBox
from rts.security.permissions import Permission, role_has
from rts.services.auth import resolve_api_token, resolve_session

SESSION_COOKIE = "rts_session"

# What an API token with "consultar" may GET. Everything else is refused, so a new
# endpoint is closed to tokens until it is added here. Left out on purpose: variables,
# settings, notifications, users and tokens. Paths are relative to API_PREFIX.
API_PREFIX = "/api/v1"
TOKEN_READ_PATHS = frozenset(
    (
        "/status",
        "/dashboard",
        "/tree",
        "/system/worker",
        "/groups",
        "/groups/{group_id}",
        "/groups/{group_id}/execution-times",
        "/subcategories",
        "/subcategories/{subcategory_id}",
        "/subcategories/{subcategory_id}/sequences",
        "/sequences/{sequence_id}",
        "/tasks",
        "/tasks/{task_id}",
        "/runs",
        "/runs/{run_id}",
    )
)
# Logs may carry data the tasks print: a permission of their own.
TOKEN_LOG_PATHS = frozenset(
    ("/runs/{run_id}/log", "/runs/{run_id}/log.txt", "/runs/{run_id}/log/stream")
)
# Pollers call every few seconds: don't write "last used" to the database each time.
TOKEN_TOUCH_EVERY = timedelta(minutes=1)

# Only documents the scheme ("Authorize" in /api/docs); the guards read the header.
bearer_scheme = HTTPBearer(
    auto_error=False, scheme_name="Token de API", description="Token criado em Configurações."
)


def get_session(request: Request) -> Iterator[Session]:
    session: Session = request.app.state.session_factory()
    try:
        yield session
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def get_secret_box(request: Request) -> SecretBox:
    return request.app.state.secret_box


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


SessionDep = Annotated[Session, Depends(get_session)]
SecretBoxDep = Annotated[SecretBox, Depends(get_secret_box)]
SettingsDep = Annotated[Settings, Depends(get_app_settings)]


def current_user(request: Request, session: SessionDep) -> User:
    user = resolve_session(session, request.cookies.get(SESSION_COOKIE))
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED, detail="Faça login para continuar."
        )
    return user


CurrentUser = Annotated[User, Depends(current_user)]


def _check(user: User, permission: Permission) -> User:
    if not role_has(user.role, permission):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Sem permissão.")
    return user


def token_from_headers(request: Request) -> str | None:
    """``Authorization: Bearer <token>`` or ``X-RTS-Token: <token>``."""
    authorization = request.headers.get("authorization", "")
    if authorization.lower().startswith("bearer "):
        return authorization[7:].strip() or None
    return request.headers.get("x-rts-token") or None


def _token_reader(request: Request, session: Session, raw: str) -> User:
    """The owner of an API token allowed to read this endpoint (else 401/403)."""
    token = resolve_api_token(session, raw, touch_every=TOKEN_TOUCH_EVERY)
    if token is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Token de API inválido ou revogado.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    # The matched route's template; older FastAPI versions include the prefix, newer don't.
    path = getattr(request.scope.get("route"), "path", "").removeprefix(API_PREFIX)
    is_log = path in TOKEN_LOG_PATHS
    if request.method not in ("GET", "HEAD") or not (is_log or path in TOKEN_READ_PATHS):
        detail = "Tokens de API não têm acesso a este endereço."
    elif not token.can_read:
        detail = "Este token não tem permissão para consultar."
    elif is_log and not token.can_read_logs:
        detail = "Este token não tem permissão para ler logs."
    else:
        user = session.get(User, token.user_id)
        try:
            session.commit()  # last_used_at
        except Exception as exc:
            session.rollback()
            if not is_locked_error(exc):
                raise
        return user
    raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=detail)


def _reader_or_user(request: Request, session: Session) -> User:
    """An API token when one is sent (least privilege), else the logged-in user."""
    raw = token_from_headers(request)
    return _token_reader(request, session, raw) if raw else current_user(request, session)


def require(permission: Permission) -> Callable[..., User]:
    def checker(
        request: Request, session: SessionDep, _scheme: Annotated[object, Depends(bearer_scheme)]
    ) -> User:
        return _check(_reader_or_user(request, session), permission)

    return checker


def require_by_method(write: Permission, read: Permission = Permission.VIEW):
    """Router-level guard: GET/HEAD need ``read``, anything else needs ``write``."""

    def checker(
        request: Request, session: SessionDep, _scheme: Annotated[object, Depends(bearer_scheme)]
    ) -> User:
        user = _reader_or_user(request, session)
        return _check(user, read if request.method in ("GET", "HEAD") else write)

    return checker
