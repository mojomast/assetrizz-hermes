"""Makeovers (0.13, B6): far-reaching remakes of a listed preset's takes, which an agent chooses by purpose (a part's
`character.makeover`, with its `purpose`; references/instrument-characters.md).  Each is built on sms.py's model:

  bigger       the body's response, estimated from the preset's own takes, moved 20% lower, with a moderate vibrato
               (5.6 Hz, 14 cents);
  toward_erhu  each note 70% of the way to the erhu's spectrum at the nearest pitch the erhu preset holds (its sustained
               takes; the bow noise likewise), with an erhu's wide, slow vibrato (5.0 Hz, 28 cents);
  section      six players from one: six voices from the model, each with its own tuning (within 9 cents), vibrato,
               body, bow noise and slow swell, entering up to 22 ms apart;
  breath       the tone turned to breath: the partials 18 dB down, their power given to noise shaped like them, the bow
               noise 3 dB up;
  glass        partials stretched off the harmonic series by the stiff-string law (f_n = n f_0 sqrt(1 + B n^2):
               Fletcher 1964; here scaled so the first partial keeps its pitch), B = 0.0015, the even ones 12 dB down,
               no bow noise, a slow narrow vibrato (4.6 Hz, 6 cents).

bigger and toward_erhu keep each note's recorded attack through the same change, as a character does; the other three
are the model from the start.  Every take keeps the recording's level over its loop, its loop seamless (whole periods
and whole vibrato cycles in the loop, the seam crossed over 50 ms), its peak under 0.98 and the 16 words after its loop
a copy of the loop's first 16.  The section's tunings (a 6-cent standard deviation) and entries (11.5 ms after the
first on average) lie inside published measurements (Ternstrom 1993; Wing et al. 2014: references/instrument-
characters.md); the other sizes have none behind them and are the skill's choices, from the 0.13 makeover trial.  A makeover plays
looped takes: the presets that take one (characters.json) loop every take.

Outside the synthesis closure: only characters.py imports it."""
import warnings

import numpy as np

from . import sms

GRID = 2 ** np.arange(np.log2(150.0), np.log2(16000.0) + 1e-9, 1 / 24)   # body and spectrum curves, 1/24 octave
BIG_SCALE = .8
ERHU_SHARE = .7
GLASS_B = .0015
# the section's six players: (cents off, entry ms, vibrato Hz, vibrato cents, voice)
SECTION = ((-9, 0, 5.3, 12, 11), (-5, 14, 6.1, 16, 12), (-2, 6, 5.7, 10, 13), (2, 22, 6.5, 18, 14), (5, 9, 5.5, 14, 15),
           (9, 18, 5.9, 11, 16))
NEEDS_SURVEY = ('bigger', 'toward_erhu')   # what reads the preset's takes (and the erhu's) before any take is made


# ---------------------------------------------------------------------------------------------- reading the takes
def steady(x, rate, root, loop, family):
    """A take's steady part: its pitch, each partial's median level over the loop (dB, the frames where it is found)
    and the residual's bands' median power (dB)."""
    m, levels, _ = sms.read_take(x, rate, root, loop, family)
    hop = m['hop']
    ls, le = sms.steady_span(x, rate, loop)
    a = m['amp'][ls // hop:max(ls // hop + 1, le // hop)]
    db = np.where(a > 0, 20 * np.log10(np.maximum(a, 1e-300)), np.nan)
    with warnings.catch_warnings():
        warnings.simplefilter('ignore', RuntimeWarning)   # a partial found on no frame: NaN, left out below
        part = np.nanmedian(db, axis=0)
    nz = levels[ls // 256:max(ls // 256 + 1, le // 256)]
    return {'pitch': m['pitch'], 'partials_db': part, 'noise_db': 10 * np.log10(np.median(nz, axis=0) + 1e-300)}


def survey_job(job):
    """`steady` for a process pool: (key, x, rate, root, loop, family)."""
    key, x, rate, root, loop, family = job
    return key, steady(x, rate, root, loop, family)


def on_grid(spec):
    """A take's partial levels as a curve over GRID (interpolated over log frequency, held flat past its ends)."""
    p = spec['partials_db']
    f = spec['pitch'] * np.arange(1, len(p) + 1)
    ok = np.isfinite(p)
    if not ok.any():
        return np.zeros(len(GRID))
    return np.interp(np.log2(GRID), np.log2(f[ok]), p[ok])


def estimate_body(specs, lam=1.0):
    """The instrument's body response over GRID (dB, zero mean, no overall tilt) from its takes' steady spectra: each
    partial's level = the take's own level + its own slope over log harmonic number + the body at the partial's
    frequency, solved by least squares with a light smoothness on the body.  Partials more than 50 dB under the take's
    loudest are left out.  Returns the body and the fit's RMS error (dB)."""
    rows, rhs = [], []
    T, G = len(specs), len(GRID)
    lg0 = np.log2(GRID[0])
    for t, s in enumerate(specs):
        p = s['partials_db']
        h = np.arange(1, len(p) + 1)
        f = s['pitch'] * h
        sel = np.isfinite(p) & (f >= GRID[0]) & (f <= GRID[-1])
        if not sel.any():
            continue
        sel &= p > np.nanmax(p) - 50
        for hh, ff, aa in zip(h[sel], f[sel], p[sel]):
            pos = (np.log2(ff) - lg0) * 24
            j = min(int(pos), G - 2)
            w = pos - j
            r = np.zeros(2 * T + G)
            r[t], r[T + t] = 1.0, np.log2(hh)
            r[2 * T + j] += 1 - w
            r[2 * T + j + 1] += w
            rows.append(r)
            rhs.append(aa)
    n_data = len(rows)
    for j in range(1, G - 1):
        r = np.zeros(2 * T + G)
        r[2 * T + j - 1:2 * T + j + 2] = (lam, -2 * lam, lam)
        rows.append(r)
        rhs.append(0.0)
    for weights in (np.ones(G), np.arange(G) - (G - 1) / 2):
        r = np.zeros(2 * T + G)
        r[2 * T:] = 100 * weights / G
        rows.append(r)
        rhs.append(0.0)
    A, y = np.array(rows), np.array(rhs)
    sol = np.linalg.lstsq(A, y, rcond=None)[0]
    fit = A[:n_data] @ sol - y[:n_data]
    return sol[2 * T:], float(np.sqrt(np.mean(fit ** 2))) if n_data else 0.0


def _smooth(curve, k=2):
    """Over 2k+1 grid steps (k=2: about a fifth of an octave)."""
    return np.convolve(np.pad(curve, k, mode='edge'), np.ones(2 * k + 1) / (2 * k + 1), 'valid')


def _fit(values, n):
    """`values` (per noise band) to `n` bands: cut, or held at the last band (two sample rates give two band counts)."""
    v = np.asarray(values, dtype=np.float64)[:n]
    return np.pad(v, (0, n - len(v)), mode='edge') if len(v) < n else v


def contexts(name, specs, refs=None):
    """What a makeover's takes need beyond themselves, from surveyed takes (`specs`: {root: steady spectrum}, one take a
    root): for `bigger`, the instrument's body over GRID; for `toward_erhu`, for each root the curve over GRID and the
    noise bands' change that move the take toward the erhu at its nearest pitch (`refs`: {root: [steady spectra]} of the
    erhu preset's takes), each the difference smoothed over a fifth of an octave and held to 18 dB.  {} for the others."""
    if name == 'bigger':
        body, rms = estimate_body(list(specs.values()))
        return {'body': body, 'fit_rms_db': round(rms, 2)}
    if name == 'toward_erhu':
        if not refs:
            raise ValueError('toward_erhu: the erhu preset gave no sustained takes to read')
        out = {}
        for root, spec in specs.items():
            er = min(refs, key=lambda r: (abs(r - root), r))
            diff = np.mean([on_grid(s) for s in refs[er]], axis=0) - on_grid(spec)
            n = len(spec['noise_db'])
            noise = np.mean([_fit(s['noise_db'], n) for s in refs[er]], axis=0) - spec['noise_db']
            out[root] = {'curve': np.clip(_smooth(diff), -18, 18), 'noise': np.clip(noise, -18, 18), 'erhu_root': er}
        return {'roots': out}
    return {}


def for_take(name, ctx, root):
    """The part of `contexts` one take of `root` needs (its nearest surveyed root's, for toward_erhu)."""
    if name == 'toward_erhu':
        roots = ctx['roots']
        return roots[min(roots, key=lambda r: (abs(r - root), r))]
    return ctx


# ------------------------------------------------------------------------------------------------- making them over
def tone_as_noise(m, rate, frames, nwin=1024, nhop=256):
    """The partials' power per noise band and frame, on noise_analyze's scale (the band's mean of |X|^2 per bin of a
    Hann frame), so noise at those levels carries the partials' power."""
    edges = sms.noise_bands(rate)
    f = np.arange(nwin // 2 + 1) * rate / nwin
    count = np.bincount(np.clip(np.searchsorted(edges, f, side='right') - 1, 0, len(edges) - 2), minlength=len(edges) - 1)
    W2 = np.sum(sms.hann(nwin) ** 2)
    out = np.zeros((frames, len(edges) - 1))
    k = np.minimum((np.arange(frames) * nhop) // m['hop'], m['amp'].shape[0] - 1)
    A, F = m['amp'][k], m['freq'][k]
    band = np.clip(np.searchsorted(edges, F, side='right') - 1, 0, len(edges) - 2)
    p = nwin * W2 * A ** 2 / 4
    for b in range(len(edges) - 1):
        if count[b]:
            out[:, b] = np.sum(np.where(band == b, p, 0.0), axis=1) / count[b]
    return out


def _recorded_attack(x, m, levels, rate, loop, Ta, tx, end, curve, sweep, noise_db, vib, rng):
    """bigger and toward_erhu: the recording's attack through `curve` (dB, a function of Hz), the cubic-phase partials
    with the same change up to tx, then partials whose phases follow a new vibrato.  `curve` changes every partial;
    under the vibrato each partial swings with the slope of `sweep` (the new body's response, held to 6 dB); the noise
    bands change by `noise_db`."""
    hop = m['hop']
    n = np.arange(tx, end)
    cents, _ = sms.vibrato(n, tx, loop, rate, *vib, rng)
    f0n = np.interp(n, np.arange(len(m['track'])) * hop, m['track']) * 2 ** (cents / 1200)
    H = m['freq'].shape[1]
    hs = np.arange(1, H + 1, dtype=np.float64)
    c = m['pitch']
    fs_db = 20 * np.log10(m['amp'] + 1e-300)
    fr_t = np.arange(len(m['track'])) * hop
    f0_fr = np.interp(fr_t, n, f0n, left=f0n[0], right=f0n[-1])
    fh = f0_fr[:, None] * hs[None, :]
    u = np.clip((fr_t - tx) / (.1 * rate), 0, 1)[:, None]
    swing = np.clip(sweep(fh) - sweep(hs * c)[None, :], -6, 6)
    a_db = np.where(m['amp'] > 0, fs_db + curve(hs * c)[None, :] + u * swing, -300.0)
    A = np.where(fh < rate / 2 - 100, 10 ** (a_db / 20), 0.0)
    head = sms.synth_mq(m['freq'], m['amp'] * 10 ** (curve(m['freq']) / 20), m['phase'], hop, rate, tx)
    tail, _ = sms.partials(f0n, A, hop, n, rate, sms.mq_phase_at(m['freq'], m['phase'], hop, rate, tx), loop)
    det = np.concatenate([head, tail])
    noise = sms.noise_synth(levels * 10 ** (noise_db / 10)[None, :], rate, end, seed=int(rng.integers(1 << 31)))
    xc = sms.filt(x[:end], sms.zero_phase_fir(curve, rate, taps=2049))
    return sms.join(xc, det + noise, Ta, int(sms.FADE_S * rate))


def rebuild(x, rate, root, loop, name, seed, family, ctx):
    """One take made over: (int16 words of the take's length, stats).  `loop`: (start, end) from the take's own start;
    `seed` the take's own (characters.take_seed); `family` the analysis settings; `ctx` what `for_take` gives it."""
    x = np.asarray(x, dtype=np.float64)
    L = len(x)
    if not (loop and 0 <= loop[0] < loop[1] <= L and loop[1] - loop[0] >= int(.05 * rate)):
        raise ValueError(f'the makeover {name!r} plays looped takes, and this take has no loop')
    ls, le = int(loop[0]), int(loop[1])
    m, levels, _ = sms.read_take(x, rate, root, (ls, le), family)
    hop = m['hop']
    H = m['freq'].shape[1]
    hs = np.arange(1, H + 1, dtype=np.float64)
    Ta = sms.attack_len(x, rate, (ls, le))
    tx = min(L - 1, Ta + int(sms.FADE_S * rate))
    end = min(L, le + 16)
    rng = np.random.default_rng(seed)
    centres = sms.band_centres(sms.noise_bands(rate))
    fr_t = np.arange(len(m['track'])) * hop
    track = np.interp(np.arange(end), fr_t, m['track'])
    fs_db = 20 * np.log10(m['amp'] + 1e-300)
    lg = np.log2(GRID)
    at = lambda f: np.log2(np.maximum(np.asarray(f, dtype=np.float64), 1.0))
    stats = {'makeover': name, 'attack_ms': round(1000 * Ta / rate), 'pitch_hz': round(m['pitch'], 2), 'partials': H}
    if name == 'bigger':
        body = ctx['body']
        moved = lambda f: np.interp(at(f) - np.log2(BIG_SCALE), lg, body, left=0.0, right=0.0)
        here = lambda f: np.interp(at(f), lg, body, left=0.0, right=0.0)
        curve = lambda f: np.clip(moved(f) - here(f), -12, 12)
        y = _recorded_attack(x, m, levels, rate, (ls, le), Ta, tx, end, curve, moved, curve(centres), (5.6, 14.0, .12, .2), rng)
    elif name == 'toward_erhu':
        # the erhu's own fine structure is not known (its takes give its spectrum at its harmonics alone), so the
        # partials sweep a seeded one
        curve = lambda f: ERHU_SHARE * np.interp(at(f), lg, ctx['curve'])
        g, fine = sms.fine_structure(int(rng.integers(1 << 31)), 5.0)
        sweep = lambda f: np.interp(f, g, fine)
        y = _recorded_attack(x, m, levels, rate, (ls, le), Ta, tx, end, curve, sweep, ERHU_SHARE * _fit(ctx['noise'], len(centres)),
                             (5.0, 28.0, .1, .22), rng)
        stats['erhu_root'] = int(ctx['erhu_root'])
    elif name == 'breath':
        breath = levels * 10 ** (3 / 10) + tone_as_noise(m, rate, levels.shape[0])
        y = (sms.synth_mq(m['freq'], m['amp'] * 10 ** (-18 / 20), m['phase'], hop, rate, end)
             + sms.noise_synth(breath, rate, end, seed=int(rng.integers(1 << 31))))
    elif name == 'section':
        y = np.zeros(end)
        n = np.arange(end)
        for cents_off, entry_ms, vhz, vcents, voice in SECTION:
            vr = np.random.default_rng([int(seed), voice])
            cents, _ = sms.vibrato(n, 0, (ls, le), rate, vhz, vcents, .12 + .02 * (voice % 4), .18, vr, margin_s=.09)
            f0n = track * 2 ** ((cents_off + cents) / 1200)
            gf, fine = sms.fine_structure(int(vr.integers(1 << 31)), 5.0)
            Fi = lambda f, gf=gf, fine=fine: np.interp(f, gf, fine)
            fh = f0n[np.minimum(fr_t, end - 1)][:, None] * hs[None, :]
            c = m['pitch'] * 2 ** (cents_off / 1200)
            swell = sms.periodic(fr_t.astype(np.float64), ls, le - ls, vr, 6, 1.2)[:, None]   # dB: a player's own bow
            a_db = fs_db + np.clip(.5 * Fi(hs * c), -3, 3)[None, :] + np.clip(Fi(fh) - Fi(hs * c)[None, :], -6, 6) + swell
            A = np.where((m['amp'] > 0) & (fh < rate / 2 - 100), 10 ** (a_db / 20), 0.0)
            v, _ = sms.partials(f0n, A, hop, n, rate, vr.uniform(0, sms.TWO_PI, H), (ls, le))
            v += sms.noise_synth(levels * 10 ** (np.clip(.5 * Fi(centres), -3, 3) / 10)[None, :], rate, end, seed=int(vr.integers(1 << 31)))
            d = int(entry_ms * rate / 1000)
            y[d:] += v[:end - d]
    elif name == 'glass':
        n = np.arange(end)
        cents, _ = sms.vibrato(n, 0, (ls, le), rate, 4.6, 6.0, .2, .2, rng)
        f0n = track * 2 ** (cents / 1200)
        stretch = np.sqrt((1 + GLASS_B * hs ** 2) / (1 + GLASS_B))
        fh = f0n[np.minimum(fr_t, end - 1)][:, None] * (hs * stretch)[None, :]
        a_db = fs_db - np.where(hs % 2 == 0, 12.0, 0.0)[None, :]
        A = np.where((m['amp'] > 0) & (fh < rate / 2 - 100), 10 ** (a_db / 20), 0.0)
        y, _ = sms.partials(f0n, A, hop, n, rate, rng.uniform(0, sms.TWO_PI, H), (ls, le), stretch=stretch)
    else:
        raise ValueError(f'there is no makeover {name!r}')
    return _finish(y, x, rate, (ls, le), tx, L, rng, stats)


def _finish(y, x, rate, loop, tx, L, rng, stats):
    """The seam crossed over 50 ms, the level of the recording over the loop, the 16 samples after the loop a copy of
    its first 16 (a take with more after its loop goes on with the loop), the peak guard at 0.98 (the cut recorded),
    16-bit with TPDF dither."""
    ls, le = loop
    y = np.array(y, dtype=np.float64)
    k = min(int(sms.SEAM_S * rate), ls, (le - ls) // 2)
    if k > 0:
        t = (np.arange(k) + .5) / k
        y[le - k:le] = y[le - k:le] * (1 - t) + y[ls - k:ls] * t
    a = max(tx, ls)
    ref, got = np.mean(x[a:le] ** 2), np.mean(y[a:le] ** 2)
    y *= np.sqrt(ref / got) if ref > 0 and got > 0 else 1.0
    copied = max(0, min(16, len(y) - le))
    y[le:le + copied] = y[ls:ls + copied]
    if L > len(y):
        y = np.concatenate([y, y[ls + (np.arange(len(y), L) - ls) % (le - ls)]])
    peak = float(np.max(np.abs(y))) if L else 0.0
    stats['cut_db'] = round(max(0.0, 20 * np.log10(peak / sms.PEAK)), 2) if peak > sms.PEAK else 0.0
    if peak > sms.PEAK:
        y *= sms.PEAK / peak
    stats['level_db_vs_recording'] = round(float(10 * np.log10(np.mean(y[a:le] ** 2) / max(np.mean(x[a:le] ** 2), 1e-30))), 2)
    stats['looped'] = True
    words = sms.to16(y, rng)
    tail = max(0, min(16, L - le))
    words[le:le + tail] = words[ls:ls + tail]
    return words, stats


def rebuild_job(job):
    """`rebuild` for a process pool: (index, x, rate, root, loop, name, seed, family, ctx)."""
    index, *rest = job
    words, stats = rebuild(*rest)
    return index, words, stats
