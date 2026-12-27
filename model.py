import pandas as pd
import lightgbm as lgb

from features import FEATURE_TABLE
from baselines import add_cell, split_by_time, fit_band_lookup, fit_cell_lookup, score

# GPS height, not baro_alt_m: that one is measured by air pressure, so it shifts with the weather
FEATURES = ['dist_km', 'km_east', 'km_north', 'heading', 'off_heading',
            'geo_alt_m', 'vertical_rate_ms', 'speed_ms', 'landing_west',
            'stack_count']
PARAMS = {'objective': 'l1', 'learning_rate': 0.05, 'num_leaves': 31, 'verbose': -1}
ROUNDS = 500
ETA_MODEL_FILE = 'data/eta_model.txt'   # the trained model, for the live server

# LightGBM needs numbers, not letters: landing W = 1, landing E = 0
def add_landing_west(rows):
    rows['landing_west'] = (rows['runway'] == "W").astype(int)
    return rows

# the model: 500 small trees, each fixing what the earlier ones got wrong
def fit_model(train, features):
    data = lgb.Dataset(train[features], label=train['to_go_s'])
    model = lgb.train(PARAMS, data, num_boost_round=ROUNDS)
    return model


if __name__ == "__main__":
    pd.set_option('display.width', 200)
    pd.set_option('display.max_columns', 20)
    pd.set_option('display.precision', 2)

    rows = pd.read_pickle(FEATURE_TABLE)
    print("feature table up to:", rows['time'].max())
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
    model = fit_model(train, FEATURES)
    by_model = model.predict(test[FEATURES])

    # save it for the live server, then check the saved copy gives the same answers
    model.save_model(ETA_MODEL_FILE)
    loaded = lgb.Booster(model_file=ETA_MODEL_FILE)
    same = (loaded.predict(test[FEATURES]) == by_model).all()
    print("saved to", ETA_MODEL_FILE, "| saved copy gives the same answers:", same)

    report = []
    report.append(score('runway + side + 5 km band', by_cell, test))
    report.append(score('LightGBM', by_model, test))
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
    one = test[(test['callsign'] == 'MSR783') & (test['touchdown_time'].dt.day == 22)]
    print()
    print(one[['time', 'dist_km', 'off_heading', 'true_min', 'lookup_min', 'model_min']].iloc[::6])