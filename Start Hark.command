#!/bin/bash
# Double-click to run. The first time, this also installs what Hark needs.
cd "$(dirname "$0")" || exit 1
export PATH="$HOME/.local/bin:$HOME/.cargo/bin:/opt/homebrew/bin:/usr/local/bin:$PATH"

if ! command -v uv >/dev/null; then
  echo "Installing uv (Python package manager)..."
  curl -LsSf https://astral.sh/uv/install.sh | sh || { read -rp "uv install failed. Press Return."; exit 1; }
fi

if command -v ollama >/dev/null && ollama list 2>/dev/null | grep -q '^NAME'; then
  if ! ollama list | grep -q '^gemma3:4b'; then
    read -rp "Download the AI cleanup model with Ollama (about 3.3 GB)? [y/N] " yes
    [[ $yes == [yY]* ]] && ollama pull gemma3:4b
  fi
else
  echo "Ollama isn't running, so Hark will use its basic cleanup rules."
fi

uv run --no-dev hark || read -rp "Hark stopped with an error (shown above). Press Return to close."
