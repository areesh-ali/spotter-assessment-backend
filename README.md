# Truck route planner API

Django API that compares up to three driving routes for a truck trip, scores the weather each one will meet, and ranks them.

- Live app: https://spotter-assessment-frontend.vercel.app
- Live API: https://spotter-assessment-backend.vercel.app/api/health
- Frontend repository: https://github.com/areesh-ali/spotter-assessment-frontend

## Run locally

Requires Python 3.12 or newer.

```
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py runserver
```

The API is at `http://localhost:8000/api`. There is no database and no API keys are needed.

## Tests

```
python manage.py test
```

Tests do not use the network.

## Environment variables

Every variable has a local default. To change them, copy `.env.example` to `.env`, edit it, and load it with `set -a; source .env; set +a`.

| Variable | Purpose |
|---|---|
| `SECRET_KEY` | Django secret key; set it on any public host |
| `DEBUG` | `true` or `false` (default `false`) |
| `ALLOWED_HOSTS` | comma-separated host names |
| `CORS_ALLOWED_ORIGINS` | comma-separated frontend origins |
| `OSRM_URL`, `OPEN_METEO_URL`, `PHOTON_URL` | provider base URLs |
| `HTTP_USER_AGENT` | sent with every provider request |

## Endpoints

- `GET /api/health`
- `GET /api/geocode?q=spring`: US place search
- `POST /api/plan`: routes, checkpoints, risk and forecast

```
curl -X POST localhost:8000/api/plan -H 'Content-Type: application/json' -d '{
  "origin_lat": 41.8781, "origin_lon": -87.6298,
  "dest_lat": 39.7392, "dest_lon": -104.9903,
  "departure": "2026-12-24T08:00", "load_lb": 42000, "interval_mi": 25
}'
```

`departure` is local time at the origin. Times in the response are UTC.

## How it works

- **Routes.** OSRM returns one or two routes. More candidates come from via points placed either side of the direct route and moved onto fast roads. Candidates over 1.5 times the fastest duration, overlapping an accepted route by 90%, or doubling back for more than a mile are dropped. The three fastest left are used. The direct route is never dropped for doubling back.
- **ETAs.** Checkpoints sit every 10, 25 or 50 miles, plus the origin and destination. ETAs come from OSRM's per-segment durations.
- **Weather.** Open-Meteo gust, rain and snow values each cover the hour ending at their timestamp, so a checkpoint uses the first hourly value at or after its ETA. The heatmap values cover the hour ending at the slider time in the same way. Checkpoints share forecast cells of 0.1 degrees, or 0.25 or 0.5 when a trip needs more than 400 cells. Forecasts are cached for 30 minutes.
- **Risk.** Wind uses gusts. A value on a shared boundary takes the higher level, except 1.00 in/hr of rain and 3.0 in/hr of snow, which are Severe. The worst of wind, rain and snow sets the checkpoint level. The load rules apply to wind.
- **Ranking.** Fewest No Travel miles, then Severe miles, High miles, average risk and travel time. Miles are compared as whole numbers and average risk to one decimal. Each checkpoint stands for the road nearest to it.
- **Heatmap.** `forecast.cells` holds one risk digit per hour for each cell, for 49 hours from the departure hour.

## Limits

- Routes use OSRM's car profile, so truck height, weight and road restrictions are not considered.
- The default OSRM, Open-Meteo and Photon servers are public and rate limited. Set the URL variables to use other servers.
- Driving is assumed to be continuous; hours-of-service stops are not modelled.
- The trip, and the 48 hours after departure, must end by 00:00 UTC 14 days from today.
