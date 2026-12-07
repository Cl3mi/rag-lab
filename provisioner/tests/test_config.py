import pytest

from lab.config import ConfigError, Settings

BASE_ENV = {
    "LAB_HOST": "10.0.0.5",
    "LAB_OWNER_EMAIL": "instructor@lab.local",
    "LAB_OWNER_PASSWORD": "Owner-1234",
    "LITELLM_MASTER_KEY": "sk-master",
    "POSTGRES_PASSWORD": "pg pw/1",
}


def test_from_env_reads_required_values_and_defaults():
    s = Settings.from_env(BASE_ENV)
    assert s.lab_host == "10.0.0.5"
    assert s.owner_password == "Owner-1234"
    assert s.n8n_url == "http://n8n:5678"
    assert s.litellm_url == "http://litellm:4000"
    assert (s.pg_host, s.pg_database, s.pg_user) == ("postgres", "n8n", "lab")
    assert s.vector_dsn == "postgresql://lab:pg%20pw%2F1@postgres:5432/vectors"
    assert s.admin_dsn == "postgresql://lab:pg%20pw%2F1@postgres:5432/n8n"
    assert s.vector_database == "vectors"
    assert s.email_domain == "lab.local"
    assert s.embed_models == ("embed-bge-m3", "embed-nomic")
    assert s.public_url == "http://10.0.0.5/"


def test_from_env_splits_model_lists_and_overrides_urls():
    env = dict(BASE_ENV, LAB_EMBED_MODELS=" a , b ", LAB_N8N_URL="http://localhost:1")
    s = Settings.from_env(env)
    assert s.embed_models == ("a", "b")
    assert s.n8n_url == "http://localhost:1"


def test_missing_required_value_raises_with_name():
    env = dict(BASE_ENV, LITELLM_MASTER_KEY="  ")
    with pytest.raises(ConfigError, match="LITELLM_MASTER_KEY"):
        Settings.from_env(env)


@pytest.mark.parametrize("password", ["Owner-1", "owner-1234", "Owner-abcd", "A1" + "x" * 63])
def test_weak_owner_password_is_rejected(password):
    with pytest.raises(ConfigError, match="LAB_OWNER_PASSWORD"):
        Settings.from_env(dict(BASE_ENV, LAB_OWNER_PASSWORD=password))


def test_owner_email_must_not_collide_with_account_email():
    with pytest.raises(ConfigError, match="LAB_OWNER_EMAIL"):
        Settings.from_env({**BASE_ENV, "LAB_OWNER_EMAIL": "Student01@LAB.local"})


def test_email_domain_is_lowercased():
    assert Settings.from_env({**BASE_ENV, "LAB_EMAIL_DOMAIN": "Lab.Example"}).email_domain == "lab.example"


def test_chat_model_and_golden_set_defaults_and_override():
    s = Settings.from_env(BASE_ENV)
    assert s.chat_model == "uni-gpt" and s.golden_set == "/golden-set.yaml"
    assert Settings.from_env({**BASE_ENV, "LAB_CHAT_MODEL": "uni-mistral"}).chat_model == "uni-mistral"


def test_public_url_defaults_to_lan_host():
    env = dict(BASE_ENV)
    env.pop("PUBLIC_HOST", None)
    s = Settings.from_env(env)
    assert s.public_url == f"http://{s.lab_host}/"


def test_public_url_uses_https_public_host_when_set():
    s = Settings.from_env({**BASE_ENV, "PUBLIC_HOST": "n8n.clxmi.com"})
    assert s.public_url == "https://n8n.clxmi.com/"


def test_postgres_password_is_required():
    env = {k: v for k, v in BASE_ENV.items() if k != "POSTGRES_PASSWORD"}
    with pytest.raises(ConfigError, match="POSTGRES_PASSWORD"):
        Settings.from_env(env)


def test_vector_database_can_be_overridden():
    s = Settings.from_env({**BASE_ENV, "LAB_VECTOR_DB": "v2"})
    assert s.vector_database == "v2"
    assert s.vector_dsn.endswith("/v2")
    assert s.admin_dsn.endswith("/n8n")


def test_local_chat_model_defaults_and_can_be_overridden():
    assert Settings.from_env(BASE_ENV).local_chat_model == "local-chat"
    assert Settings.from_env({**BASE_ENV, "LAB_LOCAL_CHAT_MODEL": "lc2"}).local_chat_model == "lc2"


def test_ollama_models_default_includes_the_local_chat_model():
    assert "qwen2.5:3b" in Settings.from_env(BASE_ENV).ollama_models
