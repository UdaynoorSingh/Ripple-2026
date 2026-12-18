"""Indian event forecasts via Open-Meteo (https://open-meteo.com/, CC BY 4.0).

Only a city and coordinates leave Ripple. Event details stay with the organiser.
Hourly WMO conditions are summarised over the setup and ceremony window.
"""

from datetime import datetime, timedelta, timezone
from math import isfinite

import httpx

IST = timezone(timedelta(hours=5, minutes=30))
GEOCODER = "https://geocoding-api.open-meteo.com/v1/search"
FORECAST = "https://api.open-meteo.com/v1/forecast"

# Most disruptive conditions first. WMO codes are categories, not a severity scale.
CONDITIONS = (
    ({95, 96, 99}, "Thunderstorms expected"),
    ({56, 57, 66, 67}, "Freezing rain expected"),
    ({65, 82}, "Heavy rain expected"),
    ({71, 73, 75, 77, 85, 86}, "Snow expected"),
    ({45, 48}, "Fog expected"),
    ({61, 63, 80, 81}, "Rain showers expected"),
    ({51, 53, 55}, "Drizzle expected"),
    ({3}, "Overcast"),
    ({1, 2}, "Partly cloudy"),
    ({0}, "Clear skies"),
)


class WeatherError(RuntimeError):
    """A safe, actionable message to display while retaining the last forecast."""


def _timestamp():
    return datetime.now(timezone.utc).isoformat()


def demo_weather():
    """An explicit winter rehearsal scenario. Never substitute it for a failed request."""
    return {
        "temperature": 11,
        "dew_point_2m": 9,
        "relative_humidity_2m": 88,
        "rain": 20,
        "description": "Winter fog advisory",
        "location": "Udaipur, Rajasthan",
        "source": "demo",
        "updatedAt": _timestamp(),
        "stale": False,
    }


def is_stale(forecast: dict | None, max_age_minutes: int = 45) -> bool:
    """Return True when a weather snapshot is missing or older than max_age_minutes."""
    if not forecast or forecast.get("stale") or not forecast.get("updatedAt"):
        return True
    try:
        updated = datetime.fromisoformat(forecast["updatedAt"])
        if updated.tzinfo is None:
            updated = updated.replace(tzinfo=timezone.utc)
        return (datetime.now(timezone.utc) - updated) > timedelta(minutes=max_age_minutes)
    except (TypeError, ValueError):
        return True


def fetch_weather_with_fallback(event: dict, prior: dict | None = None) -> dict:
    """Fetch live Open-Meteo weather, falling back gracefully to prior/demo with staleness flag."""
    try:
        live = fetch_weather(event)
        live["stale"] = False
        return live
    except WeatherError as exc:
        fallback = dict(prior) if prior else demo_weather()
        fallback["stale"] = True
        fallback["fallbackReason"] = str(exc)
        return fallback


def _get(url, **params):
    try:
        response = httpx.get(url, params=params, timeout=4)
        response.raise_for_status()
        return response.json()
    except (httpx.HTTPError, ValueError) as exc:
        raise WeatherError("Open-Meteo is unavailable. Try refreshing the forecast later.") from exc


def _locate(city):
    name, _, state = city.partition(",")
    # Open-Meteo ranks results. Prefer the largest matching city when names repeat.
    data = _get(GEOCODER, name=name.strip(), count=10, countryCode="IN", language="en")
    places = [
        place for place in data.get("results", [])
        if place.get("country_code") == "IN"
        and (not state.strip() or place.get("admin1", "").casefold() == state.strip().casefold())
    ]
    if not places:
        raise WeatherError("City not found. Try an Indian city name, optionally followed by its state.")
    exact = [p for p in places if p["name"].casefold() == name.strip().casefold()]
    return max(exact, key=lambda p: p.get("population") or 0) if exact else places[0]


def _measure(value, low, high):
    if type(value) not in (float, int) or not isfinite(value) or not low <= value <= high:
        raise WeatherError("Open-Meteo has incomplete data for the event. Please check again later.")
    return round(value)


def fetch_weather(event: dict) -> dict:
    """Return event-hour temperature and peak hourly precipitation probability.

    The window covers one hour before through two hours after the event start
    hour, clipped to the forecast horizon. Times from Open-Meteo use local IST.
    """
    start = datetime.strptime(f"{event['date']} {event['time']}", "%Y-%m-%d %H:%M")
    days = (start.date() - datetime.now(IST).date()).days
    if not 0 <= days < 16:
        raise WeatherError("Forecasts are available for today and the next 15 days in India.")

    try:
        place = _locate(event["city"])
        hourly = _get(
            FORECAST, latitude=place["latitude"], longitude=place["longitude"],
            timezone="Asia/Kolkata", forecast_days=min(days + 2, 16),
            hourly="temperature_2m,precipitation_probability,weather_code,dew_point_2m,relative_humidity_2m",
        )["hourly"]
        times = hourly["time"]
        index = times.index(start.strftime("%Y-%m-%dT%H:00"))
        window = range(max(index - 1, 0), min(index + 3, len(times)))
        temperature = _measure(hourly["temperature_2m"][index], -90, 65)
        rain = max(_measure(hourly["precipitation_probability"][i], 0, 100) for i in window)
        codes = {hourly["weather_code"][i] for i in window}
        description = next((label for group, label in CONDITIONS if codes & group), "Forecast available")
        if rain >= 60 and codes <= {0, 1, 2, 3}:
            description = "Precipitation likely"
        # A partial response can still support the existing rain forecast. Do
        # not pass invented dew points or humidity off as live measurements.
        moisture = {}
        for name, low, high in (("dew_point_2m", -100, 65), ("relative_humidity_2m", 0, 100)):
            try:
                value = hourly[name][index]
                _measure(value, low, high)
                moisture[name] = value
            except (KeyError, IndexError, TypeError, WeatherError):
                continue
        return {
            **moisture,
            "temperature_2m": hourly["temperature_2m"][index],
            "temperature": temperature, "rain": rain, "description": description,
            "location": ", ".join(filter(None, (place["name"], place.get("admin1")))),
            "source": "live", "updatedAt": _timestamp(), "stale": False,
        }
    except (AttributeError, KeyError, IndexError, TypeError, ValueError) as exc:
        raise WeatherError("Open-Meteo has no usable forecast for this event yet.") from exc
