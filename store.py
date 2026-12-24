import json
import os
import duckdb

from load import DATA_DIR, snapshot_rows, clean_positions

STORE_DIR = DATA_DIR/"store"

# a day needs converting if it has no parquet yet or its JSONL changed since
def needs_convert(source, target):
    if not target.exists():
        return True
    return source.stat().st_mtime_ns != target.stat().st_mtime_ns

# one day of JSONL is one parquet file
def convert_day(source, target):
    changed_at = source.stat().st_mtime_ns      # noted before reading incase sync.py adds line
    rows = []
    with open(source) as f:
        for line in f:
            try:
                snap = json.loads(line)
            except json.JSONDecodeError:
                continue
            rows += snapshot_rows(snap)
    day = clean_positions(rows)

    half_done = target.with_suffix(f".{os.getpid()}.tmp")    # own temp file, so two scripts never share one
    day.to_parquet(half_done, index=False, compression="zstd")
    os.utime(half_done, ns=(changed_at, changed_at))    # same time stamp as the JSONL
    try:
        os.replace(half_done, target)                   # swap it in, all or nothing
    except PermissionError:                             # another script has the Parquet open right now
        half_done.unlink()
        print("in use, will convert next time:", target.name)
        return False
    return True


# convert only the days that are new or changed
def update_store():
    STORE_DIR.mkdir(exist_ok=True)
    converted = 0
    for source in sorted(DATA_DIR.glob("*/*.jsonl")):
        target = STORE_DIR / f"{source.parent.name}_{source.stem}.parquet"
        if needs_convert(source, target):
            swapped_in = convert_day(source, target)
            if swapped_in:
                print("converted", target.name)
                converted += 1
    return converted

# every clean position, read from the store
def load_position():
    update_store()
    files = f"{STORE_DIR.as_posix()}/*.parquet"

    con = duckdb.connect()
    con.sql("SET TimeZone = 'UTC'")
    positions = con.sql(f"""
        select distinct on (icao24, time_position) *
        from read_parquet('{files}')
        order by icao24, time_position, snap_time""")
    return positions.df()


if __name__ == "__main__":
    print("files converted:", update_store())