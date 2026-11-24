"""Settings for the provisioner, read from environment variables (.env)."""
import os
from dataclasses import dataclass
from typing import Mapping


class ConfigError(RuntimeError):
    pass


def _split(value: str) -> tuple[str, ...]:
    return tuple(part.strip() for part in value.split(",") if part.strip())


@dataclass(frozen=True)
class Settings:
    lab_host: str
    owner_email: str
    owner_password: str
    litellm_master_key: str
    qdrant_api_key: str
    n8n_url: str
    litellm_url: str
    qdrant_url: str
    ollama_url: str
    docling_url: str
    email_domain: str
    state_dir: str
    workflows_dir: str
    embed_models: tuple[str, ...]
    ollama_models: tuple[str, ...]

    @property
    def public_url(self) -> str:
        return f"http://{self.lab_host}/"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> "Settings":
        env = os.environ if env is None else env

        def required(name: str) -> str:
            value = env.get(name, "").strip()
            if not value:
                raise ConfigError(f"Missing required setting {name} (see .env.example)")
            return value

        def optional(name: str, default: str) -> str:
            return env.get(name, "").strip() or default

        return cls(
            lab_host=required("LAB_HOST"),
            owner_email=required("LAB_OWNER_EMAIL"),
            owner_password=required("LAB_OWNER_PASSWORD"),
            litellm_master_key=required("LITELLM_MASTER_KEY"),
            qdrant_api_key=required("QDRANT_API_KEY"),
            n8n_url=optional("LAB_N8N_URL", "http://n8n:5678"),
            litellm_url=optional("LAB_LITELLM_URL", "http://litellm:4000"),
            qdrant_url=optional("LAB_QDRANT_URL", "http://qdrant:6333"),
            ollama_url=optional("LAB_OLLAMA_URL", "http://ollama:11434"),
            docling_url=optional("LAB_DOCLING_URL", "http://docling:5001"),
            email_domain=optional("LAB_EMAIL_DOMAIN", "lab.local"),
            state_dir=optional("LAB_STATE_DIR", "/state"),
            workflows_dir=optional("LAB_WORKFLOWS_DIR", "/workflows"),
            embed_models=_split(optional("LAB_EMBED_MODELS", "embed-bge-m3,embed-nomic")),
            ollama_models=_split(optional("LAB_OLLAMA_MODELS", "bge-m3,nomic-embed-text")),
        )
