"""Application settings, loaded from environment variables (and an optional .env file)."""
from __future__ import annotations

import logging
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

log = logging.getLogger(__name__)

DEV_JWT_SECRET = "dev-only-jwt-secret-change-me-0123456789"


class LLMRoute(BaseModel):
    """A logical LLM step mapped to a concrete model exposed by the LLM gateway (LiteLLM / vLLM / Gemini)."""

    model: str
    # free  = Gemini free tier: prompts may be used to improve Google's products -> synthetic/de-identified data only
    # paid  = Gemini paid tier: prompts are not used for training
    # self_hosted = Qwen3.5 on vLLM inside the insurer's network
    tier: Literal["free", "paid", "self_hosted"]
    max_output_tokens: int = 2048
    temperature: float = 0.0


# Step names are fixed in code (see app.llm.privacy.STEP_PRIVACY); model IDs come from config (PRD: "model ID in config").
DEFAULT_LLM_ROUTES: dict[str, LLMRoute] = {
    "extraction": LLMRoute(model="gemini-3.5-flash-lite", tier="free"),
    "contradiction": LLMRoute(model="gemini-3.8-flash", tier="free"),
    "narrative": LLMRoute(model="gemini-3.8-flash", tier="free"),
    "message_draft": LLMRoute(model="gemini-3.5-flash-lite", tier="free"),
}


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # --- runtime -----------------------------------------------------------------------------
    environment: Literal["development", "staging", "production"] = "development"
    app_name: str = "Claim Triage"
    api_prefix: str = "/api/v1"
    log_level: str = "INFO"
    timezone: str = "Asia/Jakarta"
    public_web_url: str = "http://localhost:5173"
    cors_origins: list[str] = ["http://localhost:5173", "http://127.0.0.1:5173"]

    # --- persistence -------------------------------------------------------------------------
    data_dir: Path = Path(".data")
    database_url: str = ""  # default: sqlite file under data_dir (dev); PostgreSQL + pgvector in docker/prod
    auto_create_schema: bool = True
    seed_on_startup: bool = True
    sql_echo: bool = False

    storage_backend: Literal["local", "s3"] = "local"
    storage_dir: Path | None = None
    s3_endpoint_url: str | None = None  # SeaweedFS S3 gateway, e.g. http://seaweedfs:8333
    s3_bucket: str = "claims"
    s3_access_key: str | None = None
    s3_secret_key: str | None = None
    s3_region: str = "us-east-1"

    # --- encryption (base64-encoded 32-byte keys) ---------------------------------------------
    master_key: str | None = None
    master_key_previous: str | None = None
    blind_index_key: str | None = None
    media_url_ttl_seconds: int = 600

    # --- authentication ------------------------------------------------------------------------
    auth_mode: Literal["local", "keycloak"] = "local"
    jwt_secret: str = DEV_JWT_SECRET
    jwt_ttl_minutes: int = 480
    password_hash_iterations: int = 390_000
    keycloak_url: str | None = None  # e.g. http://keycloak:8080
    keycloak_realm: str = "claims"
    keycloak_client_id: str = "claims-web"
    keycloak_audience: str | None = "claims-api"
    integration_api_keys: list[str] = []  # for core-system / partner calls (X-API-Key)

    # --- pipeline / workers --------------------------------------------------------------------
    pipeline_backend: Literal["db_queue", "temporal"] = "db_queue"
    embedded_worker: bool = True
    worker_concurrency: int = 2
    worker_poll_interval_seconds: float = 1.0
    job_lease_seconds: int = 900
    job_max_attempts: int = 5
    temporal_address: str = "localhost:7233"
    temporal_namespace: str = "default"
    temporal_task_queue: str = "claim-triage"

    # --- intake limits (CL-FR-05) ----------------------------------------------------------------
    max_files_per_claim: int = 50
    max_file_mb: int = 25
    max_pdf_pages: int = 60
    render_dpi: int = 144
    render_max_side: int = 2000

    # --- AI models -------------------------------------------------------------------------------
    ocr_engine: Literal["auto", "paddleocr_vl", "rapidocr", "none"] = "auto"
    paddleocr_vl_url: str | None = None
    classifier_backend: Literal["auto", "siglip", "keywords"] = "auto"
    siglip_model_id: str = "google/siglip2-base-patch16-224"
    page_classifier_head_path: Path = Path("models/page_classifier_head.npz")
    embedding_backend: Literal["auto", "siglip", "classic"] = "auto"
    embedding_dim: int = 768
    damage_backend: Literal["auto", "rfdetr", "demo", "none"] = "auto"
    damage_weights_path: Path = Path("models/damage_rfdetr_seg.pth")
    damage_class_map_path: Path = Path("models/damage_classes.json")
    damage_min_confidence: float = 0.35
    exiftool_path: str = "exiftool"
    fraud_model_path: Path = Path("models/fraud_lgbm.txt")  # P1 supervised model (ml/fraud/train_lightgbm.py)

    # --- LLM gateway (LiteLLM proxy, vLLM or any OpenAI-compatible endpoint) -------------------------
    llm_enabled: bool = False
    llm_base_url: str = "http://localhost:4000/v1"
    llm_api_key: str | None = None
    llm_timeout_seconds: float = 60.0
    llm_routes: dict[str, LLMRoute] = Field(default_factory=lambda: dict(DEFAULT_LLM_ROUTES))
    llm_allow_free_tier_non_pii: bool = False

    # --- core policy system (CL-FR-90) ---------------------------------------------------------------
    core_system_backend: Literal["local", "http"] = "local"
    core_system_url: str | None = None
    core_system_api_key: str | None = None
    core_system_timeout_seconds: float = 10.0

    # --- product behaviour ------------------------------------------------------------------------
    webhook_timeout_seconds: float = 10.0
    hide_recommendation_until_evidence_viewed: bool = True
    evidence_min_pages_viewed: int = 1
    audit_sample_rate: float = 0.05
    p1_features: bool = True  # narrative consistency, estimate-vs-photo, total-loss, anomaly, link graph, LLM contradictions
    health_claims_enabled: bool = False

    @model_validator(mode="after")
    def _derive_defaults(self) -> "Settings":
        if not self.database_url:
            self.database_url = f"sqlite:///{(self.data_dir / 'claims.db').as_posix()}"
        if self.storage_dir is None:
            self.storage_dir = self.data_dir / "objects"
        return self

    @property
    def is_production(self) -> bool:
        return self.environment == "production"

    @property
    def is_sqlite(self) -> bool:
        return self.database_url.startswith("sqlite")

    def production_problems(self) -> list[str]:
        """Configuration that must never reach production. Startup refuses to boot if any are present."""
        problems: list[str] = []
        if not self.master_key or not self.blind_index_key:
            problems.append("MASTER_KEY and BLIND_INDEX_KEY must be set (base64, 32 bytes).")
        if self.auth_mode == "local" and self.jwt_secret == DEV_JWT_SECRET:
            problems.append("JWT_SECRET is the development default.")
        if self.auth_mode == "keycloak" and not self.keycloak_url:
            problems.append("KEYCLOAK_URL is required when AUTH_MODE=keycloak.")
        if self.is_sqlite:
            problems.append("SQLite is for development only; use PostgreSQL with pgvector.")
        from app.llm.privacy import route_violations  # local import: avoid cycle

        problems.extend(route_violations(self))
        return problems


@lru_cache
def get_settings() -> Settings:
    return Settings()


def reset_settings_cache() -> None:
    get_settings.cache_clear()
