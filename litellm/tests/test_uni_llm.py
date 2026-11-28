"""Runs inside the pinned LiteLLM image (see run-tests.sh) against a fake uni API."""

import asyncio
import json
import os
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import litellm  # noqa: E402

from uni_llm import uni_llm  # noqa: E402

REQUESTS = []
REPLY = {"status": 200, "body": {}}


class FakeUni(BaseHTTPRequestHandler):
    def do_POST(self):
        length = int(self.headers["Content-Length"])
        REQUESTS.append({"path": self.path, "headers": dict(self.headers), "body": json.loads(self.rfile.read(length))})
        payload = json.dumps(REPLY["body"]).encode()
        self.send_response(REPLY["status"])
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def log_message(self, *args):
        pass


OK = {"success": True, "data": {"content": "1749-08-28",
                                "usage": {"promptTokens": 12, "completionTokens": 5, "totalTokens": 17}}}


class UniLLMTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.server = HTTPServer(("127.0.0.1", 0), FakeUni)
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.server.server_port}/"
        litellm.custom_provider_map = [{"provider": "uni", "custom_handler": uni_llm}]
        litellm.utils.custom_llm_setup()
        os.environ["UNI_CLIENT_ID"] = "client-123"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()

    def setUp(self):
        REQUESTS.clear()
        REPLY.update(status=200, body=OK)

    def call(self, **kw):
        return litellm.completion(model="uni/gpt-4o", api_base=self.base, api_key="secret-456", **kw)

    def test_request_matches_the_uni_api(self):
        self.call(messages=[{"role": "system", "content": "Sei kurz."},
                            {"role": "user", "content": [{"type": "text", "text": "Wann "}, {"type": "text", "text": "?"}]}],
                  temperature=0.2, max_tokens=50)
        req = REQUESTS[0]
        self.assertEqual(req["path"], "/api/v1/llm/chat")
        self.assertEqual(req["headers"]["X-Client-ID"], "client-123")
        self.assertEqual(req["headers"]["X-Client-Secret"], "secret-456")
        self.assertNotIn("Authorization", req["headers"])
        self.assertEqual(req["body"], {"model": "gpt-4o", "temperature": 0.2, "maxTokens": 50,
                                       "messages": [{"role": "system", "content": "Sei kurz."},
                                                    {"role": "user", "content": "Wann ?"}]})

    def test_reply_becomes_openai_format(self):
        r = self.call(messages=[{"role": "user", "content": "x"}])
        self.assertEqual(r.choices[0].message.content, "1749-08-28")
        self.assertEqual(r.choices[0].finish_reason, "stop")
        self.assertEqual((r.usage.prompt_tokens, r.usage.completion_tokens, r.usage.total_tokens), (12, 5, 17))

    def test_unset_params_are_not_sent(self):
        self.call(messages=[{"role": "user", "content": "x"}])
        self.assertEqual(set(REQUESTS[0]["body"]), {"model", "messages"})

    def test_async(self):
        r = asyncio.run(litellm.acompletion(model="uni/gpt-4o", api_base=self.base, api_key="secret-456",
                                            messages=[{"role": "user", "content": "x"}]))
        self.assertEqual(r.choices[0].message.content, "1749-08-28")

    def test_streaming_yields_the_whole_answer(self):
        chunks = list(self.call(messages=[{"role": "user", "content": "x"}], stream=True))
        text = "".join(c.choices[0].delta.content or "" for c in chunks)
        self.assertEqual(text, "1749-08-28")

    def test_rejected_credentials_surface_the_status(self):
        REPLY.update(status=401, body={"success": False, "error": "invalid client"})
        with self.assertRaises(Exception) as ctx:
            self.call(messages=[{"role": "user", "content": "x"}])
        self.assertIn("invalid client", str(ctx.exception))
        self.assertEqual(getattr(ctx.exception, "status_code", None), 401)

    def test_unexpected_reply_is_an_error(self):
        REPLY.update(body={"choices": []})
        with self.assertRaises(Exception) as ctx:
            self.call(messages=[{"role": "user", "content": "x"}])
        self.assertIn("unexpected reply", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
