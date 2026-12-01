import pandas as pd
import numpy as np

from load import load_position
from flights import add_flight_ids

EGLL_LAT = 51.4700
EGLL_LON = -0.4543
KM_PER_DEG_LAT = 110.57
KM_PER_DEG_LON = 111.32 * np.cos(np.radians(EGLL_LAT))  # about 69.3 at Heathrow

TOUCHDOWN_KM = 3  # on ground within 3 km of the airport is considered a landing
MIN_APPROACH_SPEED = 30 # m/s; slower "airborne" rows are taxi glitches

def add_distance(df):
    dx = (df['longitude'] - EGLL_LON) * KM_PER_DEG_LON
    dy = (df['latitude'] - EGLL_LAT) * KM_PER_DEG_LAT
    df['dist_km'] = np.sqrt(dx**2 + dy**2).round(2)
    return df

def find_touchdowns(df):
    prev = df.groupby('flight_id')[['on_ground', 'speed_ms']].shift()
    touchdown = (
        (prev['on_ground'] == False) &
        (df['on_ground'] == True) &
        (prev['speed_ms'] > MIN_APPROACH_SPEED) &
        (df['dist_km'] < TOUCHDOWN_KM)
    )
    return df[touchdown].drop_duplicates(subset='flight_id')

def build_arrivals(df):
    touchdowns = find_touchdowns(df)
    arrivals = touchdowns[['flight_id', 'icao24', 'callsign', 'time', 'dist_km']]
    arrivals = arrivals.rename(columns={'time': 'touchdown_time'})
    return arrivals.reset_index(drop=True)

if __name__ == "__main__":
    pd.set_option('display.width', 200)
    pd.set_option('display.max_rows', 100)

    df = add_distance(add_flight_ids(load_position()))
    arrivals = build_arrivals(df)

    print("arrivals at Heathrow:", len(arrivals))
    print(arrivals.head(10))
    per_hour = arrivals.groupby(arrivals['touchdown_time'].dt.floor('h')).size()
    print(per_hour)