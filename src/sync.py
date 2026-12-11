"""Pull daily health metrics from the Google Health API into health.db.

Usage: make sync   (or: uv run python src/sync.py [days_back])
Without days_back: re-fetches from 3 days before the newest date in health.db
(late device syncs rewrite recent days), or backfills 120 days on first run.
"""

import datetime as dt
import sqlite3
import sys
import time
from contextlib import closing

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

API = "https://health.googleapis.com/v4/users/me/dataTypes"
SOURCE = "google-health-api"

# dataType -> max days per dailyRollUp call (API limit: 14 for these, 90 otherwise)
ROLLUP_TYPES = {
    "steps": 90,
    "distance": 90,
    "active-zone-minutes": 90,
    "weight": 90,
    "heart-rate": 14,
    "total-calories": 14,
    "active-minutes": 14,
}
RECONCILE_TYPES = ["daily-resting-heart-rate", "daily-heart-rate-variability", "sleep"]


def session():
    creds = Credentials.from_authorized_user_file("token.json")
    if not creds.valid:
        creds.refresh(Request())  # fails after 7 days in Testing mode: run `make auth`
        with open("token.json", "w") as f:
            f.write(creds.to_json())
    s = requests.Session()
    s.headers["Authorization"] = f"Bearer {creds.token}"
    return s


def call(s, method, url, **kw):
    for attempt in range(5):
        r = s.request(method, url, timeout=30, **kw)
        if r.status_code not in (429, 500, 503):
            r.raise_for_status()
            return r.json()
        time.sleep(2**attempt)
    r.raise_for_status()


def ymd(d):  # API civil date {"year","month","day"} -> "YYYY-MM-DD"
    return f"{d['year']:04d}-{d['month']:02d}-{d['day']:02d}"


def rollup_metrics(p):
    """One DailyRollupDataPoint -> {metric: value}."""
    m = {}
    if v := p.get("steps"):
        m["steps"] = v["countSum"]
    if v := p.get("distance"):
        m["distance_km"] = float(v["millimetersSum"]) / 1e6
    if v := p.get("activeZoneMinutes"):
        for k in ("FatBurn", "Cardio", "Peak"):
            m[f"azm_{k.lower()}"] = v.get(f"sumIn{k}HeartZone", 0)
    if v := p.get("heartRate"):
        m |= {"hr_avg": v["beatsPerMinuteAvg"], "hr_min": v["beatsPerMinuteMin"], "hr_max": v["beatsPerMinuteMax"]}
    if v := p.get("totalCalories"):
        m["calories_kcal"] = v["kcalSum"]
    if v := p.get("activeMinutes"):
        for lvl in v.get("activeMinutesRollupByActivityLevel", []):
            m[f"active_min_{lvl['activityLevel'].lower()}"] = lvl["activeMinutesSum"]
    if v := p.get("weight"):
        m["weight_kg"] = v["weightGramsAvg"] / 1000
    return m


def local_time(ts, offset):
    """UTC timestamp + '20700s' offset -> local datetime."""
    return dt.datetime.fromisoformat(ts) + dt.timedelta(seconds=int(offset.rstrip("s")))


def reconcile_rows(p):
    """One reconciled data point -> [(date, metric, value)]."""
    if v := p.get("dailyRestingHeartRate"):
        return [(ymd(v["date"]), "resting_hr", float(v["beatsPerMinute"]))]
    if v := p.get("dailyHeartRateVariability"):
        rows = [(ymd(v["date"]), "hrv_ms", v["averageHeartRateVariabilityMilliseconds"])]
        if "deepSleepRootMeanSquareOfSuccessiveDifferencesMilliseconds" in v:
            rows.append(
                (ymd(v["date"]), "hrv_deep_sleep_ms", v["deepSleepRootMeanSquareOfSuccessiveDifferencesMilliseconds"])
            )
        return rows
    if v := p.get("sleep"):
        iv, sm = v["interval"], v.get("summary", {})
        # sleep belongs to the morning you wake up
        day = local_time(iv["endTime"], iv["endUtcOffset"]).date().isoformat()
        rows = [
            (day, "sleep_asleep_min", float(sm.get("minutesAsleep", 0))),
            (day, "sleep_awake_min", float(sm.get("minutesAwake", 0))),
        ]
        rows += [
            (day, f"sleep_{st['type'].lower()}_min", float(st["minutes"]))
            for st in sm.get("stagesSummary", [])
            if st["type"] != "AWAKE"
        ]
        if v.get("metadata", {}).get("mainSleep"):
            start = local_time(iv["startTime"], iv["startUtcOffset"])
            # hours after midnight of the wake-up day, so 23:30 -> -0.5, 00:30 -> 0.5 (averages cleanly)
            hour = start.hour + start.minute / 60
            rows.append((day, "bedtime_hour", hour - 24 if hour > 12 else hour))
        return rows
    return []


def fetch(s, days_back):
    """Yield (date, metric, value). Sleep naps on the same day are summed later."""
    today = dt.date.today()
    first = today - dt.timedelta(days=days_back)
    for dtype, window in ROLLUP_TYPES.items():
        start = first
        while start <= today:
            end = min(start + dt.timedelta(days=window), today + dt.timedelta(days=1))
            body = {
                "range": {
                    "start": {"date": {"year": start.year, "month": start.month, "day": start.day}},
                    "end": {"date": {"year": end.year, "month": end.month, "day": end.day}},
                },
                "pageSize": window,
            }
            for p in call(s, "POST", f"{API}/{dtype}/dataPoints:dailyRollUp", json=body).get("rollupDataPoints", []):
                for metric, value in rollup_metrics(p).items():
                    yield ymd(p["civilStartTime"]["date"]), metric, float(value)
            start = end
    for dtype in RECONCILE_TYPES:
        # shortcut: pulls the full history every run; fine for months of data, add a date filter once it gets slow.
        params = {"pageSize": 25 if dtype == "sleep" else 1000}
        while True:
            j = call(s, "GET", f"{API}/{dtype}/dataPoints:reconcile", params=params)
            for p in j.get("dataPoints", []):
                for row in reconcile_rows(p):
                    if row[0] >= first.isoformat():
                        yield row
            if not j.get("nextPageToken"):
                break
            params["pageToken"] = j["nextPageToken"]


def days_to_fetch(db="health.db"):
    try:
        with closing(sqlite3.connect(db)) as con:
            latest = con.execute("SELECT max(date) FROM daily").fetchone()[0]
    except sqlite3.OperationalError:  # no table yet
        latest = None
    if not latest:
        return 120
    return (dt.date.today() - dt.date.fromisoformat(latest)).days + 3


def save(rows, db="health.db"):
    totals = {}
    for day, metric, value in rows:
        key = (day, metric)
        if metric.startswith("sleep_") and key in totals:
            totals[key] += value  # naps add to the day's sleep
        elif metric != "bedtime_hour" or key not in totals:
            totals[key] = value
    con = sqlite3.connect(db)
    con.execute("""CREATE TABLE IF NOT EXISTS daily (
        date TEXT, metric TEXT, value REAL, source TEXT, PRIMARY KEY (date, metric, source))""")
    con.executemany(
        "INSERT OR REPLACE INTO daily VALUES (?, ?, ?, ?)", [(d, m, v, SOURCE) for (d, m), v in totals.items()]
    )
    con.commit()
    con.close()
    return len(totals)


def run(days=None):
    """Fetch and store; returns the number of daily values saved."""
    return save(fetch(session(), days or days_to_fetch()))


if __name__ == "__main__":
    print(f"Saved {run(int(sys.argv[1]) if len(sys.argv) > 1 else None)} daily values to health.db")
