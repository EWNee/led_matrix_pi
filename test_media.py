import unittest
from unittest.mock import Mock
import zlib

from media_pages import MediaPages, decode_image
from protocol import FRAME_SIZE, FRAME_TIME, MAX_FRAMES, chunks
from pi_matrix import MatrixApp, TELEMETRY_PAGE, IMAGE_PAGE, CLOCK_WEATHER_PAGE, PAGES


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.pages = MediaPages()

    def send(self, payload):
        for packet in chunks(payload, 20):
            self.pages.receive('pc', packet)

    def test_gif_loop_and_atomic_replacement(self):
        data = FRAME_TIME.pack(100) + b'\xe0' * 4096 + FRAME_TIME.pack(150) + b'\x03' * 4096
        payload = zlib.compress(data)
        self.send(payload)
        for seconds, expected in ((0, (255, 0, 0)), (0.12, (0, 0, 255)), (0.26, (255, 0, 0))):
            frame, _ = self.pages.image_frame(self.pages.started + seconds)
            self.assertEqual(frame.getpixel((0, 0)), expected)
        first, second, *_ = chunks(payload, 20)
        self.pages.receive('pc', first)
        with self.assertRaises(ValueError):
            self.pages.receive('other', second)
        with self.assertRaises(ValueError):
            self.send(payload[:-1])
        self.assertEqual(len(self.pages.frames), 2)
        with self.assertRaises(ValueError):
            decode_image(zlib.compress(bytes(FRAME_SIZE * (MAX_FRAMES + 1))))

    def test_page_refresh(self):
        matrix, glib = Mock(), Mock()
        app = MatrixApp(matrix, glib, TELEMETRY_PAGE)
        app.weather.get_reading = Mock(return_value=(None, "LOADING"))
        app.refresh()
        for page in (IMAGE_PAGE, CLOCK_WEATHER_PAGE, TELEMETRY_PAGE):
            app.change_page(1)
            self.assertEqual(PAGES[app.page_index], page)
        self.assertEqual(glib.source_remove.call_count, 3)
        self.assertEqual([c.args[0] for c in glib.timeout_add.call_args_list], [1000, 250, 1000, 1000])
        for call in matrix.SetImage.call_args_list:
            self.assertEqual(call.args[0].size, (64, 64))

    def test_missing_start(self):
        with self.assertRaises(ValueError):
            self.pages.receive('pc', list(chunks(bytes(30), 20))[1])
