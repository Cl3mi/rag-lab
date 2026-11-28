"""Offline stand-in for the MCI AI API, for the proof-of-concept only (see poc/README.md).

It speaks the exact contract that litellm/uni_llm.py targets:
  POST /api/v1/llm/chat
  headers  X-Client-ID, X-Client-Secret   (any non-empty pair is accepted)
  body     {"model", "messages", "temperature"?, "maxTokens"?}
  reply    {"data": {"content": ..., "usage": {promptTokens, completionTokens, totalTokens}}}

Generation is delegated to the lab's own Ollama (a small local chat model) so answers are
really grounded in whatever context n8n retrieved. It never talks to the real university API.
"""

import json
import os
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

OLLAMA_URL = os.environ.get("OLLAMA_URL", "http://ollama:11434")
POC_MODEL = os.environ.get("POC_MODEL", "qwen2.5:1.5b-instruct")


def _ollama_chat(messages, temperature, max_tokens):
    options = {"temperature": temperature if temperature is not None else 0.2}
    if max_tokens:
        options["num_predict"] = max_tokens
    payload = json.dumps({"model": POC_MODEL, "messages": messages, "stream": False, "options": options}).encode()
    req = urllib.request.Request(f"{OLLAMA_URL}/api/chat", payload, {"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=300) as resp:
        data = json.load(resp)
    content = data["message"]["content"]
    prompt_tokens = data.get("prompt_eval_count", 0)
    completion_tokens = data.get("eval_count", 0)
    return content, prompt_tokens, completion_tokens


class Handler(BaseHTTPRequestHandler):
    def _send(self, status, obj):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        if self.path != "/api/v1/llm/chat":
            return self._send(404, {"success": False, "message": "not found"})
        if not self.headers.get("X-Client-ID") or not self.headers.get("X-Client-Secret"):
            return self._send(401, {"success": False, "meta": {"error": {"message": "missing credentials"}}})
        try:
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            content, pt, ct = _ollama_chat(body["messages"], body.get("temperature"), body.get("maxTokens"))
        except Exception as exc:  # noqa: BLE001 - PoC: surface any backend error as 502
            return self._send(502, {"success": False, "meta": {"error": {"message": repr(exc)[:300]}}})
        self._send(200, {"success": True, "data": {
            "content": content,
            "usage": {"promptTokens": pt, "completionTokens": ct, "totalTokens": pt + ct},
        }})

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8900), Handler).serve_forever()
