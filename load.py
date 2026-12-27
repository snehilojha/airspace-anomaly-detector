from pathlib import Path
import pandas as pd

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
    13: "geo_alt_m",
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
