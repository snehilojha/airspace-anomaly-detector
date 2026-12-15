import pandas as pd
import numpy as np
import lightgbm as lgb

from load import load_position
from flights import add_flight_ids
from arrivals import build_arrivals, add_distance
from features import build_features
from baselines import add_cell, split_by_time, fit_band_lookup, fit_cell_lookup, score

FEATURES = ['dist_km', 'km_east', 'km_north', 'heading', 'off_heading',
            'baro_alt_m', 'vertical_rate_ms', 'speed_ms', 'landing_west']
PARAMS = {'objective': 'l1', 'learning_rate': 0.05, 'num_leaves': 31, 'verbose': -1}
ROUNDS = 500

def add_landing_west(rows):
    rows['landing_west'] = (rows['runway'] == "W").astype(int)
    return rows

def fit_model(train):
    data = lgb.Dataset(train[FEATURES], label=train['to_go_s'])
    model = lgb.train(PARAMS, data, num_boost_round=ROUNDS)
    return model


if __name__ == "__main__":
    pd.set_option('display.width', 200)
    pd.set_option('display.max_columns', 20)
    pd.set_option('display.precision', 2)

    df = load_position()
    df = add_flight_ids(df)
    df = add_distance(df)
    arrivals = build_arrivals(df)
    rows = build_features(df, arrivals)
    rows = add_cell(rows)
    rows = add_landing_west(rows)

    train, test = split_by_time(rows)
    print("train:", len(train), "rows | test:", len(test), "rows")

    # the bar: the lookup from Step 2b
    band_lookup = fit_band_lookup(train)
    cell_lookup = fit_cell_lookup(train)
    by_band = test['band'].map(band_lookup)
    by_cell = test['cell'].map(cell_lookup)
    by_cell = by_cell.fillna(by_band)

    # the model
    model = fit_model(train)
    by_model = model.predict(test[FEATURES])

    report = []
    report.append(score('runway + side + 5 km band', by_cell, test))
    report.append(score('LightGBM, 3a features', by_model, test))
    report = pd.DataFrame(report).set_index('baseline')
    print(report.round(2))

    # which columns the model leaned on, in % of all the error it removed
    gain = model.feature_importance(importance_type='gain')
    importance = pd.Series(gain, index=FEATURES)
    importance = importance / importance.sum() * 100
    print("\nimportance (%):")
    print(importance.sort_values(ascending=False))

    # one flight: truth vs lookup vs model, in minutes
    test['true_min'] = test['to_go_s'] / 60
    test['lookup_min'] = by_cell / 60
    test['model_min'] = by_model / 60
    one = test[(test['callsign'] == 'MSR783') & (test['touchdown_time'].dt.day == 5)]
    print()
    print(one[['time', 'dist_km', 'off_heading', 'true_min', 'lookup_min', 'model_min']].iloc[::6])