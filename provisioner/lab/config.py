"""Settings for the provisioner, read from environment variables (.env)."""
import os
import re
from dataclasses import dataclass
from typing import Mapping
from urllib.parse import quote

from .accounts import ALL_ACCOUNTS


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
    pg_password: str
    n8n_url: str
    litellm_url: str
    pg_host: str
    pg_database: str
    pg_user: str
    ollama_url: str
    docling_url: str
    email_domain: str
    state_dir: str
    workflows_dir: str
    chat_model: str
    golden_set: str
    embed_models: tuple[str, ...]
    ollama_models: tuple[str, ...]
    public_host: str = ""
    vector_database: str = "vectors"
    local_chat_model: str = "local-chat"

    def _dsn(self, database: str) -> str:
        return f"postgresql://{self.pg_user}:{quote(self.pg_password, safe='')}@{self.pg_host}:5432/{database}"

    @property
    def vector_dsn(self) -> str:
        """Superuser connection to the separate vectors database."""
        return self._dsn(self.vector_database)

    @property
    def admin_dsn(self) -> str:
        """Superuser connection to the admin database (roles, CREATE DATABASE)."""
        return self._dsn(self.pg_database)

    @property
    def public_url(self) -> str:
        return f"https://{self.public_host}/" if self.public_host else f"http://{self.lab_host}/"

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

        owner_password = required("LAB_OWNER_PASSWORD")
        if not (8 <= len(owner_password) <= 64
                and re.search(r"\d", owner_password) and re.search(r"[A-Z]", owner_password)):
            raise ConfigError(
                "LAB_OWNER_PASSWORD must be 8-64 characters with at least one digit and one uppercase letter"
            )

        email_domain = optional("LAB_EMAIL_DOMAIN", "lab.local").lower()
        owner_email = required("LAB_OWNER_EMAIL")
        if owner_email.lower() in {f"{name}@{email_domain}" for name in ALL_ACCOUNTS}:
            raise ConfigError(f"LAB_OWNER_EMAIL ({owner_email}) collides with a lab account address")

        return cls(
            lab_host=required("LAB_HOST"),
            owner_email=owner_email,
            owner_password=owner_password,
            litellm_master_key=required("LITELLM_MASTER_KEY"),
            pg_password=required("POSTGRES_PASSWORD"),
            n8n_url=optional("LAB_N8N_URL", "http://n8n:5678"),
            litellm_url=optional("LAB_LITELLM_URL", "http://litellm:4000"),
            pg_host=optional("LAB_PG_HOST", "postgres"),
            pg_database=optional("LAB_PG_DATABASE", "n8n"),
            pg_user=optional("LAB_PG_USER", "lab"),
            ollama_url=optional("LAB_OLLAMA_URL", "http://ollama:11434"),
            docling_url=optional("LAB_DOCLING_URL", "http://docling:5001"),
            email_domain=email_domain,
            state_dir=optional("LAB_STATE_DIR", "/state"),
            workflows_dir=optional("LAB_WORKFLOWS_DIR", "/workflows"),
            chat_model=optional("LAB_CHAT_MODEL", "uni-gpt"),
            golden_set=optional("LAB_GOLDEN_SET", "/golden-set.yaml"),
            embed_models=_split(optional("LAB_EMBED_MODELS", "embed-bge-m3,embed-nomic")),
            ollama_models=_split(optional("LAB_OLLAMA_MODELS", "bge-m3,nomic-embed-text,qwen2.5:3b")),
            public_host=optional("PUBLIC_HOST", ""),
            vector_database=optional("LAB_VECTOR_DB", "vectors"),
            local_chat_model=optional("LAB_LOCAL_CHAT_MODEL", "local-chat"),
        )
