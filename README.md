# Raspberry Pi LED Matrix

Display the clock and live College Park weather together, or switch to Windows
PC telemetry, Windows media playback and uploaded images/GIFs on one 64 × 64 HUB75 panel. Clone this repository onto the Raspberry Pi.

The [Windows companion repository](https://github.com/EWNee/led_matrix_simulator)
contains the desktop simulator and Bluetooth telemetry sender. For Windows
setup, see its README. Keep the `led_matrix_pi` and `led_matrix_simulator`
checkouts side by side on the PC so the companion can use this repository's
renderer and Bluetooth packet definitions.

| File | Purpose |
| --- | --- |
| `pi_matrix.py` | Drawing, page state, weather retrieval, Bluetooth receiver, and matrix output |
| `telemetry_protocol.py` | Bluetooth service UUIDs and request/reply packet definitions |
| `media_protocol.py` | Shared packet formats for music and uploads |
| `media_pages.py`, `music_display.py` | Transfer assembly, GIF playback and animated album art |
| `phone_notifications.py` | Bluetooth phone alert format and validation |
| `pairing_agent.py` | First-time Bluetooth pairing prompts in the Pi terminal |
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
sudo .venv/bin/python pi_matrix.py --led-gpio-mapping regular --page "Now Playing"
sudo .venv/bin/python pi_matrix.py --led-gpio-mapping regular --page Image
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

For first-time pairing, run the matrix app from an interactive terminal on the
Pi or in an SSH session. The Bluetooth adapter needs to be powered on.

```bash
sudo .venv/bin/python pi_matrix.py --pair
```

Start pairing from the phone or PC within two minutes. If both sides show a
code, make sure they match and type `yes` in the Pi terminal. If the phone or PC
asks for a code, enter the one shown in the Pi terminal. The matrix keeps
running after the pairing window closes. Launch normally for devices that are
already paired.

Run `Launch-PC-Telemetry.cmd` from the Windows companion repository. Click the
LED Matrix icon in the Windows notification area and use **Previous** or
**Next** to cycle through Clock & Weather, PC Telemetry, Now Playing and Image.
Update both Windows checkouts and the Pi checkout, then restart both apps.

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

## Music and images

**Now Playing** asks for the current Windows media session once per second
while visible. Start YouTube Music in a browser with Windows media controls.
The 52-pixel disc spins during playback and freezes on pause. The white title and
blue artist share one line that scrolls if needed. The progress bar fills when
the player reports a duration. Missing
art uses a generic record. No session or 15 seconds without updates shows only
a grey circle.

**Image** shows the most recent successful **Upload image or GIF…** from the
Windows tray controls. The Pi loops animated GIF frames locally. Content stays
in memory until replaced or the app restarts. No network share is needed.

Music requests use `<BBI` (version 1, type 1, cached cover CRC32) on the existing
telemetry notification characteristic. Media uses encrypted writes with response
to `d26e63c7-5dea-448c-8aba-3bfb56c6f455`. Each chunk starts with `<BBII`
(version, music=1 or image=2, byte offset, total bytes). Album art is 44 × 44 RGB,
sent only on cache misses. Image payloads are zlib-compressed sequences of
`<H` frame delay in milliseconds and 4096 RGB332 pixels per frame.

## Android phone notifications

Build or install the LED Matrix app from the `led_matrix_android` project in the
parent workspace. With the Pi app running in `--pair` mode, select **Find
matrix** on the phone, pick the Pi, and follow the pairing prompts on the phone
and in the Pi terminal. Use **Send test alert** to confirm reception.
Then enable notification access on the phone and select the apps to forward.

The panel shows the app name, its icon, and any available preview for four
seconds, then returns to the selected page. Android can set a header color
for each app or override it when a sender name or phrase matches. PC telemetry
requests pause while the alert is visible. The display keeps up to three
pending alerts and drops the oldest pending alert when the queue fills.

Phone alerts use encrypted writes with response to characteristic
`d26e63c7-5dea-448c-8aba-3bfb56c6f453` on the existing Bluetooth service.
Each write carries up to 20 bytes. The first byte is version `1` and the second
contains the zero-based chunk index in the low seven bits and the final-chunk
flag in the high bit. Concatenated chunk payloads contain the app name's byte
length, the UTF-8 app name (1–32 bytes), and the UTF-8 preview (0–72 bytes).
Incomplete transfers expire after ten seconds. The app can handle a connected
phone and PC when the Pi's Bluetooth stack accepts both links.

Styled alerts use the encrypted characteristic
`d26e63c7-5dea-448c-8aba-3bfb56c6f454` and version `2` in the same chunk
format. The payload is the app name length, icon length (`0` or `144`), three
RGB accent bytes, the UTF-8 app name, the UTF-8 preview, and the icon bytes.
The icon is a row-major 12 × 12 RGB332 bitmap with zero for transparency.
The original characteristic still handles alerts from older versions of the
Android app.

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
