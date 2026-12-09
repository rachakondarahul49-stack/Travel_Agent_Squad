"""Weather & Local Info Agent. Owner: Bhavya (issue #6).

Job: warn the traveller about weather, documents and safety for their dates.

Reads: state.request (destination, start_date, end_date), state.preferences.food
Returns: AgentResult(data=list[Alert])

How: for trips starting within the next 15 days it calls the free Open-Meteo
forecast API (no key needed, 8 s timeout). For later trips, or if the API is
down, it uses each city's seasonal climate notes. Visa, safety and food tips
come from the destination knowledge base.
"""
from __future__ import annotations

from datetime import date, timedelta
from urllib.parse import urlencode

from travel_agents.contracts import AgentResult, Alert, Status, TripState
from travel_agents.data.destinations import CITIES, find_city
from travel_agents.util import http_get_json

NAME = "weather"
FORECAST_URL = "https://api.open-meteo.com/v1/forecast"
FORECAST_DAYS = 15


def fetch_forecast(lat: float, lon: float, start: date, end: date) -> list[dict] | None:
    url = FORECAST_URL + "?" + urlencode({
        "latitude": lat, "longitude": lon, "timezone": "auto",
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_probability_max",
        "start_date": start.isoformat(), "end_date": end.isoformat(),
    })
    data = http_get_json(url)
    try:
        d = data["daily"]
        return [
            {"day": date.fromisoformat(t), "tmax": d["temperature_2m_max"][i], "tmin": d["temperature_2m_min"][i],
             "rain": d["precipitation_probability_max"][i]}
            for i, t in enumerate(d["time"])
        ]
    except (TypeError, KeyError, ValueError):
        return None


def forecast_alerts(days: list[dict]) -> list[Alert]:
    alerts = []
    for d in days:
        if d["rain"] is not None and d["rain"] >= 60:
            alerts.append(Alert(kind="weather", day=d["day"], severity="warning",
                                message=f"{d['day']:%a %d %b}: {d['rain']}% chance of rain. Plan indoor sights and carry an umbrella."))
        if d["tmax"] is not None and d["tmax"] >= 36:
            alerts.append(Alert(kind="weather", day=d["day"], severity="warning",
                                message=f"{d['day']:%a %d %b}: up to {d['tmax']:.0f}°C. Stay indoors 12-4 pm and drink water."))
    if days and not alerts:
        lo = min(d["tmin"] for d in days if d["tmin"] is not None)
        hi = max(d["tmax"] for d in days if d["tmax"] is not None)
        alerts.append(Alert(kind="weather", message=f"Forecast looks good: {lo:.0f}-{hi:.0f}°C with low chance of rain."))
    return alerts


def climate_alerts(city: str, start: date, end: date) -> list[Alert]:
    info = CITIES[city]
    months = {(start + timedelta(days=i)).month for i in range((end - start).days + 1)}
    alerts = []
    if months & set(info["rainy_months"]):
        days = [start + timedelta(days=i) for i in range((end - start).days + 1)
                if (start + timedelta(days=i)).month in info["rainy_months"]]
        for d in days:
            alerts.append(Alert(kind="weather", day=d, severity="warning",
                                message=f"{d:%a %d %b} is in {city}'s rainy season. Expect showers; keep indoor options."))
    elif months & set(info["hot_months"]):
        alerts.append(Alert(kind="weather", severity="warning",
                            message=f"{city} is very hot in this season. Plan outdoor sights for early morning and evening."))
    else:
        alerts.append(Alert(kind="weather", message=f"Usually pleasant weather in {city} at this time of year."))
    return alerts


def run(state: TripState) -> AgentResult:
    req = state.request
    city = find_city(req.destination)
    if city is None:
        return AgentResult(agent=NAME, status=Status.ERROR, errors=[f"No local info for {req.destination}"])
    info = CITIES[city]

    errors, source = [], "climate"
    alerts: list[Alert] = []
    if (req.start_date - date.today()).days < FORECAST_DAYS and req.end_date >= date.today():
        start = max(req.start_date, date.today())
        end = min(req.end_date, date.today() + timedelta(days=FORECAST_DAYS - 1))
        days = fetch_forecast(info["lat"], info["lon"], start, end)
        if days:
            alerts, source = forecast_alerts(days), "forecast"
        else:
            errors.append("Live forecast unavailable: used seasonal climate data")
    if not alerts:
        alerts = climate_alerts(city, req.start_date, req.end_date)

    alerts.append(Alert(kind="visa", message=f"Domestic trip to {info['state']}: no visa needed. Carry a government photo ID for flights and hotels."))
    alerts.append(Alert(kind="safety", message=info["safety"]))
    alerts.append(Alert(kind="food", message=info["food"]))
    return AgentResult(agent=NAME, status=Status.PARTIAL if errors else Status.OK, data=alerts,
                       errors=errors, is_mock=source != "forecast")
