#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
model_name="${1:-qwen3:4b-instruct}"
if ! command -v ollama >/dev/null; then
  if command -v brew >/dev/null; then brew install ollama
  else echo 'Install Ollama from https://ollama.com/download first.' >&2; exit 1; fi
fi
if ! curl --silent --fail http://127.0.0.1:11434/api/version >/dev/null; then
  if command -v brew >/dev/null; then brew services start ollama
  else echo 'Start ollama serve in another terminal, then rerun this script.' >&2; exit 1; fi
fi
ollama pull "$model_name"
echo "Local model is ready: $model_name. Set LLM_PROVIDER=ollama and OLLAMA_CHAT_MODEL=$model_name in .env."
