"""ai_agent — modular Gemini LLM library for code generation."""

from .providers import generate, generate_with_history
from .config import load_api_keys, DEFAULT_MODEL

__all__ = ["generate", "generate_with_history", "load_api_keys", "DEFAULT_MODEL"]
