import os
import subprocess
import time
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()  # the phone's address lives in .env, which is never committed

PHONE = os.environ["PHONE_HOST"]
PORT = os.environ["PHONE_PORT"]
REMOTE_DIR = '~/airspace/data/raw'
LOCAL_DIR = Path('data/phone')
SYNC_SECONDS = 30


# runs a command on the phone via ssh and returns the stdout
def run_on_phone(command):
    result = subprocess.run(
        ['ssh', '-p', PORT, '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', PHONE, command],
        capture_output=True, timeout=120, check=True,
    )
    return result.stdout 

# returns a dict mapping file names to sizes on the phone
def phone_file_sizes():
    out = run_on_phone(f'cd {REMOTE_DIR} && stat -c "%n %s" *.jsonl').decode()
    sizes = {}
    for line in out.splitlines():
        name, size = line.split()
        sizes[name] = int(size)
    return sizes


# syncs a single file from the phone to the local directory, appending new lines if the file has grown
def sync_file(name, phone_size):
    local = LOCAL_DIR / name
    have = local.stat().st_size if local.exists() else 0
    if phone_size <= have:
        return 0
    new = run_on_phone(f"tail -c +{have + 1} {REMOTE_DIR}/{name}")
    complete = new[: new.rfind(b"\n") + 1]
    with open(local, "ab") as f:
        f.write(complete)
    return complete.count(b"\n")

if __name__ == "__main__":
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    try:
        while True:
            try:
                for name, size in sorted(phone_file_sizes().items()):
                    added = sync_file(name, size)
                    if added:
                        print(f"{name}: +{added} lines")
            except (subprocess.SubprocessError, OSError) as e:
                print(f"Sync failed, will retry:", e)
            time.sleep(SYNC_SECONDS)
    except KeyboardInterrupt:
        print("Stopping sync...")