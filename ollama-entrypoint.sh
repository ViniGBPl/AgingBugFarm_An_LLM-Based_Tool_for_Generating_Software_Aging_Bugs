#!/bin/sh
# Starts Ollama and downloads the generation and embedding models used by AgingBugFarm.
GEN_MODEL="${GEN_MODEL:-qwen3.6:27b}"
EMBED_MODEL="${EMBED_MODEL:-nomic-embed-text}"

rm -f /root/.ollama/.models_ready   # the profile may have changed: re-check the models on every start

ollama serve &

echo "Waiting for Ollama..."
until ollama list > /dev/null 2>&1; do
  sleep 2
done
echo "Ollama is ready."

for m in "$GEN_MODEL" "$EMBED_MODEL"; do
  if ! ollama list | grep -q "$m"; then
    echo "Downloading $m (this can take a while)..."
    ollama pull "$m"
  else
    echo "$m is already available."
  fi
done
touch /root/.ollama/.models_ready
echo "Models ready."

wait
