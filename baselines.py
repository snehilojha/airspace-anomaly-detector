import pandas as pd
import numpy as np

from load import load_position
from flights import add_flight_ids
from arrivals import build_arrivals, add_distance, EGLL_LAT, EGLL_LON, KM_PER_DEG_LAT, KM_PER_DEG_LON, TOUCHDOWN_KM
from eta import build_eta_rows

TEST_FROM = pd.Timestamp('2026-12-05', tz='UTC')                              # flights landing before this train the baselines; from it on, they test them
BAND_KM = 5                                                                   # width of a distance band in the lookup
HORIZONS = [(0, 2), (2, 5), (5, 10), (10, 15), (15, 20), (20, 30), (30, 60)]  # minutes-to-go buckets for the report
APPROACH_MIN_KM = 4             # use to filter out rows that are too close to be a real approach
APPROACH_MAX_KM = 15            # use to filter out rows that are too far from the airport to be a real approach

def add_band(rows):
    rows['band'] = (rows['dist_km'] // BAND_KM * BAND_KM).astype(int)
    return rows


# which side of Heathrow the plane is on: N, E, S or W
def add_side(rows):
    km_east = (rows['longitude'] - EGLL_LON) * KM_PER_DEG_LON
    km_north = (rows['latitude'] - EGLL_LAT) * KM_PER_DEG_LAT
    bearing = np.degrees(np.arctan2(km_east, km_north)) % 360   # 0 = due north, 90 = due east

    rows['side'] = 'N'
    rows.loc[(bearing >= 45) & (bearing < 135), 'side'] = 'E'
    rows.loc[(bearing >= 135) & (bearing < 225), 'side'] = 'S'
    rows.loc[(bearing >= 225) & (bearing < 315), 'side'] = 'W'
    return rows


def label_landing_direction(df, arrivals):
    rows = df.merge(arrivals[['flight_id', 'touchdown_time']], on = 'flight_id')
    approach = rows[
        (rows['on_ground'] == False) &
        (rows['time'] < rows['touchdown_time']) &
        (rows['dist_km'] >= APPROACH_MIN_KM) &
        (rows['dist_km'] <= APPROACH_MAX_KM)
    ]
    approach = approach.sort_values('time')
    last = approach.groupby('flight_id').tail(1).copy()  

    east_of_lhr = last['longitude'] > EGLL_LON
    heading_west = (last['heading'] >= 225) & (last['heading'] <= 315)
    heading_east = (last['heading'] >= 45) & (last['heading'] <= 135)

    last['direction'] = None
    last.loc[east_of_lhr & heading_west, 'direction'] = "W"
    last.loc[~east_of_lhr & heading_east, 'direction'] = "E"

    landings = last[last['direction'].notna()]
    return landings[['touchdown_time', 'direction']]

# runway in use = the direction fo the last landing before this row
def add_runway_in_use(rows, landings):
    landings = landings.rename(columns={'touchdown_time': 'time', 'direction': 'runway'})
    landings = landings.sort_values('time')
    rows = rows.sort_values('time')
    rows = pd.merge_asof(rows, landings, on='time', direction = 'backward')
    return rows

# the lookup key: runway in use + side + band, e.g "W E 30"
def add_cell(rows):
    rows['cell'] = rows['runway'] + ' ' + rows['side'] + ' ' + rows['band'].astype(str)
    return rows

 
def split_by_time(rows):
    is_test = rows['touchdown_time'] >= TEST_FROM
    return rows[~is_test], rows[is_test]  # train, test

# baseline 1, naive: distance / speed
def predict_naive(rows):
    return rows['dist_km'] * 1000 / rows['speed_ms']

# baseline 2, stretch: distance / speed * stretch_factor
def fit_stretch(train):
    return (train['to_go_s'] / predict_naive(train)).median()

# baseline 3, lookup: median to-go for each distance band
def fit_band_lookup(train):
    return train.groupby('band')['to_go_s'].median()

# baseline 4, lookup: median to-go for each cell
def fit_cell_lookup(train):
    return train.groupby('cell')['to_go_s'].median()

# one line of the report: how wrong one baseline is, in minutes
def score(name, prediction, test):
    error = (prediction - test['to_go_s']) / 60   # minutes; negative = it said "sooner" than the truth
    size = error.abs()                           # how far off, ignoring early or late

    line = {'baseline': name}
    line['MAE'] = size.mean()                    # average miss, all rows
    line['bias'] = error.mean()                  # average signed miss

    minutes_to_go = test['to_go_s'] / 60
    for low, high in HORIZONS:
        in_bucket = (minutes_to_go > low) & (minutes_to_go <= high)
        line[f'{low}-{high}'] = size[in_bucket].mean()
    return line


if __name__ == "__main__":
    pd.set_option('display.width', 200)
    pd.set_option('display.max_columns', 20)

    df = load_position()
    df = add_flight_ids(df)
    df = add_distance(df)
    arrivals = build_arrivals(df)
    landings = label_landing_direction(df, arrivals)
    print("landings:", len(arrivals), "| with a direction:", len(landings))

    rows = build_eta_rows(df, arrivals)
    rows = add_band(rows)
    rows = add_side(rows)
    rows = add_runway_in_use(rows, landings)
    rows = add_cell(rows)

    train, test = split_by_time(rows)
    print("train:", len(train), "rows,", train['flight_id'].nunique(), "flights")
    print("test: ", len(test), "rows,", test['flight_id'].nunique(), "flights")

    # learn from the training days
    stretch = fit_stretch(train)
    band_lookup = fit_band_lookup(train)
    cell_lookup = fit_cell_lookup(train)
    print("cells:", len(cell_lookup))


    # predict every test row, four ways (seconds to go)
    naive = predict_naive(test)
    stretched = naive * stretch
    by_band = test['band'].map(band_lookup)
    by_cell = test['cell'].map(cell_lookup)
    print('test rows with no cell in training:', by_cell.isna().sum())
    by_cell = by_cell.fillna(by_band)


    # score each prediction against the truth
    report = []
    report.append(score('distance / speed', naive, test))
    report.append(score(f'x {stretch:.2f}', stretched, test))
    report.append(score('median by 5 km band', by_band, test))
    report.append(score('runway + side + 5 km band', by_cell, test))
    report = pd.DataFrame(report).set_index('baseline')
    print(report.round(2))

    print("\nrunway W, 30-35 km out, minutes to go by side:")                     
    print((cell_lookup[['W N 30', 'W E 30', 'W S 30', 'W W 30']] / 60).round(1))  