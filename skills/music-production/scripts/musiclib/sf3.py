"""SF3 banks (0.13, C1 and C2): each sample of a bank encoded alone as an Ogg Vorbis stream, the bank written by sf2.write.

The format is the one sf2.py reads (FluidSynth's "SoundFont3Format"): a sample's stream in `smpl`, its byte offsets as its
start and end, its loop counted in frames from its own start, bit 4 of its type set.  Each take is encoded by the
configuration's FFmpeg with libvorbis, mono (a stereo pair as its two mono samples, as SF2 stores them), at a quality
(`-q:a`, 6 by default: the piano-lite trial's), with bit-exact output: FFmpeg's Ogg muxer otherwise writes a random stream
serial, and the same bank gave other bytes each time (Astra's review d013a), where a lite bank's SHA-256 must be locked
like a full one's.  A stream's last granule must be its take's frame count, or the take is refused.

Imported by soundbank.py and the converter, never by the synthesis closure (render.SYNTHESIS)."""
import os
import subprocess

import numpy as np

from . import sf2

QUALITY = 6


def has_encoder(ffmpeg):
    """Whether an FFmpeg has the libvorbis encoder (Homebrew's standard FFmpeg has none: setup.md)."""
    try:
        out = subprocess.run([str(ffmpeg), '-hide_banner', '-encoders'], capture_output=True, text=True, errors='replace',
                             stdin=subprocess.DEVNULL, timeout=60, creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0).stdout
    except (OSError, subprocess.SubprocessError):
        return False
    return any(line.split()[1:2] == ['libvorbis'] for line in out.splitlines() if line.strip())


def encode(take, rate, ffmpeg, quality=QUALITY):
    """The bytes of one Ogg Vorbis stream holding `take` (mono, int16 or float in [-1, 1]), its last granule the take's
    frame count."""
    d = np.asarray(take)
    if d.dtype != np.int16:
        d = np.clip(np.round(np.asarray(d, dtype=np.float64) * 32767.0), -32768, 32767).astype('<i2')
    argv = [str(ffmpeg), '-v', 'error', '-nostdin', '-f', 's16le', '-ar', str(int(rate)), '-ac', '1', '-i', 'pipe:0',
            '-map_metadata', '-1', '-c:a', 'libvorbis', '-q:a', str(quality), '-flags', '+bitexact', '-fflags', '+bitexact',
            '-f', 'ogg', 'pipe:1']
    proc = subprocess.run(argv, input=d.astype('<i2').tobytes(), capture_output=True, timeout=600,
                          creationflags=subprocess.CREATE_NO_WINDOW if os.name == 'nt' else 0)
    if proc.returncode:
        raise ValueError(f'FFmpeg could not encode a take as Ogg Vorbis: {proc.stderr.decode("utf-8", "replace").strip()[-300:]}')
    stream = proc.stdout
    frames = sf2.granule_frames(stream)
    if frames != len(d):
        raise ValueError(f'an encoded take ends at granule {frames}, not at its {len(d)} frames')
    return stream


ATTENUATION_MAX = 1440   # cB: the most a generator 48 holds (SoundFont 2.04, 8.1.3)


def normalized(samples, instruments):
    """Each take raised to full scale, and every instrument zone that plays it attenuated by as much (generator 48), so
    the bank plays at the same levels whether the player scales a compressed sample to its peak or not.  FluidSynth
    2.6.1 scales each SF3 sample to its peak as it decodes it and 2.6.3 does not: measured on one bank, a take at -6 dBFS
    played 5.94 dB louder from SF3 than from SF2 with 2.6.1 and 0.07 dB with 2.6.3; two takes 12 dB apart played 0.004 dB
    apart, and a stereo pair lost its balance (Astra's review b013a).  FluidSynth applies generator 48 at 0.4 of its
    centibels (sf2.EMU_ATTENUATION), so the attenuation written is the gain over 0.4.  A take whose zones cannot hold its
    whole attenuation is raised only as far as they can.  Returns new (samples, instruments)."""
    insts = [{**it, 'global': dict(it.get('global') or {}), 'zones': [{**z, 'gens': dict(z['gens'])} for z in it['zones']]} for it in instruments]
    zones_of = {}
    for it in insts:
        for z in it['zones']:
            zones_of.setdefault(z['sample'], []).append((it, z))
    out = []
    for i, s in enumerate(samples):
        d = np.asarray(s['data'])
        x = d.astype(np.float64) / 32768.0 if d.dtype == np.int16 else np.asarray(d, dtype=np.float64)
        peak = float(np.max(np.abs(x))) if len(x) else 0.0
        if peak <= 0:
            out.append(s)
            continue
        base = [z['gens'].get(48, it['global'].get(48, 0)) for it, z in zones_of.get(i, [])]
        room_db = min(((ATTENUATION_MAX - b) * sf2.EMU_ATTENUATION / 10 for b in base), default=200.0)
        gain_db = max(0.0, min(-20 * np.log10(peak / (32767 / 32768)), room_db))
        steps = int(np.floor(gain_db * 10 / sf2.EMU_ATTENUATION))   # whole written centibels of generator 48
        gain_db = steps * sf2.EMU_ATTENUATION / 10
        for (it, z), b in zip(zones_of.get(i, []), base):
            z['gens'][48] = b + steps
        out.append({**s, 'data': np.clip(np.round(x * 10 ** (gain_db / 20) * 32768), -32768, 32767).astype('<i2')})
    return out, insts


def write(path, name, samples, instruments, presets, ffmpeg, quality=QUALITY, jobs=1, **kw):
    """sf2.write's bank as SF3: each take raised to full scale with its zones attenuated by as much (`normalized`), then
    encoded alone (`encode`, `jobs` FFmpeg processes at a time; the bytes do not depend on how many), its loop, type and
    link kept."""
    samples, instruments = normalized(samples, instruments)
    if jobs and jobs > 1:
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(jobs) as pool:
            streams = list(pool.map(lambda s: encode(s['data'], s['rate'], ffmpeg, quality), samples))
    else:
        streams = [encode(s['data'], s['rate'], ffmpeg, quality) for s in samples]
    packed = [{k: v for k, v in s.items() if k != 'data'} | {'ogg': st} for s, st in zip(samples, streams)]
    sf2.write(path, name, packed, instruments, presets, **kw)


def convert(source, output, ffmpeg, quality=QUALITY, jobs=None, new=True):
    """A built SF2 written again as SF3 (0.13, C2: the lite banks): every preset's tables as read (characters.subset:
    zones, generators, modulators, loops and links), each take raised to full scale with its zones attenuated by as much
    and encoded alone; INFO's name and copyright kept, its comment saying how the bank was made and from which.  A bank
    with 24-bit samples is refused (none of the listed builds has one).  Returns what was made: the source's SHA-256 and
    bytes, the output's, the quality and the takes."""
    from . import characters
    from .model import file_hash
    source, output = os.fspath(source), os.fspath(output)
    bank = sf2.read(source)
    if any(sf2.compressed(s) for s in bank['samples']):
        raise ValueError(f'{source} is compressed already')
    samples, insts, presets = characters.subset(bank, list(range(len(bank['presets']))), ffmpeg)
    sha = file_hash(source)
    info = bank['info']
    comment = ((info.get('ICMT') or '').strip() + ' ').lstrip() + (f'Lite edition: each take encoded alone as Ogg Vorbis (quality {quality}) '
                                                                  f'by music-production from the SF2 of SHA-256 {sha}.')
    write(output, info.get('INAM') or 'bank', samples, insts, presets, ffmpeg, quality, jobs=jobs or min(8, os.cpu_count() or 1),
          comment=comment, copyright_notice=info.get('ICOP') or '', new=new)
    return {'source': source, 'source_sha256': sha, 'source_bytes': os.path.getsize(source), 'output': output,
            'output_sha256': file_hash(output), 'output_bytes': os.path.getsize(output), 'quality': quality, 'takes': len(samples)}
