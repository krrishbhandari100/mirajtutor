"""
Configuration for MirajTutor using Pydantic BaseSettings.

All values are read from environment variables with sensible defaults.
Overrides from .env are applied automatically via python-dotenv.
"""

from pathlib import Path
from dotenv import load_dotenv
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    # ── Ollama ──────────────────────────────────────────────────────────
    ollama_base_url: str = "http://localhost:11434"
    chat_model: str = "llama3.2:latest"
    embedding_model: str = "nomic-embed-text:latest"

    # ── LLM call tuning ────────────────────────────────────────────────
    chat_temperature: float = 0.2
    chat_num_predict: int = 900
    extraction_temperature: float = 0.1
    extraction_num_predict: int = 600

    # ── Retrieval ────────────────────────────────────────────────────────
    chunk_size: int = 800
    chunk_overlap: int = 120
    retrieval_top_k: int = 5

    # ── CORS (mirrors existing main.py logic) ──────────────────────────
    cors_origins: str = "http://localhost:3000"  # comma-separated or single URL

    @property
    def parsed_cors_origins(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    model_config = {
        "env_file": Path(__file__).parent / ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
        "extra": "ignore",
    }


# Global singleton – imported by any module that needs settings.
settings = Settings()
