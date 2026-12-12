"""Raspberry Pi application for a single 64 × 64 HUB75 panel."""

import argparse
from collections import deque
from datetime import datetime
import json
from secrets import randbits
import signal
import sys
from threading import Thread
from time import monotonic
from typing import NamedTuple
import unicodedata
from urllib.request import Request, urlopen

from PIL import Image, ImageDraw

from media_pages import MediaPages
from media_protocol import CHUNK, MAX_WRITE, MEDIA_UUID
from phone_notifications import (
    AlertReceiver, ICON_SIZE, MAX_CHUNK_SIZE, MIN_CHUNK_SIZE, NOTIFICATION_UUID,
    STYLED_NOTIFICATION_UUID, STYLED_VERSION,
)
from telemetry_protocol import (
    PAGE_COMMAND, PAGE_CONTROL_UUID, PROTOCOL_VERSION, REQUEST, RESPONSE,
    SERVICE_UUID, TELEMETRY_TIMEOUT, TELEMETRY_UUID,
)


PIXELS = 64
CLOCK_WEATHER_PAGE = "Clock & Weather"
TELEMETRY_PAGE = "PC Telemetry"
MUSIC_PAGE = "Now Playing"
IMAGE_PAGE = "Image"
PAGES = (CLOCK_WEATHER_PAGE, TELEMETRY_PAGE, MUSIC_PAGE, IMAGE_PAGE)
PAGE_ALIASES = {"Clock": CLOCK_WEATHER_PAGE, "Weather": CLOCK_WEATHER_PAGE}
NWS_POINT = "https://api.weather.gov/points/38.9872,-76.9404"
NWS_OBSERVATION = "https://api.weather.gov/stations/KCGS/observations/latest"
WEATHER_INTERVAL = 600
WEATHER_RETRY = 60
TELEMETRY_LABELS = ("CPU", "RAM", "GPU", "VRAM")
SAMPLE_READINGS = ("22%", "48%", "35% 54°C", "4.2/12G")
ALERT_DURATION_MS = 4000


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


def fetch_conditions(hourly_url):
    current, condition = None, ""
    try:
        observation = nws_properties(NWS_OBSERVATION)
        temperature = observation.get("temperature") or {}
        current = fahrenheit(temperature.get("value"), temperature.get("unitCode"))
        condition = (observation.get("textDescription") or "").strip()
    except (OSError, KeyError, ValueError, TypeError) as error:
        print(f"NWS station observation unavailable: {error}", file=sys.stderr)

    if current is not None and condition:
        return current, condition, False

    try:
        hourly = nws_properties(hourly_url)["periods"]
        if hourly:
            period = hourly[0]
            temperature = fahrenheit(period.get("temperature"), period.get("temperatureUnit"))
            forecast = (period.get("shortForecast") or "").strip()
            if temperature is not None and forecast:
                return temperature, forecast, True
    except (OSError, KeyError, ValueError, TypeError) as error:
        print(f"NWS hourly forecast unavailable: {error}", file=sys.stderr)

    return current, condition or "No conditions", False


def fetch_weather():
    point = nws_properties(NWS_POINT)
    periods = nws_properties(point["forecast"])["periods"]
    current, condition, is_forecast = fetch_conditions(point["forecastHourly"])

    def forecast_temperature(is_daytime):
        period = next((period for period in periods if period["isDaytime"] == is_daytime), {})
        return fahrenheit(period.get("temperature"), period.get("temperatureUnit"))

    return WeatherReading(
        current=current,
        low=forecast_temperature(False),
        high=forecast_temperature(True),
        condition=condition,
        is_forecast=is_forecast,
    )


class WeatherSource:
    def __init__(self):
        self.display = (None, "LOADING")
        self.worker = None
        self.next_fetch = 0

    def refresh_if_due(self):
        if monotonic() >= self.next_fetch and (self.worker is None or not self.worker.is_alive()):
            self.worker = Thread(target=self.fetch, daemon=True)
            self.worker.start()

    def fetch(self):
        try:
            reading = fetch_weather()
        except (OSError, KeyError, ValueError, TypeError) as error:
            self.display = (None, "NO DATA")
            self.next_fetch = monotonic() + WEATHER_RETRY
            print(f"NWS weather unavailable: {error}", file=sys.stderr)
        else:
            self.display = (reading, None)
            self.next_fetch = monotonic() + WEATHER_INTERVAL


class TelemetryReceiver:
    """Track the current display session and match replies to requests."""

    def __init__(self):
        self.send = None
        self.last_update = None
        self.readings = None
        self.pending = None
        self.request_id = randbits(32)

    def set_visible(self, visible):
        self.last_update = monotonic() if visible else None
        self.readings = None
        self.pending = None

    def request_readings(self):
        if self.last_update is None or self.send is None:
            return
        now = monotonic()
        if self.pending is not None and now - self.pending[1] < TELEMETRY_TIMEOUT:
            return
        self.request_id = (self.request_id + 1) % (1 << 32)
        self.pending = (self.request_id, now)
        self.send(REQUEST.pack(PROTOCOL_VERSION, self.request_id))

    def receive(self, packet):
        if len(packet) != RESPONSE.size:
            raise ValueError("Incorrect telemetry packet size")
        version, request_id, cpu, ram, gpu, temperature, used, total = RESPONSE.unpack(packet)
        if version != PROTOCOL_VERSION:
            raise ValueError("Unsupported telemetry packet version")
        if any(value > 100 and value != 255 for value in (cpu, ram, gpu)):
            raise ValueError("Invalid utilization percentage")

        now = monotonic()
        if self.pending is None:
            return
        expected_id, requested_at = self.pending
        if request_id != expected_id or now - requested_at >= TELEMETRY_TIMEOUT:
            return

        cpu, ram, gpu = ("—" if value == 255 else f"{value}%" for value in (cpu, ram, gpu))
        degrees = "—" if temperature == -32768 else f"{temperature / 10:.0f}°C"
        vram = "—" if 0xFFFFFFFF in (used, total) else f"{used / 1024:.1f}/{total / 1024:.0f}G"
        self.readings = (cpu, ram, f"{gpu} {degrees}", vram)
        self.last_update = now
        self.pending = None

    def display_values(self):
        if self.last_update is None or monotonic() - self.last_update >= TELEMETRY_TIMEOUT:
            return None, "PC OFFLINE"
        if self.readings is None:
            return None, "WAITING FOR PC"
        return self.readings, None


# Tom Thumb glyphs by Brian Swetland and Robey Pointer, used under CC0.
# https://okulo.org/2010/01/23/tiny-monospace-font.html
# Each number is one row of dots, with the leftmost dot in the highest bit.
GLYPHS = {
    "A": (2, 5, 7, 5, 5),
    "B": (6, 5, 6, 5, 6),
    "C": (3, 4, 4, 4, 3),
    "D": (6, 5, 5, 5, 6),
    "E": (7, 4, 7, 4, 7),
    "F": (7, 4, 7, 4, 4),
    "G": (3, 4, 7, 5, 3),
    "H": (5, 5, 7, 5, 5),
    "I": (7, 2, 2, 2, 7),
    "J": (1, 1, 1, 5, 2),
    "K": (5, 5, 6, 5, 5),
    "L": (4, 4, 4, 4, 7),
    "M": (5, 7, 7, 5, 5),
    "N": (5, 7, 7, 7, 5),
    "O": (2, 5, 5, 5, 2),
    "P": (6, 5, 6, 4, 4),
    "Q": (2, 5, 5, 7, 3),
    "R": (6, 5, 7, 6, 5),
    "S": (3, 4, 2, 1, 6),
    "T": (7, 2, 2, 2, 2),
    "U": (5, 5, 5, 5, 3),
    "V": (5, 5, 5, 2, 2),
    "W": (5, 5, 7, 7, 5),
    "X": (5, 5, 2, 5, 5),
    "Y": (5, 5, 2, 2, 2),
    "Z": (7, 1, 2, 4, 7),
    "0": (3, 5, 5, 5, 6),
    "1": (1, 3, 1, 1, 1),
    "2": (6, 1, 2, 4, 7),
    "3": (6, 1, 2, 1, 6),
    "4": (5, 5, 7, 1, 1),
    "5": (7, 4, 6, 1, 6),
    "6": (3, 4, 7, 5, 7),
    "7": (7, 1, 2, 4, 4),
    "8": (7, 5, 7, 5, 7),
    "9": (7, 5, 7, 1, 6),
    " ": (0, 0, 0, 0, 0),
    "%": (4, 1, 2, 4, 1),
    "!": (1, 1, 1, 0, 1),
    "&": (4, 10, 4, 11, 5),
    "#": (10, 31, 10, 31, 10),
    '"': (5, 5, 0, 0, 0),
    "_": (0, 0, 0, 0, 7),
    "'": (1, 1, 0, 0, 0),
    "(": (1, 2, 2, 2, 1),
    ")": (2, 1, 1, 1, 2),
    "+": (0, 2, 7, 2, 0),
    ",": (0, 0, 0, 1, 2),
    "-": (0, 0, 7, 0, 0),
    ".": (0, 0, 0, 0, 1),
    "/": (1, 1, 2, 4, 4),
    ":": (0, 1, 0, 1, 0),
    "?": (7, 1, 2, 0, 2),
    "°": (2, 5, 2, 0, 0),
    "—": (0, 0, 7, 0, 0),
    "…": (0, 0, 0, 0, 21),
}


def bitmap_glyphs(text):
    for char in text.upper():
        rows = GLYPHS.get(char, GLYPHS["?"])
        yield rows, max(rows).bit_length() or 2


def bitmap_width(text):
    return max(0, sum(width + 1 for _, width in bitmap_glyphs(text)) - 1)


def draw_bitmap_text(draw, text, x, y, scale, color, *, row_scale=None):
    if row_scale is None:
        row_scale = scale
    for rows, width in bitmap_glyphs(text):
        for row, bits in enumerate(rows):
            top = y + row * row_scale
            for column in range(width):
                if bits & (1 << (width - column - 1)):
                    left = x + column * scale
                    draw.rectangle((left, top, left + scale - 1, top + row_scale - 1), fill=color)
        x += (width + 1) * scale


def fit_condition(condition, width=PIXELS - 4):
    text = " ".join(condition.split())
    if bitmap_width(text) <= width:
        return text
    while bitmap_width(text.rstrip() + "…") > width:
        text = text[:-1]
    return text.rstrip() + "…"


def render_alert(alert):
    frame = Image.new("RGB", (PIXELS, PIXELS), "#0c1820")
    draw = ImageDraw.Draw(frame)
    width = PIXELS - 8
    app, preview = (
        "".join(char for char in unicodedata.normalize("NFKD", text)
                if not unicodedata.combining(char))
        for text in (alert.app, alert.preview)
    )
    title_x = 4
    if alert.icon:
        for index, pixel in enumerate(alert.icon):
            if pixel:
                color = ((pixel >> 5) * 255 // 7, ((pixel >> 2) & 7) * 255 // 7, (pixel & 3) * 255 // 3)
                draw.point((4 + index % ICON_SIZE, 6 + index // ICON_SIZE), fill=color)
        title_x += ICON_SIZE + 3
    title = fit_condition(app, PIXELS - 4 - title_x)
    draw_bitmap_text(draw, title, title_x, 7, 1, alert.accent, row_scale=2)
    divider = tuple((channel + 32) // 3 for channel in alert.accent)
    draw.line((4, 21, 59, 21), fill=divider)

    remaining = preview or "New alert"
    for y in (27, 35, 43, 51):
        if not remaining:
            break
        if y == 51 or bitmap_width(remaining) <= width:
            line = fit_condition(remaining, width)
            remaining = ""
        else:
            end = 1
            while bitmap_width(remaining[:end + 1]) <= width:
                end += 1
            last_space = remaining.rfind(" ", 0, end + 1)
            if last_space > 0:
                end = last_space
            line, remaining = remaining[:end], remaining[end:].lstrip()
        draw_bitmap_text(draw, line, 4, y, 1, "#edfafb")
    return frame


def render_page(page, now, readings=SAMPLE_READINGS, status=None, *, weather=None):
    frame = Image.new("RGB", (PIXELS, PIXELS), (0, 0, 0))
    draw = ImageDraw.Draw(frame)
    white = "#edfafb"
    dim = "#90aab6"
    accent = "#55e1c2"
    yellow = "#ffca65"

    def center(text, y, scale, color, *, row_scale=None):
        x = (PIXELS - bitmap_width(text) * scale) // 2
        draw_bitmap_text(draw, text, x, y, scale, color, row_scale=row_scale)

    if PAGE_ALIASES.get(page, page) == CLOCK_WEATHER_PAGE:
        time = now.strftime("%I:%M").lstrip("0")
        center(time, 5, 3, white, row_scale=4)
        center(f"{now:%p}  {now:%a %b} {now.day}", 29, 1, white)
        draw.line((4, 38, 59, 38), fill="#28404b")

        if weather is None:
            center(status or "LOADING", 49, 1, dim)
        else:
            current, low, high = (
                "—" if value is None else str(value)
                for value in (weather.current, weather.low, weather.high)
            )
            temperature = f"{current}°F"
            if weather.is_forecast:
                temperature = f"FCST {temperature}"
            center(temperature, 42, 1, dim)
            center(f"L {low}°   H {high}°", 49, 1, dim)
            center(fit_condition(weather.condition), 56, 1, dim)
    elif page == IMAGE_PAGE:
        center("UPLOAD IMAGE", 29, 1, dim)
    elif page == MUSIC_PAGE:
        draw.ellipse((10, 10, 53, 53), fill="#555555")
    else:
        center("PC STATS", 3, 2, accent)
        draw.line((4, 15, 59, 15), fill="#28404b")
        if status:
            center(status, 32, 1, yellow)
        else:
            for index, (label, value) in enumerate(zip(TELEMETRY_LABELS, readings)):
                y = 21 + 11 * index
                draw_bitmap_text(draw, label, 4, y, 1, dim)
                draw_bitmap_text(draw, value, 60 - bitmap_width(value), y, 1, white)

    return frame


class MatrixApp:
    """Run the display app with a frame sink and a millisecond scheduler."""

    def __init__(self, show_frame, schedule, cancel, page=CLOCK_WEATHER_PAGE, telemetry=None):
        self.show_frame = show_frame
        self.schedule = schedule
        self.cancel = cancel
        self.page_index = PAGES.index(PAGE_ALIASES.get(page, page))
        self.telemetry = telemetry
        self.weather = WeatherSource()
        self.media = MediaPages()
        self.refresh_timer = None
        self.alert_timer = None
        self.alerts = deque(maxlen=3)
        if telemetry is not None:
            telemetry.set_visible(PAGES[self.page_index] == TELEMETRY_PAGE)

    def refresh(self):
        now = datetime.now()
        page = PAGES[self.page_index]
        if page == CLOCK_WEATHER_PAGE:
            self.weather.refresh_if_due()
        delay_ms = self.draw_page(now)
        if self.telemetry is not None:
            if page == TELEMETRY_PAGE:
                self.telemetry.request_readings()
            elif page == MUSIC_PAGE:
                self.media.request_music(self.telemetry.send, monotonic())
        self.refresh_timer = self.schedule(delay_ms, self.refresh)

    def change_page(self, step):
        page_index = (self.page_index + step) % len(PAGES)
        if page_index == self.page_index:
            return
        self.page_index = page_index
        self.media.next_request = 0
        if self.alert_timer is not None:
            return
        if self.telemetry is not None:
            self.telemetry.set_visible(PAGES[page_index] == TELEMETRY_PAGE)
        if self.refresh_timer is not None:
            self.cancel(self.refresh_timer)
        self.refresh()

    def show_alert(self, alert):
        self.alerts.append(alert)
        if self.alert_timer is not None:
            return
        if self.refresh_timer is not None:
            self.cancel(self.refresh_timer)
            self.refresh_timer = None
        if self.telemetry is not None:
            self.telemetry.set_visible(False)
        self.advance_alert()

    def advance_alert(self):
        if self.alerts:
            self.show_frame(render_alert(self.alerts.popleft()), "Phone notification")
            self.alert_timer = self.schedule(ALERT_DURATION_MS, self.advance_alert)
            return

        self.alert_timer = None
        if self.telemetry is not None:
            self.telemetry.set_visible(PAGES[self.page_index] == TELEMETRY_PAGE)
        self.refresh()

    def draw_page(self, now):
        page = PAGES[self.page_index]
        caption = f"{self.page_index + 1}/{len(PAGES)}  {page}"
        readings, status = SAMPLE_READINGS, None
        weather = None
        if page == CLOCK_WEATHER_PAGE:
            weather, status = self.weather.display
            caption += "  ·  College Park, MD (NWS)"
        elif page == TELEMETRY_PAGE:
            if self.telemetry is None:
                caption += "  ·  Sample data"
            else:
                readings, status = self.telemetry.display_values()
        elif page == MUSIC_PAGE:
            self.show_frame(self.media.music.render(monotonic()), caption)
            return 50
        elif page == IMAGE_PAGE:
            frame, delay = self.media.image_frame(monotonic())
            self.show_frame(frame if frame is not None else render_page(page, now), caption)
            return delay
        self.show_frame(render_page(page, now, readings, status, weather=weather), caption)
        return 1000


def start_bluetooth(telemetry, change_page, show_alert, media, *, pair=False):
    """Export the matrix service on a powered BlueZ adapter."""
    import dbus
    import dbus.service
    from dbus.mainloop.glib import DBusGMainLoop

    properties = "org.freedesktop.DBus.Properties"
    object_manager = "org.freedesktop.DBus.ObjectManager"
    gatt_manager = "org.bluez.GattManager1"
    advertising_manager = "org.bluez.LEAdvertisingManager1"
    service_interface = "org.bluez.GattService1"
    characteristic_interface = "org.bluez.GattCharacteristic1"
    advertisement_interface = "org.bluez.LEAdvertisement1"
    app_path = "/org/ledmatrix/telemetry"
    service_path = f"{app_path}/service"
    characteristic_path = f"{service_path}/data"
    page_control_path = f"{service_path}/page"
    media_path = f"{service_path}/media"
    phone_alert_path = f"{service_path}/phone"
    styled_alert_path = f"{service_path}/styled_alert"
    advertisement_path = "/org/ledmatrix/advertisement"

    class ExportedObject(dbus.service.Object):
        def __init__(self, path, interface, values):
            super().__init__(bus, path)
            self.interface = interface
            self.values = values

        @dbus.service.method(properties, in_signature="s", out_signature="a{sv}")
        def GetAll(self, interface):
            return self.values if interface == self.interface else {}

    class Application(dbus.service.Object):
        @dbus.service.method(object_manager, out_signature="a{oa{sa{sv}}}")
        def GetManagedObjects(self):
            return {
                service_path: {service.interface: service.values},
                characteristic_path: {characteristic.interface: characteristic.values},
                page_control_path: {page_control.interface: page_control.values},
                phone_alert_path: {phone_alert.interface: phone_alert.values},
                styled_alert_path: {styled_alert.interface: styled_alert.values},
                media_path: {media_control.interface: media_control.values},
            }

    class NotPermitted(dbus.DBusException):
        _dbus_error_name = "org.bluez.Error.NotPermitted"

    class InvalidLength(dbus.DBusException):
        _dbus_error_name = "org.bluez.Error.InvalidValueLength"

    class InvalidPacket(dbus.DBusException):
        _dbus_error_name = "org.bluez.Error.Failed"

    class WriteCharacteristic(ExportedObject):
        def __init__(self, path, uuid, flags, size, receive, *, max_size=None):
            super().__init__(path, characteristic_interface, {
                "UUID": uuid,
                "Service": dbus.ObjectPath(service_path),
                "Flags": dbus.Array(flags, signature="s"),
            })
            self.min_size = size
            self.max_size = size if max_size is None else max_size
            self.receive = receive

        @dbus.service.method(
            characteristic_interface, in_signature="aya{sv}", byte_arrays=True,
            sender_keyword="sender",
        )
        def WriteValue(self, value, options, sender):
            if sender != bluez or options.get("offset", 0) or options.get("prepare-authorize"):
                raise NotPermitted()
            if not self.min_size <= len(value) <= self.max_size:
                raise InvalidLength()
            try:
                self.receive_packet(value, options)
            except ValueError as error:
                raise InvalidPacket(str(error)) from error

        def receive_packet(self, value, _options):
            self.receive(value)

    class MediaCharacteristic(WriteCharacteristic):
        def receive_packet(self, value, options):
            peer = options.get("device")
            if not peer:
                raise NotPermitted()
            self.receive(peer, bytes(value))

    class AlertCharacteristic(WriteCharacteristic):
        def __init__(self, path, uuid, receiver):
            super().__init__(path, uuid, ["encrypt-write"], MIN_CHUNK_SIZE, show_alert, max_size=MAX_CHUNK_SIZE)
            self.receiver = receiver

        def receive_packet(self, value, options):
            peer = options.get("device")
            if not peer:
                raise NotPermitted()
            alert = self.receiver.receive(peer, bytes(value))
            if alert is not None:
                self.receive(alert)

    class TelemetryCharacteristic(WriteCharacteristic):
        @dbus.service.signal(properties, signature="sa{sv}as")
        def PropertiesChanged(self, interface, changed, invalidated):
            pass

        def send_request(self, packet):
            self.PropertiesChanged(self.interface, {"Value": dbus.ByteArray(packet)}, [])

        @dbus.service.method(characteristic_interface, sender_keyword="sender")
        def StartNotify(self, sender):
            if sender != bluez:
                raise NotPermitted()
            telemetry.send = self.send_request

        @dbus.service.method(characteristic_interface, sender_keyword="sender")
        def StopNotify(self, sender):
            if sender != bluez:
                raise NotPermitted()
            telemetry.send = None
            telemetry.pending = None

    def receive_page_command(packet):
        version, step = PAGE_COMMAND.unpack(packet)
        if version != PROTOCOL_VERSION or step not in (-1, 1):
            raise ValueError("Invalid page command")
        change_page(step)

    class Advertisement(ExportedObject):
        @dbus.service.method(advertisement_interface)
        def Release(self):
            pass

    def registration_failed(error):
        print(f"Bluetooth telemetry unavailable: {error}", file=sys.stderr)

    def advertise():
        advertising.RegisterAdvertisement(
            advertisement_path, {}, reply_handler=lambda: None,
            error_handler=registration_failed,
        )

    bus = None
    try:
        bus = dbus.SystemBus(private=True, mainloop=DBusGMainLoop())
        bluez = bus.get_name_owner("org.bluez")
        objects = dbus.Interface(bus.get_object(bluez, "/"), object_manager).GetManagedObjects()
        adapter_path = next((
            path for path, interfaces in objects.items()
            if gatt_manager in interfaces and advertising_manager in interfaces
            and interfaces.get("org.bluez.Adapter1", {}).get("Powered")
        ), None)
        if adapter_path is None:
            raise RuntimeError("No powered Bluetooth LE adapter with peripheral support")

        adapter = bus.get_object(bluez, adapter_path)
        advertising = dbus.Interface(adapter, advertising_manager)
        service = ExportedObject(service_path, service_interface, {
            "UUID": SERVICE_UUID, "Primary": dbus.Boolean(True),
        })
        characteristic = TelemetryCharacteristic(
            characteristic_path, TELEMETRY_UUID,
            ["notify", "encrypt-notify", "encrypt-write"], RESPONSE.size, telemetry.receive,
        )
        page_control = WriteCharacteristic(
            page_control_path, PAGE_CONTROL_UUID, ["encrypt-write"],
            PAGE_COMMAND.size, receive_page_command,
        )
        phone_alert = AlertCharacteristic(phone_alert_path, NOTIFICATION_UUID, AlertReceiver())
        styled_alert = AlertCharacteristic(styled_alert_path, STYLED_NOTIFICATION_UUID, AlertReceiver(STYLED_VERSION))
        media_control = MediaCharacteristic(
            media_path, MEDIA_UUID, ["encrypt-write"], CHUNK.size + 1,
            media.receive, max_size=MAX_WRITE,
        )
        Application(bus, app_path)
        Advertisement(advertisement_path, advertisement_interface, {
            "Type": "peripheral",
            "ServiceUUIDs": dbus.Array([SERVICE_UUID], signature="s"),
        })
        dbus.Interface(adapter, gatt_manager).RegisterApplication(
            app_path, {}, reply_handler=advertise, error_handler=registration_failed,
        )
    except (dbus.DBusException, RuntimeError) as error:
        if bus is not None:
            bus.close()
        raise RuntimeError(str(error)) from error

    pairing = None
    if pair:
        try:
            from pairing_agent import TerminalPairingAgent

            pairing = TerminalPairingAgent(bus, bluez, adapter_path)
            pairing.start()
        except (ImportError, OSError, dbus.DBusException) as error:
            if pairing is not None:
                pairing.close()
                pairing = None
            print(f"Bluetooth pairing is unavailable: {error}", file=sys.stderr)
    return bus, pairing


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page", choices=(*PAGES, *PAGE_ALIASES), default=CLOCK_WEATHER_PAGE)
    parser.add_argument(
        "--led-gpio-mapping", default="regular", help="GPIO mapping for your matrix adapter"
    )
    parser.add_argument("--pair", action="store_true", help="Approve new Bluetooth devices in this terminal")
    args = parser.parse_args()
    if args.pair and not sys.stdin.isatty():
        parser.error("--pair requires an interactive terminal")

    from gi.repository import GLib
    from rgbmatrix import RGBMatrix, RGBMatrixOptions

    options = RGBMatrixOptions()
    options.rows = PIXELS
    options.cols = PIXELS
    options.chain_length = 1
    options.parallel = 1
    options.hardware_mapping = args.led_gpio_mapping
    options.brightness = 40
    matrix = RGBMatrix(options=options)
    loop = GLib.MainLoop()
    telemetry = TelemetryReceiver()
    bus = None
    pairing = None

    def show_frame(frame, _caption):
        matrix.SetImage(frame)

    def schedule(delay_ms, callback):
        return GLib.timeout_add(delay_ms, callback)

    app = MatrixApp(show_frame, schedule, GLib.source_remove, args.page, telemetry)

    try:
        try:
            bus, pairing = start_bluetooth(telemetry, app.change_page, app.show_alert, app.media, pair=args.pair)
        except (ImportError, RuntimeError) as error:
            print(f"Bluetooth telemetry unavailable: {error}", file=sys.stderr)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGINT, loop.quit)
        GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, loop.quit)
        app.refresh()
        loop.run()
    except KeyboardInterrupt:
        pass
    finally:
        if pairing is not None:
            pairing.close()
        if bus is not None:
            bus.close()
        matrix.Clear()


if __name__ == "__main__":
    main()
