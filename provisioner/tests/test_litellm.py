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


def test_key_is_valid_raises_on_server_error():
    import pytest
    from lab.litellm import LiteLLMError

    def handler(request):
        return httpx.Response(500, json={"error": "boom"})

    with pytest.raises(LiteLLMError):
        make_client(handler).key_is_valid("sk-x")


def test_delete_keys_empty_sends_nothing():
    def handler(request):
        raise AssertionError("no request expected")

    make_client(handler).delete_keys([])


def test_delete_keys_one_by_one_ignores_missing():
    import pytest
    from lab.litellm import LiteLLMError
    deleted = []

    def handler(request):
        key = json.loads(request.content)["keys"][0]
        if key == "b":
            return httpx.Response(404, json={"error": "not found"})
        deleted.append(key)
        return httpx.Response(200, json={})

    make_client(handler).delete_keys(["a", "b", "c"])
    assert deleted == ["a", "c"]

    def failing(request):
        return httpx.Response(500, json={})

    with pytest.raises(LiteLLMError):
        make_client(failing).delete_keys(["a"])


def test_non_json_success_raises_litellm_error():
    import pytest
    from lab.litellm import LiteLLMError

    def handler(request):
        return httpx.Response(200, text="<html>")

    with pytest.raises(LiteLLMError, match="JSON"):
        make_client(handler).list_models()


def test_chat_returns_empty_string_for_null_content():
    def handler(request):
        return httpx.Response(200, json={"choices": [{"message": {"content": None}}]})

    assert make_client(handler).chat("sk", "m", "hi") == ""


def test_embed_base64_requests_base64_and_returns_raw_value():
    def handler(request):
        assert request.url.path == "/v1/embeddings"
        assert request.headers["authorization"] == "Bearer sk-user"
        assert json.loads(request.content)["encoding_format"] == "base64"
        return httpx.Response(200, json={"data": [{"embedding": "AAAAAA=="}]})

    assert make_client(handler).embed_base64("sk-user", "embed-bge-m3", "hallo") == "AAAAAA=="


def test_delete_key_alias_sends_alias_and_ignores_404():
    import pytest
    from lab.litellm import LiteLLMError
    bodies = []

    def handler(request):
        assert request.url.path == "/key/delete"
        bodies.append(json.loads(request.content))
        return httpx.Response(404 if len(bodies) == 2 else 200, json={})

    client = make_client(handler)
    client.delete_key_alias("student01")
    client.delete_key_alias("student01")  # nothing left: LiteLLM answers 404
    assert bodies == [{"key_aliases": ["student01"]}] * 2

    with pytest.raises(LiteLLMError):
        make_client(lambda r: httpx.Response(500, json={})).delete_key_alias("x")
