"""College Park observations and forecasts, fetched off the display thread."""

import json
from threading import Thread
from time import monotonic
from typing import NamedTuple
from urllib.request import Request, urlopen


NWS_POINT = "https://api.weather.gov/points/38.9872,-76.9404"
NWS_OBSERVATION = "https://api.weather.gov/stations/KCGS/observations/latest"
WEATHER_INTERVAL = 600
WEATHER_RETRY = 60


class WeatherReading(NamedTuple):
    current: int | None
    low: int | None
    high: int | None
    condition: str
    is_forecast: bool = False


def nws_properties(url):
    request = Request(url, headers={
        "User-Agent": "LEDMatrixWeather/1.0 (College Park LED display)",
        "Accept": "application/geo+json",
    })
    with urlopen(request, timeout=8) as response:
        return json.load(response)["properties"]


def fahrenheit(value, unit):
    if value is None:
        return None
    if unit in ("C", "wmoUnit:degC"):
        value = value * 9 / 5 + 32
    return round(value)


def forecast_temperature(period):
    return fahrenheit(period.get("temperature"), period.get("temperatureUnit"))


def first_temperature(periods, daytime):
    for period in periods:
        if period["isDaytime"] == daytime:
            return forecast_temperature(period)
    return None


def fetch_weather():
    point = nws_properties(NWS_POINT)
    periods = nws_properties(point["forecast"])["periods"]
    high = first_temperature(periods, daytime=True)
    low = first_temperature(periods, daytime=False)

    # Use the hourly forecast when the local station is offline.
    try:
        station = nws_properties(NWS_OBSERVATION)
    except OSError:
        station = {}
    temperature = station.get("temperature") or {}
    current = fahrenheit(temperature.get("value"), temperature.get("unitCode"))
    condition = (station.get("textDescription") or "").strip()
    if current is not None and condition:
        return WeatherReading(current, low, high, condition)

    hourly = nws_properties(point["forecastHourly"])["periods"][0]
    return WeatherReading(forecast_temperature(hourly), low, high, hourly["shortForecast"] or "No conditions", True)


class WeatherSource:
    def __init__(self):
        self.display = (None, "LOADING")
        self.next_fetch = 0
        self.worker = None

    def get_reading(self):
        downloading = self.worker is not None and self.worker.is_alive()
        if not downloading and monotonic() >= self.next_fetch:
            self.worker = Thread(target=self.fetch, daemon=True)
            self.worker.start()
        return self.display

    def fetch(self):
        try:
            reading = fetch_weather()
        except (OSError, ValueError, KeyError, TypeError, IndexError):
            self.display = (None, "NO DATA")
            self.next_fetch = monotonic() + WEATHER_RETRY
        else:
            self.display = (reading, None)
            self.next_fetch = monotonic() + WEATHER_INTERVAL
