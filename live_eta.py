import json
from pathlib import Path
import pandas as pd
import lightgbm as lgb

from load import snapshot_rows, clean_positions
from flights import add_flight_ids
from arrivals import build_arrivals, add_distance, MIN_APPROACH_SPEED
from baselines import label_landing_direction, add_runway_in_use
from features import add_position, add_pointing, add_in_stack, add_stack_count
from model import FEATURES, ETA_MODEL_FILE, add_landing_west
from lhr_bound import BOUND_FEATURES, BOUND_MODEL_FILE, YES_FROM

FRESH_SECONDS = 60    # a plane not heard from for a minute has left the picture

# a saved model, or None if it hasn't been trained yet (the map then runs without ETAs)
def load_model(path):
    if not Path(path).exists():
        print('no saved model at', path, "- live ETAs are off until it's trained")
        return None
    return lgb.Booster(model_file=path)

BOUND_MODEL = load_model(BOUND_MODEL_FILE)   # going to Heathrow?
ETA_MODEL = load_model(ETA_MODEL_FILE)       # if yes, how long until touchdown?

# each plane's newest row, if it was heard from in the last minute and is flying
def newest_rows(df):
    rows = df.groupby('icao24').tail(1)     # df is sorted by plane, then time
    newest = df['time'].max()
    fresh = rows['time'] > newest - pd.Timedelta(seconds=FRESH_SECONDS)
    flying = (rows['on_ground'] == False) & (rows['speed_ms'] > MIN_APPROACH_SPEED)
    return rows[fresh & flying]

# the same columns the two models learned from, built by the same functions
def build_live_rows(df):
    df = add_in_stack(df)
    arrivals = build_arrivals(df)
    landings = label_landing_direction(df, arrivals)
    rows = newest_rows(df)
    rows = add_position(rows)
    rows = add_pointing(rows)
    rows = add_stack_count(rows, df)
    rows = add_runway_in_use(rows, landings)
    rows = add_landing_west(rows)
    return rows

# ask both models about every plane flying now; keep the ones going to Heathrow
def predict_live(df):
    if BOUND_MODEL is None or ETA_MODEL is None:
        return pd.DataFrame()    # no models yet so no ETA

    rows = build_live_rows(df)
    if rows.empty:
        return rows
    rows['prob'] = BOUND_MODEL.predict(rows[BOUND_FEATURES])
    rows['eta_s'] = ETA_MODEL.predict(rows[FEATURES])
    rows['lands_at'] = rows['time'] + pd.to_timedelta(rows['eta_s'], unit='s')
    rows['lands_at'] = rows['lands_at'].dt.round('s')
    going = rows[rows['prob'] >= YES_FROM]
    return going

# an hour of history from one day file, ending at a chosen moment (to try it without the server)
def read_hour(path, end):
    end_s = end.timestamp()
    rows = []
    with open(path) as f:
        for line in f:
            try:
                snap = json.loads(line)
            except json.JSONDecodeError:
                continue
            if end_s - 3600 < snap['time'] <= end_s:
                rows += snapshot_rows(snap)
    df = clean_positions(rows)
    df = add_flight_ids(df)
    df = add_distance(df)
    return df


if __name__ == "__main__":
    pd.set_option('display.width', 200)
    pd.set_option('display.max_columns', 20)

    # the busiest moment the models haven't seen: 26 Dec 05:52 UTC, the stacks full
    end = pd.Timestamp('2026-12-26 05:52', tz='UTC')
    df = read_hour('data/phone/2026-12-26.jsonl', end)
    print("rows in the hour before", end, ":", len(df))

    going = predict_live(df)
    going['chance_pct'] = (going['prob'] * 100).round(1)
    going['eta_min'] = (going['eta_s'] / 60).round(1)
    going['lands'] = going['lands_at'].dt.strftime('%H:%M:%S')
    going = going.sort_values('eta_s')
    print("going to Heathrow:", len(going), "| runway", going['runway'].iloc[0])
    print(going[['callsign', 'dist_km', 'geo_alt_m', 'stack_count', 'chance_pct', 'eta_min', 'lands']].to_string(index=False))
