"""Bounded SoundFont 2 reader and writer, with SF3's compressed samples.

The reader parses RIFF structure and the preset/instrument/sample tables only; sample data is
located but not loaded, so multi-gigabyte banks can be inventoried.  Sizes and record counts are
checked against the file.  The writer builds banks from PCM arrays (used for CC0 sample sets that
are published as WAV files), or from samples already encoded as Ogg Vorbis (sf3.py).  Nothing in a
bank is executed.

SF3 (0.13, C1) is the format FluidSynth's wiki documents (page "SoundFont3Format"), the one MuseScore's banks use: a
sample whose sfSampleType has bit 4 (0x10) holds one Ogg Vorbis stream in `smpl`, its dwStart and dwEnd are the
stream's byte offsets there, and its loop points count frames from the start of the decoded sample.  A compressed
sample's length is its stream's last granule position, which the encoder sets to the frames encoded.
"""
import os
import struct
import subprocess
import threading
from collections import OrderedDict
from pathlib import Path
import numpy as np
from . import files

GEN = {'startAddrsOffset': 0, 'endAddrsOffset': 1, 'startloopAddrsOffset': 2, 'endloopAddrsOffset': 3,
       'startAddrsCoarseOffset': 4, 'modLfoToPitch': 5, 'vibLfoToPitch': 6, 'modEnvToPitch': 7,
       'initialFilterFc': 8, 'initialFilterQ': 9, 'modLfoToFilterFc': 10, 'modEnvToFilterFc': 11,
       'endAddrsCoarseOffset': 12, 'modLfoToVolume': 13, 'chorusEffectsSend': 15, 'reverbEffectsSend': 16,
       'pan': 17, 'delayModLFO': 21, 'freqModLFO': 22, 'delayVibLFO': 23, 'freqVibLFO': 24, 'delayModEnv': 25,
       'attackModEnv': 26, 'holdModEnv': 27, 'decayModEnv': 28, 'sustainModEnv': 29, 'releaseModEnv': 30,
       'keynumToModEnvHold': 31, 'keynumToModEnvDecay': 32, 'delayVolEnv': 33, 'attackVolEnv': 34,
       'holdVolEnv': 35, 'decayVolEnv': 36, 'sustainVolEnv': 37, 'releaseVolEnv': 38, 'keynumToVolEnvHold': 39,
       'keynumToVolEnvDecay': 40, 'instrument': 41, 'keyRange': 43, 'velRange': 44,
       'startloopAddrsCoarseOffset': 45, 'keynum': 46, 'velocity': 47, 'initialAttenuation': 48,
       'endloopAddrsCoarseOffset': 50, 'coarseTune': 51, 'fineTune': 52, 'sampleID': 53, 'sampleModes': 54,
       'scaleTuning': 56, 'exclusiveClass': 57, 'overridingRootKey': 58}
GEN_NAME = {v: k for k, v in GEN.items()}
RANGE_GENS = {43, 44}
UNSIGNED_GENS = {41, 53, 54}
PHDR = struct.Struct('<20sHHHIII')
BAG = struct.Struct('<HH')
MOD = struct.Struct('<HHhHH')
GENREC = struct.Struct('<HH')
INST = struct.Struct('<20sH')
SHDR = struct.Struct('<20sIIIIIBbHH')
PDTA = {b'phdr': PHDR, b'pbag': BAG, b'pmod': MOD, b'pgen': GENREC, b'inst': INST, b'ibag': BAG,
        b'imod': MOD, b'igen': GENREC, b'shdr': SHDR}
MAX_RECORDS = 2_000_000
# Modulators that replace a synthesizer default (a zone modulator with the same sources and destination overrides
# it).  SF2 default 1: velocity to attenuation, concave, 960 cB.  Default 2: velocity to filter cutoff, -2400 cents
# (SoundFont 2.04, 8.4.2).  FluidSynth lists default 2 with a velocity switch as second source and computes any
# modulator of that form as 0 (fluid_mod.c, since 1.1.x), so velocity moves no filter there: measured with 2.6.1, a
# bank without the override renders sample for sample as one with it.  Players that follow 2.04 apply it, so both forms
# are listed: an amount of 0 keeps a bank neutral in them, and a negative amount reaches FluidSynth through the 2.04
# form, closing the filter on a straight line in velocity (measured: -2400 took 13 dB above 12 kHz at velocity 48 and
# nothing at 127).
VELOCITY_TO_ATTENUATION = ((0x0502, 48, 0),)
# FluidSynth applies a zone's initialAttenuation (generator 48) at 0.4 of its centibels, as the EMU8000 did, so a bank
# that wants N cB heard writes N / 0.4 (measured with FluidSynth 2.6.1: 120 written, 4.8 dB heard).
EMU_ATTENUATION = 0.4
VELOCITY_TO_FILTER = ((0x0102, 8, 0), (0x0102, 8, 0x0C02))
COMPRESSED = 0x10   # sfSampleType's bit of a compressed (SF3) sample
DECODED_BYTES = 256 * 2 ** 20   # decoded takes kept per process, least recently used first out (C1)
_decoded, _decoded_bytes, _decoded_lock, _decoders = OrderedDict(), [0], threading.Lock(), {}


def compressed(sample):
    """Whether a sample `read` gave holds an Ogg Vorbis stream (SF3) rather than PCM."""
    return bool(sample['type'] & COMPRESSED)


def stereo_type(sample):
    """A sample's type without the compression bit: 1 mono, 2 right, 4 left, 8 linked (SoundFont 2.04, 7.10)."""
    return sample['type'] & ~COMPRESSED

def override(identities, amount):
    return [(src, dest, int(amount), amount_src, 0) for src, dest, amount_src in identities]

def linear_velocity_attenuation(amount):
    """Velocity to attenuation on a straight line, `amount` cB at velocity 0 and none at 127, in place of the concave
    default: every velocity step changes the level by the same number of decibels."""
    return override(VELOCITY_TO_ATTENUATION, 0) + [(0x0102, 48, int(amount), 0, 0)]

def timecents(seconds):
    return int(round(1200 * np.log2(max(seconds, 0.001))))

def _name(raw):
    return raw.split(b'\0', 1)[0].decode('latin-1', 'replace')

def _gen_value(oper, amount):
    if oper in RANGE_GENS:
        return (amount & 0xFF, amount >> 8)
    if oper in UNSIGNED_GENS:
        return amount
    return amount - 0x10000 if amount >= 0x8000 else amount

def _chunks(f, start, end):
    pos = start
    while pos + 8 <= end:
        f.seek(pos)
        cid, size = struct.unpack('<4sI', f.read(8))
        if pos + 8 + size > end:
            raise ValueError(f'Chunk {cid!r} overruns its container')
        yield cid, pos + 8, size
        pos += 8 + size + (size & 1)

SIDES = ((b'phdr', 3, b'pbag', b'pgen', b'pmod', 'preset'), (b'inst', 1, b'ibag', b'igen', b'imod', 'instrument'))

def structure(f, where):
    """The pdta tables, refusing a bank whose tables do not hold together, as the SoundFont 2.04 specification (7.2-7.3,
    7.6-7.7) and FluidSynth's loader do: the bag indices of the preset and instrument headers, and the generator and
    modulator indices of the bags, never decrease; each header table's terminal record names the bag table's terminal
    record; and each bag table's terminal record names the generator or modulator table's terminal record, or the end
    of a table that has none (FluidSynth accepts a missing terminal generator or modulator).  "Structurally defective
    ... rejected at load time" is the specification's word for any other bank.  With the indices in order, every zone
    and generator is read once, so the zones built stay in proportion to the file (non-monotonic indices repeat a range
    of zones as often as a header names it).

    `where` holds each table's place and record count, its size already checked.  The tables are read and checked in
    the specification's order, as 0.7 checked them, but a table whose size depends on another only once that size is
    known (0.8 step 1.1: 0.7 read every table whole first, two million records of a crafted bag table among them): a
    side's header table (the MAX_RECORDS cap holds it), its bag table once the header's terminal record has named its
    length, and the generator and modulator tables once the bag tables' terminal records have named theirs.  A bag
    index is 16 bits, so a table so named holds at most 65,536 records, and both sides' zones at most 131,070.  Where a
    bank has several faults, the error is the first this order reaches, as in 0.7: the preset tables before the
    instrument tables, a header before its bags."""
    n = {k: count for k, (_, count) in where.items()}
    tables = {}
    def read(table):
        off, count = where[table]
        f.seek(off)
        tables[table] = list(PDTA[table].iter_unpack(f.read(count * PDTA[table].size)))
        return tables[table]
    for head, index, bag, gen, mod, what in SIDES:
        if not n[head] or not n[bag] or not n[b'shdr']:
            raise ValueError(f'SoundFont {what} tables without their terminal records: a structurally defective bank')
        heads = [h[index] for h in read(head)]
        if any(a > b for a, b in zip(heads, heads[1:])) or heads[-1] != n[bag] - 1:
            raise ValueError(f'SoundFont {what} header indices are not monotonic or do not end at the bag table\'s end: '
                             'a structurally defective bank')
        bags = read(bag)
        for k, table in ((0, gen), (1, mod)):
            xs = [b[k] for b in bags]
            if any(a > b for a, b in zip(xs, xs[1:])) or xs[-1] not in (n[table] - 1, n[table]):
                raise ValueError(f'SoundFont {what} bag indices are not monotonic or do not end at the '
                                 f'{"generator" if k == 0 else "modulator"} table\'s end: a structurally defective bank')
    for table in where:
        if table not in tables:
            read(table)
    return tables

def read(path):
    """A SoundFont's tables and where its sample data lies, refusing a damaged file with ValueError: a chunk shorter
    than its fields says what is wrong rather than raising struct.error (found by the stress test of 0.4.0)."""
    try:
        return _read(path)
    except struct.error as e:
        raise ValueError(f'{path}: not a whole SoundFont 2 file (a chunk is shorter than its fields: {e})') from None


def _read(path):
    path = Path(path)
    total = path.stat().st_size
    with open(path, 'rb') as f:  # open(), which a check can watch (the bytes a refusal reads: 0.8 step 1.1)
        head = f.read(12)
        if head[:4] != b'RIFF' or head[8:12] != b'sfbk':
            raise ValueError('Not a SoundFont 2 file')
        riff_end = min(total, 8 + struct.unpack('<I', head[4:8])[0])
        info, sdta, where = {}, {}, {}
        for cid, off, size in _chunks(f, 12, riff_end):
            if cid != b'LIST':
                continue
            f.seek(off)
            kind = f.read(4)
            for sub, soff, ssize in _chunks(f, off + 4, off + size):
                if kind == b'INFO' and ssize <= 65536:
                    f.seek(soff)
                    raw = f.read(ssize)
                    info[sub.decode('latin-1')] = struct.unpack('<HH', raw[:4]) if sub in (b'ifil', b'iver') else _name(raw)
                elif kind == b'sdta':
                    sdta[sub] = (soff, ssize)
                elif kind == b'pdta' and sub in PDTA:
                    rec = PDTA[sub]
                    if ssize % rec.size or ssize // rec.size > MAX_RECORDS:
                        raise ValueError(f'Bad {sub!r} table size')
                    where[sub] = (soff, ssize // rec.size)  # found by name, in any order; read once its count holds
        missing = [k for k in PDTA if k not in where]
        if missing or b'smpl' not in sdta:
            raise ValueError(f'Incomplete SoundFont tables: {missing}')
        tables = structure(f, where)

    def zones(headers, bag, gen, mod, terminal):
        out = []
        for i, h in enumerate(headers[:-1]):
            first, last = h[-1], headers[i + 1][-1]
            zl = []
            for b in range(first, last):
                g0, m0 = bag[b]
                g1, m1 = bag[b + 1]
                gens = {o: _gen_value(o, a) for o, a in gen[g0:g1]}
                zl.append({'gens': gens, 'mods': mod[m0:m1], 'target': gens.get(terminal)})
            out.append(zl)
        return out

    phdr = [(h[0], h[1], h[2], h[3]) for h in tables[b'phdr']]
    pz = zones([(h[3],) for h in tables[b'phdr']], tables[b'pbag'], tables[b'pgen'], tables[b'pmod'], 41)
    iz = zones([(h[1],) for h in tables[b'inst']], tables[b'ibag'], tables[b'igen'], tables[b'imod'], 53)
    presets = [{'name': _name(n), 'program': p, 'bank': b, 'zones': z} for (n, p, b, _), z in zip(phdr[:-1], pz)]
    instruments = [{'name': _name(h[0]), 'zones': z} for h, z in zip(tables[b'inst'][:-1], iz)]
    samples = [{'name': _name(s[0]), 'start': s[1], 'end': s[2], 'loop': (s[3], s[4]), 'rate': s[5], 'root': s[6],
                'correction': s[7], 'link': s[8], 'type': s[9]} for s in tables[b'shdr'][:-1]]
    # A zone names an instrument or a sample by its index: one past the table is a defective bank, refused like the
    # others above rather than failing later wherever the zone is read.
    for what, owners, count in (('preset', presets, len(instruments)), ('instrument', instruments, len(samples))):
        for owner in owners:
            if any(z['target'] is not None and z['target'] >= count for z in owner['zones']):
                raise ValueError(f'{what} {owner["name"]!r} names an {"instrument" if what == "preset" else "sample"} '
                                 'the bank does not have: a structurally defective SoundFont')
    return {'path': str(path), 'info': info, 'presets': presets, 'instruments': instruments, 'samples': samples,
            'smpl': sdta[b'smpl'], 'sm24': sdta.get(b'sm24')}

def inventory(bank):
    """Per-preset summary: key coverage, velocity layers, sample rates/lengths and loops.  A compressed sample's length is
    its stream's frames (0.12 counted its bytes: 6.0 s for a preset whose streams hold 22.6 s)."""
    rows = []
    samples, instruments = bank['samples'], bank['instruments']
    for p in bank['presets']:
        keys, vels, used, rates, loops, seconds = set(), set(), set(), set(), 0, 0.0
        for pz in p['zones']:
            if pz['target'] is None or pz['target'] >= len(instruments):
                continue
            for iz in instruments[pz['target']]['zones']:
                sid = iz['target']
                if sid is None or sid >= len(samples):
                    continue
                lo, hi = iz['gens'].get(43, pz['gens'].get(43, (0, 127)))
                keys.update(range(lo, hi + 1))
                vels.add(iz['gens'].get(44, pz['gens'].get(44, (0, 127))))
                if sid not in used:
                    s = samples[sid]
                    used.add(sid)
                    rates.add(s['rate'])
                    seconds += sample_frames(bank, sid) / max(1, s['rate'])
                    loops += iz['gens'].get(54, 0) in (1, 3)
        rows.append({'preset': p['name'], 'bank': p['bank'], 'program': p['program'],
                     'keys': [min(keys), max(keys)] if keys else None, 'velocity_layers': len(vels),
                     'samples': len(used), 'sample_rates': sorted(rates), 'sample_seconds': round(seconds, 1),
                     'looped_zones': loops})
    return rows

def longest_release(bank, bank_number, program):
    """Seconds: the longest volume-envelope release among the zones of one preset of a bank read by `read`, which
    bounds how long a voice of it sounds after its note ends.  A zone's release is its instrument zone's (or the
    instrument's global zone's, or the SoundFont default of -12000 timecents) plus its preset zone's (or the preset's
    global zone's), as the SoundFont 2 specification adds the two levels.  None where the bank has no such preset or
    a modulator moves the release, so that no figure can be given."""
    RELEASE = GEN['releaseVolEnv']
    preset = next((p for p in bank['presets'] if (p['bank'], p['program']) == (bank_number, program)), None)
    if preset is None:
        return None
    longest = None
    preset_global = preset['zones'][0] if preset['zones'] and preset['zones'][0]['target'] is None else None
    for pz in preset['zones']:
        if pz['target'] is None:
            continue
        zones = bank['instruments'][pz['target']]['zones']
        inst_global = zones[0] if zones and zones[0]['target'] is None else None
        for iz in zones:
            if iz['target'] is None:
                continue
            if any(m[1] == RELEASE for z in (iz, inst_global, pz, preset_global) if z for m in z['mods']):
                return None
            base = iz['gens'].get(RELEASE, inst_global['gens'].get(RELEASE, -12000) if inst_global else -12000)
            more = pz['gens'].get(RELEASE, preset_global['gens'].get(RELEASE, 0) if preset_global else 0)
            seconds = 2.0 ** (max(-12000, min(8000, base + more)) / 1200)
            longest = seconds if longest is None else max(longest, seconds)
    return longest


def _stream_bytes(bank, s):
    """The Ogg stream of a compressed sample: its byte range in `smpl`, checked against the chunk in bytes."""
    off, size = bank['smpl']
    if not 0 <= s['start'] <= s['end'] <= size:
        raise ValueError(f'{bank["path"]}: compressed sample {s["name"]!r} lies outside the smpl chunk')
    with open(bank['path'], 'rb') as f:
        f.seek(off + s['start'])
        return f.read(s['end'] - s['start'])


def granule_frames(data):
    """The frames an Ogg stream decodes to: its last page's granule position.  The pages are walked from the first, each
    by its header and segment table, so bytes that only look like a page header are never taken for one (RFC 3533)."""
    pos, last = 0, None
    while pos + 27 <= len(data):
        if data[pos:pos + 4] != b'OggS':
            raise ValueError('not an Ogg stream: a page does not begin where the one before it ended')
        granule, segments = struct.unpack_from('<q', data, pos + 6)[0], data[pos + 26]
        if pos + 27 + segments > len(data):
            raise ValueError('an Ogg page runs past the end of its stream')
        body = sum(data[pos + 27:pos + 27 + segments])
        if granule >= 0:   # -1: no packet ends on this page
            last = granule
        pos += 27 + segments + body
    if last is None or pos != len(data):
        raise ValueError('an Ogg stream without a granule position, or with bytes after its last page')
    return last


def sample_frames(bank, index):
    """The frames a sample plays: its PCM length, or a compressed sample's stream's last granule."""
    s = bank['samples'][index]
    return granule_frames(_stream_bytes(bank, s)) if compressed(s) else s['end'] - s['start']


def sample_loop(bank, index):
    """A sample's loop as frames from its own start: `read` gives a PCM sample's loop as positions in the chunk and a
    compressed sample's as frames from its start already (SF3's convention)."""
    s = bank['samples'][index]
    ls, le = s['loop']
    return (ls, le) if compressed(s) else (ls - s['start'], le - s['start'])


def has_libvorbis(ffmpeg):
    """Whether an FFmpeg has the libvorbis decoder (read once per executable from `ffmpeg -decoders`)."""
    ffmpeg = str(ffmpeg)
    if ffmpeg not in _decoders:
        try:
            out = subprocess.run([ffmpeg, '-hide_banner', '-decoders'], capture_output=True, timeout=60, stdin=subprocess.DEVNULL,
                                 creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0).stdout.decode('latin-1')
        except (OSError, subprocess.SubprocessError):
            out = ''
        _decoders[ffmpeg] = any(line.split()[1:2] == ['libvorbis'] for line in out.splitlines() if line.strip())
    return _decoders[ffmpeg]


def _ffmpeg_decode(ffmpeg, data, decoder, manual):
    """Mono float32 samples of one Ogg Vorbis stream, decoded by FFmpeg through pipes."""
    argv = [str(ffmpeg), '-v', 'error', '-nostdin'] + (['-flags2', '+skip_manual'] if manual else []) + \
           (['-c:a', decoder] if decoder else []) + ['-f', 'ogg', '-i', 'pipe:0', '-map', '0:a:0', '-f', 'f32le', '-ac', '1', 'pipe:1']
    proc = subprocess.run(argv, input=data, capture_output=True, timeout=600,
                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    if proc.returncode:
        raise ValueError(f'FFmpeg could not decode a compressed sample: {proc.stderr.decode("utf-8", "replace").strip()[-300:]}')
    return np.frombuffer(proc.stdout, dtype='<f4')


def decode_stream(data, ffmpeg):
    """A compressed sample's frames: as many as its last granule position says, never padded.

    A Vorbis stream's last granule is the frame its audio ends on, and a decoder discards what the last packet decodes past
    it (Vorbis I specification, A.2; libvorbisfile's total).  FFmpeg's default decoding does not always: measured on MS
    Basic against libvorbisfile, it returned up to 1,004 frames past the granule, and 128 short of it on others (two Iowa
    takes were short so in Astra's reviews d013b and d013c, their loops ending past the decode).  With `-flags2
    +skip_manual` nothing is discarded at either end: the libvorbis decoder's output then starts on the stream's first frame
    (lag 0 against libvorbisfile on every take measured) and runs at least to the granule, where it is ended.

    Only FFmpeg's libvorbis decoder reads a compressed sample.  FFmpeg's own decoder hands back a priming of 128 or 256
    frames first, and finding it by matching the default decoding failed on a 128-frame take and moved a take with leading
    silence 128 frames late (Astra's review b013a), so it is not used: an FFmpeg without libvorbis (Homebrew's standard
    one) reads no compressed sample, and the lite tier installs the full banks there (setup.md)."""
    frames = granule_frames(data)
    if not has_libvorbis(ffmpeg):
        raise ValueError('reading a compressed (SF3) sample needs an FFmpeg with the libvorbis decoder, and the configured FFmpeg '
                         'has none (Homebrew\'s standard FFmpeg): configure one built with libvorbis, or play the full (SF2) banks')
    x = _ffmpeg_decode(ffmpeg, data, 'libvorbis', True)
    if len(x) >= frames:
        return x[:frames]
    raise ValueError(f'a compressed sample decodes to {len(x)} frames, short of the {frames} its stream says')


def load_sample(bank, index, ffmpeg=None):
    """Return one sample as float32 in [-1, 1]: 16-bit plus the optional sm24 low byte, or a compressed sample decoded by
    the configuration's FFmpeg (`ffmpeg`; without one a compressed sample raises with the reason).  0.12 read a compressed
    sample's Ogg bytes as PCM.  Decoded takes are kept per process, keyed by the bank file's path, size and time."""
    s = bank['samples'][index]
    if compressed(s):
        if not ffmpeg:
            raise ValueError(f'{bank["path"]}: sample {s["name"]!r} is compressed (SF3); reading it needs the configuration\'s FFmpeg')
        st = os.stat(bank['path'])
        key = (str(bank['path']), st.st_size, st.st_mtime_ns, index)
        with _decoded_lock:
            if key in _decoded:
                _decoded.move_to_end(key)
                return _decoded[key]
        try:
            x = decode_stream(_stream_bytes(bank, s), ffmpeg).astype(np.float32)
        except ValueError as e:
            raise ValueError(f'{bank["path"]}: sample {index} ({s["name"]!r}): {e}') from None
        x.setflags(write=False)
        with _decoded_lock:
            if key in _decoded:   # another thread decoded it meanwhile: one copy counted
                return _decoded[key]
            _decoded[key] = x
            _decoded_bytes[0] += x.nbytes
            while _decoded_bytes[0] > DECODED_BYTES and len(_decoded) > 1:
                _, old = _decoded.popitem(last=False)
                _decoded_bytes[0] -= old.nbytes
        return x
    off, size = bank['smpl']
    if not 0 <= s['start'] <= s['end'] <= size // 2:
        raise ValueError('Sample outside smpl chunk')
    with open(bank['path'], 'rb') as f:
        f.seek(off + 2 * s['start'])
        data = np.frombuffer(f.read(2 * (s['end'] - s['start'])), dtype='<i2').astype(np.int32) << 8
        if bank['sm24']:
            f.seek(bank['sm24'][0] + s['start'])
            data |= np.frombuffer(f.read(s['end'] - s['start']), dtype='u1').astype(np.int32)
    return data.astype(np.float32) / 8388608.0


def sample_words(bank, index):
    """A PCM sample's 16-bit words as they are stored (int16), for copying a take into another bank unchanged: the
    float path of load_sample moved 72 of 126 words by one step in Astra's probe (d013a).  A compressed sample or one
    with sm24 data is refused."""
    s = bank['samples'][index]
    if compressed(s) or bank['sm24']:
        raise ValueError(f'{bank["path"]}: sample {s["name"]!r} is not 16-bit PCM')
    off, size = bank['smpl']
    if not 0 <= s['start'] <= s['end'] <= size // 2:
        raise ValueError('Sample outside smpl chunk')
    with open(bank['path'], 'rb') as f:
        f.seek(off + 2 * s['start'])
        return np.frombuffer(f.read(2 * (s['end'] - s['start'])), dtype='<i2').copy()

def _genbytes(gens):
    order = sorted(gens, key=lambda o: (0 if o == 43 else 1 if o == 44 else 3 if o in (41, 53) else 2, o))
    out = b''
    for o in order:
        v = gens[o]
        amount = (v[0] | (v[1] << 8)) if o in RANGE_GENS else (v & 0xFFFF)
        out += GENREC.pack(o, amount)
    return out

def write(path, name, samples, instruments, presets, comment='', copyright_notice='', software='music-production', new=False):
    """samples: [{'name','data' (float in [-1,1] or int16),'rate','root','correction','loop':(s,e)|None,'type','link'}]
    instruments: [{'name','global':{gen:val},'mods':[(src,dest,amount,amount_src,transform)],'zones':[{'gens':{...},'sample':i}]}]
    presets: [{'name','bank','program','global':{...},'zones':[{'gens':{...},'instrument':i}]}]
    An item's 'mods' go to its global zone and apply to all of its zones.  A sample given as 'ogg' (the bytes of one Ogg
    Vorbis stream, sf3.py) in place of 'data' is written compressed, as SF3 stores it (the module's note): the bank is
    then SF3 throughout (version 3.0), and every sample must be given so."""
    if len(samples) >= 0xFFFF:   # a sample's index, and a stereo half's link to the other, are 16 bits (struct.error past them)
        raise ValueError(f'SoundFont 2 index limit exceeded ({len(samples)} samples); split the bank')
    packed = ['ogg' in s for s in samples]
    if any(packed) and not all(packed):
        raise ValueError('a bank holds compressed and PCM samples together; write it as SF3 or as SF2 throughout')
    smpl, shdr = bytearray(), bytearray()
    for s in samples:
        if 'ogg' in s:
            stream = bytes(s['ogg'])
            frames = granule_frames(stream)   # one whole Ogg stream, or refused before anything is written
            start = len(smpl)
            smpl += stream
            ls, le = s.get('loop') or (0, 0)
            if not 0 <= ls <= le <= frames:
                raise ValueError(f'sample {s["name"]!r}: its loop {ls}-{le} lies outside its {frames} frames')
            shdr += SHDR.pack(s['name'][:19].encode('latin-1', 'replace'), start, len(smpl), int(ls), int(le), int(s['rate']),
                              int(s['root']), int(s.get('correction', 0)), int(s.get('link', 0)), int(s.get('type', 1)) | COMPRESSED)
            continue
        d = np.asarray(s['data'])
        if d.dtype != np.int16:
            d = np.clip(np.round(d * 32767.0), -32768, 32767).astype('<i2')
        start = len(smpl) // 2
        smpl += d.astype('<i2').tobytes() + b'\0' * 92
        end = start + len(d)
        ls, le = s.get('loop') or (0, 0)
        shdr += SHDR.pack(s['name'][:19].encode('latin-1', 'replace'), start, end, start + ls, start + le, int(s['rate']),
                          int(s['root']), int(s.get('correction', 0)), int(s.get('link', 0)), int(s.get('type', 1)))
    shdr += SHDR.pack(b'EOS', 0, 0, 0, 0, 0, 0, 0, 0, 0)

    def tables(items, target_gen, header):
        hdr, bag, gen, mod = bytearray(), bytearray(), bytearray(), bytearray()
        nbag = ngen = nmod = 0
        for it in items:
            hdr += header(it, nbag)
            zl = ([{'gens': it.get('global') or {}, 'mods': it.get('mods', [])}] if it.get('global') or it.get('mods')
                  else []) + it['zones']
            for z in zl:
                if ngen >= 0xFFFF or nbag >= 0xFFFF or nmod >= 0xFFFF:   # before a 16-bit index is packed: past it, struct.error
                    raise ValueError(f'SoundFont 2 index limit exceeded ({ngen} generators, {nbag} zones); split the bank')   # (the whole review)
                bag += BAG.pack(ngen, nmod)
                for m in z.get('mods', []):
                    mod += MOD.pack(*m)
                    nmod += 1
                gens = dict(z['gens'])
                if 'sample' in z:
                    gens[53] = z['sample']
                if 'instrument' in z:
                    gens[41] = z['instrument']
                g = _genbytes(gens)
                gen += g
                ngen += len(g) // 4
                nbag += 1
        if ngen >= 0xFFFF or nbag >= 0xFFFF or nmod >= 0xFFFF:
            raise ValueError(f'SoundFont 2 index limit exceeded ({ngen} generators, {nbag} zones); split the bank')
        bag += BAG.pack(ngen, nmod)
        gen += GENREC.pack(0, 0)
        mod += MOD.pack(0, 0, 0, 0, 0)
        return hdr, bag, mod, gen, nbag

    ihdr, ibag, imod, igen, nib = tables(instruments, 53, lambda it, n: INST.pack(it['name'][:19].encode('latin-1', 'replace'), n))
    ihdr += INST.pack(b'EOI', nib)
    phdr, pbag, pmod, pgen, npb = tables(presets, 41, lambda it, n: PHDR.pack(it['name'][:19].encode('latin-1', 'replace'),
                                                                               it['program'], it['bank'], n, 0, 0, 0))
    phdr += PHDR.pack(b'EOP', 0, 0, npb, 0, 0, 0)

    def chunk(cid, data):
        data = bytes(data)
        return cid + struct.pack('<I', len(data)) + data + (b'\0' if len(data) & 1 else b'')

    def zstr(text):
        raw = text.encode('latin-1', 'replace') + b'\0'
        return raw + (b'\0' if len(raw) & 1 else b'')

    version = (3, 0) if any(packed) else (2, 1)
    info = (b'INFO' + chunk(b'ifil', struct.pack('<HH', *version)) + chunk(b'isng', zstr('EMU8000')) + chunk(b'INAM', zstr(name)) +
            chunk(b'ICOP', zstr(copyright_notice)) + chunk(b'ICMT', zstr(comment)) + chunk(b'ISFT', zstr(software)))
    sdta = b'sdta' + chunk(b'smpl', smpl)
    pdta = (b'pdta' + chunk(b'phdr', phdr) + chunk(b'pbag', pbag) + chunk(b'pmod', pmod) + chunk(b'pgen', pgen) +
            chunk(b'inst', ihdr) + chunk(b'ibag', ibag) + chunk(b'imod', imod) + chunk(b'igen', igen) + chunk(b'shdr', shdr))
    body = b'sfbk' + chunk(b'LIST', info) + chunk(b'LIST', sdta) + chunk(b'LIST', pdta)
    # Whole or not at all: a failed write leaves the file that was there; with `new`, only where nothing has taken the
    # name meanwhile (files.publish_new), as a bank the soundbank command found free (GPT Pro's fourth review of 0.4.0).
    with files.staged(path, new=new) as f:
        f.write(b'RIFF' + struct.pack('<I', len(body)) + body)
