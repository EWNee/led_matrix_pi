"""Reassemble bounded phone alerts from acknowledged Bluetooth LE writes."""

from time import monotonic
from typing import NamedTuple


NOTIFICATION_UUID = "d26e63c7-5dea-448c-8aba-3bfb56c6f453"
VERSION = 1
MIN_CHUNK_SIZE = 3
MAX_CHUNK_SIZE = 20
FINAL_CHUNK = 0x80
MAX_APP_BYTES = 32
MAX_PREVIEW_BYTES = 72
MAX_MESSAGE_BYTES = 1 + MAX_APP_BYTES + MAX_PREVIEW_BYTES
TRANSFER_TIMEOUT = 10


class PhoneAlert(NamedTuple):
    app: str
    preview: str


class AlertReceiver:
    def __init__(self):
        self.transfers = {}

    def receive(self, peer, chunk):
        now = monotonic()
        for device, (started, _, _) in tuple(self.transfers.items()):
            if now - started >= TRANSFER_TIMEOUT:
                del self.transfers[device]

        transfer = self.transfers.pop(peer, None)
        if not MIN_CHUNK_SIZE <= len(chunk) <= MAX_CHUNK_SIZE or chunk[0] != VERSION:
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
        if sequence != expected or len(data) > MAX_MESSAGE_BYTES:
            raise ValueError("Invalid phone alert sequence or length")
        if not final:
            self.transfers[peer] = (started, expected + 1, data)
            return None

        app_end = 1 + data[0]
        if not 1 < app_end <= min(1 + MAX_APP_BYTES, len(data)):
            raise ValueError("Invalid phone alert app length")
        if len(data) - app_end > MAX_PREVIEW_BYTES:
            raise ValueError("Invalid phone alert preview length")
        app = " ".join(data[1:app_end].decode("utf-8").split())
        if not app:
            raise ValueError("Missing phone alert app name")
        preview = " ".join(data[app_end:].decode("utf-8").split())
        return PhoneAlert(app, preview)
