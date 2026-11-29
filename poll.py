import os
from dotenv import load_dotenv
import requests
import json
import time
from datetime import datetime, timezone
from pathlib import Path

load_dotenv() # Load environment variables from .env file

POLL_SECONDS = 25 # Polling interval in seconds

DATA_DIR = Path("data/raw")

TOKEN_URL = "https://auth.opensky-network.org/auth/realms/opensky-network/protocol/openid-connect/token"
URL = "https://opensky-network.org/api/states/all"
HEATHROW_BOX = {"lamin": 51.2,
                "lomin": -0.95,
                "lamax": 51.8,
                "lomax": 0.35}


# retrieves an access token from the OpenSky API using client credentials
def get_access_token():
    response = requests.post(TOKEN_URL, data={
        "grant_type": "client_credentials",
        "client_id": os.environ["OPENSKY_CLIENT_ID"],
        "client_secret": os.environ["OPENSKY_CLIENT_SECRET"],
    }, timeout=10)
    response.raise_for_status()
    body = response.json()
    return body["access_token"], body.get("expires_in", 1800)  # default to 30 minutes if not provided


# fetches aircraft states from the OpenSky API for the specified bounding box
def fetch_aircraft_states(token=None):
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = requests.get(URL, params=HEATHROW_BOX, headers=headers, timeout=10)
    response.raise_for_status()
    print("Credits left:", response.headers.get("X-Rate-Limit-Remaining", "Unknown"))
    # print(response.headers)
    return response.json()


# prints the aircraft states in a formatted manner
def print_aircraft_states(states):
    for state in states:
        callsign = state[1].strip() if state[1] else "-"
        alt_m = state[7]
        speed_ms = state[9]
        squawk = state[14] or "-"
        alt = f"{alt_m * 3.281:>7,.0f}" if alt_m is not None else f"{'-':>7}" 
        speed = f"{speed_ms * 1.944:>4,.0f}" if speed_ms is not None else f"{'-':>4}"

        print(f"{callsign:<8} | {alt} ft | {speed} kt | squawk: {squawk}")

def save_snapshot(snapshot):
    DATA_DIR.mkdir(parents=True, exist_ok=True) # Create the directory if it doesn't exist
    day = datetime.now(timezone.utc).strftime("%Y-%m-%d")
    with open(DATA_DIR / f"{day}.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(snapshot) + "\n")


# main execution block for continuous polling
if __name__ == "__main__":
    token, expires_at = None, 0
    try:
        while True:
            try:
                if time.time() > expires_at - 60:        # renew a minute before it expires
                    token, expires_in = get_access_token()
                    expires_at = time.time() + expires_in

                snapshot = fetch_aircraft_states(token)
                save_snapshot(snapshot)
                print(f"{len(snapshot['states'] or [])} aircraft saved")

            except requests.RequestException as e:
                print("Request failed, will retry:", e)
                expires_at = 0                           # get a fresh token next time, in case it was a 401

            time.sleep(POLL_SECONDS)
    except KeyboardInterrupt:
        print("Stopped.")            
