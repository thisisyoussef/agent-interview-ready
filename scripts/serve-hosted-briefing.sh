#!/usr/bin/env bash
set -euo pipefail

: "${BRIEFING_API_TOKEN:?Set the server-to-server API token}"
: "${BRIEFING_STATE_DIR:=/data/briefing}"
: "${OLLAMA_MODELS:=/data/models}"
: "${BRIEFING_TOOL_MODEL:=qwen3:4b}"
: "${BRIEFING_EMBEDDING_MODEL:=nomic-embed-text}"
export BRIEFING_STATE_DIR OLLAMA_MODELS BRIEFING_TOOL_MODEL BRIEFING_EMBEDDING_MODEL
export OLLAMA_HOST=127.0.0.1:11434 OLLAMA_URL=http://127.0.0.1:11434
export OLLAMA_MAX_LOADED_MODELS=1 OLLAMA_NUM_PARALLEL=1 OLLAMA_KEEP_ALIVE=30s
export OLLAMA_NO_CLOUD=1
export BRIEFING_OLLAMA_THREADS="${BRIEFING_OLLAMA_THREADS:-4}"

mkdir -p "$BRIEFING_STATE_DIR" "$OLLAMA_MODELS"
children=()
cleanup() {
  if (( ${#children[@]} )); then
    kill "${children[@]}" 2>/dev/null || true
    wait "${children[@]}" 2>/dev/null || true
  fi
}
trap cleanup EXIT
trap 'exit 143' TERM
trap 'exit 130' INT

ollama serve &
ollama_pid=$!
children+=("$ollama_pid")
for ((attempt = 0; attempt < 30; attempt++)); do
  if ollama list >/dev/null 2>&1; then break; fi
  kill -0 "$ollama_pid"
  sleep 1
done
ollama list >/dev/null
for model in "$BRIEFING_EMBEDDING_MODEL" "$BRIEFING_TOOL_MODEL"; do
  if ! ollama show "$model" >/dev/null 2>&1; then
    ollama pull "$model"
  fi
done

python -m briefing.worker --ingest-only
python -m briefing.worker &
children+=("$!")
python -m uvicorn briefing.api:app --host 0.0.0.0 --port "${PORT:-8080}" --no-access-log &
children+=("$!")

wait -n "${children[@]}" || exit $?
exit 1
