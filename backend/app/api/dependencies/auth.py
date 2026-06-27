"""Authentication dependencies for the API.

The API learns the caller's identity here and binds it to the request so every DB session in
the request runs under the correct Row-Level Security identity.

Production path: the browser talks to FastAPI directly and presents a JWT issued by Better
Auth's ``jwt`` plugin — carried in the ``billing.jwt`` cookie (preferred) or an
``Authorization: Bearer <token>`` header. We verify it against the issuer's JWKS (see
``token.AccessTokenVerifier``) and use ``sub`` as ``user_id``.

Development path: until the frontend is wired (or for direct API testing), the backend trusts
an ``X-User-Id`` header — but only when ``ENVIRONMENT == development`` and
``DEV_TRUST_USER_HEADER`` is set. This is never honoured outside development.
"""
from __future__ import annotations

import asyncio
from typing import AsyncIterator

from fastapi import Depends, Header, HTTPException, Request, status

from app.api.dependencies.token import TokenError, get_token_verifier
from app.config.settings import get_settings
from app.core.context_manager import identity_scope


async def get_current_user_id(
    request: Request,
    x_user_id: str | None = Header(default=None, alias="X-User-Id"),
    authorization: str | None = Header(default=None),
) -> str:
    """Resolve the authenticated caller's user id, or raise 401.

    Args:
        request: The incoming request, used to read the ``billing.jwt`` cookie.
        x_user_id: Dev-only identity header.
        authorization: ``Bearer <jwt>`` issued by Better Auth (the production path).

    Returns:
        The authenticated user's id.
    """
    settings = get_settings()

    # Production path: verify the Better Auth JWT (cookie preferred, bearer header fallback).
    token: str | None = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    if not token:
        token = request.cookies.get(settings.AUTH_JWT_COOKIE_NAME)

    if token:
        verifier = get_token_verifier()
        if verifier.configured:
            try:
                # Verification may hit the JWKS endpoint on a cold cache; keep the event loop
                # free while that (rare) synchronous fetch happens.
                return await asyncio.to_thread(verifier.verify, token)
            except TokenError as exc:
                raise HTTPException(
                    status_code=status.HTTP_401_UNAUTHORIZED,
                    detail="Invalid or expired token",
                    headers={"WWW-Authenticate": "Bearer"},
                ) from exc

    # Development path: trust an explicit identity header for local/API testing only.
    if (
        settings.ENVIRONMENT == "development"
        and settings.DEV_TRUST_USER_HEADER
        and x_user_id
    ):
        return x_user_id

    raise HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="Not authenticated",
        headers={"WWW-Authenticate": "Bearer"},
    )


async def require_identity(
    user_id: str = Depends(get_current_user_id),
) -> AsyncIterator[str]:
    """Bind the caller's identity to the request for its full duration.

    Wraps the request in ``identity_scope`` so every ``ContextManager.session()`` opened while
    handling the request applies ``SET app.user_id`` transaction-locally for RLS.
    """
    with identity_scope(user_id):
        yield user_id
