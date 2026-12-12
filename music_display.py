"""Now-playing frames for the 64 × 64 panel. All timestamps are monotonic seconds."""

from dataclasses import dataclass
import unicodedata

from PIL import Image, ImageDraw

from bitmap_text import bitmap_width, draw_bitmap_text


_TIMEOUT = 15.0
_COVER_SIZE = 44  # Keep the Bluetooth payload compatible with existing senders.
_ART_SIZE = 52
_TEXT_Y = 56


@dataclass(frozen=True)
class _Track:
    labels: tuple
    line: Image.Image
    cover: bytes
    art: Image.Image
    started: float
    updated: float
    angle: float
    playing: bool
    position: float
    duration: float

    def angle_at(self, now):
        elapsed = max(0, now - self.updated) if self.playing else 0
        return (self.angle - 30 * elapsed) % 360


class MusicDisplay:
    def __init__(self):
        self._track = None
        self._mask = Image.new("L", (_ART_SIZE, _ART_SIZE))
        ImageDraw.Draw(self._mask).ellipse((0, 0, _ART_SIZE - 1, _ART_SIZE - 1), fill=255)

    @staticmethod
    def _line(text, color):
        text = ''.join(c for c in unicodedata.normalize('NFKD', text)
                       if not unicodedata.combining(c))
        text = text.replace('’', "'").replace('–', '-')
        strip = Image.new("RGB", (max(1, bitmap_width(text)), 5))
        draw_bitmap_text(ImageDraw.Draw(strip), text, 0, 0, 1, color)
        # Preserve thin crossbars that nearest-neighbor scaling would skip.
        return strip.resize((strip.width, 4), Image.BOX)

    @classmethod
    def _marquee(cls, title, artist):
        song = cls._line(title, '#ffffff')
        if not artist:
            return song
        name = cls._line(artist, '#55aaff')
        strip = Image.new('RGB', (song.width + 9 + name.width, song.height))
        strip.paste(song, (0, 0))
        ImageDraw.Draw(strip).line((song.width + 3, 2, song.width + 5, 2), fill='#8292a3')
        strip.paste(name, (song.width + 9, 0))
        return strip

    @staticmethod
    def _art(cover):
        size = (_COVER_SIZE, _COVER_SIZE)
        if len(cover) == _COVER_SIZE * _COVER_SIZE * 3:
            return Image.frombytes("RGB", size, cover)

        # A record with a moving highlight when metadata has no artwork.
        record = Image.new("RGB", size, "#142338")
        draw = ImageDraw.Draw(record)
        for inset in (1, 5, 9):
            bounds = (inset, inset, 43 - inset, 43 - inset)
            draw.ellipse(bounds, outline="#254461")
            draw.arc(bounds, 205, 250, fill="#85cadb")
        draw.ellipse((14, 14, 29, 29), fill="#35c3ae")
        draw.ellipse((20, 20, 23, 23), fill="black")
        return record

    def update(self, track, now):
        if track is None:
            self._track = None
            return

        labels = (track["title"], track["artist"])
        cover = track.get("cover", b"")
        previous = self._track
        if previous and previous.labels == labels and now - previous.updated < _TIMEOUT:
            started = previous.started
            angle = previous.angle_at(now)
            line = previous.line
        else:
            started = now
            angle = 0.0
            line = self._marquee(*labels)

        if previous and previous.cover == cover:
            art = previous.art
        else:
            art = self._art(cover).resize(self._mask.size, Image.BILINEAR)
        self._track = _Track(labels, line, cover, art, started, now, angle,
                             track["playing"], track["position"], track["duration"])

    def render(self, now):
        frame = Image.new("RGB", (64, 64))
        draw = ImageDraw.Draw(frame)
        track = self._track
        if track is None or now - track.updated >= _TIMEOUT:
            draw.ellipse((10, 10, 53, 53), fill="#555555")
            return frame

        art = track.art.rotate(track.angle_at(now), resample=Image.BILINEAR)
        # Row 0 is blank, the rim spans rows 1–54, and row 55 separates the text.
        left = (64 - _ART_SIZE) // 2
        draw.ellipse((left - 1, 1, left + _ART_SIZE, _ART_SIZE + 2), fill='white')
        frame.paste(art, (left, 2), self._mask)

        # Keep the two colors together across wraps and artwork refreshes.
        line = track.line
        if line.width <= 64:
            frame.paste(line, ((64 - line.width) // 2, _TEXT_Y))
        else:
            period = line.width + 10
            x = -(int(max(0, now - track.started) * 12) % period)
            frame.paste(line, (x, _TEXT_Y))
            frame.paste(line, (x + period, _TEXT_Y))

        draw.rectangle((0, 62, 63, 63), fill="#233346")
        if track.duration > 0:
            position = track.position
            if track.playing:
                position += max(0, now - track.updated)
            width = round(64 * min(1, max(0, position / track.duration)))
            if width:
                draw.rectangle((0, 62, width - 1, 63), fill="#35c3ae")
        return frame
