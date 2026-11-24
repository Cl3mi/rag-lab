"""Client for the LiteLLM proxy: virtual keys (admin) and chat/embedding calls (per user key)."""
import httpx


class LiteLLMError(RuntimeError):
    pass


class LiteLLMClient:
    def __init__(self, base_url: str, master_key: str, transport: httpx.BaseTransport | None = None):
        self._master_key = master_key
        self._http = httpx.Client(base_url=base_url, transport=transport, timeout=120)

    def _call(self, method: str, path: str, api_key: str | None = None, **kwargs) -> dict:
        headers = {"Authorization": f"Bearer {api_key or self._master_key}"}
        response = self._http.request(method, path, headers=headers, **kwargs)
        if response.status_code >= 400:
            raise LiteLLMError(f"{method} {path} -> {response.status_code}: {response.text[:300]}")
        return response.json()

    def is_ready(self) -> bool:
        try:
            return self._http.get("/health/liveliness").status_code == 200
        except httpx.HTTPError:
            return False

    def generate_key(self, alias: str) -> str:
        return self._call("POST", "/key/generate", json={"key_alias": alias, "metadata": {"lab": True}})["key"]

    def key_is_valid(self, key: str) -> bool:
        try:
            self._call("GET", "/key/info", params={"key": key})
            return True
        except LiteLLMError:
            return False

    def delete_keys(self, keys: list[str]) -> None:
        if keys:
            self._call("POST", "/key/delete", json={"keys": keys})

    def list_models(self, api_key: str | None = None) -> list[str]:
        return [model["id"] for model in self._call("GET", "/v1/models", api_key)["data"]]

    def chat_models(self, embed_models: tuple[str, ...]) -> list[str]:
        return [model for model in self.list_models() if model not in embed_models]

    def embed(self, api_key: str, model: str, text: str) -> list[float]:
        body = {"model": model, "input": text}
        return self._call("POST", "/v1/embeddings", api_key, json=body)["data"][0]["embedding"]

    def chat(self, api_key: str, model: str, prompt: str) -> str:
        body = {"model": model, "messages": [{"role": "user", "content": prompt}], "max_tokens": 20}
        return self._call("POST", "/v1/chat/completions", api_key, json=body)["choices"][0]["message"]["content"]
