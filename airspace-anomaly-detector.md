# Real-Time Airspace Anomaly Detector

Stream live aircraft positions, detect unusual flight behaviour, and predict arrival times. Built for the streaming data engineering + ML skill set (Kafka, Spark, anomaly detection, serving).

## Data sources
- **OpenSky Network (main source):** free, 4,000 credits/day for registered users. Uses OAuth2 client credentials; basic auth was dropped in March 2026. Small-area queries cost about 1 credit, so you can poll every ~20–25 s. The API only keeps the last hour of history, so record everything yourself.
- **adsb.lol / airplanes.live (second source):** both free (airplanes.live allows 1 request/s). Merging the two sources and removing duplicates is part of the project.
- **Region:** pick one with dense receiver coverage. London Heathrow is a good default because its holding stacks are busy all day.
- **Hosting:** OpenSky may block requests from AWS and other big cloud providers, so run the data collector on your own machine. The public demo can replay a recorded day.

## Build plan
| Phase | What | Output |
|---|---|---|
| 0. Explore | Get an OAuth2 token, poll one area, save to Parquet | Coverage and data-gap report |
| 1. Ingest | Async pollers → Redpanda (Docker Compose); one shared schema, dedup, late-message handling | Clean raw stream |
| 2. Process | Group positions into flights; compute turn rate, climb rate and distance to the airport; data-quality checks → Delta/Parquet + DuckDB. Start in Python (Quix/Bytewax), then port one job to Spark Structured Streaming | Flight-level tables |
| 3. Detect | Rules: emergency squawks (7500/7600/7700), holding patterns, go-arounds, diversions. ML: Isolation Forest or autoencoder for unusual tracks | Precision/recall on ~200 hand-labelled tracks |
| 4. Predict | LightGBM time-to-touchdown model; ground truth is the observed landing | Error vs a distance ÷ speed baseline (the headline result) |
| 5. Serve | FastAPI + WebSocket, live map (Leaflet/deck.gl), alerts feed, Prometheus/Grafana, GitHub Actions CI | Running demo |

## Stack
Python asyncio · Kafka/Redpanda · Spark Structured Streaming · Delta/Parquet · DuckDB · SQL · LightGBM · anomaly detection · FastAPI · Docker · Prometheus/Grafana · CI

**Budget:** ₹0 (free APIs, runs locally)

**Headline to aim for:** "Arrival-time error X% lower than the physics baseline, mostly while holding stacks are active."
