"""Harmonic-plus-noise analysis and resynthesis of single sampled notes (0.13, B1): spectral modeling synthesis (Serra
1989; Serra and Smith 1990), with partials on cubic-phase segments (McAulay and Quatieri 1986), written from the papers
with NumPy alone.  The 0.13 trials (research/sms-0.13) built it and rebuilt the Iowa violin's 137 arco takes with it.

A take is read as harmonic partials, each with a frequency, an amplitude and a phase every `hop` samples, and a residual
(the recording minus the partials) kept as band powers every `nhop` samples.  `rebuild` plays it back with a character:

1. the recording's attack through the character's colour (a zero-phase FIR): a frame model smears an onset, so the
   recording is kept for its first 60 to 120 ms (`attack_len`), as sampled attacks were joined to synthesized sustains;
2. a 30 ms crossfade into the model: partials plus noise shaped to the residual's bands;
3. for a looped take, the loop's last 50 ms crossed into the 50 ms before its start, its last 16 samples a copy of the
   loop's first 16;
4. the take scaled to the recording's level over its steady part: a character changes the tone, not how loud one note
   stands against the next;
5. the peak guard at 0.98 of full scale (the cut recorded);
6. 16-bit with TPDF dither seeded per take (`to16`).

A looped take is read as it plays (`read_take`): past the loop's end it goes on from the loop's start, so the frames at the
end see what follows them (without it every seam of the plain resynthesis clicked, +7.6 dB, in the trial).  Its partials
hold whole periods in the loop (`partials`), and a vibrato added to it whole cycles, its onset done before the loop
(`vibrato`), so the loop stays seamless.  A take that already holds a vibrato is rebuilt colour-only: its partials follow
the recorded pitch (`read_take`'s track) and nothing moves it.

Outside the synthesis closure: only characters.py imports it.  Nothing here knows an instrument: characters.json holds each
family's analysis settings, and characters.py the parameters."""
import numpy as np

TWO_PI = 2.0 * np.pi
FADE_S = .03
SEAM_S = .05
PEAK = .98
# Dünnwald (1991)'s bands of a violin's response (190-650 Hz carrying power, 650-1300 nasality, 1300-4200 brilliance,
# 4200-6400 clarity or harshness) and the air above them: the character's `body_db`, joined over a third of an octave.
BANDS = ((190, 650), (650, 1300), (1300, 4200), (4200, 6400), (6400, 20000))


# --------------------------------------------------------------------------------------------------------- analysis
def bh3(M):
    """Three-term Blackman-Harris window: side lobes 67 dB down, main lobe 3 bins either side."""
    t = TWO_PI * np.arange(M) / (M - 1)
    return 0.42323 - 0.49755 * np.cos(t) + 0.07922 * np.cos(2 * t)


def hann(N):
    """Periodic Hann window: it and its square sum to constants at a hop of N/4."""
    return 0.5 - 0.5 * np.cos(TWO_PI * np.arange(N) / N)


def held_pitch(x, rate, hint, cents=100.0):
    """Hz: the pitch held over the note's middle, as the harmonic comb with the most log energy in its average
    spectrum, searched in 1-cent steps within `cents` of `hint`."""
    a, b = int(.25 * len(x)), int(.85 * len(x))
    seg = x[a:b]
    N, hop = 16384, 4096
    if len(seg) < N:
        seg = np.pad(seg, (0, N - len(seg)))
    frames = np.lib.stride_tricks.sliding_window_view(seg, N)[::hop]
    P = np.mean(np.abs(np.fft.rfft(frames * hann(N), axis=1)) ** 2, axis=0)
    f = np.arange(len(P)) * rate / N
    cand = hint * 2 ** (np.arange(-cents, cents + 1) / 1200)
    count = int(max(1, min(10, (rate / 2 - 500) // cand[-1])))
    grid = cand[:, None] * np.arange(1, count + 1)[None, :]
    score = np.sum(np.log(np.interp(grid, f, P) + 1e-20), axis=1)
    return float(cand[int(np.argmax(score))])


def pick(mX, pX, target, tol, binhz):
    """For every frame (row) and target frequency (column), the loudest bin within `tol` Hz of the target, placed by a
    parabola through it and its neighbours in dB: frequency (Hz), level (dB of the bin), phase, and whether that bin is a
    true local maximum."""
    C = mX.shape[0]
    tb, tolb = target / binhz, tol / binhz
    span = int(np.ceil(np.max(tolb)))
    idx = np.rint(tb).astype(np.int64)[..., None] + np.arange(-span, span + 1)
    idx = np.clip(idx, 1, mX.shape[1] - 2)
    rows3 = np.arange(C)[:, None, None]
    vals = np.where(np.abs(idx - tb[..., None]) > tolb[..., None], -np.inf, mX[rows3, idx])
    j = np.argmax(vals, axis=2)
    k = np.take_along_axis(idx, j[..., None], axis=2)[..., 0]
    rows = np.arange(C)[:, None]
    a, b, c = mX[rows, k - 1], mX[rows, k], mX[rows, k + 1]
    ok = (b >= a) & (b >= c) & np.isfinite(np.take_along_axis(vals, j[..., None], axis=2)[..., 0])
    den = a - 2 * b + c
    p = np.clip(np.where(np.abs(den) > 1e-12, .5 * (a - c) / np.where(np.abs(den) > 1e-12, den, 1.0), 0.0), -.5, .5)
    k0 = np.where(p >= 0, k, k - 1)
    frac = np.where(p >= 0, p, 1 + p)
    ph0, ph1 = pX[rows, k0], pX[rows, k0 + 1]
    phase = ph0 + frac * np.angle(np.exp(1j * (ph1 - ph0)))
    return (k + p) * binhz, b - .25 * (a - c) * p, phase, ok


def fit_f0(f, m, ok, hs, prior):
    """Per frame, the fundamental that best fits the found partials (least squares of f = h f0, weighted by amplitude),
    using partials within 3% of `prior`; `prior` where none is found."""
    prior = np.broadcast_to(np.asarray(prior, dtype=np.float64), (f.shape[0],))
    good = ok & (np.abs(np.where(ok, f, 0) / hs - prior[:, None]) < .03 * prior[:, None])
    wt = np.where(good, 10 ** (np.where(good, m, -300.0) / 20), 0.0)
    num = np.sum(wt * hs * np.where(good, f, 0.0), axis=1)
    den = np.sum(wt * hs ** 2, axis=1)
    return np.where(den > 0, num / np.maximum(den, 1e-300), prior)


def analyze(x, rate, hint, hop=128, periods=6.0, fmax=16000.0, floor_db=80.0):
    """The note's harmonic partials every `hop` samples, frame k centred on sample k*hop: `pitch` (Hz, held), `track` (Hz
    per frame), `freq`, `amp` (linear sine amplitude; 0 where the partial is not found or lies more than `floor_db` under
    the frame's loudest), `phase` (radians at the frame's centre), each frames x partials.  The window is three-term
    Blackman-Harris over `periods` periods (at least 12 ms), zero-padded four times; three passes (6, 20, then all
    partials) refine the fundamental."""
    x = np.asarray(x, dtype=np.float64)
    L = len(x)
    f0 = held_pitch(x, rate, hint)
    M = int(max(periods * rate / f0, .012 * rate)) | 1
    N = 1 << int(np.ceil(np.log2(4 * M)))
    w = bh3(M)
    norm = 2.0 / w.sum()
    h1 = (M - 1) // 2
    K = L // hop + 2
    H = max(1, int(min(fmax, .95 * rate / 2) // f0))
    pad = np.concatenate([np.zeros(h1), x, np.zeros(M + K * hop - L)])
    binhz = rate / N
    hs = np.arange(1, H + 1, dtype=np.float64)
    freq = np.full((K, H), np.nan)
    amp = np.zeros((K, H))
    phase = np.zeros((K, H))
    track = np.full(K, f0)
    for a in range(0, K, 96):
        b = min(K, a + 96)
        C = b - a
        fr = pad[(np.arange(a, b) * hop)[:, None] + np.arange(M)[None, :]] * w
        buf = np.zeros((C, N))
        buf[:, :M - h1] = fr[:, h1:]
        buf[:, N - h1:] = fr[:, :h1]
        X = np.fft.rfft(buf, axis=1)
        mX = 20 * np.log10(np.abs(X) + 1e-15)
        pX = np.angle(X)
        n1 = min(6, H)
        t1 = np.broadcast_to(f0 * hs[:n1], (C, n1))
        f1, m1, _, ok1 = pick(mX, pX, t1, np.minimum(.4 * f0, .05 * t1 + 2 * binhz), binhz)
        fk = fit_f0(f1, m1, ok1, hs[:n1], f0)
        n2 = min(20, H)
        t2 = fk[:, None] * hs[:n2]
        f2, m2, _, ok2 = pick(mX, pX, t2, np.minimum(.3 * fk[:, None], .02 * t2 + 2 * binhz), binhz)
        fk = fit_f0(f2, m2, ok2, hs[:n2], fk)
        t3 = fk[:, None] * hs
        f3, m3, p3, ok3 = pick(mX, pX, t3, np.minimum(.3 * fk[:, None], .006 * t3 + 3 * binhz), binhz)
        freq[a:b] = np.where(ok3, f3, np.nan)
        amp[a:b] = np.where(ok3, norm * 10 ** (m3 / 20), 0.0)
        phase[a:b] = p3
        track[a:b] = fk
    db = 20 * np.log10(amp + 1e-300)
    loud = db.max()
    keep = (amp > 0) & (db > loud - 100) & (db > db.max(axis=1, keepdims=True) - floor_db)
    amp = np.where(keep, amp, 0.0)
    miss = ~keep
    freq = np.where(miss, track[:, None] * hs, freq)
    # a missing partial's phase runs on from the frame before; one about to appear takes its phase back from its first
    # frame, so the cubic between them stays smooth
    for k in range(1, K):
        m = miss[k]
        if m.any():
            phase[k, m] = phase[k - 1, m] + TWO_PI * freq[k - 1, m] * hop / rate
    for k in range(K - 2, -1, -1):
        m = miss[k] & ~miss[k + 1]
        if m.any():
            phase[k, m] = phase[k + 1, m] - TWO_PI * freq[k + 1, m] * hop / rate
    phase = np.angle(np.exp(1j * phase))
    return {'pitch': f0, 'track': track, 'freq': freq, 'amp': amp, 'phase': phase, 'hop': hop, 'rate': rate,
            'window': M, 'fft': N, 'length': L}


def _mq(freq, amp, phase, hop, rate, a, b):
    """Cubic-phase segments for frame intervals a..b-1: (phase, amplitude) arrays of shape (b-a, partials, hop)."""
    T = float(hop)
    n = np.arange(hop, dtype=np.float64)
    w0 = TWO_PI * freq[a:b] / rate
    w1 = TWO_PI * freq[a + 1:b + 1] / rate
    p0, p1 = phase[a:b], phase[a + 1:b + 1]
    Mx = np.rint(((p0 + w0 * T - p1) + (w1 - w0) * T / 2) / TWO_PI)
    d = p1 - p0 - w0 * T + TWO_PI * Mx
    al = 3 * d / T ** 2 - (w1 - w0) / T
    be = -2 * d / T ** 3 + (w1 - w0) / T ** 2
    th = p0[..., None] + w0[..., None] * n + al[..., None] * n ** 2 + be[..., None] * n ** 3
    A = amp[a:b, :, None] + (amp[a + 1:b + 1] - amp[a:b])[..., None] * (n / T)
    return th, A


def synth_mq(freq, amp, phase, hop, rate, length, chunk=48):
    """The partials with phases that meet every frame's measured frequency and phase (McAulay and Quatieri 1986)."""
    K = freq.shape[0]
    out = np.zeros((K - 1) * hop)
    for a in range(0, K - 1, chunk):
        b = min(K - 1, a + chunk)
        th, A = _mq(freq, amp, phase, hop, rate, a, b)
        out[a * hop:b * hop] = np.sum(A * np.cos(th), axis=1).reshape(-1)
    out = out[:length]
    return np.pad(out, (0, max(0, length - len(out))))


def mq_phase_at(freq, phase, hop, rate, s):
    """Each partial's phase at sample `s` on the cubic-phase segments (radians)."""
    k = s // hop
    th, _ = _mq(freq, np.zeros_like(freq), phase, hop, rate, k, k + 1)
    return th[0, :, s - k * hop]


def frames_at(values, hop, n):
    """Frame values (frames x partials, frame k at sample k*hop) linearly interpolated at samples `n`."""
    kf = n / hop
    k0 = np.minimum(np.floor(kf).astype(np.int64), values.shape[0] - 2)
    fr = (kf - k0)[:, None]
    return values[k0] * (1 - fr) + values[k0 + 1] * fr


def noise_bands(rate):
    """Band edges for the residual's levels: up to 100 Hz as one band, then third octaves to the Nyquist frequency."""
    edges = [0.0] + [100.0 * 2 ** (i / 3) for i in range(40) if 100.0 * 2 ** (i / 3) < rate / 2]
    return np.array(edges + [rate / 2])


def band_centres(edges):
    return np.sqrt(np.maximum(edges[:-1], 30.0) * edges[1:])


def noise_analyze(r, rate, nwin=1024, nhop=256):
    """Band power of the residual every `nhop` samples (frame j centred on sample j*nhop), per bin of a Hann frame:
    frames x bands.  Bands no bin falls in take their neighbours' level (interpolated over log frequency)."""
    r = np.asarray(r, dtype=np.float64)
    L = len(r)
    J = L // nhop + 2
    pad = np.concatenate([np.zeros(nwin // 2), r, np.zeros(nwin + J * nhop - L)])
    P = np.abs(np.fft.rfft(pad[(np.arange(J) * nhop)[:, None] + np.arange(nwin)[None, :]] * hann(nwin), axis=1)) ** 2
    edges = noise_bands(rate)
    f = np.arange(nwin // 2 + 1) * rate / nwin
    which = np.clip(np.searchsorted(edges, f, side='right') - 1, 0, len(edges) - 2)
    B = len(edges) - 1
    level = np.full((J, B), np.nan)
    for band in range(B):
        sel = which == band
        if sel.any():
            level[:, band] = P[:, sel].mean(axis=1)
    centres = band_centres(edges)
    have = ~np.isnan(level[0])
    if not have.all():
        lc = np.log(centres)
        for j in range(J):
            level[j, ~have] = np.exp(np.interp(lc[~have], lc[have], np.log(level[j, have] + 1e-300)))
    return level


def noise_synth(level, rate, length, nwin=1024, nhop=256, seed=0):
    """Noise whose short-time band power follows `level` (as `noise_analyze` measures it): random-phase frames shaped bin
    by bin (levels interpolated over log frequency, then each band scaled back to its own power, so a band that peaks
    between its neighbours, as a violin's air resonance under the bow noise does, keeps its level: interpolating the band
    centres alone lost 4 to 7 dB there), Hann-windowed and overlapped at `nhop`."""
    J = level.shape[0]
    edges = noise_bands(rate)
    lc = np.log(band_centres(edges))
    f = np.arange(nwin // 2 + 1) * rate / nwin
    lf = np.log(np.maximum(f, 15.0))
    dbl = np.log(level + 1e-300)
    Pbin = np.empty((J, len(f)))
    for j in range(J):
        Pbin[j] = np.exp(np.interp(lf, lc, dbl[j]))
    which = np.clip(np.searchsorted(edges, f, side='right') - 1, 0, len(edges) - 2)
    for band in range(len(edges) - 1):
        sel = which == band
        if sel.any():
            Pbin[:, sel] *= (level[:, band] / np.maximum(Pbin[:, sel].mean(axis=1), 1e-300))[:, None]
    rng = np.random.default_rng(seed)
    X = np.sqrt(Pbin) * np.exp(1j * TWO_PI * rng.random(Pbin.shape))
    w = hann(nwin)
    fr = np.fft.irfft(X, n=nwin, axis=1) * w
    out = np.zeros(J * nhop + nwin)
    for j in range(J):
        out[j * nhop:j * nhop + nwin] += fr[j]
    W2 = np.sum(w ** 2)
    out *= np.sqrt(nwin * nhop / (W2 * W2))
    out = out[nwin // 2:nwin // 2 + length]
    return np.pad(out, (0, max(0, length - len(out))))


def join(recording, model, start, fade):
    """The recording up to sample `start`, crossfaded linearly into the model over `fade` samples, the model after."""
    y = np.array(model, dtype=np.float64)
    y[:start] = recording[:start]
    t = (np.arange(fade) + .5) / fade
    y[start:start + fade] = recording[start:start + fade] * (1 - t) + model[start:start + fade] * t
    return y


def zero_phase_fir(gain_db, rate, taps=1025):
    """A symmetric FIR (no delay) whose magnitude follows `gain_db(f)` (dB, a function of Hz)."""
    n = 8192
    f = np.arange(n // 2 + 1) * rate / n
    h = np.fft.irfft(10 ** (gain_db(f) / 20), n=n)
    return np.roll(h, taps // 2)[:taps] * np.hanning(taps)


def filt(x, h):
    """x through the symmetric FIR h, centred (no delay), the same length as x."""
    n = len(x) + len(h) - 1
    nfft = 1 << int(np.ceil(np.log2(n)))
    y = np.fft.irfft(np.fft.rfft(x, nfft) * np.fft.rfft(h, nfft), nfft)[:n]
    return y[len(h) // 2:len(h) // 2 + len(x)]


# ------------------------------------------------------------------------------------------------------- the takes
def read_take(x, rate, root, loop, family):
    """A take analysed as it plays: past a loop's end it goes on from the loop's start (8,192 samples), so the frames at
    the end see what follows them.  Returns the model, the residual's band levels and the cubic-phase partials over the
    take's own length.  `family` holds the analysis settings (periods, fmax, floor_db)."""
    L = len(x)
    xa = np.concatenate([x[:loop[1]], x[loop[0]:loop[0] + 8192]]) if loop else x
    m = analyze(xa, rate, 440 * 2 ** ((root - 69) / 12), periods=family.get('periods', 6.0), fmax=family.get('fmax', 16000.0),
                floor_db=family.get('floor_db', 80.0))
    det_a = synth_mq(m['freq'], m['amp'], m['phase'], m['hop'], rate, len(xa))
    levels = noise_analyze(xa - det_a, rate)
    return m, levels, det_a[:L]


def steady_span(x, rate, loop):
    """(a, b): the samples a take holds steady: its loop, or for an unlooped take its middle (25% to 85%)."""
    if loop:
        return loop
    return int(.25 * len(x)), max(int(.25 * len(x)) + 1, int(.85 * len(x)))


def attack_len(x, rate, span):
    """Samples of the recording kept for the onset: to the first 10 ms frame within 6 dB of the steady part's median
    level (the bow's catch and the note's rise), plus 50 ms, between 60 and 120 ms.  (Within 2 dB, the trial's first try,
    waited out a bow stroke's slow swell and kept 250 ms, leaving no room for a vibrato to begin gently.)"""
    hop = int(.01 * rate)
    nfr = len(x) // hop
    if nfr < 2:
        return min(len(x), int(.06 * rate))
    lev = 20 * np.log10(np.sqrt(np.mean(x[:nfr * hop].reshape(nfr, hop) ** 2, axis=1)) + 1e-12)
    a, b = span[0] // hop, max(span[0] // hop + 1, span[1] // hop)
    steady = np.median(lev[a:b])
    reached = np.flatnonzero(lev >= steady - 6)
    t = (reached[0] + 1) * hop / rate + .05 if len(reached) else .1
    return int(min(.12, max(.06, t)) * rate)


def body_db(f, gains):
    """dB at frequencies `f`: each of BANDS' gains, joined to the next over a third of an octave (raised cosine)."""
    lf = np.log2(np.maximum(np.asarray(f, dtype=np.float64), 1.0))
    out = np.zeros_like(lf)

    def step(edge):
        u = np.clip((lf - np.log2(edge)) / (1 / 3) + .5, 0, 1)
        return .5 - .5 * np.cos(np.pi * u)
    for (lo, hi), g in zip(BANDS, gains):
        out += g * step(lo) * (1 - step(hi))
    return out


def fine_structure(seed, std_db):
    """A body's fine structure (dB on a log grid from 100 Hz to 20 kHz): 150 modes from 250 Hz to 12 kHz, denser upward,
    Q 12 to 40, summed with random signs; its half-octave trend taken out and its spread set to `std_db` over 300 Hz to
    10 kHz, clipped to 12 dB.  A seed is a body."""
    rng = np.random.default_rng(seed)
    fa, fb, n = 250.0, 12000.0, 150
    fm = (fa ** 1.5 + rng.random(n) * (fb ** 1.5 - fa ** 1.5)) ** (1 / 1.5)
    q = rng.uniform(12, 40, n)
    g = rng.lognormal(0, .5, n) * rng.choice([-1, 1], n)
    grid = np.exp(np.linspace(np.log(100.0), np.log(20000.0), 6000))
    H = np.sum(g[None, :] / (1 + 1j * q[None, :] * (grid[:, None] / fm[None, :] - fm[None, :] / grid[:, None])), axis=1)
    d = 20 * np.log10(np.abs(H) + 1e-9)
    step = np.log(grid[1] / grid[0])
    k = int(round(np.log(2) / 2 / step)) | 1
    trend = np.convolve(np.pad(d, k // 2, mode='edge'), np.ones(k) / k, 'valid')
    d = d - trend
    sel = (grid > 300) & (grid < 10000)
    d = d / np.std(d[sel]) * std_db if std_db > 0 else np.zeros_like(d)
    return grid, np.clip(d, -12, 12)


def periodic(n, start, period, rng, kmax, rms):
    """A smooth random curve over samples `n`, periodic with `period` samples from `start`, zero-mean over a period."""
    out = np.zeros(len(n))
    for k in range(1, kmax + 1):
        out += rng.standard_normal() / k * np.sin(TWO_PI * k * (n - start) / period + rng.uniform(0, TWO_PI))
    s = np.sqrt(np.mean(out ** 2))
    return out * (rms / s if s > 0 else 0)


def vibrato(n, start, loop, rate, hz, cents, onset_s, ramp_s, rng, margin_s=.06, rate_waver=.04, extent_waver=.12):
    """Cents (peak) of a vibrato over samples `n`.  In a looped take: whole cycles in the loop, its onset `onset_s` after
    `start` (moved earlier, then shortened, so it is full `margin_s` before the loop), its rate and extent wavering
    periodically over the loop (4% and 12%).  In an unlooped take: the rate as given, the wavers periodic over 2 s."""
    if loop:
        period = loop[1] - loop[0]
        rate_v = max(1, round(hz * period / rate)) * rate / period
        t_on, ramp = start + int(onset_s * rate), int(ramp_s * rate)
        latest = loop[0] - int(margin_s * rate)
        if t_on + ramp > latest:
            t_on = max(start + int(.03 * rate), latest - ramp)
            ramp = max(int(.1 * rate), latest - t_on)
        anchor = loop[0]
    else:
        period, rate_v, t_on, ramp, anchor = 2 * rate, hz, start + int(onset_s * rate), int(ramp_s * rate), start
    er = periodic(n, anchor, period, rng, 4, rate_waver)
    ed = periodic(n, anchor, period, rng, 4, extent_waver)
    on = n >= t_on
    psi = np.zeros(len(n))
    psi[on] = TWO_PI * np.concatenate([[0.0], np.cumsum((rate_v * (1 + er))[on][:-1])]) / rate
    e = np.clip((n - t_on) / max(ramp, 1), 0, 1)
    return cents * (.5 - .5 * np.cos(np.pi * e)) * (1 + ed) * np.sin(psi), rate_v


def partials(f0n, A, hop, n, rate, ph0, loop, stretch=None):
    """Partials from samples `n` on: partial h at h * f0n (times stretch[h] where given), amplitudes `A` (linear, frames x
    partials) between frames, starting at phases `ph0`.  In a looped take each partial is scaled (by under a cent) to hold
    whole periods in the loop, so it meets its loop-start phase at the loop's end; harmonic partials share one scale, the
    fundamental's.  Returns the signal and that scale."""
    H = A.shape[1]
    hs = np.arange(1, H + 1, dtype=np.float64)
    mult = hs if stretch is None else hs * stretch
    if loop:
        lo, hi = loop[0] - n[0], loop[1] - n[0]
        if stretch is None:
            whole = np.sum(f0n[lo:hi]) / rate
            kappa = np.full(H, round(whole) / whole)
        else:
            whole = np.sum(f0n[lo:hi]) / rate * mult
            kappa = np.maximum(np.round(whole), 1) / whole
    else:
        kappa = np.ones(H)
    out = np.zeros(len(n))
    for a0 in range(0, H, 8):
        sl = slice(a0, a0 + 8)
        f = f0n[:, None] * (mult[sl] * kappa[sl])[None, :]
        th = ph0[sl][None, :] + np.vstack([np.zeros((1, f.shape[1])), np.cumsum(TWO_PI * f[:-1] / rate, axis=0)])
        amp = frames_at(A[:, sl], hop, n)
        amp = np.where(f < rate / 2 - 100, amp, 0.0)
        out += np.sum(amp * np.cos(th), axis=1)
    return out, float(kappa[0])


def to16(y, rng):
    """16-bit words with TPDF dither."""
    d = rng.random(len(y)) - rng.random(len(y))
    return np.clip(np.round(y * 32767 + d), -32768, 32767).astype('<i2')


# ----------------------------------------------------------------------------------------------------- the rebuild
def rebuild(x, rate, root, loop, params, seed, family, recorded_vibrato=False):
    """One take rebuilt with a character: (int16 words of the take's length, stats).

    `x`: the take (float), `loop`: (start, end) from its own start or None (unlooped), `params` the resolved parameters
    (characters.py: body_db five gains, fine_std_db, bow_noise_db, bow_noise_tilt_db_oct, vibrato_hz, vibrato_cents,
    vibrato_onset_s, vibrato_ramp_s), `seed` the take's own (characters.py: from its PCM and the character), `family` the
    analysis settings.  `recorded_vibrato`: the take holds a vibrato of its own, so it is rebuilt colour-only (its partials
    follow the recorded pitch, no vibrato is added, and no fine structure is swept: its own partials' levels carry the
    body's swing)."""
    x = np.asarray(x, dtype=np.float64)
    L = len(x)
    loop = tuple(int(v) for v in loop) if loop and 0 <= loop[0] < loop[1] <= L and loop[1] - loop[0] >= int(.05 * rate) else None
    m, levels, _ = read_take(x, rate, root, loop, family)
    hop = m['hop']
    H = m['freq'].shape[1]
    hs = np.arange(1, H + 1, dtype=np.float64)
    span = steady_span(x, rate, loop)
    Ta = attack_len(x, rate, span)
    fade = int(FADE_S * rate)
    tx = min(L - 1, Ta + fade)
    gains = params.get('body_db', [0.0] * 5)
    colour = lambda f: body_db(f, gains)
    rng = np.random.default_rng(seed)
    stats = {'attack_ms': round(1000 * Ta / rate), 'pitch_hz': round(m['pitch'], 2), 'partials': H, 'looped': bool(loop),
             'colour_only': bool(recorded_vibrato)}
    # The model is played to the loop's end (and its 16 copied samples); what lies after a loop is the recording's, below.
    # (Read past the loop's end the model has no frames: extrapolated, its amplitudes grew without bound.)
    end = min(L, loop[1] + 16) if loop else L
    # the pitch after tx: the recorded track, and a vibrato on it where one is asked of a straight take
    n = np.arange(tx, end)
    track = np.interp(n, np.arange(len(m['track'])) * hop, m['track'])
    vib_hz, vib_cents = params.get('vibrato_hz'), params.get('vibrato_cents')
    moving = (not recorded_vibrato) and bool(vib_hz) and bool(vib_cents)
    if moving:
        cents, rate_v = vibrato(n, tx, loop, rate, vib_hz, vib_cents, params.get('vibrato_onset_s', .12), params.get('vibrato_ramp_s', .2), rng)
        f0n = track * 2 ** (cents / 1200)
        stats['vibrato_hz'] = round(rate_v, 3)
    else:
        f0n = track
    # amplitudes: the recording's per frame, the colour, and a seeded body's fine structure: its static half (held to 3 dB)
    # from tx on, and where the pitch moves under an added vibrato the swing the partials sweep across it (held to 6 dB:
    # unbounded, a partial carried from a valley onto a peak swung 20 dB, and the trial's highest notes clipped)
    fs_db = 20 * np.log10(m['amp'] + 1e-300)
    fr_t = np.arange(len(m['track'])) * hop
    f0_fr = np.interp(fr_t, n, f0n, left=f0n[0], right=f0n[-1])
    fh = f0_fr[:, None] * hs[None, :]
    c = m['pitch']
    grid, fine = fine_structure(int(rng.integers(1 << 31)), params.get('fine_std_db', 5.0))
    Fi = lambda f: np.interp(f, grid, fine)
    u = np.clip((fr_t - tx) / (.1 * rate), 0, 1)[:, None]
    static = np.clip(.5 * Fi(hs * c), -3, 3)[None, :]
    swing = np.clip(Fi(fh) - Fi(hs * c)[None, :], -6, 6) if moving else 0.0
    a_db = np.where(m['amp'] > 0, fs_db + colour(hs * c)[None, :] + u * (static + swing), -300.0)
    A = np.where(fh < rate / 2 - 100, 10 ** (a_db / 20), 0.0)
    # before tx the cubic-phase partials (measured frequencies and phases, the colour applied); after, phases follow f0n
    head = synth_mq(m['freq'], m['amp'] * 10 ** (colour(m['freq']) / 20), m['phase'], hop, rate, tx)
    tail, kappa = partials(f0n, A, hop, n, rate, mq_phase_at(m['freq'], m['phase'], hop, rate, tx), loop)
    det = np.concatenate([head, tail])
    stats['pitch_scaled_cents'] = round(1200 * np.log2(kappa), 3)
    centres = band_centres(noise_bands(rate))
    tilt = params.get('bow_noise_tilt_db_oct', 0.0) * np.maximum(0, np.log2(centres / 2000))
    noise = noise_synth(levels * 10 ** ((colour(centres) + params.get('bow_noise_db', 0.0) + tilt) / 10)[None, :], rate, end,
                        seed=int(rng.integers(1 << 31)))
    xc = filt(x, zero_phase_fir(colour, rate))
    y = join(xc[:end], det[:end] + noise, Ta, fade)
    if loop:
        k = min(int(SEAM_S * rate), loop[0], (loop[1] - loop[0]) // 2)
        if k > 0:
            t = (np.arange(k) + .5) / k
            y[loop[1] - k:loop[1]] = y[loop[1] - k:loop[1]] * (1 - t) + y[loop[0] - k:loop[0]] * t
    a, b = max(tx, span[0]), span[1]
    ref, got = np.mean(x[a:b] ** 2), np.mean(y[a:b] ** 2)
    gain = np.sqrt(ref / got) if ref > 0 and got > 0 else 1.0
    y *= gain
    if loop:
        copied = max(0, min(16, end - loop[1]))
        y[loop[1]:loop[1] + copied] = y[loop[0]:loop[0] + copied]
        if L > end:
            # After the loop (a loop-until-release preset plays it once the key is let go): the loop's start goes on for
            # 20 ms, crossed into the recording through the colour, then the recording through the colour.
            k = min(int(.02 * rate), L - end, loop[1] - loop[0] - 16)
            go_on = y[loop[0] + copied:loop[0] + copied + k]
            t = (np.arange(k) + .5) / k
            y = np.concatenate([y, go_on * (1 - t) + xc[end:end + k] * t, xc[end + k:]])
    peak = float(np.max(np.abs(y))) if L else 0.0
    stats['cut_db'] = round(max(0.0, 20 * np.log10(peak / PEAK)), 2) if peak > PEAK else 0.0
    if peak > PEAK:
        y *= PEAK / peak
    stats['level_db_vs_recording'] = round(float(10 * np.log10(np.mean(y[a:b] ** 2) / max(np.mean(x[a:b] ** 2), 1e-30))), 2) if b > a else 0.0
    words = to16(y, rng)
    if loop:   # the 16 words after the loop's end are its first 16 as stored, dither and all (a player interpolates across them)
        copied = max(0, min(16, L - loop[1]))
        words[loop[1]:loop[1] + copied] = words[loop[0]:loop[0] + copied]
    return words, stats


def rebuild_job(job):
    """`rebuild` for a process pool: (index, x, rate, root, loop, params, seed, family, recorded_vibrato)."""
    index, *rest = job
    words, stats = rebuild(*rest)
    return index, words, stats
