"""Weather tests: no network calls, deterministic winter demo, and staleness fallback."""

from datetime import datetime, timedelta, timezone

import httpx
import pytest

import weather


@pytest.fixture()
def event():
    day = datetime.now(weather.IST).date() + timedelta(days=2)
    return {"date": day.isoformat(), "time": "23:30", "city": "Udaipur"}


@pytest.fixture()
def hourly(event):
    start = datetime.fromisoformat(event["date"] + "T21:00")
    return {
        "time": [(start + timedelta(hours=n)).isoformat(timespec="minutes") for n in range(6)],
        "temperature_2m": [22, 21, 19.3, 17, 16, 15],
        "precipitation_probability": [100, 20, 30, 65, 10, 90],
        "weather_code": [95, 2, 3, 65, 81, 99],
    }


@pytest.fixture()
def requests(monkeypatch, hourly):
    calls = []
    places = [
        {"name": "Udaipur", "admin1": "Tripura", "country_code": "IN",
         "latitude": 23.53, "longitude": 91.48, "population": 32758},
        {"name": "Udaipur", "admin1": "Rajasthan", "country_code": "IN",
         "latitude": 24.58, "longitude": 73.71, "population": 451100},
    ]

    def get(url, *, params, timeout):
        calls.append((url, params))
        payload = {"results": places} if url == weather.GEOCODER else {"hourly": hourly}
        return httpx.Response(200, json=payload, request=httpx.Request("GET", url))

    monkeypatch.setattr(httpx, "get", get)
    return calls


def test_demo_is_explicit_and_works_offline(requests):
    sample = weather.demo_weather()
    assert sample["source"] == "demo"
    assert sample["temperature"] == 11
    assert "fog" in sample["description"].lower()
    assert sample["stale"] is False
    assert requests == []


def test_live_window_crosses_midnight_and_ignores_other_storms(event, requests):
    forecast = weather.fetch_weather(event)
    assert forecast["temperature"] == 19
    assert forecast["rain"] == 65
    assert forecast["description"] == "Heavy rain expected"
    assert forecast["location"] == "Udaipur, Rajasthan"
    assert forecast["source"] == "live"
    assert forecast["stale"] is False
    assert datetime.fromisoformat(forecast["updatedAt"]).utcoffset() == timedelta(0)
    assert requests[0][1]["countryCode"] == "IN"
    url, query = requests[1]
    assert url == weather.FORECAST
    assert query["latitude"] == 24.58 and query["longitude"] == 73.71
    assert query["timezone"] == "Asia/Kolkata"
    assert query["forecast_days"] >= 3


def test_city_state_disambiguation_and_fog(event, hourly, requests):
    event["city"] = "Udaipur, Tripura"
    hourly["weather_code"] = [45] * 6
    forecast = weather.fetch_weather(event)
    assert forecast["location"] == event["city"]
    assert forecast["description"] == "Fog expected"
    assert requests[1][1]["longitude"] == 91.48


def test_geocoding_failure_skips_forecast(event, requests):
    event["city"] = "Udaipur, Sikkim"
    with pytest.raises(weather.WeatherError, match="City not found"):
        weather.fetch_weather(event)
    assert len(requests) == 1


@pytest.mark.parametrize("offset", [-1, 16])
def test_dates_outside_forecast_horizon_make_no_requests(event, requests, offset):
    event["date"] = (datetime.now(weather.IST).date() + timedelta(days=offset)).isoformat()
    with pytest.raises(weather.WeatherError, match="15 days"):
        weather.fetch_weather(event)
    assert requests == []


@pytest.mark.parametrize("value", [None, -1, 101, "12%"])
def test_missing_or_bad_values_do_not_become_false_all_clear(event, hourly, requests, value):
    hourly["precipitation_probability"][3] = value
    with pytest.raises(weather.WeatherError, match="incomplete"):
        weather.fetch_weather(event)


def test_unavailable_service_is_never_substituted_with_demo_data(event, monkeypatch):
    def offline(*args, **kwargs):
        raise httpx.TimeoutException("private upstream detail")

    monkeypatch.setattr(httpx, "get", offline)
    with pytest.raises(weather.WeatherError, match="Open-Meteo is unavailable") as result:
        weather.fetch_weather(event)
    assert "private" not in str(result.value)


def test_staleness_and_offline_fallback(event, monkeypatch):
    old = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    assert weather.is_stale({"updatedAt": old}, max_age_minutes=45) is True
    fresh = datetime.now(timezone.utc).isoformat()
    assert weather.is_stale({"updatedAt": fresh}, max_age_minutes=45) is False

    def offline(*args, **kwargs):
        raise httpx.TimeoutException("offline")

    monkeypatch.setattr(httpx, "get", offline)
    fallback = weather.fetch_weather_with_fallback(event)
    assert fallback["stale"] is True
    assert fallback["source"] == "demo"
    assert "Open-Meteo" in fallback["fallbackReason"]
