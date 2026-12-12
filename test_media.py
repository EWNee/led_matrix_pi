import unittest
from unittest.mock import patch
import zlib

from media_pages import MediaPages, decode_image
from media_protocol import (
    COVER_SIZE, FRAME_SIZE, FRAME_TIME, IMAGE, MAX_FRAMES, MUSIC, MUSIC_REQUEST,
    chunks, decode_track, encode_track,
)
from pi_matrix import MatrixApp, MUSIC_PAGE, IMAGE_PAGE, PAGES


class MediaTests(unittest.TestCase):
    def setUp(self):
        self.pages = MediaPages()
        self.track = dict(title='A song', artist='Artist', playing=True, position=30,
                          duration=120, cover=bytes(i % 256 for i in range(COVER_SIZE)))

    def send(self, kind, payload, size=20):
        for packet in chunks(kind, payload, size):
            self.assertLessEqual(len(packet), min(size, 512))
            self.pages.receive('pc', packet)

    def test_play_pause_clear_and_cached_art(self):
        render = self.pages.music.render
        idle = render(0).tobytes()
        with patch('media_pages.monotonic', return_value=1):
            self.send(MUSIC, encode_track(self.track, 0))
        self.assertNotEqual(render(1).crop((10, 0, 54, 44)).tobytes(),
                            render(2).crop((10, 0, 54, 44)).tobytes())
        self.assertEqual(render(1).getpixel((15, 63)), (53, 195, 174))
        requests = []
        self.pages.request_music(requests.append, 2)
        self.pages.request_music(requests.append, 2.2)
        request, = requests
        _, _, checksum = MUSIC_REQUEST.unpack(request)
        self.track['playing'] = False
        payload = encode_track(self.track, checksum)
        self.assertLess(len(payload), 50)
        self.assertEqual(decode_track(payload, self.pages.cover), self.track)
        with patch('media_pages.monotonic', return_value=2):
            self.send(MUSIC, payload)
        self.assertEqual(render(2).tobytes(), render(10).tobytes())
        self.assertEqual(render(17).tobytes(), idle)
        self.send(MUSIC, encode_track(None, checksum))
        self.assertEqual(render(3).tobytes(), idle)

    def test_one_scrolling_line_and_late_cover(self):
        music = self.pages.music
        track = dict(self.track, title='A long song title', cover=b'\xff' * COVER_SIZE)
        music.update(track, 0)
        first = music.render(0)
        self.assertEqual(first.crop((0, 0, 64, 56)).getbbox(), (5, 1, 59, 55))
        self.assertEqual(first.crop((0, 55, 64, 62)).getbbox()[1::2], (1, 5))
        text = (0, 56, 64, 60)
        before = music.render(3).crop(text)
        self.assertNotEqual(first.crop(text).tobytes(), before.tobytes())
        colors = {color for _, color in before.getcolors()}
        self.assertIn((255, 255, 255), colors)
        self.assertIn((85, 170, 255), colors)
        music.update(dict(track, cover=b'\x80' * COVER_SIZE), 3)
        after = music.render(3)
        for point in ((32, 1), (32, 54), (5, 28), (58, 28)):
            self.assertEqual(after.getpixel(point), (255, 255, 255))
        for point in ((32, 2), (32, 53), (6, 28), (57, 28)):
            self.assertEqual(after.getpixel(point), (128, 128, 128))
        self.assertEqual(after.crop(text).tobytes(), before.tobytes())

    def test_music_without_importable_entrypoint(self):
        # Running pi_matrix.py directly loads it as __main__. After matrix setup
        # the unprivileged process may no longer be able to access the checkout.
        with patch.dict('sys.modules', {'pi_matrix': None}):
            self.send(MUSIC, encode_track(self.track, 0), size=180)
        self.assertEqual(self.pages.cover, self.track['cover'])

    def test_gif_loop_and_atomic_replacement(self):
        data = FRAME_TIME.pack(100) + b'\xe0' * 4096 + FRAME_TIME.pack(150) + b'\x03' * 4096
        payload = zlib.compress(data)
        self.send(IMAGE, payload)
        for seconds, expected in ((0, (255, 0, 0)), (0.12, (0, 0, 255)), (0.26, (255, 0, 0))):
            frame, _ = self.pages.image_frame(self.pages.started + seconds)
            self.assertEqual(frame.getpixel((0, 0)), expected)
        first, second, *_ = chunks(IMAGE, payload, 20)
        self.pages.receive('pc', first)
        with self.assertRaises(ValueError):
            self.pages.receive('other', second)
        with self.assertRaises(ValueError):
            self.send(IMAGE, payload[:-1])
        self.assertEqual(len(self.pages.frames), 2)
        with self.assertRaises(ValueError):
            decode_image(zlib.compress(bytes(FRAME_SIZE * (MAX_FRAMES + 1))))

    def test_page_refresh(self):
        delays = []
        app = MatrixApp(lambda *_: None, lambda ms, _: delays.append(ms), lambda _: None, MUSIC_PAGE)
        app.refresh()
        app.change_page(1)
        self.assertEqual(PAGES[app.page_index], IMAGE_PAGE)
        self.assertEqual(delays, [50, 250])


if __name__ == '__main__':
    unittest.main()
