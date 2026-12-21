from dataclasses import dataclass
import os

class ConfigurationError(RuntimeError):
    pass

@dataclass(frozen=True)
class Settings:
    app_env: str = os.getenv("APP_ENV", "local")
    db_path: str = os.getenv("AGENT_DB_PATH", "./agent.sqlite3")
    issuer: str = os.getenv("OIDC_ISSUER", "")
    audience: str = os.getenv("OIDC_AUDIENCE", "")
    jwks_url: str = os.getenv("OIDC_JWKS_URL", "")
    role_claim: str = os.getenv("OIDC_ROLE_CLAIM", "roles")
    approved_roles: tuple[str, ...] = tuple(x for x in os.getenv("AGENT_APPROVED_ROLES", "conciliacion-analyst,conciliacion-auditor").split(",") if x)
    cors_origins: tuple[str, ...] = tuple(x.strip().rstrip("/") for x in os.getenv("AGENT_CORS_ORIGINS", "http://127.0.0.1:8000,http://localhost:8000").split(",") if x.strip())
    provider_mode: str = os.getenv("LLM_PROVIDER_MODE", "proxy")
    synthetic_analysis_enabled: bool = os.getenv("AGENT_SYNTHETIC_ANALYSIS", "0").strip().lower() in {"1", "true", "yes"}
    proxy_url: str = os.getenv("LLM_PROXY_BASE_URL", "")
    completions_path: str = os.getenv("LLM_CHAT_COMPLETIONS_PATH", "")
    api_key: str = os.getenv("LLM_API_KEY", "")
    approved_proxy_hosts: tuple[str, ...] = tuple(x.lower() for x in os.getenv("LLM_PROXY_APPROVED_HOSTS", "").split(",") if x)
    model: str = os.getenv("LLM_MODEL", "")
    pricing_registry: str = os.getenv("LLM_PRICING_REGISTRY", "")
    max_rounds: int = int(os.getenv("AGENT_MAX_TOOL_ROUNDS", "3"))
    timeout_seconds: float = float(os.getenv("LLM_TIMEOUT_SECONDS", "30"))

    def validate_production(self) -> None:
        if self.app_env == "production" and not all((self.issuer, self.audience, self.jwks_url)):
            raise ConfigurationError("OIDC issuer, audience y JWKS son obligatorios en producción")
        if self.max_rounds < 1 or self.max_rounds > 5:
            raise ConfigurationError("AGENT_MAX_TOOL_ROUNDS debe estar entre 1 y 5")

settings = Settings()
