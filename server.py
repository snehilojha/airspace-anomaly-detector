from fastapi import FastAPI
from fastapi.responses import FileResponse
import json
from pathlib import Path
DATA_DIR = Path("data/phone")

app = FastAPI()

@app.get("/api/health")
def health():
    return {"ok": True}

def read_latest_snapshot():
    files = sorted(DATA_DIR.glob("*.jsonl"))
    if not files:
        return None

    with open(files[-1], "rb") as f:
        f.seek(0, 2)  # Move to the end of the file
        size = f.tell()
        f.seek(max(0, size - 200_000)) # Read the last 200KB of the file
        lines = f.read().splitlines()

    for line in reversed(lines):
        try:
            return json.loads(line)
        except json.JSONDecodeError:
            continue
    return None

@app.get("/api/aircraft")
def aircraft():
    snapshot = read_latest_snapshot()
    if snapshot is None:
        return {"time": None, "aircraft": []}

    planes = []
    for s in snapshot['states'] or []:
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
        })
    return {"time": snapshot['time'], "aircraft": planes}

@app.get("/")
def index():
    return FileResponse("static/index.html")