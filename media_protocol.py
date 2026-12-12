"""Shared media packets. All writes are acknowledged, including the final decode."""

from struct import Struct
from zlib import crc32

MEDIA_UUID = 'd26e63c7-5dea-448c-8aba-3bfb56c6f455'
VERSION = 1
MUSIC, IMAGE = 1, 2
MUSIC_REQUEST = Struct('<BBI')  # version, kind, cached artwork CRC (0 for none)
CHUNK = Struct('<BBII')  # version, kind, byte offset, total payload length
MAX_WRITE = 512
LIMITS = {MUSIC: 8192, IMAGE: 128 * 1024}
TRACK = Struct('<BIIHHI')  # playing, position/duration ms, UTF-8 lengths, artwork CRC
COVER_SIZE = 44 * 44 * 3
FRAME_TIME = Struct('<H')
FRAME_SIZE = FRAME_TIME.size + 64 * 64
MAX_FRAMES = 120


def chunks(kind, payload, write_size):
    if kind not in LIMITS or not 0 < len(payload) <= LIMITS[kind]:
        raise ValueError('Invalid media size or type')
    step = min(write_size, MAX_WRITE) - CHUNK.size
    if step <= 0:
        raise ValueError('Bluetooth packet size too small')
    for offset in range(0, len(payload), step):
        yield CHUNK.pack(VERSION, kind, offset, len(payload)) + payload[offset:offset + step]


def encode_track(track, cached_crc):
    if track is None:
        return b'\xff'
    title, artist = (track[k][:240].encode('utf-8') for k in ('title', 'artist'))
    position, duration = (max(0, min(0xffffffff, round(track[k] * 1000)))
                          for k in ('position', 'duration'))
    cover = track['cover']
    checksum = crc32(cover)
    header = TRACK.pack(track['playing'], position, duration, len(title), len(artist), checksum)
    return header + title + artist + (cover if checksum != cached_crc or not checksum else b'')


def decode_track(payload, cached_cover):
    if payload == b'\xff':
        return None
    if len(payload) < TRACK.size:
        raise ValueError('Truncated track')
    playing, position, duration, nt, na, checksum = TRACK.unpack_from(payload)
    end = TRACK.size + nt + na
    if playing > 1 or nt > 960 or na > 960 or end > len(payload):
        raise ValueError('Invalid track fields')
    cover = payload[end:] or (cached_cover if checksum else b'')
    if len(cover) not in (0, COVER_SIZE) or crc32(cover) != checksum:
        raise ValueError('Missing or invalid album cover')
    return dict(title=payload[TRACK.size:TRACK.size + nt].decode('utf-8'),
                artist=payload[TRACK.size + nt:end].decode('utf-8'), playing=bool(playing),
                position=position / 1000, duration=duration / 1000, cover=cover)
