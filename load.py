import json
from pathlib import Path
import pandas as pd

# RAW_DIR = Path("data/raw")
DATA_DIR = Path("data")

# state-vector index -> column name mapping
COLUMNS = {
    0: "icao24",
    1: "callsign",
    3: "time_position",
    5: "longitude",
    6: "latitude",
    7: "baro_alt_m",
    8: "on_ground",
    9: "speed_ms",
    10: "heading",
    11: "vertical_rate_ms",
    14: "squawk",
}

def snapshot_rows(snap):
    rows = []
    for s in snap['states'] or []:
        row = {name: s[i] for i, name in COLUMNS.items()}
        row['snap_time'] = snap['time']
        rows.append(row)
    return rows


def clean_positions(rows):
    df = pd.DataFrame(rows)
    df['callsign'] = df['callsign'].str.strip().replace('', None)
    df = df.dropna(subset=['latitude', 'longitude', 'time_position'])
    df = df.drop_duplicates(subset=['icao24', 'time_position'])
    df['time'] = pd.to_datetime(df['time_position'], unit='s', utc=True)
    return df.sort_values(['icao24', 'time']).reset_index(drop=True)


def load_position():
    rows = []
    for path in sorted(DATA_DIR.glob("*/*.jsonl")):
        with open(path) as f:
            for line in f:
                try:
                    snap = json.loads(line)
                except json.JSONDecodeError:
                    continue
                rows += snapshot_rows(snap)
    return clean_positions(rows)


if __name__ == "__main__":
    df = load_position() 
    print(df.shape)
    print(df.head())
    print('aircraft:', df['icao24'].nunique())
    print('from', df['time'].min(), 'to', df['time'].max())