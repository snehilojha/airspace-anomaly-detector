import pandas as pd
import numpy as np

from store import load_position
from flights import add_flight_ids
from arrivals import KM_PER_DEG_LAT, KM_PER_DEG_LON, TOUCHDOWN_KM, add_distance

EMERGENCY_SQUAWKS = {'7500': 'Hijack', '7600': 'Radio failure', '7700': 'General emergency'}
MIN_SQUAWK_ROWS = 2 # Minimum number of rows with the same squawk to consider it an emergency

HOLD_FIXES = {
    'BNN': (51.726, -0.549),   # Bovingdon, north-west
    'LAM': (51.646, 0.152),    # Lambourne, north-east
    'BIG': (51.331, 0.037),    # Biggin, south-east
    'OCK': (51.305, -0.447),   # Ockham, south-west
}
HOLD_RADIUS_KM = 15         # a holding racetrack stays within ~15 km of its fix
HOLD_MIN_ALT_M = 1830       # 6,000 ft; Heathrow's stacks start at 7,000 ft
HOLD_MIN_TURN = 300         # degrees turned near the fix = about one lap
MAX_STEP_SECONDS = 60       # don't trust a heading change across a longer gap
GA_RADIUS_KM = 8            # final approach: the last 8 km before the runway
GA_MAX_ALT_M = 500          # below about 1,600 ft near the airport = about to land
GA_MAX_OFF_RUNWAY_DEG = 15  # heading within 15 degrees of runway 09/27
GA_MIN_CLIMB_M = 300        # climbed 1,000 ft back up from its lowest point

# Find emergency squawk alerts
def find_squawk_alerts(df):
    emergency = df[df['squawk'].isin(EMERGENCY_SQUAWKS.keys())]
    alerts = emergency.groupby(['flight_id', 'squawk']).agg(
        icao24=('icao24', 'first'),
        callsign=('callsign', 'first'),
        first_seen=('time', 'min'),
        last_seen=('time', 'max'),
        rows=('time', 'size'),
    ).reset_index()
    alerts = alerts[alerts['rows'] >= MIN_SQUAWK_ROWS]
    alerts['alert'] = alerts['squawk'] + ' ' + alerts['squawk'].map(EMERGENCY_SQUAWKS)
    return alerts[['flight_id', 'icao24', 'callsign', 'alert', 'first_seen', 'last_seen']]


# Add a 'turn' column to the dataframe, which is the change in heading from the previous row for the same flight_id, but only if both rows are not on the ground and are within MAX_STEP_SECONDS of each other. Otherwise, set turn to 0.
def add_turn(df):
    prev = df.groupby('flight_id')[['heading', 'time_position','on_ground']].shift()
    step = (df['heading'] - prev['heading'] + 180) % 360 - 180
    valid = (
        (prev['on_ground'] == False) &
        (df['on_ground'] == False) &
        (df['time_position'] - prev['time_position'] <= MAX_STEP_SECONDS)
    )
    df['turn'] = step.where(valid, 0)
    return df

# Find holding alerts by looking for flights that are circling near a known holding fix, at a high enough altitude, and have turned enough degrees to indicate they are in a holding pattern.
def find_holding_alerts(df):
    df = add_turn(df)
    zones = []
    for fix, (lat, lon) in HOLD_FIXES.items():
        dx = (df['longitude'] - lon) * KM_PER_DEG_LON
        dy = (df['latitude'] - lat) * KM_PER_DEG_LAT
        near = np.sqrt(dx**2 + dy**2) < HOLD_RADIUS_KM
        zone = df[near & (df['baro_alt_m'] > HOLD_MIN_ALT_M)]
        zones.append(zone.assign(fix=fix))


    holds = pd.concat(zones).groupby(['flight_id', 'fix']).agg(
        icao24=('icao24', 'first'),
        callsign=('callsign', 'first'),
        first_seen=('time', 'min'),
        last_seen=('time', 'max'),
        turned=('turn', 'sum'),
    ).reset_index()
    holds = holds[holds['turned'].abs() >= HOLD_MIN_TURN]
    laps = (holds['turned'].abs() / 360).round().astype(int)
    holds['alert'] = 'holding at ' + holds['fix'] + ', laps: ' + laps.astype(str)
    return holds[['flight_id', 'icao24', 'callsign', 'alert','first_seen', 'last_seen']]


# Find go-arounds: a plane lined up on final near Heathrow that climbs back up instead of landing.
def find_go_around_alerts(df):
    df = add_distance(df)
    df['at_heathrow'] = df['on_ground'] & (df['dist_km'] < TOUCHDOWN_KM)
    landed = df.groupby('flight_id')['at_heathrow'].cummax()
    air = df[~landed & df['baro_alt_m'].notna()].copy()

    lined_up = (air['heading'] % 180 - 90).abs() < GA_MAX_OFF_RUNWAY_DEG
    air['on_final'] = (
        (air['dist_km'] < GA_RADIUS_KM) &
        (air['baro_alt_m'] < GA_MAX_ALT_M) &
        (air['vertical_rate_ms'] < 0) &
        lined_up
    )
    was_on_final = air.groupby('flight_id')['on_final'].cummax()
    lowest = air.groupby('flight_id')['baro_alt_m'].cummin()
    climbing = (
        (air['baro_alt_m'] - lowest > GA_MIN_CLIMB_M) &
        (air['vertical_rate_ms'] > 0)
    )

    go = air[was_on_final & climbing]
    alerts = go.groupby('flight_id').agg(
        icao24=('icao24', 'first'),
        callsign=('callsign', 'first'),
        first_seen=('time', 'min'),
        last_seen=('time', 'max'),
    ).reset_index()
    alerts['alert'] = 'go-around'
    return alerts[['flight_id', 'icao24', 'callsign', 'alert', 'first_seen', 'last_seen']]

# run every rule and stack the results into one alerts table, oldest first
def find_all_alerts(df):
    alerts = pd.concat([
        find_squawk_alerts(df).assign(kind='emergency'),
        find_holding_alerts(df).assign(kind='holding'),
        find_go_around_alerts(df).assign(kind='go-around'),
    ], ignore_index=True)
    return alerts.sort_values('first_seen', ignore_index=True)

# Main execution block
if __name__ == "__main__":
    pd.set_option('display.width', 200)
    pd.set_option('display.max_columns', None)

    df = add_flight_ids(load_position())
    alerts = find_all_alerts(df)

    print('alerts:', len(alerts))
    print(alerts['kind'].value_counts())
    print(pd.crosstab(alerts['first_seen'].dt.date, alerts['kind']))
    print(alerts[alerts['kind'] != 'holding'])
    print(alerts.tail(10))