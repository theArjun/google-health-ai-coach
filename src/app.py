"""Dashboard. Run: make run"""

import streamlit as st

import chat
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

st.subheader("Trends")
picked = st.multiselect("Metrics", sorted(df.columns), default=[m for m, *_ in KPIS if m in df.columns])
smooth = st.toggle("7-day average", value=True)
data = df.rolling("7D").mean() if smooth else df
cols = st.columns(2)
for i, m in enumerate(picked):
    cols[i % 2].caption(m)
    cols[i % 2].line_chart(data[m].dropna(), height=200)

st.subheader("Ask your coach")
st.caption("The model answers by querying your data with tools (daily values, stats, correlations).")
if "chat" not in st.session_state:
    st.session_state.chat = []
for m in st.session_state.chat:
    st.chat_message(m["role"]).markdown(m["content"])
STARTERS = [
    "How was my week compared to last month?",
    "How has my sleep been lately?",
    "Does more sleep lower my resting heart rate?",
    "Which day of the week am I most active?",
]
starter = None
if not st.session_state.chat:  # one-click examples until the first question
    for p, col in zip(STARTERS, st.columns(len(STARTERS)), strict=True):
        if col.button(p, use_container_width=True):
            starter = p
if q := st.chat_input("e.g. How did my sleep change this week? Does exercise affect my HRV?") or starter:
    st.chat_message("user").markdown(q)
    st.session_state.chat.append({"role": "user", "content": q})
    with st.chat_message("assistant"):
        try:
            with st.spinner("Looking at your data…"):
                answer = chat.ask(st.session_state.chat)
            st.markdown(answer)
            st.session_state.chat.append({"role": "assistant", "content": answer})
        except Exception as e:  # noqa: BLE001 - show any failure in the UI instead of crashing the page
            st.session_state.chat.pop()  # drop the unanswered question so it isn't resent
            st.error(str(e))
