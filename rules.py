import pandas as pd

from load import load_position
from flights import add_flight_ids

EMERGENCY_SQUAWKS = {'7500': 'Hijack', '7600': 'Radio failure', '7700': 'General emergency'}
MIN_SQUAWK_ROWS = 2 # Minimum number of rows with the same squawk to consider it an emergency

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

if __name__ == "__main__":
    pd.set_option('display.width', 200)
    pd.set_option('display.max_columns', None)

    df = add_flight_ids(load_position())
    squawks = find_squawk_alerts(df)

    print("emergency squawk alerts:", len(squawks))
    print(squawks)