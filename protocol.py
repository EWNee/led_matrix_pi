"""Bluetooth packet formats shared by the LED matrix and the PC."""

from struct import Struct

# Telemetry and page controls
SERVICE_UUID = "d26e63c7-5dea-448c-8aba-3bfb56c6f450"
TELEMETRY_UUID = "d26e63c7-5dea-448c-8aba-3bfb56c6f451"
PAGE_CONTROL_UUID = "d26e63c7-5dea-448c-8aba-3bfb56c6f452"
PROTOCOL_VERSION = 1
# Little-endian fields: B/b = unsigned/signed byte, h = signed short, I = unsigned 32-bit.
# Request: version, request ID.
REQUEST = Struct("<BI")
# Reply: version, ID, CPU/RAM/GPU percentages, temperature in tenths of C, VRAM used/total (MiB).
RESPONSE = Struct("<BIBBBhII")
# Page: version, signed step (-1 or +1).
PAGE_COMMAND = Struct("<Bb")
TELEMETRY_TIMEOUT = 5

# Image transfers
MEDIA_UUID = 'd26e63c7-5dea-448c-8aba-3bfb56c6f455'
MEDIA_VERSION = 1
IMAGE = 2
CHUNK = Struct('<BBII')  # version, kind, byte offset, total payload length
MAX_WRITE = 512
MAX_IMAGE_BYTES = 128 * 1024
PIXELS = 64
FRAME_TIME = Struct('<H')
FRAME_SIZE = FRAME_TIME.size + PIXELS * PIXELS
MAX_FRAMES = 120

# Each image pixel uses 3 red, 3 green and 2 blue bits.
RGB332 = []
for pixel in range(256):
    red = (pixel >> 5) * 255 // 7
    green = ((pixel >> 2) & 7) * 255 // 7
    blue = (pixel & 3) * 255 // 3
    RGB332.append((red, green, blue))


def chunks(payload, write_size):
    step = min(write_size, MAX_WRITE) - CHUNK.size
    for offset in range(0, len(payload), step):
        yield CHUNK.pack(MEDIA_VERSION, IMAGE, offset, len(payload)) + payload[offset:offset + step]
