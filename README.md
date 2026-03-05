# Unified Optimization Agent

An AI agent that analyses your BigQuery query history, identifies slot-time
waste, and generates actionable optimization recommendations powered by
**Claude Sonnet on AWS Bedrock**.

---

## Architecture

```
Browser  ──── POST /api/analyze ────►  FastAPI (Python)
                                            │
                                    ┌───────┴───────┐
                                    │               │
                             BigQuery           AWS Bedrock
                          INFORMATION_SCHEMA   Claude Sonnet
                         (expensive queries,    (generates
                          table metadata)      recommendations)
                                    │               │
                                    └───────┬───────┘
                                            │
                                    JSON response + terminal print
```

---

## Quick Start

### 1. Clone / navigate to the project

```bash
cd optimization-agent
```

### 2. Set up credentials

```bash
cp .env.example .env
# Open .env and fill in:
#   GCP_PROJECT_ID
#   GOOGLE_APPLICATION_CREDENTIALS  (or use gcloud ADC)
#   AWS_ACCESS_KEY_ID
#   AWS_SECRET_ACCESS_KEY
#   AWS_REGION
```

### 3. Install dependencies

```bash
cd backend
pip install -r requirements.txt
```

### 4. Start the backend

```bash
uvicorn main:app --host 0.0.0.0 --port 8000 --reload
```

### 5. Open the UI

Navigate to **http://localhost:8000** in your browser, then click **Optimize**.

---

## Credential Setup

### BigQuery (GCP)

**Option A — Service Account (recommended)**

1. GCP Console → IAM & Admin → Service Accounts → Create
2. Grant roles: `roles/bigquery.dataViewer` + `roles/bigquery.jobUser`
3. Create JSON key → download
4. Set path in `.env`:  `GOOGLE_APPLICATION_CREDENTIALS=/path/to/key.json`

**Option B — Application Default Credentials (easiest for local dev)**

```bash
gcloud auth application-default login
```
Leave `GOOGLE_APPLICATION_CREDENTIALS` blank in `.env`.

---

### AWS Bedrock

1. AWS Console → IAM → Users → your user → Security credentials → Create access key
2. Add IAM policy:

```json
{
  "Effect": "Allow",
  "Action": "bedrock:InvokeModel",
  "Resource": "arn:aws:bedrock:*::foundation-model/*"
}
```

3. AWS Console → Bedrock → Model access → Enable **Claude 3.5 Sonnet**
4. Fill `AWS_ACCESS_KEY_ID` and `AWS_SECRET_ACCESS_KEY` in `.env`

---

## Project Structure

```
optimization-agent/
├── backend/
│   ├── main.py             # FastAPI app — serves UI & /api/analyze endpoint
│   ├── config.py           # Loads all settings from .env
│   ├── bigquery_client.py  # Fetches expensive queries & table metadata
│   ├── bedrock_client.py   # Invokes Claude Sonnet via AWS Bedrock
│   ├── prompts.py          # Builds the LLM prompt from BQ data
│   ├── analyzer.py         # Orchestrates the full pipeline
│   └── requirements.txt
├── frontend/
│   ├── index.html          # Single-page UI
│   ├── style.css           # Dark dashboard theme
│   └── script.js           # Button handler, API calls, result rendering
├── .env.example            # Template — copy to .env and fill in
├── .gitignore
└── README.md
```

---

## What Gets Analyzed

| Data Source | Purpose |
|---|---|
| `INFORMATION_SCHEMA.JOBS` | Top N queries by total slot milliseconds |
| `INFORMATION_SCHEMA.TABLE_STORAGE` | Table size and partition count |
| `INFORMATION_SCHEMA.COLUMNS` | Partitioning and clustering columns |

---

## LLM Output

Claude Sonnet returns a structured Markdown report with:

1. **Executive Summary** — biggest waste drivers
2. **Critical Issues** — top 3 with exact DDL fixes
3. **Partitioning Recommendations** — ALTER TABLE DDL
4. **Clustering Recommendations** — CREATE TABLE DDL
5. **Materialized View Opportunities** — CREATE MATERIALIZED VIEW DDL
6. **Query Rewrite Suggestions** — optimized SQL
7. **Estimated Cumulative Impact** — projected slot-time reduction table

The full report is printed to the backend terminal AND rendered in the browser.

---

## Configuration Reference

| Variable | Default | Description |
|---|---|---|
| `GCP_PROJECT_ID` | — | GCP project ID |
| `GOOGLE_APPLICATION_CREDENTIALS` | — | Path to service-account JSON |
| `BQ_REGION` | `us` | BigQuery region |
| `BQ_DATASET` | — | Target dataset |
| `AWS_ACCESS_KEY_ID` | — | AWS IAM key |
| `AWS_SECRET_ACCESS_KEY` | — | AWS IAM secret |
| `AWS_REGION` | `us-east-1` | Bedrock region |
| `BEDROCK_MODEL_ID` | `anthropic.claude-3-5-sonnet-20241022-v2:0` | Model ID |
| `BEDROCK_MAX_TOKENS` | `4096` | Max response tokens |
| `TOP_QUERIES_LIMIT` | `10` | Queries to analyse per run |
| `ANALYSIS_INTERVAL_DAYS` | `7` | Look-back window |
