import json

import httpx

from lab.litellm import LiteLLMClient


def make_client(handler):
    return LiteLLMClient("http://litellm", "sk-master", transport=httpx.MockTransport(handler))


def test_generate_key_uses_master_key_and_alias():
    def handler(request):
        assert request.url.path == "/key/generate"
        assert request.headers["authorization"] == "Bearer sk-master"
        assert json.loads(request.content)["key_alias"] == "student01"
        return httpx.Response(200, json={"key": "sk-student"})

    assert make_client(handler).generate_key("student01") == "sk-student"


def test_key_is_valid_false_on_error_status():
    def handler(request):
        assert request.url.params["key"] == "sk-x"
        return httpx.Response(404, json={"error": "not found"})

    assert make_client(handler).key_is_valid("sk-x") is False


def test_embed_and_chat_use_given_api_key():
    def handler(request):
        assert request.headers["authorization"] == "Bearer sk-user"
        if request.url.path == "/v1/embeddings":
            return httpx.Response(200, json={"data": [{"embedding": [0.1, 0.2]}]})
        return httpx.Response(200, json={"choices": [{"message": {"content": "pong"}}]})

    client = make_client(handler)
    assert client.embed("sk-user", "embed-bge-m3", "hallo") == [0.1, 0.2]
    assert client.chat("sk-user", "some-model", "ping") == "pong"


def test_list_models_returns_ids():
    def handler(request):
        return httpx.Response(200, json={"data": [{"id": "embed-bge-m3"}, {"id": "gpt-x"}]})

    assert make_client(handler).list_models() == ["embed-bge-m3", "gpt-x"]


def test_chat_models_excludes_embedding_aliases():
    def handler(request):
        return httpx.Response(200, json={"data": [{"id": "embed-bge-m3"}, {"id": "gpt-x"}]})

    assert make_client(handler).chat_models(("embed-bge-m3",)) == ["gpt-x"]
