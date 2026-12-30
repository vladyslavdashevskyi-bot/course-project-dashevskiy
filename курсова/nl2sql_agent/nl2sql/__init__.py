"""NL2SQL: агент «природна мова -> SQL» над локальною БД «Каталог дисциплін»."""
from .config import load_settings, Settings
from .db import Database, schema_text, format_table
from .llm import OllamaClient, LLMError, CacheMiss
from .baseline import run_baseline, RunResult
from .agent import SQLAgent

__version__ = "1.0.0"
__all__ = ["load_settings", "Settings", "Database", "schema_text", "format_table",
           "OllamaClient", "LLMError", "CacheMiss", "run_baseline", "RunResult", "SQLAgent"]
