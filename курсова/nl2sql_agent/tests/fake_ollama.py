"""Імітація HTTP API Ollama для наскрізної перевірки evaluate.py / chat.py без моделі.

ТІЛЬКИ ДЛЯ ТЕСТУВАННЯ ПРОГРАМИ: «відповіді» сервера -- це еталонні запити
з eval/*.json (з навмисними помилками в частині запитань), тож отримані
з ним цифри нічого не говорять про якість моделі і у звіт не входять.

Запуск:  python tests/fake_ollama.py 11500
Потім:   OLLAMA_HOST=http://127.0.0.1:11500 python evaluate.py --no-cache --run-name _selftest
"""
import json
import sys
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
GOLD = {}
for name in ("test", "paraphrase", "dev"):
    for q in json.loads((ROOT / "eval" / f"{name}_questions.json").read_text(encoding="utf-8")):
        GOLD[q["question"]] = q["gold_sql"]


def reply(messages):
    system = messages[0]["content"]
    question = next(m["content"] for m in messages if m["role"] == "user")
    question = question.replace("Question:", "").replace("SQL:", "").strip()
    gold = GOLD.get(question, "SELECT COUNT(*) FROM teachers")
    broken = hash(question) % 4 == 0  # кожне ~4-те запитання -- з помилкою
    if "You are an agent" not in system:
        sql = gold.replace("FROM", "FROM_", 1) if broken else gold
        return f"```sql\n{sql}\n```"
    n_obs = sum(1 for m in messages if m["role"] == "user" and m["content"].startswith("Observation"))
    if n_obs == 0 and broken:
        return f"Thought: try\nAction: run_sql\nAction Input: {gold.replace('FROM', 'FROM_', 1)}"
    if n_obs == 0 or (n_obs == 1 and broken):
        return f"Thought: run it\nAction: run_sql\nAction Input: {gold}"
    return "Thought: I now know the final answer\nFinal Answer: готово"


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _send(self, obj):
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/api/tags":
            self._send({"models": [{"name": "phi4-mini:latest"}]})
        else:
            self.send_error(404)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        text = reply(body["messages"])
        self._send({"message": {"role": "assistant", "content": text},
                    "prompt_eval_count": 100, "eval_count": 20})


if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 11500
    HTTPServer(("127.0.0.1", port), Handler).serve_forever()
