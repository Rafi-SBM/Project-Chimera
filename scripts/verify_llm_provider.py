"""Verify provider reachability and one real text generation request."""
from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from backend.llm_client import OSSLLMClient


def main() -> int:
    client = OSSLLMClient()
    # Provider verification is an operator check, not a user request. Give a
    # deliberately slow free model a longer window than the API workflow.
    client.timeout = max(client.timeout, 30)
    status = client.get_status()
    print(f"provider={status['provider']} available={status['available']} model={status['model']}")
    if not status.get("configured"):
        print("generation_verified=false reason=provider_models_endpoint_unreachable")
        return 2

    try:
        response = client.generate(
            "Respond with exactly the word OK and nothing else.",
            system_prompt="You are a provider health check. Do not include any explanation.",
            temperature=0.0,
        )
    except Exception as exc:
        print(f"generation_verified=false error={str(exc)[:240]}")
        return 1

    normalized = " ".join(response.split()).upper()
    print(f"generation_verified={client.get_status()['generation_verified']} response_is_ok={normalized == 'OK'}")
    return 0 if normalized == "OK" else 1


if __name__ == "__main__":
    sys.exit(main())
