"""Налаштування проєкту: config.json + змінні середовища.

Порядок пріоритету (від найвищого): аргументи командного рядка ->
змінні середовища NL2SQL_MODEL / OLLAMA_HOST -> config.json -> типові значення.
"""
import json
import os
from dataclasses import dataclass, field, asdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DB_PATH = PROJECT_ROOT / "data" / "catalog.db"
SCHEMA_PATH = PROJECT_ROOT / "data" / "schema.sql"
CACHE_PATH = PROJECT_ROOT / "cache" / "llm_cache.jsonl"
EVAL_DIR = PROJECT_ROOT / "eval"
RESULTS_DIR = PROJECT_ROOT / "results"
CONFIG_PATH = PROJECT_ROOT / "config.json"


@dataclass
class Settings:
    model: str = "phi4-mini"
    ollama_host: str = "http://localhost:11434"
    temperature: float = 0.0
    seed: int = 42
    num_ctx: int = 8192
    max_tokens: int = 384          # максимум токенів однієї відповіді моделі
    request_timeout_s: int = 600   # таймаут одного HTTP-запиту до Ollama
    agent_max_steps: int = 8       # максимум кроків циклу ReAct
    max_rows_shown: int = 15       # скільки рядків результату бачить агент
    cache_mode: str = "readwrite"  # off | readwrite | readonly
    extra: dict = field(default_factory=dict)

    def llm_options(self):
        return {
            "temperature": self.temperature,
            "seed": self.seed,
            "num_ctx": self.num_ctx,
            "num_predict": self.max_tokens,
        }

    def as_dict(self):
        return asdict(self)


def load_settings(path=CONFIG_PATH, **overrides):
    s = Settings()
    path = Path(path)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Некоректний JSON у {path}: {exc}") from exc
        for key, value in data.items():
            if key.startswith("_"):
                continue  # коментарі в config.json
            if hasattr(s, key):
                setattr(s, key, value)
            else:
                s.extra[key] = value
    if os.environ.get("NL2SQL_MODEL"):
        s.model = os.environ["NL2SQL_MODEL"]
    if os.environ.get("OLLAMA_HOST"):
        s.ollama_host = normalize_host(os.environ["OLLAMA_HOST"])
    for key, value in overrides.items():
        if value is not None and hasattr(s, key):
            setattr(s, key, value)
    s.ollama_host = normalize_host(s.ollama_host)
    return s


def normalize_host(host):
    """'0.0.0.0', 'localhost', '127.0.0.1:11434' -> повна адреса http://...:11434.

    На Windows змінну OLLAMA_HOST=0.0.0.0 часто задають для сервера, але
    клієнт за адресою 0.0.0.0 підключитися не може -- замінюємо на 127.0.0.1.
    """
    host = host.strip().rstrip("/")
    if not host.startswith(("http://", "https://")):
        host = "http://" + host
    scheme, rest = host.split("://", 1)
    rest = rest.replace("0.0.0.0", "127.0.0.1")
    if ":" not in rest.split("/")[0]:
        rest = rest.split("/")[0] + ":11434"
    return f"{scheme}://{rest}"
