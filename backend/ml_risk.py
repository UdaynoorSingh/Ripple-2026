"""Small, inspectable logistic models. Priors and uncertainty are assumptions,
not a fit to historic transport outcomes. No native Lambda dependencies.
"""
from datetime import datetime, timezone
from math import cos, exp, isfinite, pi, sqrt

import weather


def _logistic(x):
    return 1 / (1 + exp(-max(-50, min(50, x))))


def _interval(logit, sigma, scale=1):
    # Central 90% model interval under additive Gaussian logit uncertainty.
    def value(z):
        return round(scale * _logistic(z), 3 if scale == 1 else 1)
    return value(logit), value(logit - 1.645 * sigma), value(logit + 1.645 * sigma)


def fog_delay_probability(temperature, humidity, dew_point, hour, leg="", fallback=False):
    spread = max(0, temperature - dew_point)
    dawn = cos((hour - 5) * pi / 12)
    intercept = {"Shatabdi 12013": .45, "Vande Bharat 20979": .2,
                 "IndiGo 6E-214": .65, "City Hotels Loop": -.65}.get(leg, 0)
    score = (.3 + intercept + .8 * dawn + .065 * (12 - temperature)
             + .056 * (humidity - 85) - .48 * spread)
    sigma = sqrt(.32**2 + (.48 * (.55 if not fallback else 1.6))**2
                 + (.056 * (4 if not fallback else 10))**2)
    prob, low, high = _interval(score, sigma)
    return {"fog_delay_probability": prob, "low": low, "high": high}


def thermal_risk_score(zone, occupants, temperature, fallback=False):
    total = max(1, len(occupants))
    elderly = sum(bool(g.get("elderly")) for g in occupants) / total
    wheelchair = sum(bool(g.get("wheelchair")) for g in occupants) / total
    exposed = zone["kind"] == "OUTDOOR_EXPOSED"
    density = 100 * zone.get("heaters", 0) / max(1, zone["max_capacity"])
    score = ((.5 if exposed else -1.65) + (.22 if exposed else .08) * (10 - temperature)
             - .23 * density + 1.9 * elderly + 2.3 * wheelchair)
    risk, low, high = _interval(score, .62 if fallback else .32, 100)
    return {"thermal_risk_score": risk, "low": low, "high": high, "occupied": len(occupants)}


def _age(snapshot):
    try:
        dt = datetime.fromisoformat(snapshot["updatedAt"])
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return max(0, int((datetime.now(timezone.utc) - dt).total_seconds() // 60))
    except (TypeError, ValueError, KeyError):
        return None


def _valid(value, lo, hi):
    return type(value) in (int, float) and isfinite(value) and lo <= value <= hi


def predict(event, forecast=None, *, temperature_override=None):
    snapshot = forecast or {}
    age = _age(snapshot)
    stale = weather.is_stale(snapshot)
    # Keep the unrounded Open-Meteo value for the 8°C decision boundary.
    measured = snapshot.get("temperature_2m", snapshot.get("temperature"))
    complete = (_valid(measured, -90, 65)
                and _valid(snapshot.get("dew_point_2m"), -100, 65)
                and _valid(snapshot.get("relative_humidity_2m"), 0, 100))
    live = snapshot.get("source") == "live" and complete and not stale
    # Keep the demo independent of elapsed time. Stale live forecasts are not
    # used for decisions, but their true age remains visible to the organiser.
    use_snapshot = live or (complete and snapshot.get("source") == "demo")
    fresh_temperature = not stale and _valid(measured, -90, 65)
    temp = measured if fresh_temperature else event.get("temperature", 14)
    humidity = snapshot["relative_humidity_2m"] if use_snapshot and not stale else 80
    dew = snapshot["dew_point_2m"] if use_snapshot and not stale else temp - 3.5
    if not live and event.get("temperature", 14) < 8 and temperature_override is None:
        temperature_override = event["temperature"]
    if temperature_override is not None:
        temp = temperature_override
        dew = min(temp, dew)
    legs = {}
    for wave in event.get("shuttles", []):
        leg = wave["train_leg"]
        h, m = map(int, wave["scheduled_time"].split(":"))
        estimate = fog_delay_probability(temp, humidity, dew, h + m / 60, leg, not live)
        if leg not in legs or estimate["fog_delay_probability"] > legs[leg]["fog_delay_probability"]:
            legs[leg] = estimate
    guests = event.get("guests_manifest", [])
    zones = {z["id"]: thermal_risk_score(z, [g for g in guests if g["zone_id"] == z["id"]], temp, not live)
             for z in event.get("zones", [])}
    flags = []
    for key, risk in [*((k, v["fog_delay_probability"] * 100) for k, v in legs.items()),
                      *((k, v["thermal_risk_score"]) for k, v in zones.items() if v["occupied"])]:
        if risk >= 40:
            flags.append({"target": key, "level": "Red" if risk >= 70 else "Amber", "score": round(risk, 1)})
    return {
        "source": "open-meteo-live" if live else "offline-fallback",
        "is_stale": stale, "last_updated": snapshot.get("updatedAt") if age is not None else None,
        "data_age_minutes": age, "temperature_c": temp, "scenario_override": temperature_override is not None,
        "interval": "90% model range, assumed uncertainty", "arrival_legs": legs, "zones": zones,
        "flags": sorted(flags, key=lambda f: -f["score"]),
    }


def comfort(solved, temperature):
    guests = solved["guests_manifest"]
    total = 0
    for zone in solved["zones"]:
        seated = [g for g in guests if g["zone_id"] == zone["id"]]
        total += len(seated) * (100 - thermal_risk_score(zone, seated, temperature)["thermal_risk_score"])
    return round(total / max(1, len(guests)), 1)
