import pandas as pd

from load import load_position
from flights import add_flight_ids
from arrivals import build_arrivals, add_distance, MIN_APPROACH_SPEED

MAX_PIN_GAP_S = 60 # trust a touchdown time only if the plane was seen flying in the last minute before touchdown


def build_eta_rows(df, arrivals):
    rows = df.merge(arrivals[['flight_id', 'touchdown_time']], on='flight_id')
    flying = (rows['on_ground'] == False) & (rows['speed_ms'] > MIN_APPROACH_SPEED)
    rows = rows[flying & (rows['time'] < rows['touchdown_time'])].copy()
    rows['to_go_s'] = (rows['touchdown_time'] - rows['time']).dt.total_seconds()
    pin_gap = rows.groupby('flight_id')['to_go_s'].transform('min')
    return rows[pin_gap <= MAX_PIN_GAP_S].reset_index(drop=True)


if __name__ == "__main__":
    pd.set_option('display.width', 200)
    pd.set_option('display.max_rows', 100)

    df = add_distance(add_flight_ids(load_position()))
    arrivals = build_arrivals(df)
    eta_rows = build_eta_rows(df, arrivals)

    print('landings:', len(arrivals), ", | trusted:", eta_rows['flight_id'].nunique())
    print("rows:", len(eta_rows), "| from", eta_rows['time'].min(), "to", eta_rows['time'].max())
    print((eta_rows['to_go_s'] / 60).describe().round(1))

    one = eta_rows[(eta_rows['callsign'] == 'MSR783') & (eta_rows['touchdown_time'].dt.day == 5)]
    print(one[['callsign', 'time', 'dist_km', 'baro_alt_m', 'speed_ms', 'to_go_s']].iloc[::8])