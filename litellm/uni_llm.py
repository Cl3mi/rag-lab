"""LiteLLM custom provider "uni/": translates OpenAI chat requests to the university API.

The uni API is not OpenAI-compatible:
  POST {UNI_API_BASE}/api/v1/llm/chat
  headers  X-Client-ID: <UNI_CLIENT_ID>, X-Client-Secret: <UNI_API_KEY>
  body     {"model", "messages", "temperature", "maxTokens"}
  reply    {"data": {"content": "...", "usage": {"promptTokens", "completionTokens", "totalTokens"}}}

Registered in config.yaml under litellm_settings.custom_provider_map; LiteLLM loads this file
from the config file's directory. Streaming requests get the whole answer as one chunk.
"""

import os

import httpx
from litellm import CustomLLM, ModelResponse, Usage
from litellm.llms.custom_llm import CustomLLMError

CHAT_PATH = "/api/v1/llm/chat"
DEFAULT_TIMEOUT = 120.0  # reasoning models (o3, gpt-5) can take well over the example's 30 s


def _text(content) -> str:
    """OpenAI allows content as a list of parts; the uni API gets plain text."""
    if isinstance(content, list):
        return "".join(p.get("text", "") for p in content if isinstance(p, dict))
    return content or ""


def build_request(model: str, messages: list, api_base: str, api_key: str, optional_params: dict):
    if not api_base or not api_key:
        raise CustomLLMError(status_code=500, message="UNI_API_BASE / UNI_API_KEY not set")
    client_id = os.environ.get("UNI_CLIENT_ID", "")
    if not client_id:
        raise CustomLLMError(status_code=500, message="UNI_CLIENT_ID not set")
    body = {
        "model": model,
        "messages": [{"role": m["role"], "content": _text(m.get("content"))} for m in messages],
    }
    if optional_params.get("temperature") is not None:
        body["temperature"] = optional_params["temperature"]
    max_tokens = optional_params.get("max_tokens") or optional_params.get("max_completion_tokens")
    if max_tokens:
        body["maxTokens"] = max_tokens
    headers = {"X-Client-ID": client_id, "X-Client-Secret": api_key, "Content-Type": "application/json"}
    return api_base.rstrip("/") + CHAT_PATH, headers, body


def parse_response(resp: httpx.Response, model: str, model_response: ModelResponse) -> ModelResponse:
    if resp.status_code >= 400:
        raise CustomLLMError(status_code=resp.status_code, message=f"uni API: {resp.text[:500]}")
    try:
        data = resp.json()["data"]
        content = data["content"]
    except (ValueError, KeyError, TypeError):
        raise CustomLLMError(status_code=502, message=f"uni API: unexpected reply {resp.text[:500]}")
    usage = data.get("usage") or {}
    model_response.choices[0].message.content = content
    model_response.choices[0].finish_reason = "stop"
    model_response.model = model
    prompt, completion = usage.get("promptTokens", 0), usage.get("completionTokens", 0)
    setattr(model_response, "usage", Usage(
        prompt_tokens=prompt, completion_tokens=completion,
        total_tokens=usage.get("totalTokens", prompt + completion),
    ))
    return model_response


def _chunk(response: ModelResponse) -> dict:
    u = response.usage
    return {
        "text": response.choices[0].message.content, "tool_use": None, "is_finished": True,
        "finish_reason": "stop", "index": 0,
        "usage": {"prompt_tokens": u.prompt_tokens, "completion_tokens": u.completion_tokens,
                  "total_tokens": u.total_tokens},
    }


def _timeout(timeout) -> float | httpx.Timeout:
    return timeout if isinstance(timeout, httpx.Timeout) else float(timeout or DEFAULT_TIMEOUT)


class UniLLM(CustomLLM):
    def completion(self, model, messages, api_base, custom_prompt_dict, model_response, print_verbose,
                   encoding, api_key, logging_obj, optional_params, *args, timeout=None, **kwargs):
        url, headers, body = build_request(model, messages, api_base, api_key, optional_params)
        try:
            resp = httpx.post(url, headers=headers, json=body, timeout=_timeout(timeout))
        except httpx.HTTPError as exc:
            raise CustomLLMError(status_code=503, message=f"uni API not reachable: {exc!r}")
        return parse_response(resp, model, model_response)

    async def acompletion(self, model, messages, api_base, custom_prompt_dict, model_response, print_verbose,
                          encoding, api_key, logging_obj, optional_params, *args, timeout=None, **kwargs):
        url, headers, body = build_request(model, messages, api_base, api_key, optional_params)
        try:
            async with httpx.AsyncClient(timeout=_timeout(timeout)) as client:
                resp = await client.post(url, headers=headers, json=body)
        except httpx.HTTPError as exc:
            raise CustomLLMError(status_code=503, message=f"uni API not reachable: {exc!r}")
        return parse_response(resp, model, model_response)

    def streaming(self, *args, **kwargs):
        yield _chunk(self.completion(*args, **kwargs))

    async def astreaming(self, *args, **kwargs):
        yield _chunk(await self.acompletion(*args, **kwargs))


uni_llm = UniLLM()
