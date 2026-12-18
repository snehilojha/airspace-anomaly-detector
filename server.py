import json
import pandas as pd

from fastapi import FastAPI
from fastapi.responses import FileResponse
from pathlib import Path
from load import snapshot_rows, clean_positions
from flights import add_flight_ids
from rules import find_all_alerts

from arrivals import add_distance
from live_eta import predict_live

HOUR_SNAPSHOTS = 140        # about 1 hour of history: enough to see a full hold or go-around, and the last landing
HOUR_BYTES = 4_000_000      # 140 busy snapshots are at most ~2.5 MB

ACTIVE_SECONDS = 120        # an alert seen in the last 2 minutes is still happening

DATA_DIR = Path("data/phone")

TRAIL_SNAPSHOTS = 16 # number of snapshots to keep for each aircraft in the trail

app = FastAPI()

@app.get("/api/health")
def health():
    return {"ok": True}

def read_latest_snapshot(n, max_bytes=400_000):
    files = sorted(DATA_DIR.glob("*.jsonl"))
    if not files:
        return []

    with open(files[-1], "rb") as f:
        f.seek(0, 2)  # Move to the end of the file
        size = f.tell()
        f.seek(max(0, size - max_bytes)) # Read the last max_bytes of the file
        lines = f.read().splitlines()

    snapshots = []
    for line in lines[-n:]:
        try:
            snapshots.append(json.loads(line))
        except json.JSONDecodeError:
            continue
    return snapshots

@app.get("/api/aircraft")
def aircraft():
    snapshots = read_latest_snapshot(TRAIL_SNAPSHOTS)
    if not snapshots:
        return {"time": None, "aircraft": []}

    trails = {}
    for snap in snapshots:
        for s in snap['states'] or []:
            if s[5] is None or s[6] is None:    
                continue
            trails.setdefault(s[0], []).append([s[6], s[5]])

    latest = snapshots[-1]
    planes = []
    for s in latest['states'] or []:
        if s[5] is None or s[6] is None:  # Skip if latitude or longitude is None
            continue
        planes.append({
            "icao24": s[0],
            "callsign": (s[1] or "").strip(),
            "lon": s[5],
            "lat": s[6],
            "alt_ft": round(s[7] * 3.281) if s[7] is not None else None,
            "speed_kt": round(s[9] * 1.944) if s[9] is not None else None,
            "track": s[10],
            "on_ground": s[8],
            "squawk": s[14],
            "trail": trails[s[0]],
            "pos_time": s[3] or latest['time'],
        })
    return {"time": latest['time'], "aircraft": planes}

# the last hour of positions as one table: the alerts and teh ETAs both start from this
def read_last_hour():
    rows = []
    for snap in read_latest_snapshot(HOUR_SNAPSHOTS, HOUR_BYTES):
        rows += snapshot_rows(snap)
    if not rows:
        return None
    df = clean_positions(rows)
    df = add_flight_ids(df)
    return df

@app.get("/api/alerts")
def alerts():
    df = read_last_hour()
    if df is None:
        return {"alerts": []}
    
    found = find_all_alerts(df)

    found['active'] = found['last_seen'] > (df['time'].max() - pd.Timedelta(seconds=ACTIVE_SECONDS))
    found['callsign'] = found['callsign'].fillna('')
    found = found.sort_values(['active', 'first_seen'], ascending=False)
    return {'alerts': found.drop(columns='flight_id').to_dict('records')}

# planes goint to heathrow and when each one lands
@app.get("/api/eta")
def eta():
    df = read_last_hour()
    if df is None:
        return {"eta": []}

    df = add_distance(df)
    going = predict_live(df)
    if going.empty:
        return {"eta": []}

    going['chance_pct'] = (going['prob'] * 100).round(1)
    going['eta_min'] = (going['eta_s'] / 60).round(1)
    going['callsign'] = going['callsign'].fillna('')
    going = going.sort_values('eta_s')
    columns = ['icao24', 'callsign', 'chance_pct', 'eta_min', 'lands_at']
    return {'eta': going[columns].to_dict('records')}

@app.get("/")
def index():
    return FileResponse("static/index.html")