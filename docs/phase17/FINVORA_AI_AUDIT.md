# Finvora AI / ASTRA Audit — Phase 17.17

**Status:** **`VERIFIED` (rule-based fallback & privacy controls)** / **`BLOCKED` (live Ollama LLM)**

## Architecture & Security Review
- **Local-First Privacy (`app/ai/config.py`):** Defaults to `AI_CLOUD_ENABLED=false`, `AI_CLOUD_FALLBACK=false`, `AI_CLOUD_OPT_IN=false`.
- **Cloud Adapter Guards (`app/ai/cloud_provider.py`):** Rejects requests unless enabled + explicit opt-in + configured + HTTPS (except localhost) + no URL-embedded credentials. Never logs API keys (`config_summary` exposes only `cloud_configured: bool`).
- **Ollama Provider Guards (`app/ai/ollama_provider.py`):** Rejects URL-embedded credentials, enforces `http(s)`, validates message shape, bounds concurrency via semaphore, filters `<think>` chain-of-thought tokens (`ThinkingStreamFilter`), redacts sensitive patterns (`redact_sensitive_text`), and sanitizes output.
- **Deterministic Fallback:** When `AI_ENABLED=false` or Ollama is unreachable, rule-based deterministic responders serve financial queries grounded strictly in SQLAlchemy database records (verified via `phase10b_test.py` `236/236`, `phase10c_test.py` `253/253`, `phase10d_test.py` `251/251`, `phase10e_test.py` `205/205`).
- **Safe Fix Applied (`app/ai/voice.py:19`):** Replaced dev-only hardcoded default `"/tmp/opencode/astra-voice"` with portable `os.path.join(tempfile.gettempdir(), "finvora-voice")`.

## Findings
- **P1 Performance (in `app/routes/astra_insights.py` / engines):** `/astra/insights` triggers **217–230 SQL queries** per load (45× `expenses`, 28× `reminders`, 21× `incomes`, 21× `debt_payments`, 20× `savings_transactions`, 13× `debts`, 11× `budgets`). Recommend adding request-scoped memoization / aggregated monthly snapshot cache before Neon production launch.
- **P2 Code Quality:** `app/ai/alerts_cli.py` contains 3 `print()` statements (CLI utility, acceptable), and `app/ai/` modules contain `~25` unused imports and `10` silent `except ...: pass` blocks (primarily cleanup/fallback guards in `cloud_provider.py`, `ollama_provider.py`, `voice.py`, `validators.py`).
- **Live Model Note:** Live Ollama response verification remains **`BLOCKED`** pending `ollama serve` and a pulled model.
