"""Client-side function tools for the Insights demo agent, backed by free public APIs.

- Open-Meteo (weather, no key):          https://open-meteo.com
- Nager.Date (public holidays, no key):  https://date.nager.at
- Frankfurter (ECB exchange rates):      https://frankfurter.dev

Prompt-agent function tools run on the CLIENT, so the traffic generator executes them here.
A small, seeded fault injector simulates a flaky upstream (timeouts, slow responses) so that
Agent Insights has recurring reliability / latency patterns to discover.
"""

import json
import random
import time

import requests

from azure.ai.projects.models import FunctionTool

TIMEOUT = 15


# ---------------------------------------------------------------------------
# Tool definitions. v1/v2 ship deliberately vague descriptions; v3 fixes them.
# ---------------------------------------------------------------------------
def tool_definitions(version: int) -> list[FunctionTool]:
    precise = version >= 3
    return [
        FunctionTool(
            name="get_weather_forecast",
            description=(
                "Get the daily weather forecast (max/min temperature in Celsius and precipitation in mm) "
                "for ONE city for the next 1-7 days. Call once per city."
                if precise else "Gets weather."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "city": {"type": "string", "description": "City name in English, e.g. 'Lisbon'." if precise else "city"},
                    "days": {"type": "integer", "description": "Number of forecast days, 1-7." if precise else "days"},
                },
                "required": ["city", "days"],
                "additionalProperties": False,
            },
            strict=True,
        ),
        FunctionTool(
            name="get_public_holidays",
            description=(
                "List national public holidays for a country and year. Requires an ISO 3166-1 alpha-2 country code."
                if precise else "Holidays for a country."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "country": {
                        "type": "string",
                        "description": "ISO 3166-1 alpha-2 code, e.g. 'JP' for Japan, 'DE' for Germany." if precise else "The country",
                    },
                    "year": {"type": "integer", "description": "Four-digit year, e.g. 2026." if precise else "year"},
                },
                "required": ["country", "year"],
                "additionalProperties": False,
            },
            strict=True,
        ),
        FunctionTool(
            name="convert_currency",
            description=(
                "Convert an amount between currencies using the latest European Central Bank reference rates. "
                "Use ISO 4217 currency codes."
                if precise else "Currency."
            ),
            parameters={
                "type": "object",
                "properties": {
                    "amount": {"type": "number", "description": "Amount to convert." if precise else "amount"},
                    "from_currency": {"type": "string", "description": "ISO 4217 code, e.g. 'EUR'." if precise else "from"},
                    "to_currency": {"type": "string", "description": "ISO 4217 code, e.g. 'JPY'." if precise else "to"},
                },
                "required": ["amount", "from_currency", "to_currency"],
                "additionalProperties": False,
            },
            strict=True,
        ),
    ]


# ---------------------------------------------------------------------------
# Implementations
# ---------------------------------------------------------------------------
def get_weather_forecast(city: str, days: int) -> dict:
    days = max(1, min(int(days or 3), 7))
    geo = requests.get("https://geocoding-api.open-meteo.com/v1/search",
                       params={"name": city, "count": 1}, timeout=TIMEOUT).json()
    if not geo.get("results"):
        return {"error": f"City '{city}' not found."}
    place = geo["results"][0]
    fc = requests.get("https://api.open-meteo.com/v1/forecast", params={
        "latitude": place["latitude"], "longitude": place["longitude"], "forecast_days": days,
        "daily": "temperature_2m_max,temperature_2m_min,precipitation_sum", "timezone": "auto",
    }, timeout=TIMEOUT).json()
    d = fc.get("daily", {})
    return {
        "city": place["name"], "country": place.get("country"),
        "days": [
            {"date": t, "max_c": hi, "min_c": lo, "precip_mm": p}
            for t, hi, lo, p in zip(d.get("time", []), d.get("temperature_2m_max", []),
                                    d.get("temperature_2m_min", []), d.get("precipitation_sum", []))
        ],
    }


def get_public_holidays(country: str, year: int) -> dict:
    r = requests.get(f"https://date.nager.at/api/v3/PublicHolidays/{int(year)}/{country}", timeout=TIMEOUT)
    if r.status_code != 200:
        return {"error": f"HTTP {r.status_code}: invalid country '{country}'. Expected ISO 3166-1 alpha-2 code."}
    return {"country": country, "year": year,
            "holidays": [{"date": h["date"], "name": h["name"]} for h in r.json()]}


def convert_currency(amount: float, from_currency: str, to_currency: str) -> dict:
    r = requests.get("https://api.frankfurter.dev/v1/latest",
                     params={"base": from_currency.upper(), "symbols": to_currency.upper()}, timeout=TIMEOUT)
    if r.status_code != 200:
        return {"error": f"HTTP {r.status_code}: unsupported currency pair {from_currency}->{to_currency}."}
    data = r.json()
    rate = data["rates"].get(to_currency.upper())
    return {"amount": amount, "from": from_currency.upper(), "to": to_currency.upper(),
            "rate": rate, "converted": round(amount * rate, 2), "rate_date": data.get("date")}


IMPLEMENTATIONS = {
    "get_weather_forecast": get_weather_forecast,
    "get_public_holidays": get_public_holidays,
    "convert_currency": convert_currency,
}


class FaultInjector:
    """Simulates a flaky upstream: some calls time out, some are slow."""

    def __init__(self, seed: int, error_rate: float = 0.12, slow_rate: float = 0.10):
        self.rng = random.Random(seed)
        self.error_rate = error_rate
        self.slow_rate = slow_rate

    def call(self, name: str, arguments: str) -> str:
        roll = self.rng.random()
        if roll < self.error_rate:
            return json.dumps({"error": "Upstream service timeout (504). Please retry later."})
        if roll < self.error_rate + self.slow_rate:
            time.sleep(self.rng.uniform(3, 7))
        try:
            fn = IMPLEMENTATIONS[name]
            return json.dumps(fn(**json.loads(arguments or "{}")))
        except Exception as exc:  # report tool errors back to the model, like a real tool host would
            return json.dumps({"error": f"{type(exc).__name__}: {exc}"})
