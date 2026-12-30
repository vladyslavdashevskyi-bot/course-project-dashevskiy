"""Клієнт локальної мовної моделі через HTTP API Ollama (лише стандартна бібліотека).

Кеш відповідей: кожна відповідь моделі зберігається у cache/llm_cache.jsonl
за ключем SHA-256 від (модель, повідомлення, параметри генерації). Це дає:
* відтворюваність -- повторний запуск оцінювання з тими самими промптами
  повертає ті самі відповіді, а цифри звіту можна перевірити без моделі
  (режим readonly / ключ --offline);
* економію часу під час налагодження аналізу результатів.
"""
import hashlib
import json
import threading
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from .config import CACHE_PATH


class LLMError(RuntimeError):
    """Помилка звернення до моделі (сервер недоступний, моделі немає тощо)."""


class CacheMiss(LLMError):
    """У режимі offline потрібної відповіді немає в кеші."""


@dataclass
class LLMResponse:
    text: str
    prompt_tokens: int = 0
    completion_tokens: int = 0
    seconds: float = 0.0
    cached: bool = False


class ResponseCache:
    def __init__(self, path=CACHE_PATH):
        self.path = Path(path)
        self._data = {}
        self._lock = threading.Lock()
        if self.path.exists():
            with self.path.open(encoding="utf-8") as fh:
                for line in fh:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        rec = json.loads(line)
                        self._data[rec["key"]] = rec
                    except (json.JSONDecodeError, KeyError):
                        continue  # пошкоджений рядок не повинен ламати запуск

    @staticmethod
    def make_key(model, messages, options, stop):
        payload = json.dumps(
            {"model": model, "messages": messages, "options": options, "stop": stop},
            ensure_ascii=False, sort_keys=True,
        )
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()

    def get(self, key):
        return self._data.get(key)

    def put(self, key, record):
        record = dict(record, key=key)
        with self._lock:
            self._data[key] = record
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(record, ensure_ascii=False) + "\n")

    def __len__(self):
        return len(self._data)


class OllamaClient:
    def __init__(self, settings, cache_mode=None, cache_path=CACHE_PATH):
        self.s = settings
        self.model = settings.model
        self.host = settings.ollama_host
        self.cache_mode = cache_mode or settings.cache_mode
        self.cache = ResponseCache(cache_path) if self.cache_mode != "off" else None
        self.calls = 0

    # ---- службові запити ----------------------------------------------------
    def _request(self, path, payload=None, timeout=10):
        url = f"{self.host}{path}"
        data = None if payload is None else json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            url, data=data, headers={"Content-Type": "application/json"},
            method="POST" if data is not None else "GET",
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            body = exc.read().decode("utf-8", "replace")
            if exc.code == 404 and "not found" in body:
                raise LLMError(
                    f"Модель '{self.model}' не завантажена в Ollama. "
                    f"Виконайте: ollama pull {self.model}") from exc
            raise LLMError(f"Ollama повернула HTTP {exc.code}: {body[:300]}") from exc
        except (urllib.error.URLError, ConnectionError, TimeoutError, OSError) as exc:
            raise LLMError(
                f"Не вдалося з'єднатися з Ollama за адресою {self.host} ({exc}). "
                "Переконайтеся, що Ollama встановлена і запущена "
                "(програма Ollama у треї або команда `ollama serve`).") from exc

    def check(self):
        """(ok, повідомлення): чи працює сервер і чи є потрібна модель."""
        try:
            tags = self._request("/api/tags", timeout=5)
        except LLMError as exc:
            return False, str(exc)
        names = [m.get("name", "") for m in tags.get("models", [])]
        wanted = self.model if ":" in self.model else self.model + ":latest"
        if wanted not in names and self.model not in names:
            listed = ", ".join(names) or "(жодної)"
            return False, (f"Ollama працює, але моделі '{self.model}' немає. "
                           f"Наявні моделі: {listed}. Виконайте: ollama pull {self.model}")
        return True, f"Ollama працює ({self.host}), модель '{self.model}' доступна"

    # ---- генерація -----------------------------------------------------------
    def chat(self, messages, stop=None, max_tokens=None):
        options = self.s.llm_options()
        if max_tokens:
            options["num_predict"] = max_tokens
        if stop:
            options["stop"] = list(stop)
        key = ResponseCache.make_key(self.model, messages, options, stop)

        if self.cache is not None:
            hit = self.cache.get(key)
            if hit is not None:
                return LLMResponse(hit["text"], hit.get("prompt_tokens", 0),
                                   hit.get("completion_tokens", 0),
                                   hit.get("seconds", 0.0), cached=True)
            if self.cache_mode == "readonly":
                raise CacheMiss(
                    "Відповіді немає в кеші (режим offline). Запустіть без "
                    "--offline, щоб звернутися до моделі.")

        payload = {
            "model": self.model,
            "messages": messages,
            "stream": False,
            "options": options,
            "keep_alive": "30m",
        }
        t0 = time.time()
        data = self._request("/api/chat", payload, timeout=self.s.request_timeout_s)
        seconds = time.time() - t0
        self.calls += 1
        text = (data.get("message") or {}).get("content", "")
        resp = LLMResponse(text, data.get("prompt_eval_count", 0) or 0,
                           data.get("eval_count", 0) or 0, seconds)
        if self.cache is not None:
            self.cache.put(key, {
                "model": self.model,
                "text": text,
                "prompt_tokens": resp.prompt_tokens,
                "completion_tokens": resp.completion_tokens,
                "seconds": round(seconds, 3),
                "created": time.strftime("%Y-%m-%d %H:%M:%S"),
            })
        return resp
