"""Offline, repeatable risk estimates and forecast provenance."""
from datetime import datetime, timedelta, timezone

import pytest

import engine
import ml_risk
import weather
from events import initial_state


@pytest.fixture()
def event():
    return initial_state(engine.RESOURCES, demo=True)["event"]


def test_fog_depends_on_dew_point_humidity_temperature_and_arrival_hour():
    def p(t=8, humidity=95, dew=7, hour=6):
        return ml_risk.fog_delay_probability(t, humidity, dew, hour)["fog_delay_probability"]
    assert p() > p(dew=1)
    assert p() > p(humidity=60)
    assert p() > p(hour=14)
    assert p() > p(t=18, dew=17)


def test_heat_exposure_ratios_and_heaters(event):
    lawn = event["zones"][2]
    def risk(zone=lawn, guests=None, temp=8):
        return ml_risk.thermal_risk_score(zone, guests or [{}], temp)["thermal_risk_score"]
    assert risk() > risk(event["zones"][0])
    assert risk() > risk({**lawn, "heaters": 8})
    assert risk(temp=4) > risk(temp=10)
    assert risk(guests=[{"elderly": True}]) > risk(guests=[{"elderly": True}, {}]) > risk()
    assert risk(guests=[{"wheelchair": True}]) > risk()


def test_ranges_and_freshness(event):
    live = dict(weather.demo_weather(), source="live")
    risk = ml_risk.predict(event, live)
    assert risk["source"] == "open-meteo-live" and not risk["is_stale"]
    assert risk["data_age_minutes"] == 0 and risk["last_updated"] == live["updatedAt"]
    assert len(risk["zones"]) == len(risk["arrival_legs"]) == 4
    for v in risk["arrival_legs"].values():
        assert 0 <= v["low"] <= v["fog_delay_probability"] <= v["high"] <= 1
    for v in risk["zones"].values():
        assert 0 <= v["low"] <= v["thermal_risk_score"] <= v["high"] <= 100
    old = (datetime.now(timezone.utc) - timedelta(minutes=65)).isoformat()
    stale = ml_risk.predict(event, dict(live, updatedAt=old))
    assert stale["data_age_minutes"] == 65 and stale["is_stale"]
    assert stale["source"] == "offline-fallback"
    assert stale["temperature_c"] == event["temperature"]
    widths = [item["zones"]["Lawn-A"]["high"] - item["zones"]["Lawn-A"]["low"]
              for item in (risk, stale)]
    assert widths[1] > widths[0]


@pytest.mark.parametrize("missing", [{"stale": True}, {"updatedAt": "broken"}, {"dew_point_2m": None},
                                    {"relative_humidity_2m": 110}, {"source": "demo"}])
def test_partial_or_sample_forecasts_never_show_live(event, missing):
    data = {**weather.demo_weather(), "source": "live", **missing}
    assert ml_risk.predict(event, data)["source"] == "offline-fallback"
    empty = ml_risk.predict(event, None)
    assert empty["is_stale"] and empty["last_updated"] is None


def test_open_meteo_moisture_fields(event, monkeypatch):
    def fetch(url, **params):
        assert {"dew_point_2m", "relative_humidity_2m"} <= set(params["hourly"].split(","))
        return {"hourly": {"time": [event["date"] + "T18:00"], "temperature_2m": [7],
                           "weather_code": [45], "precipitation_probability": [30],
                           "dew_point_2m": [6.7], "relative_humidity_2m": [98]}}
    monkeypatch.setattr(weather, "_locate", lambda _: {"name": "Udaipur", "latitude": 24, "longitude": 73})
    monkeypatch.setattr(weather, "_get", fetch)
    forecast = weather.fetch_weather(event)
    assert forecast["dew_point_2m"] == 6.7 and forecast["relative_humidity_2m"] == 98
    assert ml_risk.predict(event, forecast)["source"] == "open-meteo-live"
