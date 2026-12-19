---
title: Factory Investigator Agent
emoji: 🏭
colorFrom: green
colorTo: blue
sdk: docker
app_port: 7860
pinned: false
license: mit
short_description: An AI agent that investigates factory data with DS tools
---

# Factory Investigator Agent

The backend for https://nitishsingh.com/projects/factory-agent/.

Ask a question like "Why did Line 2's OEE drop in the last two weeks?". A
language model plans an investigation and calls data science tools on a
synthetic packaging plant: OEE breakdowns, Welch t-tests, downtime Pareto,
Isolation Forest anomaly detection, Spearman correlation, a maintenance log
search and read-only SQL (DuckDB). Every step streams to the page as it happens.

| File | What it does |
|---|---|
| `factory_data.py` | Generates 61 days of production, downtime, sensor and maintenance data, with three hidden problems |
| `tools.py` | The data science tools, and the descriptions the model sees |
| `agent.py` | The agent loop (model, tool, result, repeat) and a scripted replay mode that needs no model |
| `app.py` | FastAPI: CORS, cost limits, and the `/investigate` stream |

## Endpoints

- `GET /` health check: is a model configured?
- `GET /dataset` the tables and columns
- `POST /investigate` with `{"question": "...", "mode": "auto" | "replay"}` returns Server-Sent Events

```bash
curl -N -X POST https://nitman118-factory-investigator-agent.hf.space/investigate \
  -H "Content-Type: application/json" \
  -d '{"question": "Why did Line 2 OEE drop in the last two weeks?", "mode": "replay"}'
```

## Settings (Space secrets and variables)

| Name | Default | Purpose |
|---|---|---|
| `LLM_API_KEY` (secret) | none | Key for the model API. Without it the Space runs the scripted replay |
| `LLM_BASE_URL` | `https://router.huggingface.co/v1` | Any OpenAI-compatible chat API with tool calling |
| `LLM_MODEL` | `openai/gpt-oss-120b` | Model id at that API |
| `PER_VISITOR_LIMIT` | `5` | Live-model runs per visitor per hour |
| `DAILY_LLM_LIMIT` | `100` | Live-model runs per day, for everyone |

Run the tests with `pytest test_app.py`. The code lives in the `hf-space/`
folder of [nitman118/nitman118.github.io](https://github.com/nitman118/nitman118.github.io)
and a GitHub Action uploads it here.
