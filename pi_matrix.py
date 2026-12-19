"""Raspberry Pi application for a single 64 × 64 HUB75 panel."""

import argparse
import os
import signal

from datetime import datetime
from pathlib import Path
from time import monotonic

from bluetooth_server import start_bluetooth
from display import draw_clock_weather, draw_image_prompt, draw_telemetry
from media_pages import MediaPages
from protocol import PIXELS, PROTOCOL_VERSION, REQUEST, RESPONSE, TELEMETRY_TIMEOUT
from weather import WeatherSource


CLOCK_WEATHER_PAGE = "Clock & Weather"
TELEMETRY_PAGE = "PC Telemetry"
IMAGE_PAGE = "Image"
PAGES = (CLOCK_WEATHER_PAGE, TELEMETRY_PAGE, IMAGE_PAGE)


def percentage(value):
    return "—" if value == 255 else f"{value}%"


class TelemetryReceiver:
    """Track the current display session and match replies to requests."""

    def __init__(self):
        self.send = None
        self.request_id = 0
        self.reset()

    def reset(self):
        # Ignore replies from before a page change.
        self.last_update = monotonic()
        self.readings = None
        self.request_time = None

    def request_readings(self):
        if self.send is None:
            return
        now = monotonic()
        if self.request_time is not None and now - self.request_time < TELEMETRY_TIMEOUT:
            return
        self.request_id = (self.request_id + 1) % (2 ** 32)
        self.request_time = now
        self.send(REQUEST.pack(PROTOCOL_VERSION, self.request_id))

    def receive(self, packet):
        if self.request_time is None or len(packet) != RESPONSE.size:
            return
        version, request_id, cpu, ram, gpu, temperature, used, total = RESPONSE.unpack(packet)
        now = monotonic()
        if version != PROTOCOL_VERSION or request_id != self.request_id:
            return
        if now - self.request_time >= TELEMETRY_TIMEOUT:
            return

        # The PC reserves 255, -32768 and 0xffffffff for unavailable sensors.
        degrees = "—" if temperature == -32768 else f"{temperature / 10:.0f}°C"
        vram = "—" if 0xFFFFFFFF in (used, total) else f"{used / 1024:.1f}/{total / 1024:.0f}G"
        self.readings = (percentage(cpu), percentage(ram), f"{percentage(gpu)} {degrees}", vram)
        self.last_update = now
        self.request_time = None

    def display_values(self):
        if monotonic() - self.last_update >= TELEMETRY_TIMEOUT:
            return None, "PC OFFLINE"
        if self.readings is None:
            return None, "WAITING FOR PC"
        return self.readings, None


class MatrixApp:
    def __init__(self, matrix, glib, page=CLOCK_WEATHER_PAGE):
        self.matrix = matrix
        self.glib = glib
        self.page_index = PAGES.index(page)
        self.telemetry = TelemetryReceiver()
        self.weather = WeatherSource()
        self.media = MediaPages()
        self.timer = None

    def refresh(self):
        page = PAGES[self.page_index]
        delay = 1000

        if page == CLOCK_WEATHER_PAGE:
            weather, status = self.weather.get_reading()
            frame = draw_clock_weather(datetime.now(), weather, status)
        elif page == TELEMETRY_PAGE:
            self.telemetry.request_readings()
            readings, status = self.telemetry.display_values()
            frame = draw_telemetry(readings, status)
        elif page == IMAGE_PAGE:
            frame, delay = self.media.image_frame(monotonic())
            if frame is None:
                frame = draw_image_prompt()

        self.matrix.SetImage(frame)
        self.timer = self.glib.timeout_add(delay, self.refresh)

    def change_page(self, step):
        self.page_index = (self.page_index + step) % len(PAGES)
        if self.timer is not None:
            self.glib.source_remove(self.timer)
        self.telemetry.reset()
        self.refresh()


def open_matrix(options):
    from rgbmatrix import RGBMatrix

    # The C++ driver writes startup suggestions directly to stderr.
    saved = os.dup(2)
    try:
        with open(os.devnull, "w") as quiet:
            os.dup2(quiet.fileno(), 2)
            return RGBMatrix(options=options)
    finally:
        os.dup2(saved, 2)
        os.close(saved)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--page", choices=PAGES, default=CLOCK_WEATHER_PAGE)
    args = parser.parse_args()

    from gi.repository import GLib
    from rgbmatrix import RGBMatrixOptions

    options = RGBMatrixOptions()
    options.rows = PIXELS
    options.cols = PIXELS
    options.chain_length = 1
    options.parallel = 1
    options.hardware_mapping = "regular"
    options.brightness = 40
    # The Pi's onboard audio uses the same hardware as the LED pulses.
    if Path("/sys/module/snd_bcm2835").exists():
        options.disable_hardware_pulsing = True
    matrix = open_matrix(options)
    loop = GLib.MainLoop()
    app = MatrixApp(matrix, GLib, args.page)

    bus = start_bluetooth(app)
    try:
        for sig in (signal.SIGINT, signal.SIGTERM):
            GLib.unix_signal_add(GLib.PRIORITY_DEFAULT, sig, loop.quit)
        app.refresh()
        loop.run()
    finally:
        if bus is not None:
            bus.close()
        matrix.Clear()


if __name__ == "__main__":
    main()
