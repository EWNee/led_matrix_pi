# Raspberry Pi LED Matrix

Display a clock, live College Park weather, or Windows PC telemetry on one
64 × 64 HUB75 panel. This directory is the repository to clone onto the Pi.

| File | Purpose |
| --- | --- |
| `pi_matrix.py` | Drawing, page state, weather retrieval, Bluetooth receiver, and matrix output |
| `telemetry_protocol.py` | Bluetooth service UUIDs and request/reply packet definitions |
| `requirements.txt` | Python dependencies, including the matrix driver built from its upstream repository |
| `.gitignore` | Excludes local environments, caches, and environment secrets from Git |

## Install on the Pi

Use Raspberry Pi OS with Python 3.11 or newer. Clone this repository, then
run the following commands inside its directory.

```bash
sudo apt update
sudo apt install git build-essential cmake ninja-build python3-dev python3-venv python3-gi python3-dbus bluez
python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install -r requirements.txt
```

The environment uses system site packages to access GLib and D-Bus. The
matrix driver builds on the Pi during installation. The dependency file
fetches the upstream driver's current default branch.
[Driver installation documentation](https://github.com/hzeller/rpi-rgb-led-matrix/tree/master/bindings/python)

## Hardware settings and launch

The project hardware is a Raspberry Pi 3 Model B Rev 1.2 and a WatangTech
64 × 64 P3.0 HUB75 panel (ASIN B0FCYCBN3L). The panel listing specifies
3 mm pitch, a 192 × 192 mm display, 1/32 scanning, and 5 V / 4 A power.
The application configures one 64 × 64 panel at 40% brightness.
[Panel listing](https://www.amazon.com/dp/B0FCYCBN3L)

The WatangTech adapter (ASIN B0FBKYYP15) is described by its seller as a
Seengreat RGB Matrix Adapter Board. Seengreat's documented Raspberry Pi
pinout matches the driver's `regular` mapping, including E on BCM 15,
clock on BCM 17, latch on BCM 4, and output enable on BCM 18. This makes
`regular` the expected mapping for this setup. The board's identity is
inferred from its product description and still needs confirmation against
the delivered board. The application already defaults to `regular`.
[Adapter documentation](https://seengreat.com/wiki/75/rgb-matrix-adapter-board),
[driver wiring documentation](https://github.com/hzeller/rpi-rgb-led-matrix/blob/master/wiring.md)

Use the panel's input HUB75 connector for the adapter ribbon cable.
Check the adapter's Pi-power selector against its instructions before
connecting power. Seengreat documents a default-enabled Pi power feed.
[Adapter connection instructions](https://seengreat.com/wiki/75/rgb-matrix-adapter-board)

Launch with the expected mapping and your chosen page.

```bash
sudo .venv/bin/python pi_matrix.py --led-gpio-mapping regular
sudo .venv/bin/python pi_matrix.py --led-gpio-mapping regular --page Weather
sudo .venv/bin/python pi_matrix.py --led-gpio-mapping regular --page "PC Telemetry"
```

Choose the page at launch. Physical joystick input is still to be implemented.
Press Ctrl+C to clear the panel and exit. Physical panel output and the
Bluetooth connection require hardware testing.

## Weather

The Weather page fetches College Park Airport's current temperature and
condition from the National Weather Service. It displays the next available
overnight low and daytime high. Temperatures are in Fahrenheit. Requests run
every ten minutes while the page is visible. Failed requests show `NO DATA`
and retry after one minute.
[NWS API documentation](https://www.weather.gov/documentation/services-web-api)

## Bluetooth telemetry

Enable Bluetooth with `bluetoothctl power on`. For first-time pairing, open
`bluetoothctl` in another terminal and enter the following commands. Keep
that terminal open to handle the pairing prompt.

```text
agent on
default-agent
pairable on
```

Run the Windows telemetry sender on the PC and select `PC Telemetry` on the
Pi. The Pi advertises the service while its app runs and requests readings
once per second while the telemetry page is visible. Replies require an
encrypted connection. After five seconds without a valid reply the panel
shows `PC OFFLINE`. Unavailable measurements appear as dashes.

The protocol uses service UUID `d26e63c7-5dea-448c-8aba-3bfb56c6f450` and
characteristic UUID `d26e63c7-5dea-448c-8aba-3bfb56c6f451`.

| Packet | Little-endian struct format | Fields |
| --- | --- | --- |
| Pi request notification | `<BI` | Version 1, request ID |
| PC reply with write response | `<BIBBBhII` | Version 1, matching request ID, CPU %, RAM %, GPU %, GPU temperature in tenths of a degree Celsius, VRAM used in MiB, VRAM total in MiB |

Unavailable values use `255` for percentages, `-32768` for temperature, and
`4294967295` for VRAM. Each request expires after five seconds.

## Update

Stop the app with Ctrl+C, then run these commands in the repository directory.

```bash
git pull --ff-only
.venv/bin/python -m pip install -r requirements.txt
```

Restart the app with your page and GPIO mapping arguments.
