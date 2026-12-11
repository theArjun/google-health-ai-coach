"""Self-check for insights.summarize. Run: make test"""

import pandas as pd

from insights import summarize

days = pd.date_range(end="2026-12-10", periods=40)
df = pd.DataFrame({"steps": [5000.0] * 33 + [10000.0] * 7}, index=days)
df.loc[pd.Timestamp("2026-12-11"), "steps"] = 100  # today's partial day must be ignored

s = summarize(df, today="2026-12-11")["steps"]
assert s["last_7d_avg"] == 10000 and s["prior_30d_avg"] == 5000, s
assert s["change_pct"] == 100 and s["days_with_data_last_7d"] == 7, s
print("ok")

# Smoke test: the dashboard renders without raising (no network: buttons aren't clicked).
from streamlit.testing.v1 import AppTest

assert not AppTest.from_file("app.py").run(timeout=30).exception
print("app ok")
