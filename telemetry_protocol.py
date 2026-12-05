"""Bluetooth packet definitions shared by the Pi app and Windows sender."""

from struct import Struct


SERVICE_UUID = "d26e63c7-5dea-448c-8aba-3bfb56c6f450"
TELEMETRY_UUID = "d26e63c7-5dea-448c-8aba-3bfb56c6f451"
PAGE_CONTROL_UUID = "d26e63c7-5dea-448c-8aba-3bfb56c6f452"
PROTOCOL_VERSION = 1
REQUEST = Struct("<BI")
RESPONSE = Struct("<BIBBBhII")
PAGE_COMMAND = Struct("<Bb")
TELEMETRY_TIMEOUT = 5
