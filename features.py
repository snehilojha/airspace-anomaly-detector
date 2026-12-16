import pandas as pd
import numpy as np

from load import load_position
from flights import add_flight_ids
from arrivals import build_arrivals, add_distance, EGLL_LAT, EGLL_LON, KM_PER_DEG_LAT, KM_PER_DEG_LON
from eta import build_eta_rows
from baselines import add_band, add_side, label_landing_direction, add_runway_in_use

FEATURE_TABLE = 'data/features.pkl'   # the saved end product: rebuild after a sync or a feature change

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

# every row, with everything known at that moment
def build_features(df, arrivals):
    landings = label_landing_direction(df, arrivals)
    rows = build_eta_rows(df, arrivals)
    rows = add_band(rows)
    rows = add_side(rows)
    rows = add_runway_in_use(rows, landings)
    rows = add_position(rows)
    rows = add_pointing(rows)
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