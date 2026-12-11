# Health AI Coach

Pull your own data from the [Google Health API](https://developers.google.com/health) into a local SQLite file, see your trends, and chat with an AI coach about them, using a free LLM via [OpenRouter](https://openrouter.ai).

Your data stays in a local file. The LLM only sees the daily values and stats it requests through tools to answer your question; nothing minute-by-minute.

## Motivation

**Google's own AI health coach costs about $9.99 per month, and it isn't available in Nepal at all because of strict geographic IP fencing. I still wanted AI insights from my Fitbit data, so I built this project: it uses the official Google Health API and a free LLM instead.**

![Headline metrics](docs/dashboard-metrics.png)
![Trend charts](docs/trends.png)

## What it tracks

Steps, distance, calories, active minutes, active zone minutes, heart rate, resting heart rate, HRV, weight, and sleep (asleep/awake/deep/REM/light minutes, bedtime).

## Chat with your coach

Ask questions like *"How did my sleep change this week?"* or *"Does exercise affect my HRV the next day?"*. Or click one of the starter questions. The model answers by calling tools over your data.

![Chatting with the coach](docs/coach-chat.png)

Tools available to the model:

| Tool | Returns |
| --- | --- |
| `list_metrics` | Available metrics and their date ranges |
| `get_daily` | Daily values for chosen metrics and dates |
| `period_stats` | Mean / min / max per metric for a date range |
| `correlation` | How two metrics move together, with an optional day lag |
| `weekly_summary` | Last 7 days vs the 30 before, with % change |

Adding a tool is one Python function plus a short schema entry in `src/chat.py`.

## Setup

Requires [uv](https://docs.astral.sh/uv/) and a Google account with health data (Fitbit / Pixel Watch).

### 1. Google Cloud (one time, ~10 min)

1. Create a project in the [Google Cloud Console](https://console.cloud.google.com/projectcreate) and enable the **Google Health API**.
2. **Google Auth Platform → Branding**: create the consent screen. Audience: **External**.
3. **Audience → Test users**: add your own Google email.
4. **Data Access → Add or remove scopes**, paste these three, then Save:
   ```
   https://www.googleapis.com/auth/googlehealth.activity_and_fitness.readonly
   https://www.googleapis.com/auth/googlehealth.health_metrics_and_measurements.readonly
   https://www.googleapis.com/auth/googlehealth.sleep.readonly
   ```
5. **Clients → Create client → Desktop app**, download the JSON, save it in this folder as `client_secret.json`.

### 2. Install and sign in

```bash
make install
make auth      # opens Google sign-in; click "Continue" on the unverified-app warning
make sync      # first run backfills 120 days into health.db
```

### 3. Chat (optional)

```bash
cp .env.example .env   # then paste your key from https://openrouter.ai/keys
```

The default model `openrouter/free` routes to whichever free model is available. Set `OPENROUTER_MODEL` in `.env` to use another.

### 4. Run

```bash
make           # dashboard at http://localhost:8501
```

## Commands

| Command | Does |
| --- | --- |
| `make` / `make run` | Start the dashboard |
| `make sync` | Fetch new data (from 3 days before the newest stored day) |
| `make auth` | Sign in again |
| `make test` | Self-checks |
| `make lint` | Ruff format + lint |

## Good to know

- **Weekly re-login:** while the OAuth app is in Testing mode, Google expires the refresh token after 7 days. When sync fails, run `make auth`.
- **History:** the API only returns data recorded by your current Google/Fitbit devices. Older Google Fit history isn't available through it.
- **Private files:** `client_secret.json`, `token.json`, `health.db`, `insights/` and `.env` are git-ignored. Keep it that way.
- Not medical advice.

## Files

| File | Role |
| --- | --- |
| `src/auth.py` | One-time OAuth sign-in → `token.json` |
| `src/sync.py` | Google Health API → `health.db` (one `daily(date, metric, value, source)` table) |
| `src/insights.py` | Loads `health.db`; 7-day vs prior-30-day stats |
| `src/chat.py` | Chat agent: OpenRouter tool-calling loop + data tools |
| `src/app.py` | Streamlit dashboard |

## License

[MIT](LICENSE)
