"""Minimal configuration: .env loading and API key resolution."""
import os
from pathlib import Path

DEFAULT_MODEL = "gemini-2.5-flash"
BASE_URL = "https://generativelanguage.googleapis.com/v1beta/openai/"

def _load_dotenv():
    # Walk up from this file's directory to find a .env (handles being
    # run from inside ai_agent/ or from the package/project root).
    search = Path(__file__).parent
    for _ in range(5):
        env_path = search / ".env"
        if env_path.exists():
            break
        parent = search.parent
        if parent == search:
            return  # reached filesystem root, no .env found
        search = parent
    else:
        return

    with open(env_path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("#") or "=" not in line:
                continue
            key, _, value = line.partition("=")
            key = key.strip()
            value = value.strip()
            if key and key not in os.environ:
                os.environ[key] = value

_load_dotenv()


def load_api_keys() -> list[str]:
    placeholder = "your_gemini_api_key"
    keys: list[str] = []
    for i in range(1, 6):
        val = os.environ.get(f"GEMINI_API_KEY{i}", "").strip()
        if val and not val.startswith(placeholder):
            keys.append(val)
    if not keys:
        single = os.environ.get("GEMINI_API_KEY", "").strip()
        if single and not single.startswith(placeholder):
            keys.append(single)
    return keys
