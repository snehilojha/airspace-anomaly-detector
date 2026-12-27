import pandas as pd
import lightgbm as lgb

from store import load_position
from flights import add_flight_ids
from arrivals import build_arrivals, add_distance, MIN_APPROACH_SPEED
from features import add_position, add_pointing
from baselines import TEST_FROM

BOUND_FEATURES = ['dist_km', 'km_east', 'km_north', 'heading', 'off_heading',
                  'geo_alt_m', 'vertical_rate_ms', 'speed_ms']   # GPS height, as in model.py
BOUND_PARAMS = {'objective': 'binary', 'learning_rate': 0.05, 'num_leaves': 31, 'verbose': -1}
BOUND_ROUNDS = 500   # same as the ETA model
WITHIN_MIN = 60      # "going to Heathrow" = lands there within the next 60 minutes
YES_FROM = 0.5       # the model gives a probability; from 0.5 up we call it a yes
BOUND_MODEL_FILE = 'data/lhr_bound_model.txt'   # the trained model, for the live server

# every flying row of every plane, with the answer: does it land at Heathrow within the next hour?
def build_bound_rows(df, arrivals):
    rows = df[(df['on_ground'] == False) & (df['speed_ms'] > MIN_APPROACH_SPEED)]
    rows = rows.merge(arrivals[['flight_id', 'touchdown_time']], on='flight_id', how='left')
    to_go_min = (rows['touchdown_time'] - rows['time']).dt.total_seconds() / 60
    rows['lhr_bound'] = ((to_go_min > 0) & (to_go_min <= WITHIN_MIN)).astype(int)
    rows = add_position(rows)
    rows = add_pointing(rows)
    return rows

# the yes/no model: same kind of trees as the ETA model, but it outputs a probability
def fit_bound_model(train):
    data = lgb.Dataset(train[BOUND_FEATURES], label=train['lhr_bound'])
    model = lgb.train(BOUND_PARAMS, data, num_boost_round=BOUND_ROUNDS)
    return model


if __name__ == "__main__":
    pd.set_option('display.width', 200)
    pd.set_option('display.max_columns', 20)
    pd.set_option('display.precision', 3)

    df = load_position()
    df = add_flight_ids(df)
    df = add_distance(df)
    arrivals = build_arrivals(df)
    rows = build_bound_rows(df, arrivals)
    print("flying rows:", len(rows), "| going to Heathrow:", rows['lhr_bound'].sum())

    train = rows[rows['time'] < TEST_FROM]
    test = rows[rows['time'] >= TEST_FROM]
    print("train:", len(train), "rows | test:", len(test), "rows")

    model = fit_bound_model(train)
    test['prob'] = model.predict(test[BOUND_FEATURES])
    test['say_yes'] = test['prob'] >= YES_FROM

    # save it for the live server, then check the saved copy gives the same answers
    model.save_model(BOUND_MODEL_FILE)
    loaded = lgb.Booster(model_file=BOUND_MODEL_FILE)
    same = (loaded.predict(test[BOUND_FEATURES]) == test['prob']).all()
    print("saved to", BOUND_MODEL_FILE, "| saved copy gives the same answers:", same)

    # four boxes: what the model said vs what really happened
    print()
    print(pd.crosstab(test['lhr_bound'], test['say_yes'], rownames=['really landed'], colnames=['model said yes']))

    said_yes = test[test['say_yes']]
    really_landed = test[test['lhr_bound'] == 1]
    right_yes = said_yes[said_yes['lhr_bound'] == 1]
    print("\nprecision (of our yeses, how many landed):", round(len(right_yes) / len(said_yes) * 100, 1), "%")
    print("recall (of the landers, how many got a yes):", round(len(right_yes) / len(really_landed) * 100, 1), "%")

    # the same two numbers, day by day
    test['day'] = test['time'].dt.strftime('%d %b')
    by_day = []
    for day, one_day in test.groupby('day'):
        yes = one_day[one_day['say_yes']]
        landed = one_day[one_day['lhr_bound'] == 1]
        right = yes[yes['lhr_bound'] == 1]
        by_day.append({'day': day,
                       'landings': landed['flight_id'].nunique(),
                       'precision': round(len(right) / len(yes) * 100, 1),
                       'recall': round(len(right) / len(landed) * 100, 1)})
    print()
    print(pd.DataFrame(by_day).to_string(index=False))

    # per flight: how long before touchdown do we first say yes?
    first_seen = really_landed.groupby('flight_id')['time'].min()
    first_yes = right_yes.groupby('flight_id')['time'].min()
    touchdown = really_landed.groupby('flight_id')['touchdown_time'].first()
    seen_min = (touchdown - first_seen).dt.total_seconds() / 60
    yes_min = (touchdown - first_yes).dt.total_seconds() / 60
    print("\nHeathrow arrivals in test:", len(touchdown), "| ever got a yes:", first_yes.count())
    print("minutes before touchdown, median: first seen", round(seen_min.median(), 1),
          "| first yes", round(yes_min.median(), 1))

    # two flights on 22 Dec: one to Heathrow, one to Gatwick
    for callsign in ['MSR783', 'EZY92NW']:
        one = test[(test['callsign'] == callsign) & (test['time'].dt.day == 22)]
        one['chance_pct'] = (one['prob'] * 100).round(1)
        print("\n" + callsign)
        print(one[['time', 'dist_km', 'geo_alt_m', 'off_heading', 'chance_pct', 'lhr_bound']].iloc[::6])
