import pandas as pd

from load import load_position
from flights import add_flight_ids
from arrivals import build_arrivals, add_distance
from eta import build_eta_rows

TEST_FROM = pd.Timestamp('2026-12-05', tz='UTC')                              # flights landing before this train the baselines; from it on, they test them
BAND_KM = 5                                                                   # width of a distance band in the lookup
HORIZONS = [(0, 2), (2, 5), (5, 10), (10, 15), (15, 20), (20, 30), (30, 60)]  # minutes-to-go buckets for the report

def add_band(rows):
    rows['band'] = (rows['dist_km'] // BAND_KM * BAND_KM).astype(int)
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
    rows = build_eta_rows(df, arrivals)
    rows = add_band(rows)

    train, test = split_by_time(rows)
    print("train:", len(train), "rows,", train['flight_id'].nunique(), "flights")
    print("test: ", len(test), "rows,", test['flight_id'].nunique(), "flights")

    # learn from the training days
    stretch = fit_stretch(train)
    band_lookup = fit_band_lookup(train)

    # predict every test row, three ways (seconds to go)
    naive = predict_naive(test)
    stretched = naive * stretch
    by_band = test['band'].map(band_lookup)

    # score each prediction against the truth
    report = []
    report.append(score('distance / speed', naive, test))
    report.append(score(f'x {stretch:.2f}', stretched, test))
    report.append(score('median by 5 km band', by_band, test))

    report = pd.DataFrame(report).set_index('baseline')
    print(report.round(2))