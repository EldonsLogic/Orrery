"""A stand-in for the AI provider, for a load run of the online judge demo (WEB-062, ADR-0141). It answers the two calls the service
makes, knows only the example story of the chat, waits as long as told before each reply, and counts one token each way, so a run costs
nothing and leaves the day's money as it was. It is for load runs only: nobody who opens the demo may get its answers.

    python3 -m services.studio.stand_in_ai --port 9000 --seconds 5

Start the service with ANTHROPIC_BASE_URL=http://<this address>:9000 and ANTHROPIC_API_KEY=made-up; its `started` line then says
`"ai_stand_in": true`. With any other key it does not start. Standard library only; what it is sent is neither kept nor written to a log."""
from __future__ import annotations

import argparse
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

KEY = "made-up"  # the only key the service takes together with another address than the provider's (online.py, `create_app`)
MOST_BYTES = 200_000  # the service's own requests are far smaller
FACTS = {  # question: the value, and the words of the example story that say it, in English and in Arabic
    "q_company_name": ("Strictly Business Trading", "Strictly Business Trading", "Strictly Business Trading"),
    "q_country": ("ae", "in Dubai", "في دبي"),
    "q_sector": ("trading_distribution", "a wholesale company", "نبيع بالجملة"),
    "q_branches": ("2", "two branches", "لدينا فرعان"),
    "q_size_band": ("25-49", "40 people", "40 موظفًا"),
    "q_vat_registered": ("true", "We are registered for VAT", "نحن مسجلون في ضريبة القيمة المضافة"),
    "q_sales_order_threshold": ("75000", "Any sales order above 75,000 needs my approval", "أي طلب بيع فوق 75,000 يحتاج موافقتي"),
    "q_sales_approver": ("owner", "needs my approval, I'm the owner", "يحتاج موافقتي، فأنا المالك"),
    "q_reorder_levels": ("true", "We keep a minimum stock for each item", "لكل صنف لدينا حد أدنى للمخزون"),
    "q_customer_terms": ("45", "Customers pay within 45 days", "ويدفع العملاء خلال 45 يومًا"),
}


def reply_to(sent: dict) -> str:
    """What the model would say: the facts of a chat message whose words are the example's, or "none" for a question to Ask."""
    user = json.loads(sent["messages"][0]["content"])
    if "message" not in user:
        return json.dumps({"id": "none"})
    found = [(q, value if q != "q_company_name" else words, words) for q, (value, *both) in FACTS.items() for words in dict.fromkeys(both) if words in user["message"]]
    return json.dumps({"facts": [{"question": q, "value": value, "value_ar": "", "quote": words} for q, value, words in found], "other_requests": []},
                      ensure_ascii=False)


class Handler(BaseHTTPRequestHandler):
    seconds = 0.0

    def do_GET(self):  # the service asks once, at its start, whether the key and the model are known
        name = self.path.removeprefix("/v1/models/").split("?")[0]
        self._answer(200, {"id": name, "type": "model", "display_name": "stand-in", "created_at": "2026-01-01T00:00:00Z"})

    def do_POST(self):
        size = int(self.headers.get("Content-Length") or 0)
        try:
            sent = json.loads(self.rfile.read(size)) if 0 < size <= MOST_BYTES else None
            text, model = reply_to(sent), sent["model"]
        except (ValueError, TypeError, KeyError, IndexError):
            return self._answer(400, {"type": "error", "error": {"type": "invalid_request_error", "message": "not a request of the demo"}})
        time.sleep(self.seconds)
        self._answer(200, {"id": "msg_stand_in", "type": "message", "role": "assistant", "model": model, "content": [{"type": "text", "text": text}],
                           "stop_reason": "end_turn", "stop_sequence": None, "usage": {"input_tokens": 1, "output_tokens": 1}})

    def _answer(self, status: int, body: dict) -> None:
        raw = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *_):
        pass


def server(host: str, port: int, seconds: float) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), type("Waiting", (Handler,), {"seconds": seconds}))


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--host", default="127.0.0.1")
    ap.add_argument("--port", type=int, default=9000)
    ap.add_argument("--seconds", type=float, default=5.0, help="how long each reply takes")
    args = ap.parse_args()
    server(args.host, args.port, args.seconds).serve_forever()
