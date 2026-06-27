import time
from types import SimpleNamespace

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from app.api.dependencies.token import AccessTokenVerifier, TokenError
from app.config.settings import Settings


ISSUER = "http://localhost:3000"
AUDIENCE = "http://localhost:3000"

# Asymmetric key pair: tokens are signed with the private key; the verifier checks them with
# the matching public key (the role the JWKS endpoint plays in production). A second, unrelated
# key lets us simulate a token signed by an untrusted issuer.
_PRIVATE_KEY = Ed25519PrivateKey.generate()
_PUBLIC_KEY = _PRIVATE_KEY.public_key()
_OTHER_KEY = Ed25519PrivateKey.generate()


def _settings(**overrides) -> Settings:
    base = dict(
        OPENAI_API_KEY="x",
        POSTGRES_CONNECTION_STRING="postgresql+asyncpg://x/y",
        APP_DB_CONNECTION_STRING="postgresql+asyncpg://x/y",
        AUTH_JWKS_URL="http://localhost:3000/api/auth/jwks",
        AUTH_JWT_ISSUER=ISSUER,
        AUTH_JWT_AUDIENCE=AUDIENCE,
    )
    base.update(overrides)
    return Settings(**base)  # type: ignore[arg-type]


def _token(key=_PRIVATE_KEY, *, sub: str | None = "user-123", ttl: int = 60,
           iss: str = ISSUER, aud: str = AUDIENCE, **claims):
    payload = {"exp": int(time.time()) + ttl, "iss": iss, "aud": aud, **claims}
    if sub is not None:
        payload["sub"] = sub
    return jwt.encode(payload, key, algorithm="EdDSA")


def _verifier(settings: Settings | None = None, public_key=_PUBLIC_KEY) -> AccessTokenVerifier:
    """Build a verifier whose JWKS lookup returns ``public_key`` (no network)."""
    verifier = AccessTokenVerifier(settings or _settings())
    if verifier._jwk_client is not None:  # type: ignore[attr-defined]
        verifier._jwk_client.get_signing_key_from_jwt = (  # type: ignore[attr-defined]
            lambda _token, _k=public_key: SimpleNamespace(key=_k)
        )
    return verifier


def test_verify_returns_subject():
    assert _verifier().verify(_token(sub="user-123")) == "user-123"


def test_configured_reflects_jwks_presence():
    assert AccessTokenVerifier(_settings()).configured is True
    assert AccessTokenVerifier(_settings(AUTH_JWKS_URL=None)).configured is False


def test_rejects_wrong_signature():
    # Token signed by an untrusted key; verifier only trusts the public half of _PRIVATE_KEY.
    with pytest.raises(TokenError):
        _verifier().verify(_token(key=_OTHER_KEY))


def test_rejects_expired_token():
    with pytest.raises(TokenError):
        _verifier().verify(_token(ttl=-120))


def test_rejects_missing_subject():
    with pytest.raises(TokenError):
        _verifier().verify(_token(sub=None))


def test_rejects_wrong_issuer():
    with pytest.raises(TokenError):
        _verifier().verify(_token(iss="http://evil.example"))


def test_rejects_wrong_audience():
    with pytest.raises(TokenError):
        _verifier().verify(_token(aud="http://evil.example"))


def test_unconfigured_verifier_raises():
    verifier = AccessTokenVerifier(_settings(AUTH_JWKS_URL=None))
    with pytest.raises(TokenError):
        verifier.verify(_token())

