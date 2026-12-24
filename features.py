import pandas as pd
import numpy as np

from store import load_position
from flights import add_flight_ids
from arrivals import build_arrivals, add_distance, EGLL_LAT, EGLL_LON, KM_PER_DEG_LAT, KM_PER_DEG_LON
from eta import build_eta_rows
from baselines import add_band, add_side, label_landing_direction, add_runway_in_use
from rules import HOLD_FIXES, HOLD_RADIUS_KM, HOLD_MIN_ALT_M

FEATURE_TABLE = 'data/features.pkl'   # the saved end product: rebuild after a sync or a feature change
STACK_MAX_ALT_M = 5000    # higher than this is an overflight cruising past, not a plane in a stack
STACK_MAX_CLIMB_MS = 2    # climbing faster than this is a departure, not a plane in a stack

# where the plane is, in km from heathrow (east and north)
def add_position(rows):
    rows['km_east'] = (rows['longitude'] - EGLL_LON) * KM_PER_DEG_LON
    rows['km_north'] = (rows['latitude'] - EGLL_LAT) * KM_PER_DEG_LAT
    return rows

# how far the nose points away from Heathrow: 0 = straight at it, 180 = straight away
def add_pointing(rows):
    to_lhr = np.degrees(np.arctan2(-rows['km_east'], -rows['km_north'])) % 360   # compass bearing from the plane to Heathrow
    off = (rows['heading'] - to_lhr + 180) % 360 - 180                           # -180..180, the short way round
    rows['off_heading'] = off.abs()
    return rows

# 1 if the plane is in (or passing through) one of Heathrow's four stacks right now
def add_in_stack(df):
    airborne = df['on_ground'] == False
    stack_height = (df['baro_alt_m'] > HOLD_MIN_ALT_M) & (df['baro_alt_m'] < STACK_MAX_ALT_M)
    not_climbing = df['vertical_rate_ms'].fillna(0) <= STACK_MAX_CLIMB_MS

    df['in_stack'] = 0
    for lat, lon in HOLD_FIXES.values():
        km_east = (df['longitude'] - lon) * KM_PER_DEG_LON
        km_north = (df['latitude'] - lat) * KM_PER_DEG_LAT
        near = np.sqrt(km_east**2 + km_north**2) < HOLD_RADIUS_KM
        df.loc[near & airborne & stack_height & not_climbing, 'in_stack'] = 1
    return df

# how many planes are in the stacks in this row's snapshot: the length of the queue
def add_stack_count(rows, df):
    count = df.groupby('snap_time')['in_stack'].sum()
    rows['stack_count'] = rows['snap_time'].map(count)
    return rows

# every row, with everything known at that moment
def build_features(df, arrivals):
    df = add_in_stack(df)
    landings = label_landing_direction(df, arrivals)
    rows = build_eta_rows(df, arrivals)
    rows = add_band(rows)
    rows = add_side(rows)
    rows = add_runway_in_use(rows, landings)
    rows = add_position(rows)
    rows = add_pointing(rows)
    rows = add_stack_count(rows, df)
    return rows


if __name__ == "__main__":
    pd.set_option('display.width', 200)
    pd.set_option('display.max_columns', 20)
    pd.set_option('display.precision', 1)

    df = load_position()
    df = add_flight_ids(df)
    df = add_distance(df)
    arrivals = build_arrivals(df)
    rows = build_features(df, arrivals)
    rows.to_pickle(FEATURE_TABLE)
    print("rows:", len(rows), "| saved to", FEATURE_TABLE)

    # one flight, every 6th row
    one = rows[(rows['callsign'] == 'MSR783') & (rows['touchdown_time'].dt.day == 5)]
    print(one[['time', 'dist_km', 'km_east', 'km_north', 'heading', 'off_heading', 'to_go_s']].iloc[::6])

    # does pointing matter? same ring, 15-20 km out
    ring = rows[(rows['dist_km'] >= 15) & (rows['dist_km'] < 20)]
    nose_at = ring[ring['off_heading'] < 30]
    nose_off = ring[ring['off_heading'] >= 30]
    print("\n15-20 km out, median minutes to go:")
    print("  nose at Heathrow:", round(nose_at['to_go_s'].median() / 60, 1), "|", len(nose_at), "rows")
    print("  nose elsewhere:  ", round(nose_off['to_go_s'].median() / 60, 1), "|", len(nose_off), "rows")

    # the queue: how many planes sit in the stacks at once
    print("\nplanes in the stacks at the moment of each row:")
    print(rows['stack_count'].describe())
    busiest = rows.loc[rows['stack_count'].idxmax()]
    print("busiest moment:", busiest['time'], "|", busiest['stack_count'], "planes")