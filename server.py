from fastapi import FastAPI
from fastapi.responses import FileResponse
import json
from pathlib import Path
DATA_DIR = Path("data/phone")

TRAIL_SNAPSHOTS = 16 # number of snapshots to keep for each aircraft in the trail

app = FastAPI()

@app.get("/api/health")
def health():
    return {"ok": True}

def read_latest_snapshot(n):
    files = sorted(DATA_DIR.glob("*.jsonl"))
    if not files:
        return []

    with open(files[-1], "rb") as f:
        f.seek(0, 2)  # Move to the end of the file
        size = f.tell()
        f.seek(max(0, size - 400_000)) # Read the last 400KB of the file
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

@app.get("/")
def index():
    return FileResponse("static/index.html")