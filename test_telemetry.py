import unittest
from unittest.mock import Mock

from pi_matrix import MatrixApp, TELEMETRY_PAGE, TelemetryReceiver
from protocol import REQUEST, RESPONSE


class TelemetryTests(unittest.TestCase):
    def test_wrong_size_then_valid_reply(self):
        receiver = TelemetryReceiver()
        receiver.send = Mock()
        receiver.request_readings()
        reply = RESPONSE.pack(1, receiver.request_id, 42, 12, 35, 520, 1024, 8192)
        receiver.receive(reply[:-1])
        receiver.receive(reply + b"extra")
        self.assertIsNone(receiver.readings)
        receiver.receive(reply)
        self.assertEqual(receiver.readings[0], "42%")

    def test_stale_reply_after_page_change(self):
        requests = []
        app = MatrixApp(Mock(), Mock(), TELEMETRY_PAGE)
        receiver = app.telemetry
        receiver.send = requests.append
        app.refresh()
        version, old_id = REQUEST.unpack(requests[-1])
        app.change_page(1)
        app.change_page(-1)
        _, fresh_id = REQUEST.unpack(requests[-1])
        receiver.receive(RESPONSE.pack(version, old_id, 99, 12, 35, 520, 1024, 8192))
        self.assertEqual(receiver.display_values(), (None, "WAITING FOR PC"))
        receiver.receive(RESPONSE.pack(version, fresh_id, 42, 12, 255, -32768, 1024, 8192))
        self.assertEqual(receiver.readings, ("42%", "12%", "— —", "1.0/8G"))
