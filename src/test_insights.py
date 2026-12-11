"""Self-checks for stats, chat tools and the dashboard. Run: make test"""

import pandas as pd

from insights import summarize

days = pd.date_range(end="2026-12-10", periods=40)
df = pd.DataFrame({"steps": [5000.0] * 33 + [10000.0] * 7}, index=days)
df.loc[pd.Timestamp("2026-12-11"), "steps"] = 100  # today's partial day must be ignored

s = summarize(df, today="2026-12-11")["steps"]
assert s["last_7d_avg"] == 10000 and s["prior_30d_avg"] == 5000, s
assert s["change_pct"] == 100 and s["days_with_data_last_7d"] == 7, s
print("ok")

# Chat tools on the same fake data, and the tool-calling loop with a fake model (no network).
import json

import chat

chat.insights.load = lambda: df.assign(steps_copy=df["steps"])
assert chat.correlation("steps", "steps_copy")["pearson_r"] == 1.0
assert len(chat.get_daily(["steps"], "2026-12-04", "2026-12-10")) == 7
assert "error" in chat.run_tool("get_daily", json.dumps({"metrics": ["nope"], "start_date": "x", "end_date": "y"}))
assert "error" in chat.run_tool("no_such_tool", "{}")

replies = iter(
    [
        {
            "tool_calls": [
                {
                    "id": "1",
                    "function": {
                        "name": "period_stats",
                        "arguments": '{"start_date": "2026-12-04", "end_date": "2026-12-10"}',
                    },
                }
            ]
        },
        {"content": "You averaged 10,000 steps."},
    ]
)
sent = []
chat.complete = lambda messages: (sent.append(list(messages)), next(replies))[1]
assert chat.ask([{"role": "user", "content": "steps?"}]) == "You averaged 10,000 steps."
assert sent[1][-1]["role"] == "tool" and json.loads(sent[1][-1]["content"])["steps"]["mean"] == 10000
print("chat ok")

# Smoke test: the dashboard renders without raising (no network: buttons aren't clicked).
from streamlit.testing.v1 import AppTest

assert not AppTest.from_file("app.py").run(timeout=30).exception
print("app ok")
