import pandas as pd

from load import load_position

GAP_SECONDS = 15 * 60 # 15 minutes, Silence longer than this starts a new flight


# seperate each flight 
def add_flight_ids(df):
    gap = df.groupby('icao24')['time_position'].diff()
    new_flight = gap.isna() | (gap > GAP_SECONDS)
    df['flight_id'] = new_flight.cumsum()
    return df


# summarize and group each flight
def summarize_flights(df):
    flights = df.groupby('flight_id').agg(
        icao24=('icao24', 'first'),
        callsign=('callsign', 'first'),
        start_time=('time', 'min'),
        end_time=('time', 'max'),
        points=('time', 'size'),
        started_on_ground=('on_ground', 'first'),
        ended_on_ground=('on_ground', 'last'),
    )
    minutes = (flights['end_time'] - flights['start_time']).dt.total_seconds() / 60
    flights['minutes'] = minutes.round(1)
    return flights

if __name__ == "__main__":
    pd.set_option('display.width', 200)
    pd.set_option('display.max_columns', None)

    df = add_flight_ids(load_position())
    flights = summarize_flights(df)

    print("positions:", len(df), "aircraft:", df["icao24"].nunique(), "flights:", len(flights))
    print(flights["minutes"].describe().round(1))
    print("started on ground:", flights["started_on_ground"].sum())
    print("ended on ground:", flights["ended_on_ground"].sum())
    print(flights.sort_values("points", ascending=False).head(10))