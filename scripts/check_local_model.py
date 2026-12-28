"""Warn when research is configured for an Ollama model that is not available."""
import json
from pathlib import Path
import sys
import urllib.request

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))


def missing_model_message(provider: str, model: str, installed: list[str] | None) -> str | None:
    """Return a setup hint, or None when nothing is missing. installed=None means unreachable."""
    if provider.lower() != "ollama":
        return None
    fix = f"Run: bash scripts/setup_ollama.sh {model}"
    if installed is None:
        return f"Ollama is not reachable, so research briefs and chat cannot generate answers. {fix}"
    if model in installed or f"{model}:latest" in installed:
        return None
    return f"The configured model {model} is not installed in Ollama, so briefs and chat cannot generate answers. {fix}"


def main() -> None:
    from backend.config import get_settings
    settings = get_settings()
    installed = None
    if settings.llm_provider.lower() == "ollama":
        try:
            url = settings.ollama_base_url.rstrip("/") + "/api/tags"
            with urllib.request.urlopen(url, timeout=5) as response:
                installed = [item["name"] for item in json.load(response).get("models", [])]
        except (OSError, ValueError):
            pass
    message = missing_model_message(settings.llm_provider, settings.ollama_chat_model, installed)
    if message:
        print(f"WARNING: {message}", file=sys.stderr)


if __name__ == "__main__":
    main()
