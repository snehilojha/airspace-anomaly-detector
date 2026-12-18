import pandas as pd

from features import FEATURE_TABLE
from baselines import HORIZONS, add_band, add_side, add_cell, split_by_time, fit_band_lookup, fit_cell_lookup
from replay import REPLAY_FILE

QUEUES = [('0-4', 0, 4), ('5-9', 5, 9), ('10-14', 10, 14), ('15+', 15, 99)]   # planes in the four stacks

# minutes still to go and minutes off, on every row (blank where one side is missing)
def add_minutes(replay):
    replay['to_go_min'] = (replay['touchdown_time'] - replay['moment']).dt.total_seconds() / 60
    replay['miss_min'] = (replay['lands_at'] - replay['touchdown_time']).dt.total_seconds() / 60   # negative = said too early
    return replay

# the Step 2b lookup, learned from the same training days as the model, the same way model.py does
def fit_lookups():
    rows = pd.read_pickle(FEATURE_TABLE)
    rows = add_cell(rows)
    train, _ = split_by_time(rows)        # the test half isn't needed: the replay is the test now
    band_lookup = fit_band_lookup(train)
    cell_lookup = fit_cell_lookup(train)
    return band_lookup, cell_lookup

# what the lookup would have said for the same plane at the same moment, and how far off that was
def add_lookup_miss(came_true, band_lookup, cell_lookup):
    came_true = add_band(came_true)
    came_true = add_side(came_true)
    came_true = add_cell(came_true)
    by_band = came_true['band'].map(band_lookup)
    by_cell = came_true['cell'].map(cell_lookup)
    seconds = by_cell.fillna(by_band)      # no runway known yet means no cell: fall back to the band alone
    came_true['lookup_at'] = came_true['time'] + pd.to_timedelta(seconds, unit='s')
    came_true['lookup_miss'] = (came_true['lookup_at'] - came_true['touchdown_time']).dt.total_seconds() / 60
    return came_true

# the same numbers for any group of ETAs that came true: lookup next to model
def miss_summary(header, name, rows):
    model_closer = rows['miss_min'].abs() < rows['lookup_miss'].abs()
    return {header: name,
            'ETAs': len(rows),
            'lookup miss': round(rows['lookup_miss'].abs().mean(), 2),
            'model miss': round(rows['miss_min'].abs().mean(), 2),
            'lookup bias': round(rows['lookup_miss'].mean(), 2),
            'model bias': round(rows['miss_min'].mean(), 2),
            'model closer %': round(model_closer.mean() * 100, 1)}

# for planes about to land: could we see them, and were they on the list?
def coverage_by_minutes_to_go(replay):
    landed = replay[replay['touchdown_time'].notna()]
    lines = []
    for low, high in HORIZONS:
        band = landed[(landed['to_go_min'] > low) & (landed['to_go_min'] <= high)]
        seen = band[band['flying']]
        listed = seen[seen['lands_at'].notna()]
        lines.append({'minutes to go': f'{low}-{high}',
                      'checks': len(band),
                      'in box %': round(len(seen) / len(band) * 100, 1),
                      'on list %': round(len(listed) / len(seen) * 100, 1)})
    return pd.DataFrame(lines)

# for the ETAs that came true: how far off, by minutes still to go
def by_minutes_to_go(came_true):
    lines = []
    for low, high in HORIZONS:
        band = came_true[(came_true['to_go_min'] > low) & (came_true['to_go_min'] <= high)]
        lines.append(miss_summary('minutes to go', f'{low}-{high}', band))
    return pd.DataFrame(lines)

# quiet vs busy: does the ETA lean early or late when the stacks fill up?
def by_queue(came_true):
    lines = []
    for name, low, high in QUEUES:
        band = came_true[(came_true['stack_count'] >= low) & (came_true['stack_count'] <= high)]
        lines.append(miss_summary('planes holding', name, band))
    return pd.DataFrame(lines)

# one line per day
def by_day(came_true):
    came_true['day'] = came_true['moment'].dt.strftime('%d %b')
    lines = []
    for day, one_day in came_true.groupby('day'):
        lines.append(miss_summary('day', day, one_day))
    return pd.DataFrame(lines)


if __name__ == "__main__":
    replay = pd.read_pickle(REPLAY_FILE)
    replay = add_minutes(replay)

    on_list = replay['lands_at'].notna()
    landed = replay['touchdown_time'].notna()
    came_true = replay[on_list & landed]
    never = replay[on_list & ~landed]

    print('ETAs given:', on_list.sum(), '| plane landed:', len(came_true), '| never landed:', len(never),
          '|', round(len(came_true) / on_list.sum() * 100, 1), '% came true')
    print('mean miss:', round(came_true['miss_min'].abs().mean(), 2), 'min',
          '| median:', round(came_true['miss_min'].abs().median(), 2),
          '| bias:', round(came_true['miss_min'].mean(), 2))

    band_lookup, cell_lookup = fit_lookups()
    came_true = add_lookup_miss(came_true, band_lookup, cell_lookup)
    model_closer = came_true['miss_min'].abs() < came_true['lookup_miss'].abs()
    print('lookup on the same ETAs:', round(came_true['lookup_miss'].abs().mean(), 2), 'min',
          '| bias:', round(came_true['lookup_miss'].mean(), 2),
          '| model closer on', round(model_closer.mean() * 100, 1), '% of them')

    print('\ncould we see them, by minutes to go')
    print(coverage_by_minutes_to_go(replay).to_string(index=False))

    print('\nhow far off, by minutes to go')
    print(by_minutes_to_go(came_true).to_string(index=False))

    print('\nby queue length')
    print(by_queue(came_true).to_string(index=False))

    print('\nby day')
    print(by_day(came_true).to_string(index=False))

    print('\ngot an ETA but never landed, most often')
    print(never['callsign'].value_counts().head(8).to_string())
