"""Chat with your health data: an OpenRouter model that answers by calling tools over health.db."""

import datetime as dt
import json
import os
import time

import requests

import insights

SYSTEM = """You are a friendly, evidence-minded health coach for one person. You can query their wearable data
(daily values, from {first} to {last}) with tools. Today is {today}.
Always get numbers from tools; never invent data or statistics the tools didn't return (e.g. no p-values). If unsure which metric names exist, call list_metrics.
Answer concisely in markdown. When you give health suggestions, add one short line that this is not medical advice."""


def list_metrics():
    df = insights.load()
    return {
        m: {
            "first": str(s.first_valid_index().date()),
            "last": str(s.last_valid_index().date()),
            "days": int(s.count()),
        }
        for m, s in df.items()
    }


def get_daily(metrics, start_date, end_date):
    df = insights.load().loc[start_date:end_date, metrics].dropna(how="all")
    # shortcut: caps at 120 rows to keep the prompt small; use period_stats for longer ranges.
    return [{"date": str(d.date()), **row.dropna().to_dict()} for d, row in df.tail(120).round(2).iterrows()]


def period_stats(start_date, end_date, metrics=None):
    df = insights.load().loc[start_date:end_date]
    df = df[metrics] if metrics else df
    return df.agg(["mean", "min", "max", "count"]).round(2).to_dict()


def correlation(metric_a, metric_b, lag_days=0):
    df = insights.load()
    b = df[metric_b].shift(-lag_days)  # lag_days=1: metric_a today vs metric_b tomorrow
    pairs = df[metric_a].notna() & b.notna()
    return {"pearson_r": round(df[metric_a].corr(b), 3), "days_compared": int(pairs.sum())}


def weekly_summary():
    return insights.summarize(insights.load())


TOOLS = {f.__name__: f for f in (list_metrics, get_daily, period_stats, correlation, weekly_summary)}
DATE = {"type": "string", "description": "YYYY-MM-DD"}
METRICS = {"type": "array", "items": {"type": "string"}, "description": "metric names from list_metrics"}
SCHEMAS = [
    {
        "type": "function",
        "function": {"name": n, "description": d, "parameters": {"type": "object", "properties": p, "required": r}},
    }
    for n, d, p, r in [
        ("list_metrics", "List available metrics with their date range and number of days.", {}, []),
        (
            "get_daily",
            "Daily values of some metrics between two dates (inclusive).",
            {"metrics": METRICS, "start_date": DATE, "end_date": DATE},
            ["metrics", "start_date", "end_date"],
        ),
        (
            "period_stats",
            "Mean/min/max/count per metric between two dates. Omit metrics for all.",
            {"start_date": DATE, "end_date": DATE, "metrics": METRICS},
            ["start_date", "end_date"],
        ),
        (
            "correlation",
            (
                "Pearson correlation of two metrics across days: metric_a on day D vs metric_b on day D+lag_days. "
                "Sleep metrics are dated to the morning you wake up, so last night's sleep and today's resting_hr/hrv "
                "share a date: use lag_days=0 for 'sleep the night before'."
            ),
            {"metric_a": {"type": "string"}, "metric_b": {"type": "string"}, "lag_days": {"type": "integer"}},
            ["metric_a", "metric_b"],
        ),
        ("weekly_summary", "Last 7 complete days vs the 30 days before, per metric, with % change.", {}, []),
    ]
]


def run_tool(name, arguments):
    """Model output is untrusted: bad names/args come back as an error the model can recover from."""
    try:
        return TOOLS[name](**json.loads(arguments or "{}"))
    except Exception as e:  # noqa: BLE001 - any tool failure is reported back to the model, not raised
        return {"error": f"{type(e).__name__}: {e}"}


def complete(messages):
    key = os.environ.get("OPENROUTER_API_KEY")
    if not key:
        raise RuntimeError("OPENROUTER_API_KEY is not set: copy .env.example to .env and add your key.")
    for attempt in range(4):  # free models are often briefly rate-limited upstream (429)
        r = requests.post(
            "https://openrouter.ai/api/v1/chat/completions",
            headers={"Authorization": f"Bearer {key}"},
            json={
                "model": os.environ.get("OPENROUTER_MODEL", "openrouter/free"),
                "messages": messages,
                "tools": SCHEMAS,
            },
            timeout=120,
        )
        if r.status_code != 429:
            break
        time.sleep(2 * 2**attempt)
    if not r.ok:
        raise RuntimeError(f"OpenRouter error {r.status_code}: {r.text[:300]}")
    return r.json()["choices"][0]["message"]


def ask(history, max_steps=8):
    """history: [{"role": "user"|"assistant", "content": str}]. Returns the assistant's answer."""
    df = insights.load()
    first, last = (str(df.index.min().date()), str(df.index.max().date())) if not df.empty else ("-", "-")
    messages = [{"role": "system", "content": SYSTEM.format(first=first, last=last, today=dt.date.today())}, *history]
    for _ in range(max_steps):
        msg = complete(messages)
        if not msg.get("tool_calls"):
            return msg.get("content") or ""
        messages.append(msg)
        for call in msg["tool_calls"]:
            result = run_tool(call["function"]["name"], call["function"]["arguments"])
            messages.append({"role": "tool", "tool_call_id": call["id"], "content": json.dumps(result, default=str)})
    return "I couldn't finish within the tool-call limit. Try a narrower question."
