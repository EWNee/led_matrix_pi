"""Receive bounded BLE transfers and play uploaded frames locally on the Pi."""

from bisect import bisect_right
from time import monotonic
import zlib

from PIL import Image

from media_protocol import (
    CHUNK, FRAME_SIZE, FRAME_TIME, IMAGE, LIMITS, MAX_FRAMES, MAX_WRITE,
    MUSIC, MUSIC_REQUEST, VERSION, decode_track,
)
from music_display import MusicDisplay


PALETTE = bytes(channel for p in range(256) for channel in (
    (p >> 5) * 255 // 7, ((p >> 2) & 7) * 255 // 7, (p & 3) * 255 // 3,
))


def decode_image(payload):
    stream = zlib.decompressobj()
    try:
        data = stream.decompress(payload, FRAME_SIZE * MAX_FRAMES + 1)
    except zlib.error as error:
        raise ValueError('Corrupt image') from error
    if not stream.eof or stream.unused_data or not data or len(data) % FRAME_SIZE:
        raise ValueError('Invalid image frames')
    frames, ends = [], []
    elapsed = 0
    for offset in range(0, len(data), FRAME_SIZE):
        duration, = FRAME_TIME.unpack_from(data, offset)
        elapsed += max(20, duration)
        ends.append(elapsed)
        frame = Image.frombytes('P', (64, 64), data[offset + FRAME_TIME.size:offset + FRAME_SIZE])
        frame.putpalette(PALETTE)
        frames.append(frame.convert('RGB'))
    return frames, ends


class MediaPages:
    def __init__(self):
        self.pending = {}
        self.music = MusicDisplay()
        self.cover = b''
        self.next_request = 0
        self.frames = []
        self.ends = []
        self.started = 0

    def request_music(self, send, now):
        if send and now >= self.next_request:
            send(MUSIC_REQUEST.pack(VERSION, MUSIC, zlib.crc32(self.cover)))
            self.next_request = now + 1

    def receive(self, peer, packet):
        if not CHUNK.size < len(packet) <= MAX_WRITE:
            raise ValueError('Invalid media chunk size')
        version, kind, offset, total = CHUNK.unpack_from(packet)
        if version != VERSION or kind not in LIMITS or total > LIMITS[kind]:
            raise ValueError('Invalid media header')
        # One buffer per type, so music can update during a long GIF upload.
        if offset == 0:
            self.pending[kind] = (peer, total, bytearray())
        entry = self.pending.get(kind)
        if not entry or entry[:2] != (peer, total) or len(entry[2]) != offset:
            raise ValueError('Out-of-order media chunk')
        data = entry[2]
        if offset + len(packet) - CHUNK.size > total:
            raise ValueError('Oversized media chunk')
        data.extend(packet[CHUNK.size:])
        if len(data) < total:
            return
        del self.pending[kind]
        if kind == IMAGE:
            self.frames, self.ends = decode_image(data)
            self.started = monotonic()
        else:
            track = decode_track(bytes(data), self.cover)
            self.cover = track['cover'] if track else b''
            self.music.update(track, monotonic())

    def image_frame(self, now):
        if not self.frames:
            return None, 250
        if len(self.frames) == 1:
            return self.frames[0], 250
        elapsed = int((now - self.started) * 1000) % self.ends[-1]
        index = bisect_right(self.ends, elapsed)
        return self.frames[index], min(250, self.ends[index] - elapsed)
