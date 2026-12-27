#!/usr/bin/env bash
# Local-only Ollama bootstrap for Phase 13 reproduction. No paid API is used.
# Installs to /tmp (outside the repository) and pulls the frozen model tag.
set -u
mkdir -p /tmp/ollama-runtime /tmp/ollama-models
if [ ! -x /tmp/ollama-runtime/bin/ollama ]; then
  curl -fsSL https://github.com/ollama/ollama/releases/download/v0.40.26/ollama-linux-amd64.tar.zst -o /tmp/ollama.tgz || exit 1
  tar -xf /tmp/ollama.tgz -C /tmp/ollama-runtime || exit 1
fi
if ! curl -fsS -m 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1; then
  OLLAMA_MODELS=/tmp/ollama-models OLLAMA_HOST=127.0.0.1:11434 OLLAMA_NUM_PARALLEL=1 OLLAMA_MAX_LOADED_MODELS=1 \
    setsid nohup /tmp/ollama-runtime/bin/ollama serve > /tmp/ollama-serve.log 2>&1 < /dev/null &
  for i in $(seq 1 20); do
    sleep 1
    curl -fsS -m 2 http://127.0.0.1:11434/api/tags >/dev/null 2>&1 && break
  done
fi
OLLAMA_HOST=127.0.0.1:11434 OLLAMA_MODELS=/tmp/ollama-models \
  /tmp/ollama-runtime/bin/ollama pull qwen2.5:3b > /tmp/ollama-pull.log 2>&1
echo "pull_exit=$?"
curl -fsS -m 5 http://127.0.0.1:11434/api/tags
