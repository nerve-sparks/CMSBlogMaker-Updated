import os
from dotenv import load_dotenv

load_dotenv()

class Settings:
    """Application settings for CMS Blog API"""
    
    # Application Settings
    APP_NAME: str = os.getenv("APP_NAME", "CMS Blog API")
    ENV: str = os.getenv("ENV", "dev")
    
    # API Settings
    CORS_ORIGINS: str = os.getenv("CORS_ORIGINS", "")
    PUBLIC_BASE_URL: str = os.getenv("PUBLIC_BASE_URL", "")
    
    # --- Auth Gateway Settings ---
    AUTH_JWKS_URL: str = os.getenv("AUTH_JWKS_URL", "https://auth.nervesparks.com/api/v1/auth/.well-known/jwks.json")
    # Accepted `iss` values, comma-separated. The gateway now signs tokens with
    # its public URL; "auth-gateway" is the issuer it used before and stays
    # accepted so tokens minted before that switch keep working until expiry.
    JWT_ISSUER: str = os.getenv("JWT_ISSUER", "https://auth.nervesparks.com/,auth-gateway")
    JWT_AUDIENCE: str = os.getenv("JWT_AUDIENCE", "auth-gateway-access")

    @property
    def JWT_ISSUERS(self) -> list[str]:
        return [issuer.strip() for issuer in self.JWT_ISSUER.split(",") if issuer.strip()]

    # --- PostgreSQL Database Settings ---
    DATABASE_URL: str = os.getenv("DATABASE_URL", "")
    
    # Admin Settings
    ADMIN_EMAIL: str = os.getenv("ADMIN_EMAIL", "")
    
    # AI/ML Settings
    GEMINI_API_KEY: str = os.getenv("GEMINI_API_KEY", "")
    GEMINI_TEXT_MODEL: str = os.getenv("GEMINI_TEXT_MODEL", "gemini-3.8-flash")
    GEMINI_IMAGE_MODEL: str = os.getenv("GEMINI_IMAGE_MODEL", "gemini-3.1-flash-image")
    
    # Google Cloud Storage Settings
    GCS_BUCKET: str = os.getenv("GCS_BUCKET", "")
    GCS_FOLDER: str = os.getenv("GCS_FOLDER", "")
    GCS_PUBLIC_BASE: str = os.getenv("GCS_PUBLIC_BASE", "https://storage.googleapis.com")
    GOOGLE_APPLICATION_CREDENTIALS: str = os.getenv("GOOGLE_APPLICATION_CREDENTIALS", "")  

    # Redis (shared session store for multi-worker deployments)
    REDIS_URL: str = os.getenv("REDIS_URL", "")

    # OpenAI fallback configuration
    OPENAI_API_KEY: str = os.getenv("OPENAI_API_KEY", "")
    OPENAI_TEXT_MODEL: str = os.getenv("OPENAI_TEXT_MODEL", "gpt-4o")
    OPENAI_IMAGE_MODEL: str = os.getenv("OPENAI_IMAGE_MODEL", "gpt-image-1")

    # YouTube transcript — Supadata API (supadata.ai)
    # Free: 100/day — upgrade plan at supadata.ai when needed
    SUPADATA_API_KEY: str = os.getenv("SUPADATA_API_KEY", "")

    # LiteLLM/BridgeLLM proxy toggle — routes text (and image) generation through an
    # OpenAI-compatible proxy instead of calling Gemini/OpenAI directly. The model id
    # the user picks (e.g. "gemini-3.8-flash") is sent to the proxy unchanged, no prefix.
    USE_LITELLM: bool = os.getenv("USE_LITELLM", "false").lower() == "true"
    LLM_API_KEY: str = os.getenv("LLM_API_KEY", "")
    LLM_BASE_URL: str = os.getenv("LLM_BASE_URL", "")

settings = Settings()