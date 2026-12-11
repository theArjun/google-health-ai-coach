"""Dashboard. Run: make run"""

import streamlit as st

import insights
import sync

st.set_page_config(page_title="Health AI Coach", layout="wide")
st.title("Health AI Coach")

if st.button("Sync now"):
    try:
        with st.spinner("Pulling from Google Health…"):
            n = sync.run()
        st.success(f"Saved {n} daily values.")
    except Exception as e:  # noqa: BLE001 - show any failure in the UI; most often an expired token
        st.error(f"Sync failed: {e}. If sign-in expired, run `make auth`.")

df = insights.load()
if df.empty:
    st.info("No data yet. Click **Sync now**.")
    st.stop()
summary = insights.summarize(df)

# Headline numbers: last 7 complete days, delta vs the 30 days before.
KPIS = [
    ("steps", "Steps / day", 1, ",.0f", "normal"),
    ("sleep_asleep_min", "Sleep (h)", 1 / 60, ".1f", "normal"),
    ("resting_hr", "Resting HR (bpm)", 1, ".0f", "inverse"),
    ("hrv_ms", "HRV (ms)", 1, ".0f", "normal"),
]
for col, (m, label, scale, fmt, color) in zip(st.columns(len(KPIS)), KPIS, strict=True):
    if s := summary.get(m):
        delta = None if s["change_pct"] is None else f"{s['change_pct']:+.1f}% vs prior 30d"
        col.metric(label, f"{s['last_7d_avg'] * scale:{fmt}}", delta, delta_color=color)

st.subheader("Insight")
day, text = insights.latest()
if st.button("Generate new insight"):
    try:
        with st.spinner("Asking the model…"):
            text = insights.write_insight(summary)
        day = insights.save(text).stem
    except Exception as e:  # noqa: BLE001 - show any failure in the UI instead of crashing the page
        st.error(str(e))
if text:
    st.caption(f"Generated {day}")
    st.markdown(text)
else:
    st.caption("No insight yet. Click **Generate new insight**.")

st.subheader("Trends")
picked = st.multiselect("Metrics", sorted(df.columns), default=[m for m, *_ in KPIS if m in df.columns])
smooth = st.toggle("7-day average", value=True)
data = df.rolling("7D").mean() if smooth else df
cols = st.columns(2)
for i, m in enumerate(picked):
    cols[i % 2].caption(m)
    cols[i % 2].line_chart(data[m].dropna(), height=200)
