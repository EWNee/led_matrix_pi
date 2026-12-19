"""Receive bounded BLE transfers and play uploaded frames locally on the Pi."""

from bisect import bisect_right
from time import monotonic
import zlib

from PIL import Image

from protocol import (
    CHUNK, FRAME_SIZE, FRAME_TIME, IMAGE, MAX_IMAGE_BYTES, MAX_FRAMES, MAX_WRITE,
    PIXELS, RGB332, MEDIA_VERSION,
)


PALETTE = []
for color in RGB332:
    PALETTE.extend(color)


def decode_image(payload):
    stream = zlib.decompressobj()
    data = stream.decompress(payload, FRAME_SIZE * MAX_FRAMES + 1)
    if not stream.eof or stream.unused_data or not data or len(data) % FRAME_SIZE:
        raise ValueError('Invalid image frames')
    frames, ends = [], []
    elapsed = 0
    for offset in range(0, len(data), FRAME_SIZE):
        duration, = FRAME_TIME.unpack_from(data, offset)
        elapsed += max(20, duration)
        ends.append(elapsed)
        frame = Image.frombytes('P', (PIXELS, PIXELS), data[offset + FRAME_TIME.size:offset + FRAME_SIZE])
        frame.putpalette(PALETTE)
        frames.append(frame.convert('RGB'))
    return frames, ends


class MediaPages:
    def __init__(self):
        self.sender = None
        self.frames = []
        self.ends = []
        self.started = 0

    def receive(self, peer, packet):
        if not peer or not CHUNK.size < len(packet) <= MAX_WRITE:
            raise ValueError('Invalid media sender or chunk size')
        version, kind, offset, total = CHUNK.unpack_from(packet)
        chunk = packet[CHUNK.size:]
        if version != MEDIA_VERSION or kind != IMAGE or total > MAX_IMAGE_BYTES or offset + len(chunk) > total:
            raise ValueError('Invalid media header')

        if offset == 0:
            self.sender, self.total, self.data = peer, total, bytearray()
        if peer != self.sender or total != self.total or len(self.data) != offset:
            raise ValueError('Out-of-order media chunk')
        self.data.extend(chunk)
        if len(self.data) < total:
            return
        self.sender = None
        # Keep the last good upload until every replacement frame decodes.
        self.frames, self.ends = decode_image(self.data)
        self.started = monotonic()

    def image_frame(self, now):
        if not self.frames:
            return None, 250
        if len(self.frames) == 1:
            return self.frames[0], 250
        # Wrap elapsed time into one loop, then find the first frame ending after it.
        loop_ms = self.ends[-1]
        elapsed = int((now - self.started) * 1000) % loop_ms
        index = bisect_right(self.ends, elapsed)
        return self.frames[index], min(250, self.ends[index] - elapsed)
