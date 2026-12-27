# Airspace Anomaly Detector

A live map of every aircraft around London Heathrow that flags **holding**, **go-arounds** and **emergency squawks**, and **predicts when each Heathrow arrival will touch down**. It's built on positions recorded around the clock since 29 Nov 2026.

![Live map of the London area: aircraft coloured by altitude with trails, nine of them ringed in blue while circling in Heathrow's holding stacks, and an alerts list on the right](assets/live-map.jpg)

*Real data from 4 Dec 2026, 11:03 UTC: nine aircraft holding in Heathrow's four stacks (blue rings). The list on the right shows the last hour of alerts, including AAL20's go-around.*

## What it does

- **Records** every aircraft in a ~165 × 135 km box around Heathrow every ~26 s from the [OpenSky Network](https://opensky-network.org) API, 24/7, on an old Android phone.
- **Rebuilds flights** from the raw positions and **detects landings** at Heathrow.
- **Flags unusual behaviour** with rules that can be explained and checked:

  | alert | rule |
  |---|---|
  | Emergency squawk | 7500 (hijack), 7600 (radio failure) or 7700 (general emergency), seen in at least 2 reports |
  | Holding | at least 300° of net turning within 15 km of a stack fix (BNN, LAM, BIG, OCK), above 6,000 ft |
  | Go-around | on final (within 8 km, below 500 m, descending, lined up with a runway), then climbs 300 m above its lowest point before landing |

- **Predicts time to touchdown** with two LightGBM models: a yes/no model picks the aircraft that will land at Heathrow within the hour, and a second predicts the minutes until each one touches down.
- **Shows it all live:** a Leaflet map with altitude-coloured trails, smooth movement between updates (dead reckoning), a ring on each flagged aircraft, the landing time in each Heathrow arrival's tooltip ("lands 07:54 (in 12 min)"), and a list of the last hour's alerts.

## Results so far

Recorded from 29 Nov to 4 Dec 2026:

| what | count |
|---|---|
| Positions | 691,497 from 4,863 aircraft |
| Flights rebuilt | 22,137 |
| Heathrow landings detected | 2,923 (40–42 an hour at peak) |
| Alerts | 805: 788 holds, 16 go-arounds, 1 emergency |

## How do I know the rules are right?

There are no labels, so each rule is checked against something it knows nothing about:

- **Go-arounds:** all 16 landed at Heathrow 12–17.6 min later, which is one circuit. 7 of them happened after the rule was written, so they're an out-of-sample test. All 16 also turned away from the other runway, which the rule never looks at.
- **Holding:** every hold at LAM turns left and every hold at the other three stacks turns right, matching the published procedures, and the rule doesn't know turn direction. 778 of 788 holds ended with a Heathrow landing. Most of the other 10 circled in the same airspace and then landed at Farnborough, Northolt or Luton.
- **Landings:** 40–42 an hour through the morning, about one every 90 s, which is what one arrivals runway handles. Almost none land overnight, during the night restrictions.
- **Emergency:** found a real 7700, CFE62N, which diverted to Stansted on 30 Nov.
- **Live map vs batch:** replaying 4 Dec minute by minute, all 253 alerts from the full-history run also appeared on the live map.

## Time to touchdown

The models learn from landings between 29 Nov and 19 Dec 2026 (7,970 flights) and are tested on 20–27 Dec (2,732 flights), which they never saw. The split is by time, not by random rows, because positions of one flight 26 s apart are near-copies of each other. The answer for every position is when that flight really touched down.

| prediction | mean error (min) | 5–10 min out | 20–30 min out |
|---|---|---|---|
| distance ÷ speed | 6.49 | 2.68 | 16.47 |
| median for the runway in use + side of the airport + 5 km distance band | 2.35 | 1.37 | 6.33 |
| **LightGBM** | **1.30** | **0.54** | **3.61** |

- **The bar to beat is the lookup, not distance ÷ speed.** When Heathrow lands to the west, an aircraft 25–35 km out to the east is already lined up and takes a median 7.8 min; one the same distance to the west has to fly past the airport and come back, and takes 17.7. Distance ÷ speed says 3–5 min for both. The lookup knows the side and the runway, and the model still nearly halves its error.
- **The inputs:** distance and position, heading and how far the nose points away from Heathrow, GPS altitude, climb rate, speed, the runway in use, and how many aircraft are holding. Everything is known at that moment: the runway in use comes from the direction of the last landing (right for 99.9% of rows), not from the future.
- **The biggest single gain is the queue:** the number of aircraft in the four holding stacks at that moment takes the error from 1.47 to 1.30 min. Features about the aircraft's own holding added nothing, because its position and altitude already show it.
- **Altitude comes from GPS, not air pressure.** Barometric altitude moves with the weather: it read about 250 m below GPS on 6 Dec and 250 m above it on 19 Dec. The first model learned from 6 days without weather like the 19th, and that day it was 1.5 min off for aircraft less than 5 min from landing, against a usual 0.14. Trained up to 14 Dec and tested on 15–19 Dec, switching to GPS altitude takes the error from 1.56 to 1.29 min.

### How do I know the live ETAs are right?

The offline test only scores aircraft that really landed. Live, the yes/no model picks the aircraft, so one can get an ETA and land somewhere else, or land without one. So `replay.py` runs the live code over 20–27 Dec: every 5 minutes it gets only the hour before, and its list is compared with the real touchdowns in the hour after. Moments when the phone wasn't recording are skipped (804 moments used).

| | |
|---|---|
| ETAs shown | 4,574 |
| for aircraft that then landed at Heathrow | 97.0% |
| mean error | 1.42 min (median 0.60) |
| the lookup, asked about the same aircraft at the same moments | 2.56 min; LightGBM is closer on 73% of them |
| in the last 5 minutes | 8–11 s |

- The going-to-Heathrow model alone: precision 93.0%, recall 98.7% on 20–27 Dec.
- Of the 136 wrong ETAs, 56 came down at Heathrow but the touchdown detector missed the landing, and 31 landed at another airfield, most often Luton. The rest dropped out of view.

## How it works

```
OpenSky API
   │  every ~26 s
   ▼
poll.py ─── on an Android phone (Termux), 24/7 ───► data/raw/YYYY-MM-DD.jsonl   (one JSON snapshot per line)
   │  sync.py copies only the new bytes over SSH, every 30 s
   ▼
data/phone/YYYY-MM-DD.jsonl   (laptop)
   ├──► server.py (FastAPI)
   │       /api/aircraft   positions and trails from the last ~7 min
   │       /api/alerts     the same rules, run on the last hour
   │       /api/eta        live_eta.py: both saved models, run on the last hour
   │          └──► static/index.html (Leaflet map)
   │
   ├──► load.py → flights.py → arrivals.py → rules.py   (analysis over all history)
   │
   └──► time to touchdown, from all history:
           eta.py → features.py → data/features.pkl → model.py → data/eta_model.txt
           lhr_bound.py ────────────────────────────────────► data/lhr_bound_model.txt
           replay.py → data/replay.pkl → replay_score.py   (live ETAs scored on unseen days)
```

| file | job |
|---|---|
| `poll.py` | Gets an OAuth2 token, polls OpenSky's `/states/all` for the box every 25 s, and appends each snapshot to a daily JSONL file. |
| `sync.py` | Mirrors the phone's files to the laptop by byte offset. |
| `load.py` | Parses the snapshots into one clean row per position: drops repeats and rows without a position. |
| `flights.py` | Splits each aircraft's positions into flights at gaps over 15 min. |
| `arrivals.py` | Distance to Heathrow, and touchdowns (on the ground within 3 km, with flying speed in one of the last 3 airborne reports, so one or two glitched reports can't hide a landing). |
| `rules.py` | The three rules, combined into one alerts table. |
| `eta.py` | The answer key: for each position of a flight that landed at Heathrow, the seconds until its touchdown. Only touchdowns pinned to within a minute are trusted. |
| `baselines.py` | The runway in use, the time split, the simple predictions to beat (distance ÷ speed, the lookups) and the scoring. |
| `features.py` | The model inputs for every position, saved as `data/features.pkl`. |
| `model.py` | Trains the time-to-touchdown model, scores it against the lookup, and saves it. |
| `lhr_bound.py` | Trains and saves the yes/no model: will this aircraft land at Heathrow within 60 min? |
| `live_eta.py` | Builds the same inputs from the last hour and runs both saved models. |
| `replay.py` | Replays unseen days through the live code every 5 min and lines each list up with the real landings. |
| `replay_score.py` | Scores the replay, next to the lookup asked the same questions. |
| `notebooks/eta_lab.ipynb` | Quick model experiments on the saved feature table. |
| `server.py` | Serves positions, trails, live alerts and ETAs. |
| `static/index.html` | The map. |

**Design choices**
- **Output first, in thin slices.** Plain files and pandas until the data and the rules are proven; streaming infrastructure comes when there's a real need for it.
- **Raw data is kept exactly as received** (append-only JSONL), so every step can be re-run later with better logic.
- **The live map imports the analysis code** instead of copying it, so the map and the analysis can't disagree. The live ETA builds its model inputs with the same functions as training.
- **Every model is reported against the best simple baseline**, not just the weakest one, and is tested on later days than it learned from.
- **Thresholds come from the data:** each one sits at a natural gap in a histogram, and is swept to check the results don't depend on its exact value.

## Running it

You need Python 3.11+ and a free OpenSky account with an API client.

```bash
python -m venv .venv
.venv\Scripts\activate            # Windows; on macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
```

Create a `.env` file in the project root (it's gitignored):

```
OPENSKY_CLIENT_ID=your-client-id
OPENSKY_CLIENT_SECRET=your-client-secret
PHONE_HOST=user@phone-address     # only for sync.py
PHONE_PORT=phone-ssh-port         # only for sync.py
```

Then:

```bash
python poll.py          # collector: writes data/raw/YYYY-MM-DD.jsonl
python features.py      # model inputs from everything recorded -> data/features.pkl
python model.py         # trains and saves the ETA model -> data/eta_model.txt
python lhr_bound.py     # trains and saves the going-to-Heathrow model -> data/lhr_bound_model.txt
uvicorn server:app      # live map at http://127.0.0.1:8000
python rules.py         # every alert in everything recorded
python arrivals.py      # Heathrow landings per hour
python replay.py        # replays the unseen days through the live code (~2 min) -> data/replay.pkl
python replay_score.py  # how right the live ETAs were
```

Notes:
- The server reads `data/phone/`, where `sync.py` puts the phone's data. If you run `poll.py` on the same machine, change `DATA_DIR` in `server.py` to `Path("data/raw")`.
- Without the two saved models the map still runs, just without ETAs. Run `model.py` and `lhr_bound.py` to turn them on, then restart the server.
- Training uses landings before `TEST_FROM` in `baselines.py` (20 Dec 2026); testing uses the ones after it. Set it to a date inside your own recording.
- `sync.py` is only needed when the collector runs on another device. Put the device's SSH address and port in `.env`.
- The analysis scripts read both `data/raw/` and `data/phone/`, and keep each day as Parquet in `data/store/`. After changing the columns in `load.py`, delete `data/store/` so it rebuilds.
- A 25 s poll uses about 3,300 of OpenSky's 4,000 daily credits, so run only one collector per account.

## Known limits

- One data source, so coverage is whatever OpenSky's receivers see. While the phone collected sparsely (Android power saving, on 30 Nov and parts of 2–3 Dec), approaches are missing.
- The map and the alert rules use barometric altitude, which assumes standard pressure, so it reads low on high-pressure days. The ETA models use GPS altitude.
- A hold appears on the live map about 6 min after the aircraft enters the stack zone, the time it takes to turn 300°.
- Touchdown times come from the first on-ground report, so they run up to one poll (~26 s) late, and minutes late when ground reports are sparse.
- Map trails and the live alerts list start empty again at 00:00 UTC.
- ETAs run early for aircraft still far out: about 3 min early at 20–30 min to go. The model knows how long the holding queue is, but not where each aircraft sits in it.
- An aircraft gets its first ETA when it enters the recording box, usually 15–20 min before landing.
- Both models learned from three weeks of landings, and the phone recorded little on some of those days.
- Heathrow landed only to the west during the test week, so the scores say nothing about landings to the east.

## Roadmap

- [x] **Slice 1:** collect positions and show them live
- [x] **Slice 2:** flights, landings, the three rules and live alerts
- [x] **Slice 3:** predict time to touchdown with LightGBM, beat a runway + side + distance lookup, show it live on the map, and check it by replaying unseen days
- [ ] **Slice 4:** full streaming build: a second data source with deduplication, Redpanda, Bytewax/Spark, Delta + DuckDB, Isolation Forest on labelled tracks, WebSocket, Grafana, CI

## Credits

- Aircraft positions: [The OpenSky Network](https://opensky-network.org). The raw data isn't included in this repo.
- Map: [Leaflet](https://leafletjs.com) with tiles © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
