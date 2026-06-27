"""Verification of the JWT the browser presents to the API.

Topology: the Next.js app owns the Better Auth session (httpOnly cookies). Better Auth's
``jwt`` plugin issues a short-lived JWT whose ``sub`` claim is the authenticated user's id,
signed **asymmetrically** (EdDSA by default). The browser sends that JWT to the API directly
— in the ``billing.jwt`` cookie (``settings.AUTH_JWT_COOKIE_NAME``), or an
``Authorization: Bearer`` header — and the API verifies it here, then treats ``sub`` as the
caller identity, which is propagated into the DB session for RLS.

The API holds **no signing secret**. It fetches the issuer's public keys from the JWKS
endpoint (``AUTH_JWKS_URL``) and selects the right key by the token's ``kid``. Keys are cached
in-process, so the JWKS endpoint is hit at most once per key/refresh window, not per request.
"""
from __future__ import annotations

from functools import lru_cache

import jwt
from jwt import PyJWKClient

from app.config.settings import Settings, get_settings


class TokenError(Exception):
    """Raised when a bearer token is missing, malformed, expired, or untrusted."""


class AccessTokenVerifier:
    """Verifies Better Auth-issued JWTs via JWKS and extracts the subject (user id).

    The wrapped ``PyJWKClient`` caches fetched keys, so a single long-lived instance should be
    reused across requests (see :func:`get_token_verifier`).
    """

    def __init__(self, settings: Settings) -> None:
        self._algorithms = [settings.AUTH_JWT_ALGORITHM]
        self._issuer = settings.AUTH_JWT_ISSUER
        self._audience = settings.AUTH_JWT_AUDIENCE
        self._leeway = settings.AUTH_JWT_LEEWAY_SECONDS
        self._jwk_client: PyJWKClient | None = (
            PyJWKClient(settings.AUTH_JWKS_URL, cache_keys=True)
            if settings.AUTH_JWKS_URL
            else None
        )

    @property
    def configured(self) -> bool:
        """True when a JWKS endpoint is configured, so token auth can be attempted."""
        return self._jwk_client is not None

    def verify(self, token: str) -> str:
        """Verify a JWT against the issuer's JWKS and return its ``sub`` claim.

        Args:
            token: The raw JWT (without the ``Bearer `` prefix).

        Returns:
            The authenticated user's id.

        Raises:
            TokenError: If verification is unconfigured, or the token is invalid, expired, has
                the wrong issuer/audience, or carries no usable subject.
        """
        if self._jwk_client is None:
            raise TokenError("Token verification is not configured.")
        try:
            signing_key = self._jwk_client.get_signing_key_from_jwt(token)
            claims = jwt.decode(
                token,
                signing_key.key,
                algorithms=self._algorithms,
                leeway=self._leeway,
                issuer=self._issuer,
                audience=self._audience,
                options={
                    "require": ["exp", "sub"],
                    "verify_aud": self._audience is not None,
                    "verify_iss": self._issuer is not None,
                },
            )
        except jwt.PyJWTError as exc:  # invalid signature, expired, bad iss/aud, JWKS errors
            raise TokenError(str(exc)) from exc

        subject = claims.get("sub")
        if not isinstance(subject, str) or not subject:
            raise TokenError("Token has no subject.")
        return subject


@lru_cache
def get_token_verifier() -> AccessTokenVerifier:
    """Return the process-wide verifier so the JWKS key cache is shared across requests."""
    return AccessTokenVerifier(get_settings())
