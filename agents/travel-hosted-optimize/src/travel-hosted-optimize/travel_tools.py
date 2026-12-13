"""Tool implementations backed by free public APIs (no keys):
Open-Meteo (weather), Nager.Date (public holidays), Frankfurter (ECB exchange rates)."""

import requests

TIMEOUT = 15


def get_weather_forecast(city: str, days: int = 3) -> dict:
    days = max(1, min(int(days or 3), 7))
    geo = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                       params={"name": city, "count": 1}, timeout=TIMEOUT).json()
    if not geo.get("results"):
        return {"error": f"City '{city}' not found."}
    place = geo["results"][0]
    d = requests.get("https://api.open-meteo.com/v1/forecast", params={
        "latitude": place["latitude"], "longitude": place["longitude"], "forecast_days": days,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum", "timezone": "auto",
    }, timeout=TIMEOUT).json().get("daily", {})
    return {"city": place["name"], "country": place.get("country"),
            "days": [{"date": t, "max_c": hi, "min_c": lo, "precip_mm": p} for t, hi, lo, p in
                     zip(d.get("time", []), d.get("temperature_2m_max", []),
                         d.get("temperature_2m_min", []), d.get("precipitation_sum", []))]}


def get_public_holidays(country: str, year: int) -> dict:
    r = requests.get(f"https://date.nager.at/api/v3/PublicHolidays/{int(year)}/{country}", timeout=TIMEOUT)
    if r.status_code != 200:
        return {"error": f"HTTP {r.status_code}: invalid country '{country}'. Expected ISO 3166-1 alpha-2 code."}
    return {"country": country, "year": year, "holidays": [{"date": h["date"], "name": h["name"]} for h in r.json()]}


def convert_currency(amount: float, from_currency: str, to_currency: str) -> dict:
    r = requests.get("https://api.frankfurter.dev/v1/latest",
                     params={"base": from_currency.upper(), "symbols": to_currency.upper()}, timeout=TIMEOUT)
    if r.status_code != 200:
        return {"error": f"HTTP {r.status_code}: unsupported currency pair {from_currency}->{to_currency}."}
    data = r.json()
    rate = data["rates"].get(to_currency.upper())
    return {"amount": amount, "from": from_currency.upper(), "to": to_currency.upper(), "rate": rate,
            "converted": round(amount * rate, 2), "rate_date": data.get("date")}


IMPLEMENTATIONS = {
    "get_weather_forecast": get_weather_forecast,
    "get_public_holidays": get_public_holidays,
    "convert_currency": convert_currency,
}
