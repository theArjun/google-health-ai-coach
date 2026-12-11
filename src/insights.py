"""Turn health.db into a short written insight using an OpenRouter model.

Usage: make insights
"""

import datetime as dt
import json
import os
import pathlib
import sqlite3

import pandas as pd
import requests

PROMPT = """You are a friendly, evidence-minded health coach. Below are my wearable stats as JSON:
for each metric, the average over the last 7 complete days vs the 30 days before, and % change.
Write a short markdown report:
1. **What changed** - the 3 most meaningful changes, with numbers.
2. **Worth noticing** - patterns across metrics (e.g. sleep vs resting HR / HRV).
3. **Try this week** - 1-2 concrete, small suggestions.
Ignore metrics with too little data. Be concise. This is not medical advice; say so in one short line at the end."""


def load(db="health.db"):
    """daily table -> DataFrame, one row per date, one column per metric."""
    con = sqlite3.connect(db)
    try:
        df = pd.read_sql("SELECT date, metric, value FROM daily", con)
    except pd.errors.DatabaseError:  # no table yet
        return pd.DataFrame()
    finally:
        con.close()
    df = df.pivot_table(index="date", columns="metric", values="value")
    df.index = pd.to_datetime(df.index)
    return df.sort_index()


def summarize(df, today=None):
    """Last 7 complete days vs the 30 before. Today is excluded: it's still in progress."""
    end = pd.Timestamp(today or dt.date.today()) - pd.Timedelta(days=1)
    last = df[(df.index > end - pd.Timedelta(days=7)) & (df.index <= end)]
    prior = df[(df.index > end - pd.Timedelta(days=37)) & (df.index <= end - pd.Timedelta(days=7))]
    out = {}
    for m in df.columns:
        a, b = last[m].mean(), prior[m].mean()
        if pd.isna(a):
            continue
        out[m] = {
            "last_7d_avg": round(a, 1),
            "prior_30d_avg": None if pd.isna(b) else round(b, 1),
            "change_pct": None if pd.isna(b) or b == 0 else round((a - b) / abs(b) * 100, 1),
            "days_with_data_last_7d": int(last[m].count()),
        }
    if b := out.get("bedtime_hour"):  # hours relative to midnight: % change is meaningless, use a shift
        b["change_pct"] = None
        b["shift_hours"] = None if b["prior_30d_avg"] is None else round(b["last_7d_avg"] - b["prior_30d_avg"], 2)
        b["std_hours_last_7d"] = round(last["bedtime_hour"].std(), 2)  # spread = schedule consistency
    return out


def write_insight(summary):
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY is not set: copy .env.example to .env and add your key.")
    r = requests.post(
        "https://openrouter.ai/api/v1/chat/completions",
        headers={"Authorization": f"Bearer {key}"},
        json={
            "model": os.environ.get("OPENROUTER_MODEL", "openrouter/free"),
            "messages": [{"role": "system", "content": PROMPT}, {"role": "user", "content": json.dumps(summary)}],
        },
        timeout=120,
    )
    if not r.ok:
        raise RuntimeError(f"OpenRouter error {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]["content"]


def save(text, folder="insights"):
    path = pathlib.Path(folder) / f"{dt.date.today()}.md"
    path.parent.mkdir(exist_ok=True)
    path.write_text(text)
    return path


def latest(folder="insights"):
    files = sorted(pathlib.Path(folder).glob("*.md"))
    return (files[-1].stem, files[-1].read_text()) if files else (None, None)


if __name__ == "__main__":
    text = write_insight(summarize(load()))
    print(text, f"\n\nSaved to {save(text)}")
