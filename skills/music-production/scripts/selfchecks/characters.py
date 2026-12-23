"""selfcheck.py's checks of one area (0.13, B2 and C1): SF3's compressed samples read as their streams say, a part's
`character` checked, and a part with a character playing its own small bank (musiclib/characters.py).

Each check is defined in define(S), closed over the names it shares with the others (selfcheck.checks' work folder,
configuration, judging helpers and bank fixture), and selfcheck runs it in its place in one order (ROSTER, and with a
configuration ROSTER_CONFIG)."""
import copy
import json
import os
import struct
from pathlib import Path

import numpy as np

from musiclib.model import file_hash, save_json

SCRIPTS = Path(__file__).resolve().parents[1]


def ogg_page(granule, body, eos=False, seq=0):
    """One Ogg page (RFC 3533) holding `body` as one packet: what sf2 reads a compressed sample's length from, not a stream
    any decoder plays."""
    lacing, n = [], len(body)
    while n >= 255:
        lacing.append(255)
        n -= 255
    lacing.append(n)
    return b'OggS' + bytes([0, 4 if eos else 0]) + struct.pack('<qIII', granule, 1, seq, 0) + bytes([len(lacing)]) + bytes(lacing) + body


def smf(notes, path, program=0):
    """A one-track MIDI file (480 ticks a quarter, 120 BPM) of notes (start s, end s, key)."""
    ev = [(0, bytes([0xC0, program]))]
    for on, off, key in notes:
        ev += [(round(on * 960), bytes([0x90, key, 100])), (round(off * 960), bytes([0x80, key, 0]))]
    ev.sort(key=lambda e: (e[0], e[1][0] == 0x90))
    out, last = bytearray(), 0
    for t, msg in ev:
        d, last = t - last, t
        vl = [d & 0x7F]
        d >>= 7
        while d:
            vl.insert(0, (d & 0x7F) | 0x80)
            d >>= 7
        out += bytes(vl) + msg
    out += b'\x00\xff\x2f\x00'
    Path(path).write_bytes(b'MThd' + struct.pack('>IHHH', 6, 0, 1, 480) + b'MTrk' + struct.pack('>I', len(out)) + out)


def seam_db(z, loop, rate):
    """A looped take's seam as played (its start to the loop's end, then the loop once more), on the high-passed level of
    5 ms frames (second differences) against the median of the 200 ms around the jump, in dB (B1's test): (the loudest of
    the frame holding the jump and its two neighbours, the 95th percentile of the frames around them).  One frame alone
    misread real takes: the double bass's recorded seam frame lay 5 dB under its surroundings, the bass clarinet's had a
    frame 10.8 dB over them beside it, and a low brass note's buzz puts every third frame some 12 dB over the median."""
    played = np.concatenate([z[:loop[1]], z[loop[0]:loop[1]]])
    d = np.diff(played, 2)
    fr = int(.005 * rate)
    lev = 20 * np.log10(np.sqrt(np.mean(d[:len(d) // fr * fr].reshape(-1, fr) ** 2, axis=1)) + 1e-12)
    k = loop[1] // fr
    med = np.median(lev[max(0, k - 20):k + 20])
    around = np.concatenate([lev[max(0, k - 20):k - 1], lev[k + 2:k + 20]])
    return float(np.max(lev[k - 1:k + 2]) - med), float(np.percentile(around, 95) - med)


def seam_clean(x, z, loop, rate):
    """Whether a rebuilt take's seam (z) stands no more than 1.5 dB over the recording's own (x) or over its own
    surroundings' 95th percentile, whichever is higher: a jump the loop adds stands out of both."""
    (rec, _), (reb, around) = seam_db(x, loop, rate), seam_db(z, loop, rate)
    return reb <= max(rec, around) + 1.5


def mean_pitch(sig, rate, f0, start, stop):
    """(the median of a take's pitch track between two samples in cents against f0, the frames that found a pitch), by
    motion.pitch_track; None where no frame did.  (The median: the bass trombone's C1 as recorded tracked an octave low in
    six frames of 88, which moved the mean 78 cents.)"""
    from musiclib import motion
    frames = motion.pitch_track(np.asarray(sig, dtype=np.float64), rate, f0, round(start / rate / motion.HOP), round(stop / rate / motion.HOP))
    found = [c for c in frames if c is not None]
    return (float(np.median(found)) if found else None), len(found)


def vibrato_kept(recorded, rebuilt):
    """Whether a colour-only rebuild kept a take's recorded vibrato, each a (spread in cents, rate in Hz) read back: the
    spread within 2 cents or a fifth of it (on the Iowa flutes the rates came back alike and the spreads within 6%, but the
    bass flute's C3, 16% narrower), and the rate within 0.2 Hz where the recording swings at least twice motion's pitch
    floor (VSCO's solo violin on its open G swings 5 cents, a rate read at the floor)."""
    from musiclib import motion
    (s0, r0), (s1, r1) = recorded, rebuilt
    if s0 is None or s1 is None or abs(s1 - s0) >= max(2.0, .2 * s0):
        return False
    return s0 < 2 * motion.FLOORS['pitch'] or bool(r0 and r1 and abs(r1 - r0) <= .2 + 1e-9)   # within 0.2 Hz, as the design states


def first_partial_cents(x, z, rate, f0, start, stop):
    """The first partial's frequency between two samples, z against x, in cents: the peak of the averaged spectrum (32,768
    points) within a semitone of f0, placed by a parabola through its neighbours in dB.  For a makeover that stretches
    the partials above the first (glass), which moves a harmonic comb's pitch: motion.pitch_track read the cello's B3
    88 cents sharp."""
    N = 1 << 15

    def peak(sig):
        seg = np.asarray(sig[start:stop], dtype=np.float64)
        if len(seg) < N:
            seg = np.pad(seg, (0, N - len(seg)))
        frames = np.lib.stride_tricks.sliding_window_view(seg, N)[::N // 4]
        P = np.mean(np.abs(np.fft.rfft(frames * np.hanning(N), axis=1)) ** 2, axis=0)
        lo, hi = int(f0 * 2 ** (-1 / 12) * N / rate), int(np.ceil(f0 * 2 ** (1 / 12) * N / rate))
        k = lo + int(np.argmax(P[lo:hi + 1]))
        a, b, c = 10 * np.log10(P[k - 1:k + 2] + 1e-30)
        return (k + (.5 * (a - c) / (a - 2 * b + c) if a - 2 * b + c else 0.0)) * rate / N
    return 1200 * np.log2(peak(z) / peak(x))


def read_back(sig, rate, f0, start, stop):
    """(spread in cents, rate in Hz) of a take's pitch between two samples (motion.pitch_track and motion.swing), leaving
    out frames more than 300 cents from the track's median: a jump to another partial, not a vibrato (VSCO's open G,
    straight within 5 cents, had 37 of 949 frames a fifth or an octave up, which read as a 183-cent swing)."""
    from musiclib import motion
    frames = motion.pitch_track(np.asarray(sig, dtype=np.float64), rate, f0, round(start / rate / motion.HOP), round(stop / rate / motion.HOP))
    found = [c for c in frames if c is not None]
    if found:
        mid = float(np.median(found))
        found = [c for c in found if abs(c - mid) <= 300]
    return motion.swing(found)


def define(S):
    """The checks of this area, {name: function}; those of the configuration's block only with one."""
    config, rejects, work, xf_bank = S['config'], S['rejects'], S['work'], S['xf_bank']

    def sf3_samples_count_their_streams():
        # 0.13, C1: a compressed sample's start and end are its Ogg stream's bytes, its length the stream's last granule,
        # its loop counted from its own start; 0.12 read the Ogg bytes as PCM and counted bytes as frames
        from musiclib import sf2
        stream = ogg_page(0, b'\x01vorbis header') + ogg_page(-1, b'a packet that ends on no page') + ogg_page(3000, b'audio', eos=True, seq=2)
        sf2.write(work / 'sf3_shape.sf2', 'shape', [{'name': 'z', 'ogg': stream, 'rate': 48000, 'root': 60, 'loop': (100, 2900), 'type': 1}],
                  [{'name': 'i', 'zones': [{'gens': {54: 1}, 'sample': 0}]}], [{'name': 'p', 'bank': 0, 'program': 0, 'zones': [{'gens': {}, 'instrument': 0}]}])
        bank = sf2.read(work / 'sf3_shape.sf2')
        s = bank['samples'][0]
        assert bank['info']['ifil'] == (3, 0) and sf2.compressed(s) and sf2.stereo_type(s) == 1 and s['type'] == 0x11, (bank['info'], s)
        assert sf2.sample_frames(bank, 0) == 3000 and sf2.sample_loop(bank, 0) == (100, 2900), (sf2.sample_frames(bank, 0), sf2.sample_loop(bank, 0))
        assert sf2.inventory(bank)[0]['sample_seconds'] == round(3000 / 48000, 1)
        try:
            sf2.load_sample(bank, 0)
            raise AssertionError('a compressed sample read without FFmpeg')
        except ValueError as e:
            assert 'FFmpeg' in str(e), e
        assert rejects(lambda: sf2.sample_words(bank, 0))
        # what is not one whole stream, or a bank of both kinds, is refused before anything is written
        assert rejects(lambda: sf2.granule_frames(stream[:-1])) and rejects(lambda: sf2.granule_frames(stream + b'x'))
        tone = np.zeros(10, dtype=np.int16)
        assert rejects(lambda: sf2.write(work / 'sf3_mixed.sf2', 'mixed', [{'name': 'a', 'ogg': stream, 'rate': 48000, 'root': 60},
                                                                         {'name': 'b', 'data': tone, 'rate': 48000, 'root': 60}],
                                         [{'name': 'i', 'zones': [{'gens': {}, 'sample': 0}]}], [{'name': 'p', 'bank': 0, 'program': 0, 'zones': [{'gens': {}, 'instrument': 0}]}]))
        assert not (work / 'sf3_mixed.sf2').exists()
        return {'frames': 3000}

    def a_character_is_checked_and_its_bank_copied_whole():
        from make_example import example
        from musiclib import characters, clean, sf2
        from musiclib.model import validate
        p = example()
        sf = next(t for t in p['tracks'] if t['engine'] == 'soundfont')
        good = copy.deepcopy(p)
        next(t for t in good['tracks'] if t['id'] == sf['id'])['character'] = {'words': ['warm:0.5', 'rosiny'], 'params': {'body_db': [1.5, 0, 0, 0, 0]},
                                                                              'toward': {'soundfont': 'erhu', 'patch': [0, 110], 'share': .5}, 'seed': 'x', 'colour': 1}
        warned = validate(good)['warnings']
        assert any('colour' in w for w in warned), warned   # a misspelt field of the character is named
        for bad in ({'words': ['a'] * 7}, {'words': ['warm:2']}, {'params': {'body_db': 'loud'}}, {'toward': {'soundfont': 'erhu', 'patch': [0]}},
                    {'toward': {'soundfont': 'erhu', 'patch': [0, 110], 'share': 2}}, {'seed': True}, {'makeover': 'Big!'}, 'warm',
                    # the table's own (b013b: validate passed these, and only the render refused them)
                    {'words': ['warmer']}, {'params': {'vibrato_rate': 5}}, {'params': {'bow_noise_db': 14}}, {'params': {'bow_noise_db': [1, 2]}},
                    {'params': {'body_db': [1, 2]}}, {'makeover': 'big'}):
            q = copy.deepcopy(p)
            next(t for t in q['tracks'] if t['id'] == sf['id'])['character'] = bad
            assert rejects(lambda: validate(q)), bad
        other = next((t for t in p['tracks'] if t['engine'] != 'soundfont'), None)
        if other is not None:
            q = copy.deepcopy(p)
            next(t for t in q['tracks'] if t['id'] == other['id'])['character'] = {'seed': 1}
            assert rejects(lambda: validate(q))
        # the small bank: the part's preset and its layered presets, every zone, generator, modulator, loop and word as read
        src = sf2.read(xf_bank())
        keep = characters.presets_of(src, {'patch': {'bank': 0, 'program': 48}, 'performance': {'dynamics': [[0, 40], [4, 100]]}})
        samples, insts, presets = characters.subset(src, keep)
        sf2.write(work / 'xf_small.sf2', 'small', samples, insts, presets)
        got = sf2.read(work / 'xf_small.sf2')
        assert sorted((x['bank'], x['program']) for x in got['presets']) == sorted((src['presets'][i]['bank'], src['presets'][i]['program']) for i in keep)
        assert {(x['bank'], x['program']) for x in got['presets']} >= {(0, 48), (16, 48), (32, 48)}, [(x['bank'], x['program']) for x in got['presets']]

        def zones(bank, preset):
            out = []
            for pz in preset['zones']:
                if pz['target'] is None:
                    out.append(('global', sorted(pz['gens'].items()), pz['mods']))
                    continue
                inst = bank['instruments'][pz['target']]
                for iz in inst['zones']:
                    s = bank['samples'][iz['target']] if iz['target'] is not None else None
                    out.append((sorted((k, v) for k, v in pz['gens'].items() if k != 41), pz['mods'], sorted((k, v) for k, v in iz['gens'].items() if k != 53),
                                iz['mods'], s and (s['name'], s['rate'], s['root'], s['correction'], sf2.stereo_type(s))))
            return out
        for x in got['presets']:
            y = next(q for q in src['presets'] if (q['bank'], q['program']) == (x['bank'], x['program']))
            assert zones(got, x) == zones(src, y), (x['name'], zones(got, x)[:2], zones(src, y)[:2])
        by_name = {s['name']: i for i, s in enumerate(src['samples'])}
        for i, s in enumerate(got['samples']):
            j = by_name[s['name']]
            assert np.array_equal(sf2.sample_words(got, i), sf2.sample_words(src, j)) and sf2.sample_loop(got, i) == sf2.sample_loop(src, j), s['name']
        smpl = got['smpl'][1]
        estimate = characters.estimate_bytes(src, keep)
        assert smpl <= estimate <= smpl + 131072, (smpl, estimate)
        # a rebuilt take goes in whole, its length kept; another length is refused
        flipped, _, _ = characters.subset(src, keep, take=lambda k, s, w: (-w.astype(np.int32)).clip(-32768, 32767).astype(np.int16))
        assert all(np.array_equal(a['data'], (-b['data'].astype(np.int32)).clip(-32768, 32767).astype(np.int16)) for a, b in zip(flipped, samples))
        assert rejects(lambda: characters.subset(src, keep, take=lambda k, s, w: w[:-1]))
        # the presets kept are those the part plays: a drum part with no patch plays the kit at bank 128 (midi.py), and a layered
        # part the consecutive layers from banks 16 and 32 only (layered.banks); others play their own preset alone (b013a)
        one = [{'name': 'x', 'data': np.zeros(64, dtype=np.int16), 'rate': 48000, 'root': 60}]
        sf2.write(work / 'kept_presets.sf2', 'kept', one, [{'name': 'i', 'zones': [{'gens': {}, 'sample': 0}]}],
                  [{'name': f'p{b}', 'bank': b, 'program': 0, 'zones': [{'gens': {}, 'instrument': 0}]} for b in (0, 16, 18, 32, 128)])
        kb = sf2.read(work / 'kept_presets.sf2')
        banks_of = lambda tr: sorted(kb['presets'][i]['bank'] for i in characters.presets_of(kb, tr))
        assert banks_of({'patch': {'bank': 0, 'program': 0}, 'performance': {}}) == [0]
        assert banks_of({'patch': {'bank': 0, 'program': 0}, 'performance': {'dynamics': [[0, 40], [4, 100]]}}) == [0, 16, 32]
        assert banks_of({'drums': True, 'program': 0, 'performance': {}}) == [128]
        # the seed's draws (B3.2): the same for the same seed and part whatever else the piece holds, other for another part,
        # inside the ranges measured for the family (0.13 Part G); a vibrato drawn only for a family that plays with one and
        # has a measured range (the strings, the flutes; not the oboe); nothing drawn where nothing was measured (the body)
        fams = characters.table()['families']
        lead = characters.resolve({'seed': 'A piece'}, fams['strings'], 'lead')
        assert lead == characters.resolve({'seed': 'A piece'}, fams['strings'], 'lead') != characters.resolve({'seed': 'A piece'}, fams['strings'], 'alto')
        assert lead['vibrato_hz'] and not characters.past_measured(lead, fams['strings']) and characters.resolve({'seed': 'A piece'}, fams['clarinets'], 'lead')['vibrato_hz'] is None
        P = characters.table()['parameters']
        for i in range(40):
            s_, f_ = characters.resolve({'seed': f'p {i}'}, fams['strings'], 'lead'), characters.resolve({'seed': f'p {i}'}, fams['flutes'], 'lead')
            assert P['vibrato_hz']['measured']['strings'][0] <= s_['vibrato_hz'] <= P['vibrato_hz']['measured']['strings'][1], s_
            assert P['vibrato_cents']['measured']['strings'][0] <= s_['vibrato_cents'] <= P['vibrato_cents']['measured']['strings'][1], s_
            assert P['vibrato_onset_s']['measured']['flutes'][0] <= f_['vibrato_onset_s'] <= P['vibrato_onset_s']['measured']['flutes'][1], f_
            assert s_['body_db'] == [0] * 5 and s_['bow_noise_db'] == 0 and s_['vibrato_onset_s'] == P['vibrato_onset_s']['default'], s_
        assert characters.resolve({'seed': 'A piece'}, fams['oboes'], 'lead')['vibrato_hz'] is None   # plays with one, none measured
        centre = characters.table()['vibrato_centre']
        width = characters.resolve({'params': {'vibrato_cents': 18}}, fams['clarinets'], 'lead')
        rate = characters.resolve({'params': {'vibrato_hz': 6.2}}, fams['brass'], 'lead')
        assert (width['vibrato_hz'], width['vibrato_cents']) == (centre['vibrato_hz'], 18) and (rate['vibrato_hz'], rate['vibrato_cents']) == (6.2, centre['vibrato_cents'])
        assert characters.resolve({'seed': 'A piece', 'params': {'vibrato_cents': 0}}, fams['strings'], 'lead')['vibrato_cents'] == 0
        assert characters.resolve({'words': ['wide:0']}, fams['clarinets'], 'lead')['vibrato_hz'] is None
        # clean keeps a render's small banks: its stem receipts name their entries
        r = work / 'keys_render'
        r.mkdir(exist_ok=True)
        save_json(r / 'project.json', {'title': 't', 'tracks': [{'id': 'a'}, {'id': 'b'}]})
        save_json(r / 'stem_receipts.json', [{'track': 'a', 'cache_key': '1' * 20, 'character': {'key': '2' * 20}}, {'track': 'b', 'cache_key': '3' * 20}])
        assert clean.keys_played(r) == {'1' * 20, '2' * 20, '3' * 20}, clean.keys_played(r)
        save_json(r / 'stem_receipts.json', [{'track': 'a', 'cache_key': '1' * 20, 'character': {'key': 'not a key'}}, {'track': 'b', 'cache_key': '3' * 20}])
        assert clean.keys_played(r) is None
        return {'presets': len(got['presets']), 'samples': len(got['samples']), 'estimate_bytes': estimate}

    def sms_rebuilds_keep_seams_levels_and_vibratos():
        # 0.13, B1 (design section B1's tests): the model's resynthesis, its noise, a rebuilt take's loop seam, whole periods,
        # level and peak, and a take with a recorded vibrato rebuilt colour-only reading back the same vibrato
        from musiclib import sms
        rate = 48000
        rng = np.random.default_rng(7)
        t = np.arange(3 * rate) / rate
        f0 = 220.0
        hs = np.arange(1, 13)
        tone = sum(.3 / h * np.sin(2 * np.pi * f0 * h * t + h) for h in hs)
        noise = .002 * rng.standard_normal(len(t))
        x = (tone + noise) * np.minimum(1, t / .05)
        m = sms.analyze(x, rate, f0)
        det = sms.synth_mq(m['freq'], m['amp'], m['phase'], m['hop'], rate, len(x))
        mid = slice(rate, 2 * rate)
        err = 10 * np.log10(np.mean((x[mid] - det[mid] - noise[mid]) ** 2) / np.mean(tone[mid] ** 2))
        assert err < -40, err   # the partials come back 40 dB under the tone (the residual is the noise)
        # the model, partials and noise shaped to the residual's bands, gives the take's band levels back (within 1 dB from 300 Hz
        # to 15 kHz), and the noise model the residual's own from 500 Hz (a band below holds one or two bins of a 1,024-point
        # frame, and a partial's hole in the residual moves between two of them: 2.2 dB measured at 356 and 449 Hz)
        centres = sms.band_centres(sms.noise_bands(rate))
        band = (centres > 300) & (centres < 15000)
        wide = (centres > 500) & (centres < 15000)
        residual = sms.noise_analyze(x - det, rate)
        made_noise = sms.noise_synth(residual, rate, len(x), seed=5)
        rows = slice(len(residual) // 3, 2 * len(residual) // 3)
        whole = 10 * np.log10(np.median(sms.noise_analyze(det + made_noise, rate)[rows], axis=0) / np.median(sms.noise_analyze(x, rate)[rows], axis=0))
        assert np.max(np.abs(whole[band])) < 1.0, whole[band]
        trip = 10 * np.log10(np.median(sms.noise_analyze(made_noise, rate)[rows], axis=0) / np.median(residual[rows], axis=0))
        assert np.max(np.abs(trip[wide])) < 1.0, trip[wide]
        white = rng.standard_normal(2 * rate)
        back = sms.noise_synth(sms.noise_analyze(white, rate), rate, len(white), seed=3)
        level_back = 10 * np.log10(np.mean(back[rate // 4:-rate // 4] ** 2) / np.mean(white ** 2))
        assert abs(level_back) < .2, level_back
        # a looped take rebuilt with a vibrato: the seam as clean as the recording's, whole periods, the level kept, no peak past 0.98
        period = rate / f0
        loop = (int(round(period * 120)), int(round(period * 520)))
        family = {'periods': 6.0, 'fmax': 16000.0, 'floor_db': 80.0}
        params = {'body_db': [2, 0, -1, -2, -1], 'fine_std_db': 5, 'bow_noise_db': 1, 'bow_noise_tilt_db_oct': 0,
                  'vibrato_hz': 5.6, 'vibrato_cents': 14, 'vibrato_onset_s': .12, 'vibrato_ramp_s': .2}
        words, stats = sms.rebuild(x, rate, 57, loop, params, 11, family)
        y = words.astype(np.float64) / 32768

        assert seam_clean(x, y, loop, rate), (seam_db(x, loop, rate), seam_db(y, loop, rate))
        clicked = y.copy()
        clicked[loop[1] - int(.002 * rate):loop[1]] += .05   # a jump the loop would add: the measure finds it
        assert not seam_clean(x, clicked, loop, rate), seam_db(clicked, loop, rate)
        assert np.max(np.abs(y)) <= .98 + 1e-4 and abs(stats['level_db_vs_recording']) < .1, stats
        assert np.array_equal(words[loop[1]:loop[1] + 16], words[loop[0]:loop[0] + 16])
        # a take whose balance darkens before its loop: its loop kept at its level (b013b: levelled from the attack's end,
        # a loop came back 1 dB under while 0.0 was reported)
        fade_in = np.clip(1 - t / .4, 0, 1)
        moving = sum((.3 / h) * (1 + 2 * fade_in * (h > 3)) * np.sin(2 * np.pi * f0 * h * t + h) for h in hs) * np.minimum(1, t / .05)
        moved, mst = sms.rebuild(moving, rate, 57, loop, {**params, 'body_db': [3, 0, -3, -3, -3], 'vibrato_hz': None, 'vibrato_cents': None}, 13, family)
        in_loop = 10 * np.log10(np.mean((moved[loop[0]:loop[1]] / 32768) ** 2) / np.mean(moving[loop[0]:loop[1]] ** 2))
        assert abs(in_loop) < .1 and abs(in_loop - mst['level_db_vs_recording']) < .02, (in_loop, mst)
        f0n = np.full(loop[1] - loop[0] + 10, f0 * 1.0003)
        out, kappa = sms.partials(f0n, np.ones((len(f0n) // 128 + 2, 3)), 128, np.arange(len(f0n)), rate, np.zeros(3), (0, loop[1] - loop[0]))
        phase_end = 2 * np.pi * np.sum(f0n[:loop[1] - loop[0]] * kappa) / rate
        assert abs(np.angle(np.exp(1j * phase_end))) < 1e-6, phase_end
        # a take with a recorded vibrato (5.5 Hz, 20 cents) keeps it through a colour-only rebuild
        cents = 20 * np.sin(2 * np.pi * 5.5 * t) * np.minimum(1, np.maximum(0, t - .3) / .2)
        phase = 2 * np.pi * np.cumsum(f0 * 2 ** (cents / 1200)) / rate
        vib = sum(.3 / h * np.sin(h * phase) for h in hs) * np.minimum(1, t / .05) + .001 * rng.standard_normal(len(t))
        rebuilt_vib, st = sms.rebuild(vib, rate, 57, None, {**params, 'vibrato_hz': None, 'vibrato_cents': None}, 12, family, recorded_vibrato=True)
        z = rebuilt_vib.astype(np.float64) / 32768
        (s0, r0), (s1, r1) = read_back(vib, rate, f0, int(.8 * rate), int(2.8 * rate)), read_back(z, rate, f0, int(.8 * rate), int(2.8 * rate))
        assert st['colour_only'] and abs(s1 - s0) < 2 and r0 and r1 and abs(r1 - r0) < .2, (s0, r0, s1, r1)
        return {'resynthesis_error_db': round(float(err), 1), 'seam_db': [[round(v, 2) for v in seam_db(z_, loop, rate)] for z_ in (x, y)],
                'vibrato_read_back': [[round(s0, 1), r0], [round(s1, 1), r1]]}

    def makeovers_are_checked_and_keep_seams_levels_and_pitch():
        # 0.13, B6 (the owner, 2026-12-03: an agent may make a part over, for a purpose it states): what validation and the
        # table refuse, what a makeover resolves to, and each makeover on a synthetic looped take: the seam as clean as the
        # recording's, the level over the loop within 0.1 dB, no peak past 0.98, the 16 words after the loop its first 16,
        # the same take from the same seed, and the pitch held (the first partial for glass, whose stretch moves a comb's
        # pitch; none for breath, a tone 18 dB under noise shaped like it)
        from make_example import example
        from musiclib import characters, makeover, sms
        from musiclib.model import validate
        p = example()
        sf = next(t for t in p['tracks'] if t['engine'] == 'soundfont')
        good = copy.deepcopy(p)
        next(t for t in good['tracks'] if t['id'] == sf['id'])['character'] = {'makeover': 'glass', 'purpose': 'a dream sequence', 'seed': 'x'}
        assert not any('purpose' in w for w in validate(good)['warnings'])
        for bad in ({'makeover': 'glass'}, {'makeover': 'glass', 'purpose': ' '}, {'makeover': 'glass', 'purpose': 'x' * 301},
                    {'makeover': 'glass', 'purpose': 'a dream', 'words': ['warm']}, {'makeover': 'glass', 'purpose': 'a dream', 'params': {'bow_noise_db': 1}},
                    {'purpose': 'a dream'}, {'makeover': 'shiny', 'purpose': 'a dream'}, {'makeover': 'glass', 'purpose': 3}):
            q = copy.deepcopy(p)
            next(t for t in q['tracks'] if t['id'] == sf['id'])['character'] = bad
            assert rejects(lambda: validate(q)), bad
        assert characters.resolve({'makeover': 'section', 'purpose': 'a few players', 'seed': 'x'}, {'vibrato': 'idiomatic'}, 'v') == {'makeover': 'section', 'seed': 'x'}
        assert set(characters.table()['makeovers']) == {'bigger', 'toward_erhu', 'section', 'breath', 'glass'}
        rate = 48000
        rng = np.random.default_rng(9)
        t = np.arange(3 * rate) / rate
        f0, hs = 220.0, np.arange(1, 13)
        x = (sum(.3 / h * np.sin(2 * np.pi * f0 * h * t + h) for h in hs) + .002 * rng.standard_normal(len(t))) * np.minimum(1, t / .05)
        period = rate / f0
        loop = (int(round(period * 120)), int(round(period * 520)))
        x = x[:loop[1] + 16]
        family = {'periods': 6.0, 'fmax': 16000.0, 'floor_db': 80.0}
        own = {57: makeover.steady(x, rate, 57, loop, family)}
        other = sum(.3 * (1 if h % 3 else 4) / h * np.sin(2 * np.pi * 261.63 * h * t) for h in hs)[:loop[1] + 16]   # a darker, odd-leaning "erhu"
        refs = {60: [makeover.steady(other, rate, 60, (int(rate * .6), int(rate * 1.4)), family)]}
        ctx = {'bigger': makeover.contexts('bigger', own), 'toward_erhu': makeover.contexts('toward_erhu', own, refs)}
        rows = {}
        a_, b_ = sms.steady_span(x, rate, loop)
        for name in characters.table()['makeovers']:
            take = makeover.for_take(name, ctx.get(name, {}), 57)
            words, st = makeover.rebuild(x, rate, 57, loop, name, 21, family, take)
            again, _ = makeover.rebuild(x, rate, 57, loop, name, 21, family, take)
            y = words.astype(np.float64) / 32768
            assert np.array_equal(words, again) and len(words) == len(x), name
            assert seam_clean(x, y, loop, rate), (name, seam_db(x, loop, rate), seam_db(y, loop, rate))
            assert np.max(np.abs(y)) <= .98 + 1e-4 and abs(st['level_db_vs_recording']) < .1, (name, st)
            assert np.array_equal(words[loop[1]:loop[1] + 16], words[loop[0]:loop[0] + 16]), name
            if name == 'glass':
                moved = first_partial_cents(x, y, rate, f0, a_, b_)
                assert abs(moved) < 10, (name, moved)
            elif name != 'breath':
                moved, n = mean_pitch(y, rate, f0, a_, b_)
                assert moved is not None and abs(moved - mean_pitch(x, rate, f0, a_, b_)[0]) < 25, (name, moved)
            rows[name] = {'level_db': st['level_db_vs_recording'], 'seam_db': [round(v, 2) for v in seam_db(y, loop, rate)], 'pitch_cents': round(float(moved), 2) if name != 'breath' else None}
        from musiclib import render
        from musiclib.played import Clock
        q = copy.deepcopy(good)
        part = next(t for t in q['tracks'] if t['id'] == sf['id'])
        ident = lambda t: render.digest(render.synthesis_identity(q, Clock(q), t, {}, 'r'))
        reworded = {**part, 'character': {**part['character'], 'purpose': 'another sentence', 'comment': 'a note'}}
        assert ident(part) == ident(reworded) != ident({**part, 'character': {**part['character'], 'makeover': 'section'}})
        try:
            makeover.rebuild(x, rate, 57, None, 'glass', 1, family, {})
            raise AssertionError('a makeover played an unlooped take')
        except ValueError as e:
            assert 'looped takes' in str(e), e
        # b013d, finding 4: the reference take of middle loudness is read as it plays, its words less its zones'
        # attenuation: three takes played at 0.04, 0.6 and 0.2 and stored as a lite bank stores them (each raised to
        # near full scale, its zones attenuated by as much), whose words alone would name the loud one
        from musiclib import characters as ch
        stored = {0: .95, 1: .96, 2: .97}
        played = {0: .04, 1: .6, 2: .2}
        words = {k: np.full(1000, int(v * 32767), dtype='<i2') for k, v in stored.items()}
        att = {k: 20 * np.log10(stored[k] / played[k]) for k in stored}
        assert ch.middle_take([0, 1, 2], words, att) == 2 and ch.middle_take([0, 1, 2], words, {}) == 1
        # finding 5: a stereo pair read as one at the balance it plays at: a half attenuated 20 dB more counts a tenth
        left, right = np.full(100, .9), np.full(100, .9)
        assert np.allclose(ch.stereo_mean(left, right, 3.0, 23.0), .5 * (.9 + .09)) and np.allclose(ch.stereo_mean(left, right, 5.0, 5.0), .9)
        return rows

    def variety_draws_equivalents_and_colour():
        # 0.13, D1: a piece's own pick among the guides' equivalents its configuration has, drawn from the title and the part
        # (the same seed the same pick, two seeds two picks where the list has more than one), the Steinway outside lo-fi and
        # an upright with its decision in it, nothing for a style no guide names, and a colour of three bands within 1.5 dB
        from musiclib import variety
        every = {'soundfonts': {n: {} for n in ('bass_darkblack', 'bass_pick', 'bass_finger', 'fsbs_dist1', 'fsbs_dist2', 'fsbs_clean',
                                                'guitar_shiny', 'rusty', 'vcsl', 'vcsl_keys', 'vsco_colors')}}
        picks = {variety.choose(every, 'bass', 'rock/alternative', ['A title', f'bass{i}'])[0] for i in range(40)}
        assert picks == {'bass_darkblack 0:33', 'bass_pick 0:0'}, picks   # bass_finger is named for an anime opening alone
        assert 'bass_finger 0:0' in {variety.choose(every, 'bass', 'jpop/anime-opening', ['T', f'b{i}'])[0] for i in range(40)}
        assert variety.choose(every, 'bass', 'rock/punk', ['T', 'b']) == variety.choose(every, 'bass', 'rock/punk', ['T', 'b'])
        no_pick = {'soundfonts': {k: v for k, v in every['soundfonts'].items() if k != 'bass_pick'}}
        assert {variety.choose(no_pick, 'bass', 'rock/punk', ['T', f'b{i}'])[0] for i in range(40)} == {'bass_darkblack 0:33'}
        assert variety.choose(every, 'bass', 'beats/lo-fi', ['T', 'b']) is None and variety.choose({}, 'kit', 'rock/punk', ['T', 'k']) is None
        assert variety.choose(every, 'kit', None, ['T', 'k']) == ('rusty 0:0', None)
        assert variety.choose(every, 'piano', 'pop/ballad', ['T', 'p']) == ('vcsl 0:0', None)
        upright, decision = variety.choose(every, 'piano', {'primary': 'beats/lo-fi'}, ['T', 'p'])
        assert upright in variety.UPRIGHTS[0] and decision[0] == 'piano' and "upright's sound" in decision[1], (upright, decision)
        assert {variety.choose(every, 'guitar_distorted', 'rock/heavy-metal', ['T', f'g{i}'])[0] for i in range(40)} == {'fsbs_dist1 0:0', 'fsbs_dist2 0:0'}
        eq = variety.colour(['T', 'p'])
        assert [b for b, _ in eq] == [120, 1000, 5000] and all(-1.5 <= g <= 1.5 for _, g in eq) and eq == variety.colour(['T', 'p']) != variety.colour(['T', 'q'])
        assert rejects(lambda: variety.choose(every, 'harp', None, ['T', 'h']))
        # b013d, finding 7: the style that governs the timbre draws (a lo-fi piece borrowing rock's timbre has rock's basses
        # and the Steinway), as styles.governing reads it
        hybrid = {'primary': 'beats/lo-fi', 'borrow': {'timbre': 'rock/alternative'}}
        assert variety.choose(every, 'bass', hybrid, ['T', 'b'])[0] in {'bass_darkblack 0:33', 'bass_pick 0:0'}
        assert variety.choose(every, 'piano', hybrid, ['T', 'p']) == ('vcsl 0:0', None)
        assert variety.choose(every, 'bass', {'primary': 'rock/punk', 'borrow': {'timbre': 'beats/lo-fi'}}, ['T', 'b']) is None
        # finding 6: a preset the part names through `soundfont` and `patch` stays as named, as one named by `instrument`
        # does; vary still gives the colour
        from musiclib.builder import Song
        song = Song('Varied by fields', bars=2, style='beats/lo-fi', characters=None)
        song._config_dict = lambda: every
        named = song.part('keys', 'chords', soundfont='vcsl', patch={'bank': 0, 'program': 0}, vary='piano')
        track = next(t for t in song.project['tracks'] if t['id'] == 'keys')
        assert track['soundfont'] == 'vcsl' and track['patch'] == {'bank': 0, 'program': 0} and len(track['mix']['eq']) == 3, track
        return {'bass_picks_in_rock': sorted(picks), 'colour': eq}

    def audition_names_hears_and_leaves_out_characters():
        # 0.13, B4.2: audition's character forms (words joined by '/', a strength after '@'), their labels, and what each
        # sound does to a part's character: `character:` keeps the part's bank, patch and key map; an explicit SoundFont
        # sound clears the old character before taking its own; another engine leaves it out and says so
        from musiclib import audition, synth
        a = audition.parse_sound('character:warm/rosiny@0.5')
        b = audition.parse_sound('soundfont:default:0:40+character=bright')
        c = audition.parse_sound('soundfont:default:0:40+character_file=mine.json')
        assert a == ('character', ('warm', 'rosiny:0.5')) and audition.label(a) == 'character_warm-rosiny_p05', (a, audition.label(a))
        assert b == ('soundfont', 'default', 0, 40, ('character', ('bright',))) and audition.label(b) == 'soundfont_default_0_40_character_bright', b
        assert c[4] == ('character_file', 'mine.json') and audition.label(c) == 'soundfont_default_0_40_character_file_mine', c
        for bad in ('character:loud', 'character:warm@2', 'character:' + '/'.join(['warm'] * 7), 'soundfont:default:0:40+makeover=big',
                    'soundfont:default:0:40+character_file=../mine.json', 'soundfont:default:0:40+character_file=sub/mine.json',
                    'soundfont:default:0:40+character=warm+character=dark'):
            assert rejects(lambda: audition.parse_sound(bad)), bad
        part = {'id': 'v', 'engine': 'soundfont', 'soundfont': 'iowa_strings', 'patch': {'bank': 0, 'program': 40}, 'key_map': {'60': 62},
                'notes': [], 'performance': {'notes': {}, 'legato': {'mode': 'crossfade'}}, 'character': {'seed': 'a line'}}
        t = copy.deepcopy(part)
        assert audition.with_sound(t, a) == [] and t['character'] == {'words': ['warm', 'rosiny:0.5']}, t
        assert all(t[k] == part[k] for k in ('engine', 'soundfont', 'patch', 'key_map', 'performance')), t
        t = copy.deepcopy(part)
        assert audition.with_sound(t, ('without_character',)) == [] and 'character' not in t and t['patch'] == part['patch'], t
        t = copy.deepcopy(part)
        audition.with_sound(t, audition.parse_sound('soundfont:default:0:0'))
        assert 'character' not in t and t['patch'] == {'bank': 0, 'program': 0} and 'key_map' not in t, t
        t = copy.deepcopy(part)
        audition.with_sound(t, b)
        assert t['character'] == {'words': ['bright']}, t
        t = copy.deepcopy(part)
        left = audition.with_sound(t, audition.parse_sound(f'synth:{next(iter(synth.presets()))}'))
        assert 'character' in left and 'legato' in left and 'character' not in t, (left, t)
        assert rejects(lambda: audition.with_sound({**copy.deepcopy(part), 'engine': 'synth', 'synth': {'preset': 'pluck'}}, a))
        from musiclib import starter   # (b013b: start took the sound and left its character out)
        assert rejects(lambda: starter.start(work / 'start_with_character', 'A line', ['a:2'], ['solo melody soundfont:default:0:40+character=warm']))
        assert not (work / 'start_with_character').exists()
        return {'labels': [audition.label(x) for x in (a, b, c)]}

    found = {'sf3_samples_count_their_streams': sf3_samples_count_their_streams,
             'a_character_is_checked_and_its_bank_copied_whole': a_character_is_checked_and_its_bank_copied_whole,
             'sms_rebuilds_keep_seams_levels_and_vibratos': sms_rebuilds_keep_seams_levels_and_vibratos,
             'makeovers_are_checked_and_keep_seams_levels_and_pitch': makeovers_are_checked_and_keep_seams_levels_and_pitch,
             'variety_draws_equivalents_and_colour': variety_draws_equivalents_and_colour,
             'audition_names_hears_and_leaves_out_characters': audition_names_hears_and_leaves_out_characters}
    if not config:
        return found
    render, p, cache = S['render'], S['p'], S['cache']

    def xf_config(name):
        from musiclib.model import file_hash as fh
        bank = xf_bank()
        cfg = json.loads(Path(config).read_text(encoding='utf-8'))
        for key in ('fluidsynth', 'ffmpeg', 'soundfont'):
            value = Path(cfg[key]['path'])
            cfg[key]['path'] = str(value if value.is_absolute() else Path(config).resolve().parent / value)
        cfg['soundfonts'] = {'xf': {'path': str(bank), 'sha256': fh(bank)}}
        save_json(work / name, cfg)
        return work / name

    def sf3_banks_decode_whole_and_play_as_sf2():
        from musiclib import audio, bankcheck, sf2, sf3
        cfg = audio.load_config(config)
        ffmpeg = cfg['ffmpeg']['path']
        out = {}
        # the default bank (MS Basic, SF3): each take decodes to its granule's frames with the libvorbis decoder, take 1500
        # among them, which FFmpeg's default decoding leaves 128 frames short; without libvorbis a compressed take is refused
        # with the reason (FFmpeg's own decoder misplaced takes: Astra's review b013a)
        msb = sf2.read(cfg['soundfont']['path'])
        if any(sf2.compressed(s) for s in msb['samples']) and sf2.has_libvorbis(ffmpeg):
            for i in (0, 117, 211, 1500):
                if i >= len(msb['samples']):
                    continue
                stream = sf2._stream_bytes(msb, msb['samples'][i])
                x = sf2.decode_stream(stream, ffmpeg)
                assert len(x) == sf2.granule_frames(stream), (i, len(x))
            sf2._decoders[str(ffmpeg)] = False
            try:
                sf2.decode_stream(stream, ffmpeg)
                raise AssertionError('a compressed take decoded without libvorbis')
            except ValueError as e:
                assert 'libvorbis' in str(e), e
            finally:
                del sf2._decoders[str(ffmpeg)]
            out['default_bank_takes'] = 'decoded to their granules'
        if not sf3.has_encoder(ffmpeg):
            return {**out, 'written': 'skipped: this FFmpeg has no libvorbis encoder (setup.md)'}
        rate = 48000
        t = np.arange(2 * rate) / rate
        tone = (.5 * np.sin(2 * np.pi * 240 * t)).astype(np.float32)
        pluck = (.6 * np.exp(-3 * t) * np.sin(2 * np.pi * 330 * t)).astype(np.float32)
        loop = (50 * 200, 150 * 200)   # whole periods of 240 Hz at 48 kHz: a seamless loop
        # a soft take 12 dB under the loud one, and a stereo pair whose right side lies 12 dB under its left (b013a: a player
        # that scales each compressed take to its peak played such takes 0.004 dB apart and lost the pair's balance)
        samples = [{'name': 'tone', 'data': tone, 'rate': rate, 'root': 59, 'loop': loop}, {'name': 'pluck', 'data': pluck, 'rate': rate, 'root': 64},
                   {'name': 'L', 'data': tone * .9, 'rate': rate, 'root': 59, 'loop': loop, 'type': 4, 'link': 3},
                   {'name': 'R', 'data': tone * .9 / 4, 'rate': rate, 'root': 59, 'loop': loop, 'type': 2, 'link': 2},
                   {'name': 'soft', 'data': tone / 4, 'rate': rate, 'root': 59, 'loop': loop}]
        insts = [{'name': 'held', 'global': {38: sf2.timecents(.3)}, 'zones': [{'gens': {43: (40, 70), 54: 1}, 'sample': 0}]},
                 {'name': 'pluck', 'zones': [{'gens': {43: (71, 90)}, 'sample': 1}]},
                 {'name': 'pair', 'zones': [{'gens': {54: 1, 17: -500}, 'sample': 2}, {'gens': {54: 1, 17: 500}, 'sample': 3}]},
                 {'name': 'soft', 'global': {48: 25}, 'zones': [{'gens': {54: 1}, 'sample': 4}]}]
        presets = [{'name': 'held', 'bank': 0, 'program': 0, 'zones': [{'gens': {}, 'instrument': 0}, {'gens': {}, 'instrument': 1}]},
                   {'name': 'pair', 'bank': 0, 'program': 1, 'zones': [{'gens': {}, 'instrument': 2}]},
                   {'name': 'soft', 'bank': 0, 'program': 2, 'zones': [{'gens': {}, 'instrument': 3}]}]
        sf2.write(work / 'lite.sf2', 'lite', samples, insts, presets)
        sf3.write(work / 'lite.sf3', 'lite', samples, insts, presets, ffmpeg)
        sf3.write(work / 'lite_again.sf3', 'lite', samples, insts, presets, ffmpeg)
        assert (work / 'lite.sf3').read_bytes() == (work / 'lite_again.sf3').read_bytes(), 'the same bank encoded twice gave other bytes'
        a, b = sf2.read(work / 'lite.sf2'), sf2.read(work / 'lite.sf3')
        assert a['presets'] == b['presets'] and b['info']['ifil'] == (3, 0)
        # the same zones but each take's attenuation, which makes up for the take raised to full scale
        drop48 = lambda insts: [[{k: v for k, v in z['gens'].items() if k != 48} for z in it['zones']] for it in insts]
        assert drop48(a['instruments']) == drop48(b['instruments']), 'the SF3 zones differ beyond their attenuation'
        for i in range(len(samples)):
            x, ref = sf2.load_sample(b, i, ffmpeg).astype(np.float64), sf2.load_sample(a, i).astype(np.float64)
            g = float(np.dot(x, ref) / np.dot(ref, ref))
            err = 20 * np.log10(np.sqrt(np.mean((x - g * ref) ** 2)) / np.sqrt(np.mean((g * ref) ** 2)))
            assert len(x) == len(ref) == sf2.sample_frames(b, i) and sf2.sample_loop(a, i) == sf2.sample_loop(b, i) and err < -30, (i, len(x), err)
            assert .97 < float(np.max(np.abs(x))) < 1.03 and sf2.stereo_type(a['samples'][i]) == sf2.stereo_type(b['samples'][i]), (i, float(np.max(np.abs(x))))
        bankcheck.refuse_unsafe(work / 'lite.sf3')
        # FluidSynth plays it as it plays the SF2: a looped note held, a plucked one, the release after; the soft take; the pair
        smf([(0.0, 1.5, 60), (2.0, 2.4, 76)], work / 'lite.mid')
        smf([(0.0, 1.5, 60)], work / 'lite_pair.mid', program=1)
        smf([(0.0, 1.5, 60)], work / 'lite_soft.mid', program=2)
        heard = {}
        for name in ('lite.sf2', 'lite.sf3'):
            for mid in ('lite', 'lite_pair', 'lite_soft'):
                out_wav = work / f'{name}.{mid}.wav'
                audio.fluidsynth(cfg, str(work / name), work / f'{mid}.mid', out_wav, work, label=f'fs_{name.replace(".", "_")}_{mid}')
                heard[name, mid] = np.asarray(audio.read_wav(out_wav)[0], dtype=np.float64)

        def level(z, s0, s1, ch=None):
            seg = z[int(s0 * audio.RATE):int(s1 * audio.RATE)]
            seg = seg if ch is None else seg[:, ch]
            return 20 * np.log10(np.sqrt(np.mean(seg ** 2)) + 1e-12)

        def end(z):
            above = np.nonzero(np.max(np.abs(z), axis=1) > 1e-4)[0]
            return (above[-1] + 1) / audio.RATE
        x, y = heard['lite.sf2', 'lite'], heard['lite.sf3', 'lite']
        diffs = [level(y, s0, s1) - level(x, s0, s1) for s0, s1 in ((.2, 1.4), (2.0, 2.4), (1.5, 1.9))]
        soft = level(heard['lite.sf3', 'lite_soft'], .2, 1.4) - level(heard['lite.sf2', 'lite_soft'], .2, 1.4)
        balance = [level(heard[n, 'lite_pair'], .2, 1.4, 0) - level(heard[n, 'lite_pair'], .2, 1.4, 1) for n in ('lite.sf2', 'lite.sf3')]
        assert len(x) == len(y) and max(abs(d) for d in diffs + [soft]) < .5 and abs(end(x) - end(y)) < .001, (len(x), len(y), diffs, soft, end(x), end(y))
        assert abs(balance[0] - balance[1]) < .5, balance
        return {**out, 'level_differences_db': [round(d, 2) for d in diffs], 'soft_take_db': round(soft, 2),
                'pair_balance_db': [round(v, 2) for v in balance], 'sf3_bytes': (work / 'lite.sf3').stat().st_size}

    def a_part_with_a_character_plays_its_own_bank():
        from musiclib import characters, sf2
        from musiclib.clean import clean
        cfg_file = xf_config('character_config.json')
        piece = work / 'character_piece'
        piece.mkdir(exist_ok=True)
        q = copy.deepcopy(p)
        q['clock'] = {'bars': 2, 'meter': [4, 4], 'tempo': [[0, 90]], 'tail_seconds': 2}
        q['sections'] = [{'id': 'line', 'start_bar': 0, 'bars': 2, 'intent': 'A slurred line'}]
        line = [60, 64, 67, 64, 60, 62, 64, 67]
        t = copy.deepcopy(p['tracks'][0])
        t.update(id='leg', soundfont='xf', patch={'bank': 0, 'program': 48}, program=48, bank=0, role='melody', range=[55, 75])
        t['notes'] = [{'id': f'leg_{i}', 'on': i, 'duration': 1, 'pitch': x} for i, x in enumerate(line)]
        t['performance'] = {'notes': {f'leg_{i}': {'velocity': 80} for i in range(len(line))}, 'legato': {'mode': 'crossfade', 'crossfade_ms': 100},
                            'dynamics': [[0, 40], [8, 127]], 'dynamics_mode': 'crossfade'}
        t['mix'] = {**t['mix'], 'reverb_db': None, 'delay_db': None, 'level_dbfs': -20, 'pan': 0}
        q['tracks'] = [t]
        q['mix'] = {'chain': 'bus', 'dynamics': 'wide', 'target_lufs': -20}
        save_json(piece / 'song.json', q)
        render(piece / 'song.json', piece / 'plain', cfg_file)
        t['character'] = {'seed': 'a slurred line', 'words': ['warm:0.5']}
        save_json(piece / 'song.json', q)
        # a preset not on the table's list is refused before anything is written, with the presets that are
        try:
            render(piece / 'song.json', piece / 'refused', cfg_file)
            raise AssertionError('a preset not on the list took a character')
        except ValueError as e:
            assert 'takes no character' in str(e) and 'iowa_strings 0:40 (Violin)' in str(e) and not (piece / 'refused').exists(), e
        # the fixture's sustained preset listed for this check only, as a string family's
        table = characters.table()
        saved = list(table['presets'])
        table['presets'] = saved + [{'soundfont': 'xf', 'bank': 0, 'program': 48, 'name': 'held', 'family': 'strings'}]
        try:
            render(piece / 'song.json', piece / 'with', cfg_file)
            render(piece / 'song.json', piece / 'again', cfg_file)
            sized = characters.sized_fonts(q, {'leg': {'path': str(xf_bank()), 'sha256': file_hash(xf_bank())}})
        finally:
            table['presets'] = saved
        row = lambda r: json.loads((piece / r / 'stem_receipts.json').read_text(encoding='utf-8'))[0]
        plain, with_, again = row('plain'), row('with'), row('again')
        ch = with_['character']
        # rebuilt takes: another raw take, under another cache key, from the part's own bank, with the parameters it resolved to
        assert with_['raw_sha256'] != plain['raw_sha256'] and with_['cache_key'] != plain['cache_key'], (with_, plain)
        assert ch['derived_from'] == file_hash(xf_bank()) and [0, 48] in ch['presets'] and [16, 48] in ch['presets'] and [32, 48] in ch['presets'], ch
        assert ch['params']['body_db'] != [0] * 5 and ch['params']['vibrato_hz'] and ch['past_measured'] == ['body_db'] and ch['peak_cuts'] == 0, ch   # `warm` moves a body nothing measured
        entry = piece / 'cache' / ch['key']
        receipt = json.loads((entry / 'receipt.json').read_text(encoding='utf-8'))
        assert file_hash(entry / 'bank.sf2') == ch['sha256'] == receipt['sha256'] and receipt['key'] == ch['key'] and not ch['reused'], (ch, receipt)
        assert again['cache_hit'] and again['character']['reused'] and again['character']['sha256'] == ch['sha256'], again
        # judged for memory by its small bank, before it is built
        assert sized['leg']['bytes'] >= sf2.read(entry / 'bank.sf2')['smpl'][1], sized
        # clean keeps the bank while a render that played it stays, and lists it once none does
        listed = lambda report: sorted(x['path'] for x in report['listed'])
        keep_with = clean(piece, [piece / 'with'])
        assert f'cache/{ch["key"]}' not in listed(keep_with) and 'plain' in listed(keep_with), listed(keep_with)
        keep_plain = clean(piece, [piece / 'plain'])
        assert f'cache/{ch["key"]}' in listed(keep_plain) and f'cache/{with_["cache_key"]}' in listed(keep_plain), listed(keep_plain)
        return {'bank_key': ch['key'], 'presets': ch['presets']}

    def new_pieces_auditions_and_review_meet_characters():
        # 0.13, B3.4, B4.2 and B4.3, the fixture's sustained preset listed for this check only, as a string family's: a script
        # marked as new gives its melody a seed character only while characters.json's default_on is true; an audition of a
        # part with a character also plays it without, and gives each version's figures on its longest held note (they were
        # read under a suppression, so a fault would drop them unseen); review describes a character past what is measured
        # and asks nothing
        from musiclib import audio, characters, starter, summary
        from musiclib.audition import audition
        from musiclib.builder import Song
        from musiclib.review import review
        cfg_file = xf_config('new_piece_config.json')
        starter.start(work / 'new_piece_started', 'A line', ['a:2'], ['lead melody'])
        assert "characters='auto'" in (work / 'new_piece_started' / 'compose.py').read_text(encoding='utf-8')
        piece = work / 'new_piece'
        piece.mkdir(exist_ok=True)
        table = characters.table()
        saved = list(table['presets']), table['default_on']
        table['presets'] = saved[0] + [{'soundfont': 'xf', 'bank': 0, 'program': 48, 'name': 'held', 'family': 'strings'}]

        def written(flag, on):
            table['default_on'] = on
            song = Song('A slurred line', 2, config=str(cfg_file), characters=flag)
            for ident, role, instrument, extra in (('lead', 'melody', 'xf 0:48', {}), ('chords', 'harmony', 'xf 0:48', {}),
                                                    ('layer', 'countermelody', 'xf 16:48', {}),
                                                    ('own', 'countermelody', 'xf 0:48', {'character': {'words': ['warm']}}),
                                                    ('out', 'countermelody', 'xf 0:48', {'character': None}),
                                                    ('fields', 'melody', None, {'soundfont': 'xf', 'patch': {'bank': 0, 'program': 48}})):
                song.part(ident, role, instrument, **extra)
            return {t['id']: t.get('character') for t in song.project['tracks']}
        try:
            on, off, unmarked = written('auto', True), written('auto', False), written(None, True)
            table['default_on'] = saved[1]
            q = copy.deepcopy(p)
            q['clock'] = {'bars': 2, 'meter': [4, 4], 'tempo': [[0, 90]], 'tail_seconds': 2}
            q['sections'] = [{'id': 'line', 'start_bar': 0, 'bars': 2, 'intent': 'A held line'}]
            t = copy.deepcopy(p['tracks'][0])
            t.update(id='leg', soundfont='xf', patch={'bank': 0, 'program': 48}, program=48, bank=0, role='melody', range=[55, 75])
            t['notes'] = [{'id': 'leg_0', 'on': 0, 'duration': 2, 'pitch': 60}, {'id': 'leg_1', 'on': 2, 'duration': 2, 'pitch': 64},
                          {'id': 'leg_2', 'on': 4, 'duration': 4, 'pitch': 67}]
            t['performance'] = {'notes': {'leg_0': {'velocity': 90}, 'leg_1': {'velocity': 90}, 'leg_2': {'velocity': 90, 'gate': .25}}}
            t['mix'] = {**t['mix'], 'reverb_db': None, 'delay_db': None, 'level_dbfs': -20, 'pan': 0}
            t['character'] = {'seed': 'a held line'}
            q['tracks'] = [t]
            q['mix'] = {'chain': 'bus', 'dynamics': 'wide', 'target_lufs': -20}
            save_json(piece / 'song.json', q)
            audition(piece / 'song.json', 'leg', [('character', ('bright', 'singing:0.5')), ('synth', 'supersaw_lead')], 1, 2, piece / 'audition', cfg_file)
            # an alternative its render would refuse is refused before the first version renders (b013b): the fixture's
            # layer preset listed for this check as a take recorded with vibrato, given a vibrato word
            from musiclib import sf2
            layer = next(x['name'] for x in sf2.read(xf_bank())['presets'] if (x['bank'], x['program']) == (16, 48))
            table['presets'].append({'soundfont': 'xf', 'bank': 16, 'program': 48, 'name': layer, 'family': 'flutes_recorded'})
            try:
                audition(piece / 'song.json', 'leg', [('soundfont', 'xf', 16, 48, ('character', ('singing',)))], 1, 2, piece / 'audition_refused', cfg_file)
                raise AssertionError('a vibrato word on a take recorded with vibrato was auditioned')
            except ValueError as e:
                assert 'recorded with its own vibrato' in str(e), e
            refused = piece / 'audition_refused'   # (refused before its folder is made)
            assert not refused.exists() or not any(x.is_dir() and x.name != 'cache' for x in refused.iterdir()), list(refused.iterdir())
            past = copy.deepcopy(q)
            past['tracks'][0]['character'] = {'seed': 'a held line', 'params': {'vibrato_cents': 40}}
            cfg = audio.load_config(cfg_file)
            r_in, r_past = review(q, piece / 'review_in', cfg), review(past, piece / 'review_past', cfg)
            r_score = review(past, piece / 'review_score', None)   # the score alone describes it too (b013b)
            # a seed whose drawn vibrato `wide` carries past the measured width: the strings' range names the width alone, and
            # the score alone reads the family from the table (b013c: it took one that draws none; read as one, the vibrato's
            # rate would be named as unmeasured too)
            strings = characters.table()['families']['strings']
            seed = next(f'seed {i}' for i in range(500) if characters.past_measured(characters.resolve({'seed': f'seed {i}', 'words': ['wide']}, strings, 'leg'), strings) == ['vibrato_cents'])
            assert characters.past_measured(characters.resolve({'seed': seed, 'words': ['wide']}, {'vibrato': 'none'}, 'leg'), {'vibrato': 'none'}) != ['vibrato_cents']
            wide = copy.deepcopy(q)
            wide['tracks'][0]['character'] = {'seed': seed, 'words': ['wide']}
            r_wide_score, r_wide_cfg = review(wide, piece / 'review_wide_score', None), review(wide, piece / 'review_wide_cfg', cfg)
        finally:
            table['presets'], table['default_on'] = saved
        assert on == {'lead': {'seed': 'A slurred line'}, 'chords': None, 'layer': None, 'own': {'words': ['warm']}, 'out': None,
                      'fields': {'seed': 'A slurred line'}}, on   # a preset given as fields too (b013c)
        assert off == unmarked == {**on, 'lead': None, 'fields': None}, (off, unmarked)
        rows = {r['sound']: r for r in json.loads((piece / 'audition' / 'audition.json').read_text(encoding='utf-8'))['versions']}
        assert list(rows) == ['as_written', 'without_character', 'character_bright-singing_p05', 'synth_supersaw_lead'], list(rows)
        synth_fig = rows.pop('synth_supersaw_lead').get('character_figures') or {}
        assert synth_fig.get('note') in ('C4', 'E4') and synth_fig.get('distance_db_from_recording') is not None, synth_fig   # every engine
        fig = {k: r.get('character_figures') for k, r in rows.items()}
        # the longest written note, G4, sounds a quarter of its length: its middle is silent, and the next longest is read
        assert all(f and f['note'] in ('C4', 'E4') and f['noise_db_vs_tone'] is not None and f['noise_db_vs_tone'] < -3 for f in fig.values()), fig
        assert 'distance_db_from_recording' not in fig['without_character'] and 'params' not in fig['without_character'], fig
        assert fig['as_written']['distance_db_from_recording'] > 0 and fig['as_written']['past_measured'] == [], fig
        sung, plain = fig['character_bright-singing_p05'], fig['without_character']
        assert sung['vibrato_hz'] and 4.5 < sung['vibrato_hz'] < 7.5 and sung['vibrato_cents_spread'] > (plain['vibrato_cents_spread'] or 0) + 5, fig
        assert plain['vibrato_hz'] is None, plain   # a straight take: no rate given for no swing
        assert 'character_past_measured' not in r_in and r_past['character_past_measured'] == {'leg': ['vibrato_cents']}, r_past.get('character_past_measured')
        assert [x['id'] for x in r_past['questions']] == [x['id'] for x in r_in['questions']], (r_past['questions'], r_in['questions'])
        assert 'Characters past what is measured: leg (vibrato_cents)' in summary.review(r_past, piece / 'review_past')
        assert r_score['character_past_measured'] == {'leg': ['vibrato_cents']}, r_score.get('character_past_measured')
        assert r_wide_score.get('character_past_measured') == r_wide_cfg.get('character_past_measured') == {'leg': ['vibrato_cents']}, (r_wide_score.get('character_past_measured'), r_wide_cfg.get('character_past_measured'))
        return {'figures': {k: {x: f.get(x) for x in ('vibrato_cents_spread', 'vibrato_hz', 'distance_db_from_recording')} for k, f in fig.items()}}

    def every_listed_preset_rebuilds_its_takes_cleanly():
        # 0.13, B5: each listed preset the configuration has, its lowest, middle and highest takes (at each root the take of
        # middle loudness) rebuilt with a seed's character as a part plays them: the seam no worse than the recording's by
        # 1.5 dB (seam_clean), the level within 0.1 dB, no peak past 0.98, the pitch held (below); a take recorded with
        # vibrato reads back its own (vibrato_kept)
        from musiclib import audio, characters, sms, sf2
        cfg = audio.load_config(config)
        rows, banks = [], {}
        for e in characters.listing(config):
            if not e['configured']:
                continue
            path = audio.soundfont_for(cfg, {'id': 'x', 'soundfont': e['soundfont']})[1]['path']
            bank = banks.get(path) or banks.setdefault(path, sf2.read(path))
            index = next(i for i, x in enumerate(bank['presets']) if (x['bank'], x['program'], x['name']) == (e['patch']['bank'], e['patch']['program'], e['preset']))
            family = characters.table()['families'][e['family']]
            params = characters.resolve({'seed': 'selfcheck'}, family, 'part')
            _, order, _ = characters._parts(bank, [index])
            takes = {}
            for s in order:
                if sf2.stereo_type(bank['samples'][s]) != 2:   # mono or a left half: a right half follows its left
                    takes.setdefault(bank['samples'][s]['root'], []).append(s)
            roots = sorted(takes)
            for root in dict.fromkeys((roots[0], roots[len(roots) // 2], roots[-1])):
                # the take of middle loudness as it plays: a lite take, raised to full scale, by its level less its zones' attenuation
                loud = sorted(takes[root], key=lambda s: float(np.mean(sf2.load_sample(bank, s, cfg['ffmpeg']['path']).astype(np.float64) ** 2))
                              * (10 ** (-characters.attenuation_db(bank, [index]).get(s, 0) / 10) if sf2.compressed(bank['samples'][s]) else 1))
                s = loud[len(loud) // 2]
                sample = bank['samples'][s]
                # as a small bank reads it (characters.rebuilt): a lite take decoded with its headroom, its seed from its words
                x = characters.take_float(bank, s, cfg['ffmpeg']['path'], characters.headroom(bank, [index]))
                words = characters._take_words(bank, s, cfg['ffmpeg']['path'])
                rate, loop = sample['rate'], sf2.sample_loop(bank, s)
                loop = loop if loop[1] - loop[0] >= int(.05 * rate) else None
                y, st = sms.rebuild(x, rate, root, loop, params, characters.take_seed(words, params), family,
                                    family['vibrato'] == 'recorded')
                z = y.astype(np.float64) / 32768
                row = {'preset': f'{e["soundfont"]} {e["patch"]["bank"]}:{e["patch"]["program"]}', 'take': sample['name'], 'root': root,
                       'level_db': st['level_db_vs_recording'], 'peak': round(float(np.max(np.abs(z))), 4)}
                # the pitch, as rebuilt against as recorded: the median of its track over the steady part (a vibrato dwells at its
                # extremes, so a comb's best pitch moved by up to its extent), and the frames that found one.  A take rebuilt on
                # a wrong root lost its track (a synthetic tone 7 semitones off: a 204-cent swing); the whole periods in a loop
                # move the pitch by a few cents (pitch_scaled_cents, by design), and the track's mean wandered by some 10 cents
                # on the lowest notes (the cello's C2: -12.6 with a vibrato, +6.0 without, the same scale), so a gross error is
                # what this holds: within 25 cents, and a track found on at least half the frames found on the recording
                a_, b_ = sms.steady_span(x, rate, loop)
                f0 = sms.held_pitch(x, rate, 440.0 * 2 ** ((root - 69) / 12))
                (heard, n_heard), (made, n_made) = mean_pitch(x, rate, f0, a_, b_), mean_pitch(z, rate, f0, a_, b_)
                row.update(pitch_scaled_cents=st['pitch_scaled_cents'], pitch_frames=[n_heard, n_made],
                           pitch_cents=None if heard is None or made is None else round(made - heard, 2))
                if loop:
                    row['seam_db'] = [[round(v, 2) for v in seam_db(z_, loop, rate)] for z_ in (x, z)]
                    row['seam_clean'] = seam_clean(x, z, loop, rate)
                if family['vibrato'] == 'recorded':
                    a, b = sms.steady_span(x, rate, loop)
                    f0 = 440.0 * 2 ** ((root - 69) / 12 - sample['correction'] / 1200)
                    row['vibrato'] = [read_back(x, rate, f0, a, b), read_back(z, rate, f0, a, b)]
                rows.append(row)
        bad = [r for r in rows if abs(r['level_db']) >= .1 or r['peak'] > .98 + 1e-4 or not r.get('seam_clean', True) or r['pitch_frames'][1] < .5 * r['pitch_frames'][0]
               or (r['pitch_cents'] is not None and abs(r['pitch_cents']) > 25)
               or ('vibrato' in r and not vibrato_kept(*r['vibrato']))]
        if bad:
            failure = AssertionError(bad)
            failure.rows = rows   # every take's figures, for research/sms-0.13/vsco_takes.py
            raise failure
        return {'takes': len(rows), 'rows': rows}

    def every_makeover_rebuilds_its_takes_cleanly():
        # 0.13, B6: each makeover on each preset it plays on that the configuration has, the lowest, middle and highest
        # takes (at each root the take of middle loudness), read beside what it reads (the body, the erhu): the seam no
        # worse than the recording's by 1.5 dB, the level within 0.1 dB, no peak past 0.98, the pitch held (within 25 cents,
        # found on at least half the frames; glass by its first partial within 10 cents, measured within 5.3; breath, a tone
        # 18 dB under noise shaped like it, has no pitch to read: its first partial wandered by up to 110 cents).  And the
        # refusals that need a configuration: a makeover on a preset it does not play on, and toward_erhu without the erhu.
        from musiclib import audio, characters, makeover, sms, sf2
        cfg = audio.load_config(config)
        T = characters.table()
        rows, skipped = [], []
        for name, mk in T['makeovers'].items():
            for sf, b0, prog in mk['presets']:
                try:
                    entry = audio.soundfont_for(cfg, {'id': 'x', 'soundfont': sf})[1]
                except ValueError:
                    continue
                # a makeover that reads another bank is skipped where that bank is not configured, as a preset is (the
                # 0.13 fresh-environment test: a four-bank setup with iowa_strings and no erhu stopped here)
                if mk.get('needs') and mk['needs']['soundfont'] not in cfg.get('soundfonts', {}):
                    skipped.append(f'{name} on {sf} {b0}:{prog}: {mk["needs"]["soundfont"]} is not configured')
                    continue
                bank = sf2.read(entry['path'])
                pi = next((i for i, x in enumerate(bank['presets']) if (x['bank'], x['program']) == (b0, prog)), None)
                listed = next(x for x in T['presets'] if (x['soundfont'], x['bank'], x['program']) == (sf, b0, prog))
                if pi is None or bank['presets'][pi]['name'] != listed['name']:
                    continue
                family = T['families'][listed['family']]
                params = characters.resolve({'makeover': name, 'purpose': 'selfcheck'}, family, 'part')
                w = {'bank': bank, 'keep': [pi], 'params': params, 'family': family, 'needs': None}
                if mk.get('needs'):
                    src, _ = characters.needed(mk['needs'], cfg, 'x')
                    w['needs'] = {'path': src['path'], 'sha256': src['sha256']}
                order = characters._parts(bank, [pi])[1]
                words = {s: characters._take_words(bank, s, cfg['ffmpeg']['path']) for s in order}
                w['shift'] = characters.headroom(bank, [pi])
                ctx = characters.makeover_context(w, words, cfg['ffmpeg']['path'], min(8, os.cpu_count() or 1)) if name in makeover.NEEDS_SURVEY else {}
                takes = {}
                for s in order:
                    if sf2.stereo_type(bank['samples'][s]) != 2:
                        takes.setdefault(bank['samples'][s]['root'], []).append(s)
                roots = sorted(takes)
                for root in dict.fromkeys((roots[0], roots[len(roots) // 2], roots[-1])):
                    ss = sorted(takes[root], key=lambda k: float(np.mean((words[k].astype(np.float64) / 32768) ** 2)))
                    s = ss[len(ss) // 2]
                    x = characters.take_float(bank, s, cfg['ffmpeg']['path'], w['shift'])
                    rate, loop = bank['samples'][s]['rate'], sf2.sample_loop(bank, s)
                    y, st = makeover.rebuild(x, rate, root, loop, name, characters.take_seed(words[s], params), family, makeover.for_take(name, ctx, root))
                    z = y.astype(np.float64) / 32768
                    a_, b_ = sms.steady_span(x, rate, loop)
                    f0 = sms.held_pitch(x, rate, 440.0 * 2 ** ((root - 69) / 12))
                    row = {'makeover': name, 'preset': f'{sf} {b0}:{prog}', 'root': root, 'level_db': st['level_db_vs_recording'],
                           'peak': round(float(np.max(np.abs(z))), 4), 'seam_clean': seam_clean(x, z, loop, rate),
                           'seam_db': [[round(v, 2) for v in seam_db(q, loop, rate)] for q in (x, z)]}
                    if name == 'glass':
                        row['first_partial_cents'] = round(first_partial_cents(x, z, rate, f0, a_, b_), 2)
                    elif name != 'breath':
                        (heard, n_heard), (made, n_made) = mean_pitch(x, rate, f0, a_, b_), mean_pitch(z, rate, f0, a_, b_)
                        row.update(pitch_frames=[n_heard, n_made], pitch_cents=None if heard is None or made is None else round(made - heard, 2))
                    rows.append(row)
        bad = [r for r in rows if abs(r['level_db']) >= .1 or r['peak'] > .98 + 1e-4 or not r['seam_clean']
               or abs(r.get('first_partial_cents', 0)) >= 10
               or ('pitch_frames' in r and (r['pitch_frames'][1] < .5 * r['pitch_frames'][0] or r['pitch_cents'] is None or abs(r['pitch_cents']) > 25))]
        assert not bad, bad
        # the refusals a configuration settles: toward_erhu plays on the violin alone, and reads the erhu
        q = copy.deepcopy(p)
        t = copy.deepcopy(p['tracks'][0])
        t.update(id='v', engine='soundfont', soundfont='iowa_strings', patch={'bank': 0, 'program': 41}, role='melody')
        t['character'] = {'makeover': 'toward_erhu', 'purpose': 'a fusion line'}
        q['tracks'] = [t]
        if 'iowa_strings' in cfg.get('soundfonts', {}):
            fonts = {'v': audio.soundfont_for(cfg, t)[1]}
            try:
                characters.check(q, fonts, cfg)
                raise AssertionError('toward_erhu was taken on the viola')
            except ValueError as e:
                assert 'plays on iowa_strings 0:40' in str(e) and 'D4' in str(e), e
            t['patch'] = {'bank': 0, 'program': 40}
            no_erhu = copy.deepcopy(cfg)
            no_erhu.get('soundfonts', {}).pop('erhu', None)
            try:
                characters.check(q, fonts, no_erhu)
                raise AssertionError('toward_erhu was taken without the erhu configured')
            except ValueError as e:
                assert 'erhu' in str(e), e
        return {'takes': len(rows), 'rows': rows, 'skipped': skipped}

    def a_made_over_part_renders_and_review_names_it():
        # 0.13, B6: a melody on the Iowa violin made over as glass renders from its own small bank (the receipt's parameters
        # the makeover's), its render reuses that bank, and review describes the part with the purpose it states
        from musiclib import audio, summary
        from musiclib.review import review
        cfg = audio.load_config(config)
        if 'iowa_strings' not in cfg.get('soundfonts', {}):
            return {'skipped': 'iowa_strings is not configured'}
        piece = work / 'made_over'
        piece.mkdir(exist_ok=True)
        q = copy.deepcopy(p)
        q['clock'] = {'bars': 2, 'meter': [4, 4], 'tempo': [[0, 90]], 'tail_seconds': 2}
        q['sections'] = [{'id': 'line', 'start_bar': 0, 'bars': 2, 'intent': 'A glassy line'}]
        t = copy.deepcopy(p['tracks'][0])
        t.update(id='v', engine='soundfont', soundfont='iowa_strings', patch={'bank': 0, 'program': 40}, program=40, bank=0, role='melody', range=[60, 84])
        for k in ('synth', 'surge', 'instrument', 'key_map'):
            t.pop(k, None)
        t['notes'] = [{'id': f'v_{i}', 'on': 2 * i, 'duration': 2, 'pitch': x} for i, x in enumerate((67, 71, 74, 79))]
        t['performance'] = {'notes': {f'v_{i}': {'velocity': 80} for i in range(4)}}
        t['mix'] = {**t['mix'], 'reverb_db': None, 'delay_db': None, 'level_dbfs': -20, 'pan': 0}
        t['character'] = {'makeover': 'glass', 'purpose': 'a glassy, unreal line for a dream'}
        q['tracks'] = [t]
        q['mix'] = {'chain': 'bus', 'dynamics': 'wide', 'target_lufs': -20}
        save_json(piece / 'song.json', q)
        render(piece / 'song.json', piece / 'with', config)
        render(piece / 'song.json', piece / 'again', config)
        row = lambda r: json.loads((piece / r / 'stem_receipts.json').read_text(encoding='utf-8'))[0]
        made, again = row('with'), row('again')
        assert made['character']['params'] == {'makeover': 'glass'} and not made['character']['reused'] and made['character']['peak_cuts'] == 0, made['character']
        assert made['character']['past_measured'] == ['makeover'], made['character']   # past what is measured by design (b013c)
        assert again['character']['reused'] and again['character']['sha256'] == made['character']['sha256'], again['character']
        r = review(q, piece / 'review', cfg)
        assert r['character_makeovers'] == {'v': {'makeover': 'glass', 'purpose': 'a glassy, unreal line for a dream'}}, r.get('character_makeovers')
        if 'erhu' in cfg.get('soundfonts', {}):
            from musiclib import characters
            erhu = copy.deepcopy(q)
            erhu['tracks'][0]['character'] = {'makeover': 'toward_erhu', 'purpose': 'a fusion line'}
            fonts = {'v': audio.soundfont_for(cfg, erhu['tracks'][0])[1]}
            entry = characters.build(erhu, fonts, cfg, piece / 'erhu_cache', piece / 'erhu_out', copy_only=True)['v']
            assert entry['reads'] == {'soundfont': 'erhu', 'sha256': cfg['soundfonts']['erhu']['sha256']}, entry
        assert 'Made over: v (glass: a glassy, unreal line for a dream)' in summary.review(r, piece / 'review')
        assert not any('character' in x['id'] for x in r['questions']), r['questions']
        return {'bank_key': made['character']['key']}

    def a_varied_part_writes_its_preset_colour_and_decision():
        # 0.13, D1, through the builder with the configuration: vary picks a preset where the script names none (and a
        # named one wins), writes the colour unless the script gives an EQ, records an upright's decision, which review
        # takes as the piano question's answer; the Steinway stays in a ballad; the project validates
        from musiclib import audio
        from musiclib.builder import Song
        from musiclib.model import validate
        from musiclib.review import review
        cfg = audio.load_config(config)
        need = {'vcsl', 'vcsl_keys', 'rusty', 'bass_darkblack', 'bass_pick', 'fsbs_dist1', 'fsbs_dist2'}
        if not need <= set(cfg.get('soundfonts', {})):
            return {'skipped': 'the configuration lacks a bank variety draws from'}
        lofi = Song('Rain on the Tram Window', 2, tempo=80, config=str(config), style='beats/lo-fi')
        lofi.section('loop', 2, 'A loop')
        keys = lofi.part('keys', 'harmony', vary='piano')
        keys.note(1, 1, 'C4', 4)
        t = lofi.project['tracks'][0]
        assert (t['soundfont'], t['patch']['bank'], t['patch']['program']) in {('vcsl_keys', 0, 3), ('vcsl_keys', 1, 3), ('vsco_colors', 0, 0)}, t
        assert [b for b, _ in t['mix']['eq']] == [120, 1000, 5000] and any(d.startswith('piano:keys: ') for d in lofi.project['decisions']), lofi.project.get('decisions')
        assert rejects(lambda: lofi.part('bass', 'bass', vary='bass'))   # no guide gives lo-fi a band bass
        validate(lofi.project)
        r = review(lofi.project, work / 'varied_review', cfg)
        assert not any(q['id'] == 'piano:keys' for q in r['questions']) and any(a['id'] == 'piano:keys' for a in r['answered']), (r['questions'], r['answered'])
        rock = Song('Seven Gears Down', 2, tempo=140, config=str(config), style='rock/alternative')
        for ident, role, family, extra in (('kit', 'drums', 'kit', {}), ('bass', 'bass', 'bass', {}), ('gtr', 'rhythm', 'guitar_distorted', {}),
                                           ('named', 'bass', 'bass', {'instrument': 'bass_pick 0:0', 'mix': {'eq': [[400, -2]]}})):
            rock.part(ident, role, vary=family, **extra)
        tr = {x['id']: x for x in rock.project['tracks']}
        assert tr['kit']['soundfont'] == 'rusty' and tr['bass']['soundfont'] in ('bass_darkblack', 'bass_pick') and tr['gtr']['soundfont'] in ('fsbs_dist1', 'fsbs_dist2'), tr
        assert tr['named']['soundfont'] == 'bass_pick' and tr['named']['mix']['eq'] == [[400, -2]] and 'decisions' not in rock.project, tr['named']
        ballad = Song('Paper Lanterns', 2, config=str(config), style='pop/ballad')
        ballad.part('piano', 'harmony', vary='piano')
        assert ballad.project['tracks'][0]['soundfont'] == 'vcsl' and ballad.project['tracks'][0]['patch'] == {'bank': 0, 'program': 0} and 'decisions' not in ballad.project
        return {'lofi_piano': f"{t['soundfont']} {t['patch']['bank']}:{t['patch']['program']}", 'rock_bass': tr['bass']['soundfont']}

    found.update({'sf3_banks_decode_whole_and_play_as_sf2': sf3_banks_decode_whole_and_play_as_sf2,
                  'a_part_with_a_character_plays_its_own_bank': a_part_with_a_character_plays_its_own_bank,
                  'new_pieces_auditions_and_review_meet_characters': new_pieces_auditions_and_review_meet_characters,
                  'every_listed_preset_rebuilds_its_takes_cleanly': every_listed_preset_rebuilds_its_takes_cleanly,
                  'every_makeover_rebuilds_its_takes_cleanly': every_makeover_rebuilds_its_takes_cleanly,
                  'a_made_over_part_renders_and_review_names_it': a_made_over_part_renders_and_review_names_it,
                  'a_varied_part_writes_its_preset_colour_and_decision': a_varied_part_writes_its_preset_colour_and_decision})
    return found
