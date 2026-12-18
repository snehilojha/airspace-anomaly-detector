import json
from pathlib import Path
import pandas as pd

from load import snapshot_rows, clean_positions
from flights import add_flight_ids
from arrivals import add_distance, build_arrivals
from baselines import TEST_FROM
from live_eta import predict_live, newest_rows

PHONE_DIR = Path('data/phone')
REPLAY_FILE = 'data/replay.pkl'    # every check, saved so the scoring can be re-run without replaying
HOUR = pd.Timedelta(hours=1)
STEP = pd.Timedelta(minutes=5)     # ask the models every 5 minutes through the day
FULL_SNAPSHOTS = 270               # the phone saves ~138 snapshots an hour; fewer than 270 in the 2 hours around a moment means it was asleep

# every snapshot in one day file, in order
def read_day(path):
    snaps = []
    with open(path) as f:
        for line in f:
            try:
                snaps.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return snaps

# the snapshots after start, up to and including end
def snaps_between(snaps, start, end):
    start_s = start.timestamp()
    end_s = end.timestamp()
    picked = []
    for snap in snaps:
        if start_s < snap['time'] <= end_s:
            picked.append(snap)
    return picked

# snapshots -> a table of positions, the same steps the server takes
def positions(snaps):
    rows = []
    for snap in snaps:
        rows += snapshot_rows(snap)
    df = clean_positions(rows)
    df = add_flight_ids(df)
    df = add_distance(df)
    return df

# one moment: what the list said, next to what really happened in the hour after
def check_moment(df, landings, moment):
    going = predict_live(df)
    soon = (landings['touchdown_time'] >= moment) & (landings['touchdown_time'] <= moment + HOUR)
    coming = landings.loc[soon, ['icao24', 'callsign', 'touchdown_time']]
    if going.empty:
        checked = coming     # nothing on the list, so every landing coming was missed
    else:
        # time, place and runway too, so the score can ask the lookup the same question later
        said = going[['icao24', 'callsign', 'time', 'longitude', 'latitude', 'dist_km', 'runway',
                      'stack_count', 'prob', 'lands_at']]
        checked = coming.merge(said, on='icao24', how='outer', suffixes=('', '_said'))
        checked['callsign'] = checked['callsign'].fillna(checked['callsign_said'])
        checked = checked.drop(columns='callsign_said')
    checked['flying'] = checked['icao24'].isin(newest_rows(df)['icao24'])
    checked['moment'] = moment
    return checked

# a whole day, one moment every 5 minutes, skipping the times the phone was asleep
def replay_day(path):
    snaps = read_day(path)
    landings = build_arrivals(positions(snaps))     # the answers: every real touchdown that day
    day = pd.Timestamp(path.stem, tz='UTC')
    checks = []
    moment = day + HOUR                             # each moment needs an hour before and an hour after in the same file
    while moment <= day + 23 * HOUR:
        around = snaps_between(snaps, moment - HOUR, moment + HOUR)
        if len(around) >= FULL_SNAPSHOTS:
            df = positions(snaps_between(snaps, moment - HOUR, moment))
            checks.append(check_moment(df, landings, moment))
        moment += STEP
    return checks


if __name__ == "__main__":
    all_checks = []
    for path in sorted(PHONE_DIR.glob('*.jsonl')):
        day = pd.Timestamp(path.stem, tz='UTC')
        if day < TEST_FROM:
            continue        # the models learned from these days
        checks = replay_day(path)
        print(path.stem, '| moments checked:', len(checks), 'of 265')
        all_checks += checks

    replay = pd.concat(all_checks, ignore_index=True)
    replay.to_pickle(REPLAY_FILE)
    print('saved', len(replay), 'rows to', REPLAY_FILE)

    # each row is one of three kinds
    on_list = replay['lands_at'].notna()
    landed = replay['touchdown_time'].notna()
    print('on the list and landed:   ', (on_list & landed).sum())
    print('landed, not on the list:  ', (landed & ~on_list).sum())
    print('on the list, never landed:', (on_list & ~landed).sum())
