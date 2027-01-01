# Ollama Live Verification Report — Finvora 2.0 (Phase 17.17)

**Status:** **`BLOCKED`** *(Ollama CLI `0.40.25` is installed, but daemon is not running and no models exist in `~/.ollama/models`).*

## Observed State
- `which ollama`: `/usr/local/bin/ollama`
- `ollama --version`: `0.40.25` (`Warning: could not connect to a running Ollama instance`)
- `ollama list`: `Error: could not connect to ollama server, run 'ollama serve' to start it`
- `~/.ollama/models`: **does not exist** (no models downloaded; per instructions, no large model was automatically pulled).

## Hardware Suitability (`14 GiB` RAM, `8` cores)
- Configured default model: `qwen3:4b` (`~2.5 GB` quantized — safe for this host).
- Recommended optional alternative for faster CPU latency: `qwen2.5:3b` or `llama3.2:3b`.
- `AI_KEEP_ALIVE=15m`, `AI_THINK=false`, `AI_MAX_CONCURRENCY=1`, `AI_MAX_OUTPUT_TOKENS=768` keep memory and CPU pressure controlled.

## Commands to Run Live Verification Later
```bash
ollama serve &
ollama pull qwen3:4b   # optional ~2.5 GB download
.venv/bin/python tests/phase10b_ollama_test.py
.venv/bin/python tests/phase10e_ollama_test.py
```
