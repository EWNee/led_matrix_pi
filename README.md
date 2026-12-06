# Raspberry Pi LED Matrix

Display the clock and live College Park weather together, or switch to Windows
PC telemetry on one 64 × 64 HUB75 panel. Clone this repository onto the Raspberry Pi.

The [Windows companion repository](https://github.com/EWNee/led_matrix_simulator)
contains the desktop simulator and Bluetooth telemetry sender. For Windows
setup, see its README. Keep the `led_matrix_pi` and `led_matrix_simulator`
checkouts side by side on the PC so the companion can use this repository's
renderer and Bluetooth packet definitions.

| File | Purpose |
| --- | --- |
| `pi_matrix.py` | Drawing, page state, weather retrieval, Bluetooth receiver, and matrix output |
| `telemetry_protocol.py` | Bluetooth service UUIDs and request/reply packet definitions |
| `requirements.txt` | Pinned upstream revision of the matrix driver |
| `.gitignore` | Excludes local environments, caches, and environment secrets from Git |

## Install on the Pi

Use Raspberry Pi OS with Python 3.11 or newer. Clone this repository, then
run the following commands inside its directory.

```bash
sudo apt update
sudo apt install curl git build-essential ninja-build python3-dev python3-pil python3-gi python3-dbus bluez
```

Install `uv` once on the Pi. If you already have `uv`, skip this block.

```bash
curl -LsSf https://astral.sh/uv/install.sh | sh
export PATH="$HOME/.local/bin:$PATH"
```

```bash
uv venv --python /usr/bin/python3 --system-site-packages --allow-existing .venv
uv pip sync --python .venv/bin/python requirements.txt
```

The virtual environment uses the Pi's prebuilt Pillow, GLib, and D-Bus packages.
`python3-pil` supplies both Pillow and the matching `Imaging.h` header the
driver needs. The driver builds from its pinned Git revision on the first
install. Its build backend downloads a CMake wheel when required, so you can
skip the APT `cmake` package. `uv` caches the built driver wheel for later
installs on the same Pi while the revision and Python version match.
[Driver build instructions](https://github.com/hzeller/rpi-rgb-led-matrix#python-support) · [uv cache documentation](https://docs.astral.sh/uv/concepts/cache/)

Check the dependencies before launching the panel.

```bash
.venv/bin/python -c 'import dbus, PIL; from gi.repository import GLib; from rgbmatrix import RGBMatrix'
```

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
sudo .venv/bin/python pi_matrix.py --led-gpio-mapping regular --page "Clock & Weather"
sudo .venv/bin/python pi_matrix.py --led-gpio-mapping regular --page "PC Telemetry"
```

The app opens on Clock & Weather by default. The previous `--page Clock` and
`--page Weather` arguments also open the combined page. Use the Windows
companion to switch pages over Bluetooth. Physical joystick input is still to be implemented.
Press Ctrl+C to clear the panel and exit. Physical panel output and the
Bluetooth connection require hardware testing.

## Weather

The Clock & Weather page uses the National Weather Service for College Park
Airport observations and the next available overnight low and daytime high. If
the airport report is unavailable or missing its temperature or condition, the
page uses the first hourly forecast for College Park when available and marks
the temperature `FCST`. Temperatures are in Fahrenheit. Requests run every ten
minutes while the page is visible. If the page cannot load weather, it shows
`NO DATA` and retries after one minute.
[NWS API documentation](https://www.weather.gov/documentation/services-web-api)

## Bluetooth page controls and telemetry

Enable Bluetooth with `bluetoothctl power on`. For first-time pairing, open
`bluetoothctl` in another terminal and enter the following commands. Keep
that terminal open to handle the pairing prompt.

```text
agent on
default-agent
pairable on
```

Start the Pi app on any page and run `Launch-PC-Telemetry.cmd` from the Windows
companion repository. Click the LED Matrix icon in the Windows notification
area and use **Previous** or **Next**. The controls switch between Clock & Weather
and PC Telemetry.

The Pi advertises the service while its app runs and requests readings once per
second while PC Telemetry is visible. After five seconds without a valid reply
the panel shows `PC OFFLINE`. Unavailable measurements appear as dashes.

The Bluetooth service UUID is `d26e63c7-5dea-448c-8aba-3bfb56c6f450`.
Telemetry uses characteristic `d26e63c7-5dea-448c-8aba-3bfb56c6f451`.
Page commands use `d26e63c7-5dea-448c-8aba-3bfb56c6f452`.
Both characteristics require an encrypted connection for writes.

| Packet | Little-endian struct format | Fields |
| --- | --- | --- |
| Pi request notification | `<BI` | Version 1, request ID |
| PC reply with write response | `<BIBBBhII` | Version 1, matching request ID, CPU %, RAM %, GPU %, GPU temperature in tenths of a degree Celsius, VRAM used in MiB, VRAM total in MiB |
| PC page command with write response | `<Bb` | Version 1, signed step (`-1` for previous, `1` for next) |

Unavailable values use `255` for percentages, `-32768` for temperature, and
`4294967295` for VRAM. Each request expires after five seconds.

## Update

Stop the app with Ctrl+C, then run these commands in the repository directory.

```bash
git pull --ff-only
uv pip sync --python .venv/bin/python requirements.txt
```

If you originally set up the project with `pip`, run the installation steps
above once after pulling the update. The sync removes the old virtual
environment copy of Pillow so Python imports the OS copy.

Restart the app with your page and GPIO mapping arguments.
