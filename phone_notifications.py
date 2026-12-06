"""Reassemble bounded phone alerts from acknowledged Bluetooth LE writes."""

from time import monotonic
from typing import NamedTuple


NOTIFICATION_UUID = "d26e63c7-5dea-448c-8aba-3bfb56c6f453"
STYLED_NOTIFICATION_UUID = "d26e63c7-5dea-448c-8aba-3bfb56c6f454"
VERSION = 1
STYLED_VERSION = 2
MIN_CHUNK_SIZE = 3
MAX_CHUNK_SIZE = 20
FINAL_CHUNK = 0x80
MAX_APP_BYTES = 32
MAX_PREVIEW_BYTES = 72
ICON_SIZE = 12
ICON_BYTES = ICON_SIZE ** 2
DEFAULT_ACCENT = (85, 225, 194)
TRANSFER_TIMEOUT = 10


class PhoneAlert(NamedTuple):
    app: str
    preview: str
    accent: tuple[int, int, int] = DEFAULT_ACCENT
    icon: bytes = b""


class AlertReceiver:
    def __init__(self, version=VERSION):
        self.version = version
        self.transfers = {}

    def receive(self, peer, chunk):
        now = monotonic()
        for device, (started, _, _) in tuple(self.transfers.items()):
            if now - started >= TRANSFER_TIMEOUT:
                del self.transfers[device]

        transfer = self.transfers.pop(peer, None)
        if not MIN_CHUNK_SIZE <= len(chunk) <= MAX_CHUNK_SIZE or chunk[0] != self.version:
            raise ValueError("Invalid phone alert chunk")

        sequence = chunk[1] & 0x7F
        final = chunk[1] & FINAL_CHUNK
        if sequence == 0:
            started, expected, data = now, 0, b""
        elif transfer is not None:
            started, expected, data = transfer
        else:
            raise ValueError("Missing phone alert start")

        data += chunk[2:]
        max_length = MAX_APP_BYTES + MAX_PREVIEW_BYTES + (5 + ICON_BYTES if self.version == STYLED_VERSION else 1)
        if sequence != expected or len(data) > max_length:
            raise ValueError("Invalid phone alert sequence or length")
        if not final:
            self.transfers[peer] = (started, expected + 1, data)
            return None

        app_start, preview_end, accent = 1, len(data), DEFAULT_ACCENT
        if self.version == STYLED_VERSION:
            if len(data) < 5 or data[1] not in (0, ICON_BYTES):
                raise ValueError("Invalid phone alert icon length")
            app_start = 5
            preview_end -= data[1]
            accent = tuple(data[2:5])
        app_end = app_start + data[0]
        if not app_start < app_end <= min(app_start + MAX_APP_BYTES, preview_end):
            raise ValueError("Invalid phone alert app length")
        if preview_end - app_end > MAX_PREVIEW_BYTES:
            raise ValueError("Invalid phone alert preview length")
        app = " ".join(data[app_start:app_end].decode("utf-8").split())
        if not app:
            raise ValueError("Missing phone alert app name")
        preview = " ".join(data[app_end:preview_end].decode("utf-8").split())
        return PhoneAlert(app, preview, accent, data[preview_end:])
