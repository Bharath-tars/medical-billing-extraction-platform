from functools import lru_cache
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # OpenAI
    OPENAI_API_KEY: str
    OPENAI_MODEL: str = "gpt-5.4-mini"

    # Postgres
    # Owner / migration role — used by Alembic only (see alembic/env.py).
    POSTGRES_CONNECTION_STRING: str
    # RLS-subject application role — used by the API and worker at runtime.
    # Must NOT be the table owner or a BYPASSRLS role.
    APP_DB_CONNECTION_STRING: str

    # App
    PDF_MOUNT_PATH: str = "/app/pdfs"
    LOG_LEVEL: str = "INFO"
    ENVIRONMENT: str = "development"
    WORKER_POLL_INTERVAL_SECONDS: int = 5

    # Extraction agent
    # Maximum agent turns (tool calls + final answer) per document. Large multi-record PDFs
    # need many reads; with the batched ``read_pages`` tool a few dozen turns covers even
    # 150+ page documents. Raised from the original 12, which caused MaxTurnsExceeded failures
    # and silent under-extraction on the largest documents.
    EXTRACTION_MAX_TURNS: int = 30

    # OCR fallback for scanned/image-only PDFs: pages with no extractable text are rendered and
    # transcribed by the vision model (no system OCR binary), bounded by OCR_MAX_PAGES to cap the
    # extra vision calls. Disable to keep extraction text-only.
    OCR_ENABLED: bool = True
    OCR_MAX_PAGES: int = 50

    # Reliability (M3)
    MAX_RETRIES: int = 3
    RETRY_BACKOFF_BASE_SECONDS: float = 2.0
    STALLED_JOB_TIMEOUT_MINUTES: int = 5
    RESULT_CACHE_ENABLED: bool = True

    # Auth (dev convenience): when true AND ENVIRONMENT == development, the API trusts an
    # `X-User-Id` header as the caller identity so the backend is testable before the
    # Better Auth frontend exists. Never enable outside development.
    DEV_TRUST_USER_HEADER: bool = True

    # Auth (production path): the browser talks to FastAPI directly and presents a JWT issued
    # by the Better Auth `jwt` plugin (carried in the `billing.jwt` cookie, falling back to an
    # `Authorization: Bearer` header). The token is signed asymmetrically (EdDSA by default);
    # the API verifies it against the issuer's published JWKS — it holds no signing secret.
    # `AUTH_JWKS_URL` is where the API fetches the public keys (reachable from the API
    # container — e.g. `http://web:3000/api/auth/jwks` under compose). `AUTH_JWT_ISSUER` /
    # `AUTH_JWT_AUDIENCE` are the public Better Auth base URL the tokens are stamped with.
    AUTH_JWKS_URL: str | None = "http://localhost:3000/api/auth/jwks"
    AUTH_JWT_ISSUER: str | None = "http://localhost:3000"
    AUTH_JWT_AUDIENCE: str | None = "http://localhost:3000"
    AUTH_JWT_ALGORITHM: str = "EdDSA"
    AUTH_JWT_LEEWAY_SECONDS: int = 30
    AUTH_JWT_COOKIE_NAME: str = "billing.jwt"

    # CORS: the browser now calls the API cross-origin (web origin -> API origin), so the API
    # must explicitly allow that origin with credentials. Never use "*" with credentials.
    CORS_ALLOW_ORIGINS: list[str] = ["http://localhost:3000"]

    # Retained only so an existing BETTER_AUTH_SECRET in .env doesn't trip "extra" validation;
    # the API no longer uses a shared secret to verify tokens.
    BETTER_AUTH_SECRET: str | None = None

    model_config = {
        "env_file": ".env",
        "case_sensitive": True,
        "extra": "ignore",
    }


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore
