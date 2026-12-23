"""A part's synthesis file at one tempo, for FluidSynth.

FluidSynth's player counts its place in whole ticks and whole milliseconds, and at every tempo event it starts counting
afresh from that place (fluid_midi.c, 2.6.3: fluid_player_callback and fluid_player_update_tempo), so each event leaves a
small rounding behind and the roundings add up.  Measured (the projects of four examples with a part added): under tempo
lines of 857 to 1,656 points a part ended 18 to 35 ms ahead of the clock or 11 ms behind it, while the parts the skill
places itself (the drum machine, the synthesizers, Surge XT) keep to the clock within a millisecond.  So a sampled and a
synthesized part that strike together came apart over the piece, and a ducking, a crossfade or a reversed note timed by
the clock met the sampled sound at the wrong moment.  Played from a copy at one tempo, every event at the time the file's
own tempo map gives it, the same parts stay within 3 ms of where they start, from first to last.

A file whose tempo never changes is played as it is, however often it names that tempo, so what a piece at a steady tempo
sounds like does not change.
"""
import bisect
import contextlib
import os
from pathlib import Path
import struct

from . import files

DIVISION, TEMPO = 24_000, 500_000   # ticks and microseconds a quarter note: a tick of the copy is 1/48,000 s
SET_TEMPO = b'\xff\x51'


def _number(data, pos):
    value = 0
    for _ in range(4):
        byte = data[pos]
        pos += 1
        value = value << 7 | byte & 127
        if byte < 128:
            return value, pos
    raise ValueError('a length of more than four bytes in a MIDI file')


def _coded(n):
    out = [n & 127]
    while n >> 7:
        n >>= 7
        out.insert(0, n & 127 | 128)
    return bytes(out)


def _messages(data, pos, end):
    """[(tick, message)] of one track's bytes, each message whole (a running status written out)."""
    out, tick, running = [], 0, None
    while pos < end:
        delta, pos = _number(data, pos)
        tick += delta
        status = data[pos]
        if status >= 0xF0:
            start, pos = pos, pos + (2 if status == 0xFF else 1)
            length, pos = _number(data, pos)
            pos += length
            out.append((tick, data[start:pos]))
            running = None
            continue
        if status >= 0x80:
            running, pos = status, pos + 1
        elif running is None:
            raise ValueError('a MIDI message without its status byte')
        length = 1 if running >> 4 in (0xC, 0xD) else 2
        out.append((tick, bytes([running]) + data[pos:pos + length]))
        pos += length
    if pos != end:
        raise ValueError('a MIDI message past the end of its track')
    return out


def one_tempo(data):
    """The standard MIDI file `data` (format 0 or 1, timed in quarter notes) with one tempo and every event at the time its
    own tempo map gives it, in the order it had; `data` itself where its tempo never changes (or it is no such file)."""
    if data[:8] != b'MThd\x00\x00\x00\x06' or len(data) < 14 or data[9] > 1 or data[12] & 0x80:
        return data
    count, division = struct.unpack_from('>HH', data, 10)
    tracks, pos = [], 14
    try:
        for _ in range(count):
            size = struct.unpack_from('>I', data, pos + 4)[0]
            tracks.append(_messages(data, pos + 8, pos + 8 + size))
            pos += 8 + size
    except (IndexError, struct.error):
        raise ValueError('a MIDI file that ends before its tracks do') from None
    tempos = sorted(((tick, int.from_bytes(m[3:6], 'big')) for t in tracks for tick, m in t if m[:2] == SET_TEMPO), key=lambda x: x[0])
    if tempos and tempos[0][0]:
        tempos.insert(0, (0, TEMPO))   # a MIDI file's tempo until its first event: 120
    if len({tempo for _, tempo in tempos}) < 2:
        return data
    starts, spans, done = [], [], 0    # done: microseconds times `division` up to a tempo's start, a whole number
    for k, (tick, tempo) in enumerate(tempos):
        if k:
            done += (tick - tempos[k - 1][0]) * tempos[k - 1][1]
        starts.append(tick)
        spans.append((tick, tempo, done))
    whole = division * TEMPO

    def moved(tick):
        start, tempo, before = spans[bisect.bisect_right(starts, tick) - 1]
        return (2 * (before + (tick - start) * tempo) * DIVISION + whole) // (2 * whole)   # to the nearest tick of the copy
    out = [data[:12] + struct.pack('>H', DIVISION)]
    for k, messages in enumerate(tracks):
        body, last = bytearray(), 0
        if not k:
            body += b'\x00' + SET_TEMPO + b'\x03' + TEMPO.to_bytes(3, 'big')
        for tick, message in messages:
            if message[:2] == SET_TEMPO:
                continue
            at = moved(tick)
            body += _coded(at - last) + message
            last = at
        out.append(b'MTrk' + struct.pack('>I', len(body)) + bytes(body))
    return b''.join(out)


@contextlib.contextmanager
def played(path):
    """The file FluidSynth is given for the synthesis file `path`: itself where its tempo never changes (or it cannot be
    read: FluidSynth says so), else its copy at one tempo, a new file beside it that goes when the run is over (one a
    killed run leaves is named in the folder's journal, as every new file is)."""
    try:
        data = Path(path).read_bytes()
    except OSError:
        data = None
    moved = data if data is None else one_tempo(data)
    if moved is data:
        yield path
        return
    copy = files.stage_name(path, '.mid')
    try:
        Path(copy).write_bytes(moved)
        yield copy
    finally:
        with contextlib.suppress(OSError):
            os.unlink(copy)
