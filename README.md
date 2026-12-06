# Airspace Anomaly Detector

A live map of every aircraft around London Heathrow that flags **holding**, **go-arounds** and **emergency squawks**. It's built on positions recorded around the clock since 29 Nov 2026.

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

- **Shows it all live:** a Leaflet map with altitude-coloured trails, smooth movement between updates (dead reckoning), a ring on each flagged aircraft, and a list of the last hour's alerts.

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
   │          └──► static/index.html (Leaflet map)
   │
   └──► load.py → flights.py → arrivals.py → rules.py   (analysis over all history)
```

| file | job |
|---|---|
| `poll.py` | Gets an OAuth2 token, polls OpenSky's `/states/all` for the box every 25 s, and appends each snapshot to a daily JSONL file. |
| `sync.py` | Mirrors the phone's files to the laptop by byte offset. |
| `load.py` | Parses the snapshots into one clean row per position: drops repeats and rows without a position. |
| `flights.py` | Splits each aircraft's positions into flights at gaps over 15 min. |
| `arrivals.py` | Distance to Heathrow, and touchdowns (on the ground within 3 km, with flying speed in one of the last 3 airborne reports, so one or two glitched reports can't hide a landing). |
| `rules.py` | The three rules, combined into one alerts table. |
| `server.py` | Serves positions, trails and live alerts. |
| `static/index.html` | The map. |

**Design choices**
- **Output first, in thin slices.** Plain files and pandas until the data and the rules are proven; streaming infrastructure comes when there's a real need for it.
- **Raw data is kept exactly as received** (append-only JSONL), so every step can be re-run later with better logic.
- **The live map imports the analysis code** instead of copying it, so the map and the analysis can't disagree.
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
```

Then:

```bash
python poll.py          # collector: writes data/raw/YYYY-MM-DD.jsonl
uvicorn server:app      # live map at http://127.0.0.1:8000
python rules.py         # every alert in everything recorded
python arrivals.py      # Heathrow landings per hour
```

Notes:
- The server reads `data/phone/`, where `sync.py` puts the phone's data. If you run `poll.py` on the same machine, change `DATA_DIR` in `server.py` to `Path("data/raw")`.
- `sync.py` is only needed when the collector runs on another device. Set the device's address at the top of the file.
- The analysis scripts read both `data/raw/` and `data/phone/`.
- A 25 s poll uses about 3,300 of OpenSky's 4,000 daily credits, so run only one collector per account.

## Known limits

- One data source, so coverage is whatever OpenSky's receivers see. While the phone collected sparsely (Android power saving, on 30 Nov and parts of 2–3 Dec), approaches are missing.
- Altitude is barometric and assumes standard pressure, so it reads low on high-pressure days.
- A hold appears on the live map about 6 min after the aircraft enters the stack zone, the time it takes to turn 300°.
- Touchdown times come from the first on-ground report, so they run up to one poll (~26 s) late, and minutes late when ground reports are sparse.
- Map trails and the live alerts list start empty again at 00:00 UTC.

## Roadmap

- [x] **Slice 1:** collect positions and show them live
- [x] **Slice 2:** flights, landings, the three rules and live alerts
- [ ] **Slice 3:** predict time to touchdown, comparing LightGBM with a distance ÷ speed baseline, scored on the detected landings
- [ ] **Slice 4:** full streaming build: a second data source with deduplication, Redpanda, Bytewax/Spark, Delta + DuckDB, Isolation Forest on labelled tracks, WebSocket, Grafana, CI

## Credits

- Aircraft positions: [The OpenSky Network](https://opensky-network.org). The raw data isn't included in this repo.
- Map: [Leaflet](https://leafletjs.com) with tiles © [OpenStreetMap](https://www.openstreetmap.org/copyright) contributors.
