"""Measurements of a finished render, for reviewing a mix without listening.  They locate problems; they are not a
verdict on how the music sounds.

- Each section of the master: ungated K-weighted level (LUFS-like), peak, crest factor, the share of power in six
  bands, left/right correlation, and the level change when folded to mono.
- Each processed stem: its K-weighted level per section.
- Lead presence: the melody against everything else, as the mix hears it.  In a bus-chain render that is the lead
  bus's output against the sum of the other buses (bus processing included: a lead compressor can take several dB);
  in a room-chain render, the melody stems (role "melody") against all other stems, which is what that chain sums.
  Reverb and delay returns count on neither side.  Two measures per section:
  - the K-weighted level of the melody minus that of the accompaniment, full band, over the whole section
    (`lead_minus_accompaniment_level_db`), the usual sense of "the lead sits 2 dB above the band";
  - frame by frame in 24 log bands from 200 Hz to 8 kHz, the median and 10th percentile of lead minus
    accompaniment, and the share of lead energy in bands where the accompaniment is at least 3 dB louder ("masked
    share").  Bass and cymbals are left out, so these read several dB higher than the full-band level difference.
  Both are proxies, not a model of masking.
- Lead spans (0.12, B3.8): where the plan says parts carry the lead in turn (a section's `leads` as a list of spans),
  each span as its carrier's stem against the sum of every other stem in the span, by the same two measures, its
  frames read against the carrier's loudest frame in the span (`lead_spans`, each with its id `<section>.<n>`, its
  section, written bounds and carrier).  The sections keep their own rows as above.
- The melody group: in each section (and each requested bar span), the melody parts and every part whose onsets fall
  on theirs, at the same pitch class in any octave, at least 60% of the time. An orchestral tune is played by many
  parts at once, most of them on the ensemble bus, so the group's stems against all other stems
  (`melody_group_minus_rest_db`) reads the balance the bus measure misses.
- Balance suggestions: parts within a few dB of the group's loudest stem, with the cut that would put each 6 dB under
  it (3 dB for bass and countermelody parts). Near full velocity a softer velocity changes the level very little;
  make the cut with `level_dbfs` or let the part rest.
- The whole master: its long-term spectrum (slope over 100 Hz-4 kHz, low and top ends; `tonal_balance`), its width
  per band (`side_minus_mid_db`) and its peak-to-loudness ratio, against published measurements of commercial
  recordings and, with a reference, against that reference: a measured demo of the genre from tonal-references.json,
  another render or a WAV file.  Pestana et al. (2013)'s slope over 100 Hz-10 kHz is set beside the mean of the
  number ones of the genre that governs the piece's mix axis (`published_genre`, from style-maps.json).
- Warnings from the stem receipts: parts whose dynamics sat between two recorded takes that disagree in phase, and
  Surge XT parts that played their fallback preset.
- In a bus-chain render, what the project and the spaces' impulse responses say of the reverb (`reverb`): the early
  decay time of the spaces as the project's sends weight them, and the mix's clarity.
"""
import json
import math
from pathlib import Path
import tempfile

import numpy as np

from . import audio, files
from .measure import HALL_C80_DB, clarity_c80, k_filter, level, release
from .model import Clock, load_project, sounded

RATE = audio.RATE
BANDS = [(20, 60), (60, 250), (250, 800), (800, 2500), (2500, 6000), (6000, 16000)]
NPERSEG, HOP = 4096, 1024
REFERENCES = Path(__file__).resolve().parents[2] / 'references' / 'tonal-references.json'
OCTAVE_NAMES = {-5: '31', -4: '63', -3: '125', -2: '250', -1: '500', 0: '1k', 1: '2k', 2: '4k', 3: '8k', 4: '16k'}


def db(x):
    return 10 * np.log10(np.maximum(x, 1e-20))


def section_spans(p, clock):
    return [(s['id'], round(clock.seconds(clock.bar_beat(s['start_bar'])) * RATE),
             round(clock.seconds(clock.bar_beat(s['start_bar'] + s['bars'])) * RATE)) for s in p['sections']]


def band_powers(x, edges):
    """Power per frame in each band [edges[i], edges[i+1]) of a mono signal (Hann window of 4096, hop 1024, frames
    centred on multiples of the hop).  Returns (bands x frames, frame centres in samples)."""
    f = np.fft.rfftfreq(NPERSEG, 1 / RATE)
    lo, hi = np.searchsorted(f, edges[:-1]), np.searchsorted(f, edges[1:])
    pad = np.concatenate([np.zeros(NPERSEG // 2), np.asarray(x, dtype=np.float64), np.zeros(NPERSEG // 2)])
    frames = 1 + max(0, (len(pad) - NPERSEG) // HOP)
    window = np.hanning(NPERSEG + 1)[:-1]
    out = np.empty((len(lo), frames))
    for start in range(0, frames, 256):
        idx = np.arange(start, min(frames, start + 256))
        power = np.abs(np.fft.rfft(pad[idx[:, None] * HOP + np.arange(NPERSEG)] * window, axis=1)) ** 2
        c = np.concatenate([np.zeros((len(idx), 1)), np.cumsum(power, axis=1)], axis=1)
        out[:, idx] = (c[:, hi] - c[:, lo]).T
    return out, np.arange(frames) * HOP


def master_sections(master, spans):
    km = k_filter(master)
    rows = []
    for sid, a, b in spans:
        x = np.asarray(master[a:b], dtype=np.float64)
        if len(x) < 2:
            continue
        mono = x.mean(axis=1)
        spec = np.abs(np.fft.rfft(mono * np.hanning(len(mono)))) ** 2
        f = np.fft.rfftfreq(len(mono), 1 / RATE)
        total = max(float(spec[(f >= 20) & (f < 16000)].sum()), 1e-30)
        left, right = x[:, 0], x[:, 1]
        corr = float(np.corrcoef(left, right)[0, 1]) if left.std() > 0 and right.std() > 0 else 1.0
        mono_change = 10 * math.log10(max(float(np.mean(mono ** 2)), 1e-30) / max(float(np.mean(x ** 2)), 1e-30))
        peak = 20 * math.log10(max(float(np.abs(x).max()), 1e-15))
        rows.append({'section': sid, 'seconds': [round(a / RATE, 1), round(b / RATE, 1)],
                     'level_lufs_ungated': round(level(km[a:b]), 2), 'peak_dbfs': round(peak, 2),
                     'crest_db': round(peak - 10 * math.log10(max(float(np.mean(x ** 2)), 1e-30)), 1),
                     'band_share_pct': {f'{lo}-{hi}': round(float(spec[(f >= lo) & (f < hi)].sum()) / total * 100, 1)
                                        for lo, hi in BANDS},
                     'lr_correlation': round(corr, 3), 'mono_sum_change_db': round(mono_change, 2)})
    return rows


def tonal_balance(master):
    """The master's long-term average spectrum against published measurements of commercial recordings.

    Power per hertz in third-octave bands from 31.5 Hz to 16 kHz (mono, the whole render), the slope of a line fitted
    from 100 Hz to 4 kHz in dB per octave (pink noise reads -3, white noise 0), and how far the bands below 80 Hz and
    from 6.3 to 12.5 kHz sit from that line extended.  Popular recordings fall about 5 dB per octave over 100 Hz-4 kHz
    (Pestana et al. 2013, about 800 recordings 1950-2010; Elowsson and Friberg 2017 measured 4.5), hip-hop and
    electronic ones extend further into the low end and jazz and folk fall away at the top (Pestana et al. 2013), and
    more percussion raises the top (Elowsson and Friberg 2017)."""
    mono = np.asarray(master, dtype=np.float64).mean(axis=1)
    centres = 1000 * 2 ** (np.arange(-15, 15) / 3)
    centres = centres[(centres >= 31.5) & (centres <= 16000)]
    edges = np.concatenate([[centres[0] * 2 ** (-1 / 6)], centres * 2 ** (1 / 6)])
    power, _ = band_powers(mono, edges)
    f = np.fft.rfftfreq(NPERSEG, 1 / RATE)
    bins = np.array([max(1, int(np.sum((f >= lo) & (f < hi)))) for lo, hi in zip(edges[:-1], edges[1:])])
    spectrum = db(power.mean(axis=1) / bins)
    octaves = np.log2(centres / 1000)
    fit = (centres >= 100) & (centres <= 4000)
    slope, offset = np.polyfit(octaves[fit], spectrum[fit], 1)
    line = slope * octaves + offset
    low = centres < 80
    top = (centres >= 6300) & (centres <= 12500)
    return {'slope_db_per_octave_100hz_4khz': round(float(slope), 2),
            'slope_log_log_100hz_10khz': log_log_slope(mono),
            'low_end_vs_line_db': round(float(np.mean(spectrum[low] - line[low])), 1),
            'top_end_vs_line_db': round(float(np.mean(spectrum[top] - line[top])), 1),
            'third_octaves_db': {f'{c:.0f}': round(float(v - line[np.argmin(np.abs(centres - 1000))]), 1) for c, v in zip(centres, spectrum)},
            'reference': 'popular recordings fall about 4.5-5 dB per octave over 100 Hz-4 kHz (Pestana et al. 2013; Elowsson and Friberg 2017)'}


TOP_BAND = (6000, 16000)   # the last of BANDS: where the master's top is read from


def top_power(stem):
    """A stem's mean power from 6 to 16 kHz, its two channels' power added.  (Folded to one channel first, a part
    panned to one side at equal power had half the power of the same part in the middle, and a top out of phase
    between the sides had none: the second review of 0.9's step 4.)"""
    y = np.asarray(stem, dtype=np.float64)
    y = y.reshape(len(y), -1)
    return float(sum(band_powers(y[:, c], list(TOP_BAND))[0].mean() for c in range(y.shape[1])))


def top_end(p, power):
    """Which parts carry the top of the mix: each part's share of the stems' power from 6 to 16 kHz (`power`: part id ->
    its stem's mean power in the band, top_power), the largest first, with what bounds its top beside it: a `lowpass`
    under the band's top, an amplifier's loudspeaker (`mix.amp`).  The shares are rounded for reading; the order and
    the drum parts' share are the powers' own.  A drum part is one by what it is (review.kit), wherever the mix sends it.  The stems are the parts after their own processing and before
    the buses, the shared reverbs and the master, so the shares say where the top comes from, not how loud it is.
    More percussion gives more top (Elowsson and Friberg 2017): `drums_share_pct` is the drum parts' share.  A
    description; nothing here is a target."""
    from .review import kit
    total = sum(power.values())
    rows = []
    for t in sorted(p['tracks'], key=lambda t: -power.get(t['id'], 0)):   # by the powers themselves (the sort keeps ties in the project's order)
        if t['id'] not in power or total <= 0:
            continue
        low, amp = t['mix'].get('lowpass'), t['mix'].get('amp')
        rows.append({'part': t['id'], 'share_pct': round(100 * power[t['id']] / total, 6),
                     'drums': kit(t),
                     **({'lowpass_hz': low} if isinstance(low, (int, float)) and low < TOP_BAND[1] else {}),
                     **({'amp': amp.get('voice')} if isinstance(amp, dict) else {})})
    drums = sum(power[x['part']] for x in rows if x['drums'])
    return {'band_hz': list(TOP_BAND), 'by_part': rows, 'drums_share_pct': round(100 * drums / total, 1) if rows else None}


def log_log_slope(mono, rate=RATE, block=256):
    """Pestana et al. (2013)'s spectral slope of a whole song: the long-term spectrum as the mean magnitude of frames of
    about 10.8 Hz resolution (4096 samples at 44.1 kHz, 4458 at 48 kHz; no window, as their equation 1), and the slope
    of the regression of log magnitude on log frequency over the bins from 100 Hz to 10 kHz.  US and UK number-one
    singles measured -0.75 (electronic) to -1.29 (jazz), pop -0.94: the steeper, the less top.  Frames are summed in
    blocks, so a long master is not held as one spectrogram."""
    n = int(round(4096 * rate / 44100))
    frames = len(mono) // n
    if frames == 0:
        return None
    total = np.zeros(n // 2 + 1)
    for a in range(0, frames, block):
        b = min(frames, a + block)
        total += np.abs(np.fft.rfft(np.asarray(mono[a * n:b * n], dtype=np.float64).reshape(b - a, n), axis=1)).sum(axis=0)
    f = np.fft.rfftfreq(n, 1 / rate)
    sel = (f >= 100) & (f <= 10000)
    return round(float(np.polyfit(np.log10(f[sel]), np.log10(total[sel] / frames + 1e-20), 1)[0]), 3)


# A master steeper than the published mean of its style's genre by more than this asks for a look: this skill's choice,
# about half the spread between the brightest and the darkest genre means (-0.75 to -1.29), not a quality class.
STEEPER_THAN_GENRE = 0.3


def published_genre(p):
    """The published spectrum measurement that governs the piece's mix axis (style-maps.json, `published_mix`): the
    governing entry's own, else its family's.  None without a style, or where the entry or family has none (an entry
    may set {"slope": null, "why_none": ...})."""
    from . import styles
    reg = styles.registry()
    entry = styles.governing(styles.parse(p.get('style'), reg), 'mix')
    if entry is None:
        return None
    spec = reg['styles'][entry]
    if 'published_mix' in spec:
        ref, owner = spec['published_mix'], entry
    else:
        family = spec.get('family') or entry.split('/')[0]
        ref, owner = reg['families'].get(family, {}).get('published_mix'), family
    if not ref or ref.get('slope') is None:
        return None
    return {**ref, 'set_by': owner}


def stereo_width(master):
    """Side minus mid power in dB below 120 Hz, from 120 Hz to 2 kHz and from 2 to 16 kHz: -60 (the floor) is mono,
    0 as much side as mid (left and right unrelated)."""
    x = np.asarray(master, dtype=np.float64)
    edges = [20, 120, 2000, 16000]
    mid, _ = band_powers((x[:, 0] + x[:, 1]) / 2, edges)
    side, _ = band_powers((x[:, 0] - x[:, 1]) / 2, edges)
    return {f'{lo}-{hi}': round(max(-60.0, float(db(s.sum()) - db(m.sum()))), 1)
            for lo, hi, m, s in zip(edges[:-1], edges[1:], mid, side)}


def long_term(master, meter):
    """What a reference stores: tonal balance, width per band, and from the loudness meter (`meter`: the report's
    master entry) integrated loudness, true peak, loudness range and the peak-to-loudness ratio (PLR)."""
    loud = {k: meter.get(k) for k in ('integrated_lufs', 'true_peak_dbtp', 'lra_lu')}
    if loud['integrated_lufs'] is not None and loud['true_peak_dbtp'] is not None:
        loud['plr_db'] = round(loud['true_peak_dbtp'] - loud['integrated_lufs'], 1)
    return {'tonal_balance': tonal_balance(master), 'side_minus_mid_db': stereo_width(master), 'loudness': loud}


def no_links_in(folder):
    """Refuse a render folder holding links: it holds its own files only, so nothing is read through a link."""
    odd = files.links_in(folder)
    if odd:
        raise ValueError(f'{folder} holds links ({", ".join(str(Path(p).relative_to(folder)) for p in odd[:5])}); a render '
                         'folder holds its own files only, so the tools read none through a link')


def load_reference(spec, config=None):
    """(name, long_term measures) of a reference: a name in tonal-references.json, a render folder (its master.wav
    and report.json), or a WAV file, which FFmpeg converts to 48 kHz and meters in a temporary folder (needs a
    config).  Nothing of a WAV reference is kept."""
    table = json.loads(REFERENCES.read_text(encoding='utf-8'))['references']
    if spec in table:
        return spec, table[spec]
    path = Path(spec)
    if path.is_dir():
        # Held while it is read, as analyze and compare hold theirs: clean leaves it alone meanwhile, and a render
        # still at work there is refused (it was read unheld, and a clean could take its master mid-read; found by
        # GPT Pro's fourth review of 0.4.0).
        with files.working(path):
            no_links_in(path)
            report = files.read_json(path / 'report.json')  # bounded: a render folder from elsewhere
            if not isinstance(report, dict):
                raise ValueError(f'--reference {spec}: its report.json is no render report')
            if isinstance(report.get('failed'), dict):
                raise ValueError(f'--reference {spec}: that render stopped before it finished ({report["failed"].get("error")})')
            master, _ = audio.read_wav(path / 'master.wav')
        return f'{path.resolve().parent.name}/{path.name}', long_term(master, report.get('master', {}))
    if path.is_file():
        if path.suffix.lower() != '.wav':
            raise ValueError(f'--reference {spec}: convert it to WAV first (for example ffmpeg -i song.flac song.wav)')
        if config is None:
            raise ValueError('--reference with a WAV file needs --config: FFmpeg converts and meters it')
        with tempfile.TemporaryDirectory() as tmp:
            wav = Path(tmp) / 'reference.wav'
            # At most a second past the longest WAV read (audio.MAX_WAV_SECONDS), so a longer reference is refused
            # when it is read rather than converted whole first.
            audio.ffmpeg(config, ['-i', str(path), '-t', str(audio.MAX_WAV_SECONDS + 1), '-ac', '2', '-ar', str(RATE), '-c:a',
                                  'pcm_f32le', str(wav)], tmp, 'reference')
            meter = audio.measure(config, wav, tmp, 'reference_loudness')
            master, _ = audio.read_wav(wav)
            measures = long_term(np.array(master), meter)
            del master
        return path.name, measures
    raise ValueError(f'--reference {spec}: not one of {", ".join(sorted(table))}, a render folder or a WAV file')


def octaves(third_octaves):
    """Third-octave levels (dB, keyed by centre in Hz) power-averaged into octaves."""
    groups = {}
    for key, v in third_octaves.items():
        groups.setdefault(round(math.log2(float(key) / 1000)), []).append(10 ** (v / 10))
    return {OCTAVE_NAMES[k]: 10 * math.log10(sum(g) / len(g)) for k, g in sorted(groups.items())}


def compare(here, ref, name):
    """The master's long-term measures minus a reference's, with warnings where they differ widely: a tilt over
    1.5 dB per octave (8 dB across 100 Hz-4 kHz), a low or top end 6 dB apart, a PLR 4 dB apart, a bass much wider
    than the reference's.  Both spectra are levelled at their own fitted line at 1 kHz."""
    a, b = here['tonal_balance'], ref['tonal_balance']
    oa, ob = octaves(a['third_octaves_db']), octaves(b['third_octaves_db'])
    la, lb = here['loudness'], ref['loudness']

    def diff(x, y):
        return None if x is None or y is None else round(x - y, 2)
    out = {'reference': name,
           'slope_difference_db_per_octave': diff(a['slope_db_per_octave_100hz_4khz'], b['slope_db_per_octave_100hz_4khz']),
           'low_end_difference_db': diff(a['low_end_vs_line_db'], b['low_end_vs_line_db']),
           'top_end_difference_db': diff(a['top_end_vs_line_db'], b['top_end_vs_line_db']),
           'octaves_minus_reference_db': {k: round(oa[k] - ob[k], 1) for k in oa if k in ob},
           'side_minus_mid_difference_db': {k: diff(v, ref['side_minus_mid_db'].get(k)) for k, v in here['side_minus_mid_db'].items()},
           **{f'{k}_difference': diff(la.get(k), lb.get(k)) for k in ('integrated_lufs', 'plr_db', 'lra_lu')}}
    warnings = []
    tilt = out['slope_difference_db_per_octave']
    if abs(tilt) > 1.5:
        warnings.append(f'the master tilts {abs(tilt):g} dB per octave {"brighter" if tilt > 0 else "darker"} than {name} over '
                        f'100 Hz-4 kHz ({a["slope_db_per_octave_100hz_4khz"]:g} against {b["slope_db_per_octave_100hz_4khz"]:g}): '
                        'octaves_minus_reference_db shows where.')
    for key, region in (('low_end_difference_db', 'low end (below 80 Hz)'), ('top_end_difference_db', 'top (6.3-12.5 kHz)')):
        if abs(out[key]) > 6:
            warnings.append(f'the {region} sits {abs(out[key]):g} dB {"above" if out[key] > 0 else "below"} that of {name}, '
                            'each measured against its own slope.')
    plr = out['plr_db_difference']
    if plr is not None and abs(plr) > 4:
        warnings.append(f'the master\'s peak-to-loudness ratio is {la["plr_db"]:g} dB against {lb["plr_db"]:g} for {name}: '
                        f'{"more compressed" if plr < 0 else "more dynamic"} than the reference.')
    low_here, low_ref = here['side_minus_mid_db']['20-120'], ref['side_minus_mid_db'].get('20-120')
    if low_ref is not None and low_here > -20 and low_here - low_ref > 10:
        warnings.append(f'below 120 Hz the side is {-low_here:g} dB under the mid, against {-low_ref:g} for {name}: a bass wider '
                        'than the reference loses level in mono; check the panning of the bass parts and their reverb, or '
                        'set mix.mono_below_hz.')
    return out, warnings


def lead_presence(lead, accompaniment, spans):
    """`lead` and `accompaniment` are stereo sums of their stems."""
    lead_k, acc_k = k_filter(lead), k_filter(accompaniment)
    level_diff = {sid: level(lead_k[a:b]) - level(acc_k[a:b]) for sid, a, b in spans}
    del lead_k, acc_k
    edges = np.geomspace(200, 8000, 25)
    bl, centres = band_powers(lead.mean(axis=1), edges)
    ba, _ = band_powers(accompaniment.mean(axis=1), edges)
    lead_total, acc_total = bl.sum(axis=0), ba.sum(axis=0)
    # A frame counts while the lead sounds: some energy (db() floors silence at -200 dB, so a silent lead would be
    # within 35 dB of its own "loudest" frame everywhere) and within 35 dB of its loudest.  A lead that rests
    # throughout a section has no active frames there, and no figures.
    active = (lead_total > 1e-20) & (db(lead_total) > db(lead_total).max() - 35)
    rows = []
    for sid, a, b in spans:
        sel = active & (centres >= a) & (centres < b)
        row = {'section': sid, 'lead_active_frames': int(sel.sum())}
        if sel.sum() >= 5:
            ratio = db(lead_total[sel]) - db(acc_total[sel])
            masked = (ba[:, sel] > 2 * bl[:, sel]) * bl[:, sel]
            row.update(lead_minus_accompaniment_level_db=round(level_diff[sid], 1),
                       lead_minus_accompaniment_db_median=round(float(np.median(ratio)), 1),
                       lead_minus_accompaniment_db_p10=round(float(np.percentile(ratio, 10)), 1),
                       masked_share_pct=round(float(masked.sum() / bl[:, sel].sum() * 100), 1))
        rows.append(row)
    return rows


def early_decay_time(responses):
    """The early decay time (s) of impulse responses heard together, `responses` being (frames x channels, energy
    weight) pairs: six times the time their summed backward-integrated energy decay takes to fall 10 dB (ISO
    3382's definition).  Each response's decay curve is weighted by what the parts send into its space as the
    project writes it (mixbus.written_energies); the responses themselves are known, so their curves are combined."""
    total, longest = None, max((len(x) for x, _ in responses), default=0)
    for x, weight in responses:
        e = (np.asarray(x, dtype=np.float64) ** 2).sum(axis=1)
        curve = np.cumsum(e[::-1])[::-1]
        if curve[0] <= 0 or weight <= 0:
            continue
        curve = np.pad(curve / curve[0] * weight, (0, longest - len(curve)))
        total = curve if total is None else total + curve
    if total is None:
        return None
    below = np.flatnonzero(total <= total[0] * .1)
    return round(6 * float(below[0]) / RATE, 3) if len(below) else None


def mix_measures(render_dir, report, p=None):
    """What a bus-chain render says of its reverb: {'reverb': ...}, None where the render lacks what it needs
    (another chain; no part sends to a space; no project).

    The reverb is described from the project `p` (the render's own project.json without it) and from the spaces'
    impulse responses in returns/, never from the returns' audio: the early decay time of the responses heard
    together and the clarity (measure.clarity_c80), each part counting as the project writes it
    (mixbus.written_energies).  Only buses and spaces the mix knows are read, whatever names the report holds.
    No audio is read."""
    from .mixbus import clarity_rooms, written_energies
    from .mixbus import SPACES
    from .model import BUSES
    returns = render_dir / 'returns'
    mix = report.get('buses') or {}
    spaces = [n[:-len('_return.wav')] for n in mix.get('returns') or [] if isinstance(n, str) and n.endswith('_return.wav')]
    spaces = [s for s in spaces if s in SPACES]
    buses = sorted({b for b in (mix.get('assignment') or {}).values() if b in BUSES})
    if report.get('chain') != 'bus' or not buses or any(not (returns / f'bus_{b}.wav').is_file() for b in buses):
        return {'reverb': None}

    def read(path):
        return np.asarray(audio.read_wav(path)[0], dtype=np.float64)
    out = {'reverb': None}
    if p is None and (render_dir / 'project.json').is_file():
        try:
            p = load_project(render_dir / 'project.json')
        except (OSError, ValueError):
            p = None
    if p is not None and spaces and all((returns / f'{s}_ir.wav').is_file() for s in spaces):
        from .perform import played_clock
        clock = played_clock(render_dir, p)
        responses = {s: read(returns / f'{s}_ir.wav') for s in spaces}
        sent = written_energies(p, clock)[1]
        dry, rooms = clarity_rooms(p, clock, responses)
        # The returns stand where the mix's rules of version 2 set them; their responses are as written.
        c80 = clarity_c80(dry, rooms, float(((mix.get('rules') or {}).get('reverb') or {}).get('gain_db') or 0.0)) if rooms else None
        out['reverb'] = {'early_decay_time_s': early_decay_time([(responses[s], sent.get(s, 0.0)) for s in spaces]),
                         'clarity_c80_db': None if c80 is None else round(c80, 1), 'hall_c80_db': list(HALL_C80_DB), 'spaces': spaces}
    return out


def doublings(p, lo, hi, share=.6, leads=(), clock=None):
    """The melody parts sounding in beats [lo, hi) and the parts that double them: at least `share` of a part's onsets
    there fall on a melody onset of the same pitch class.  `leads`: the parts the plan says lead here, in place of the
    parts of role melody where one plays there (a verse tune on two horns read 8.6 dB under a trumpet that only answers it).
    One of them that holds a note across [lo, hi) sounds there, though it starts nothing, by the note as played where
    `clock` is given (a gate carries it past what is written, or ends it before); doubling is still read by onsets."""
    leads = {leads} if isinstance(leads, str) else set(leads or ())
    plays = lambda t: any(lo <= n['on'] < hi for n in t['notes'])
    if clock is None:
        sounds = lambda t: any(n['on'] < hi and n['on'] + n['duration'] > lo for n in t['notes'])
    else:
        start, stop = clock.seconds(lo), clock.seconds(hi)
        sounds = lambda t: any(n['start_seconds'] < stop and n['end_seconds'] > start for n in sounded(t, clock))
    melody = [t for t in p['tracks'] if t['id'] in leads and sounds(t)] or [t for t in p['tracks'] if t.get('role') == 'melody' and plays(t)]
    keys = {(round(n['on'], 3), n['pitch'] % 12) for t in melody for n in t['notes'] if lo <= n['on'] < hi}
    group = {t['id'] for t in melody}
    for t in p['tracks']:
        if t['id'] in group or t.get('drums'):
            continue
        notes = [n for n in t['notes'] if lo <= n['on'] < hi]
        if len(notes) >= 4 and sum((round(n['on'], 3), n['pitch'] % 12) in keys for n in notes) >= share * len(notes):
            group.add(t['id'])
    return sorted(group)


def _covered(regions, a, b):
    """Whether lead regions (from, to, part), in time order, cover beats [a, b) without a gap."""
    at = a
    for x, y, _ in regions:
        if y <= at + 1e-9:
            continue
        if x > at + 1e-9:
            return False
        at = y
        if at >= b - 1e-9:
            return True
    return at >= b - 1e-9


def leads_over(p, lo, hi):
    """The parts the plan names as lead over beats [lo, hi) (plan.lead_regions: a section's part over the section, or
    the parts that carry the lead in turn over their spans, 0.12 B3.8), with the parts of role melody where some of
    [lo, hi) inside a section has none named: a span is read by its sections, across a change of lead too (a span of one
    section's bar, read by the span's own name, chose the flute and advised cutting the guitar the plan leads with)."""
    from .plan import lead_regions
    clock = Clock(p)
    regions = lead_regions(p, clock)
    over = [(max(lo, a), min(hi, b)) for a, b in ((clock.bar_beat(s['start_bar']), clock.bar_beat(s['start_bar'] + s['bars']))
                                                    for s in p['sections']) if a < hi - 1e-9 and b > lo + 1e-9]
    named = {part for a, b, part in regions if a < hi - 1e-9 and b > lo + 1e-9}
    melody = {t['id'] for t in p['tracks'] if t.get('role') == 'melody'}
    return named | (melody if not over or any(not _covered(regions, a, b) for a, b in over) else set())


MARGIN_DB = {'bass': 3, 'countermelody': 3}


def balance(p, levels, group):
    """Non-melody parts within MARGIN_DB (6 dB by default) of the loudest melody-group stem, loudest first."""
    roles = {t['id']: t.get('role') for t in p['tracks']}
    drums = {t['id'] for t in p['tracks'] if t.get('drums')}
    lead = max((levels[t] for t in group if t in levels and levels[t] > -90), default=None)
    out = []
    if lead is None:
        return out
    for tid, x in sorted(levels.items(), key=lambda kv: -kv[1]):
        if tid in group or tid in drums or x <= -90:
            continue
        want = lead - MARGIN_DB.get(roles.get(tid), 6)
        if x > want:
            out.append({'track': tid, 'role': roles.get(tid), 'level_minus_melody_db': round(x - lead, 1),
                        'suggested_cut_db': round(x - want, 1)})
    return out


def region_names(sections, bar_spans):
    """Refuse two regions of one name: a span given twice, or one named as a section is (a section may be called
    span:focus).  They shared their figures and their sum, and a section's came out wrong, with a cut suggested on them
    (found by GPT Pro's seventh review of 0.4.0).  A round asks before its render, analyze before it reads a stem."""
    seen = set()
    for name in [*sections, *(f'span:{n}' for n, _, _ in bar_spans)]:
        if name in seen:
            raise ValueError(f'{name} names two regions (a section and a --span, or one --span label given twice); '
                             'give each --span a label of its own')
        seen.add(name)


def analyze(render_dir, bar_spans=(), reference=None):
    """`bar_spans`: (name, first bar, last bar), 1-based and inclusive, measured like the sections.  `reference`:
    (name, measures) from load_reference."""
    render_dir = Path(render_dir)
    # 0.8 step 2.1: a folder that is no render is named as such, as compare names it (it stopped on a missing file)
    if not render_dir.is_dir():  # (a round folder is taken to its render/ by the command, studio.render_folder)
        raise ValueError(f'{render_dir} is not a folder: analyze takes a render folder, the --output of studio.py render')
    for name in ('project.json', 'master.wav'):
        if not (render_dir / name).is_file():
            raise ValueError(f'{render_dir} is not a finished render ({name} is missing): analyze takes the --output of studio.py render')
    # The project as the render wrote it, read as any project is (size bounded, validated): a render folder from
    # elsewhere cannot name stems outside it or ask for an unbounded length, nor reach one through a link.
    no_links_in(render_dir)
    p = load_project(render_dir / 'project.json')
    from .perform import played_clock
    clock = played_clock(render_dir, p)   # the render's own clock, a version-2 render's as it played (C1)
    spans = section_spans(p, clock)
    for name, first, last in bar_spans:
        if last > p['clock']['bars']:
            raise ValueError(f'--span {name}:{first}-{last}: the piece has {p["clock"]["bars"]} bars')
    extra = [(f'span:{name}', round(clock.seconds(clock.bar_beat(first - 1)) * RATE), round(clock.seconds(clock.bar_beat(last)) * RATE))
             for name, first, last in bar_spans]
    regions = spans + extra
    region_names([s['id'] for s in p['sections']], bar_spans)
    beats = {sid: (clock.bar_beat(s['start_bar']), clock.bar_beat(s['start_bar'] + s['bars'])) for sid, s in zip([x[0] for x in spans], p['sections'])}
    beats.update({f'span:{name}': (clock.bar_beat(first - 1), clock.bar_beat(last)) for name, first, last in bar_spans})
    groups = {sid: doublings(p, *beats[sid], leads=leads_over(p, *beats[sid]), clock=clock) for sid, _, _ in regions}
    sums = {sid: [np.zeros((b - a, 2)), np.zeros((b - a, 2))] for sid, a, b in regions}
    # 0.12 (B3.8): the parts the plan says carry the lead in turn, each span read as its carrier's stem against the sum
    # of every other stem there; the sections and --span regions keep their own rows as before.
    from .plan import spans_of
    lead_spans = [x for rows_ in spans_of(p, clock).values() for x in rows_]
    parts = {t['id'] for t in p['tracks']}
    cuts = {x['id']: (round(clock.seconds(x['beats'][0]) * RATE), round(clock.seconds(x['beats'][1]) * RATE))
            for x in lead_spans if x['beats'] and x['part'] in parts}
    carried = {k: [np.zeros((b - a, 2)), np.zeros((b - a, 2))] for k, (a, b) in cuts.items()}   # the carrier, the rest
    carrier = {x['id']: x['part'] for x in lead_spans}
    master, _ = audio.read_wav(render_dir / 'master.wav')
    measured_regions = master_sections(master, regions)
    named_spans = {sid for sid, _, _ in extra}
    rows, span_rows = [x for x in measured_regions if x['section'] not in named_spans], [x for x in measured_regions if x['section'] in named_spans]
    report_file = render_dir / 'report.json'
    report = files.read_json(report_file) if report_file.is_file() else {}
    buses = (report.get('buses') or {}).get('assignment') if report.get('chain') == 'bus' else None
    if buses is not None:
        # The report is the render folder's own word, and a folder from elsewhere may say anything: each bus named
        # becomes a file's name below (returns/bus_<name>.wav), and a name holding a path was read from wherever it
        # led (GPT's security audit of 0.5, L01).  A render assigns each of its parts to one of the mix's buses.
        from .model import BUSES
        parts = {t['id'] for t in p['tracks']}
        if not isinstance(buses, dict) or any(k not in parts or not isinstance(b, str) or b not in BUSES for k, b in buses.items()):
            raise ValueError(f'{report_file}: its buses assign a part the project does not have, or to a bus that is none of '
                             f'{", ".join(BUSES)}; this is not a report the render wrote')
    stems, lead, accompaniment, tops = {}, None, None, {}
    # With nothing on the lead bus (a melody routed to the ensemble bus) the melody stems stand in, as on the room chain:
    # the bus measure then had no lead at all, and said "no lead" for four runs of 0.9.1.
    lead_bus = buses is not None and any(b == 'lead' for b in buses.values())
    for b in sorted(set((buses or {}).values())):   # a render's own bus files, also where the stems are read instead
        if not (render_dir / 'returns' / f'bus_{b}.wav').is_file():
            raise ValueError(f'{render_dir}: the report assigns parts to the bus {b}, and returns/bus_{b}.wav is missing')
    for t in p['tracks']:
        y, _ = audio.read_wav(render_dir / 'stems' / f'{t["id"]}.wav')
        tops[t['id']] = top_power(y)
        ky = k_filter(y)
        stems[t['id']] = {sid: round(level(ky[a:b]), 2) for sid, a, b in regions}
        del ky
        for sid, a, b in regions:
            seg = np.asarray(y[a:b], dtype=np.float64)
            sums[sid][0 if t['id'] in groups[sid] else 1][:len(seg)] += seg
        for k, (a, b) in cuts.items():
            seg = np.asarray(y[a:b], dtype=np.float64)
            carried[k][0 if t['id'] == carrier[k] else 1][:len(seg)] += seg
        if not lead_bus:
            y = np.asarray(y, dtype=np.float64)
            if t.get('role') == 'melody':
                lead = y if lead is None else lead + y
            else:
                accompaniment = y if accompaniment is None else accompaniment + y
    if lead_bus:
        lead_tracks = [tid for tid, b in buses.items() if b == 'lead']
        for b in sorted(set(buses.values())):
            y = np.asarray(audio.read_wav(render_dir / 'returns' / f'bus_{b}.wav')[0], dtype=np.float64)
            if b == 'lead':
                lead = y
            else:
                accompaniment = y if accompaniment is None else accompaniment + y
    else:
        lead_tracks = [t['id'] for t in p['tracks'] if t.get('role') == 'melody']
    carried_rows = []
    for x in lead_spans:
        row = {'id': x['id'], 'section': x['section'], 'from': x['from'], 'to': x['to'], 'carrier': x['part']}
        if x['id'] not in carried:
            row['unread'] = x['problem'] or f'{x["part"]} is not a part of the project'
        else:
            g, r = carried[x['id']]
            if not np.any(g):
                row['unread'] = f'{x["part"]} is silent there on its stem'
            elif not np.any(r):
                row['unread'] = 'nothing but its carrier sounds there'
            else:
                row.update({k: v for k, v in lead_presence(g, r, [(x['id'], 0, len(g))])[0].items() if k != 'section'})
        carried_rows.append(row)
    del carried
    melody = []
    for sid, a, b in regions:
        g, r = sums[sid]
        row = {'region': sid, 'melody_group': groups[sid]}
        if groups[sid] and np.any(g) and np.any(r):
            row['melody_group_minus_rest_db'] = round(level(k_filter(g)) - level(k_filter(r)), 1)
        row['balance'] = balance(p, {tid: v[sid] for tid, v in stems.items()}, groups[sid])
        melody.append(row)
    warnings = []
    here = long_term(master, report.get('master', {}))
    slope = here['tonal_balance']['slope_db_per_octave_100hz_4khz']
    if not -8 <= slope <= -1.5:
        warnings.append(f'the master falls {-slope:g} dB per octave over 100 Hz-4 kHz, far {"darker" if slope < -8 else "brighter"} '
                        'than commercial recordings, which average about 4.5-5 (Pestana et al. 2013; Elowsson and Friberg '
                        '2017): check the bass and pads against the cymbals and leads, and compare with a reference of the '
                        'genre (--reference).')
    genre = published_genre(p)
    if genre is not None and here['tonal_balance']['slope_log_log_100hz_10khz'] is not None:
        mine = here['tonal_balance']['slope_log_log_100hz_10khz']
        genre = {**genre, 'master_slope': mine, 'difference': round(mine - genre['slope'], 3)}
        if genre['difference'] < -STEEPER_THAN_GENRE:
            lent = f' (borrowed: {genre["borrowed"]})' if genre.get('borrowed') else ''
            warnings.append(f'the master slopes {mine:g} over 100 Hz-10 kHz on Pestana et al. (2013)\'s log-log measure, '
                            f'{-genre["difference"]:g} steeper than the {genre["slope"]:g} of the US and UK number ones they '
                            f'tag {genre["genre"]}{lent}: less top. Their songs carry vocals and drums; a piece with fewer '
                            'cymbals sits steeper (more percussion, more top: Elowsson and Friberg 2017), and so does one '
                            'whose parts are low-passed or played on dark patches or soft dynamics. If the style should '
                            'sound bright, look there first (performance-and-mix.md, Brightness and air). The '
                            f'{STEEPER_THAN_GENRE:g} is this skill\'s choice: a prompt to look, not a target.')
    comparison = None
    if reference is not None:
        comparison, differ = compare(here, reference[1], reference[0])
        warnings += differ
    squeezed = {k: v for k, v in ((report.get('mastering') or {}).get('limiting_db') or {}).items() if v > 3}
    if squeezed:
        worst = max(squeezed, key=squeezed.get)
        warnings.append(f'the delivery limiter took {squeezed[worst]:g} dB of level from {worst} '
                        f'({", ".join(f"{k} {v:g}" for k, v in squeezed.items())}): Sound On Sound\'s guidance is 3-6 dB of '
                        'gain reduction on loud peaks and rarely more than 6 (White 2003), and heavier limiting can flatten '
                        'transients; have it heard, lower target_lufs, or lower that section\'s peaks '
                        '(mix.saturate on its loudest parts, ducking, less level on what it adds).')
    mixed = mix_measures(render_dir, report, p)
    if mixed['reverb'] is not None:
        r = mixed['reverb']
        if p['mix'].get('c80_db') is not None:
            # The piece names how near it is heard: the range measured on mixes of songs is not its measure, and a
            # hall's amount of reverb is not too much of it.
            r['c80_asked_db'] = p['mix']['c80_db']
    receipts_file = render_dir / 'stem_receipts.json'
    for r in files.read_json(receipts_file) if receipts_file.is_file() else []:
        played = r.get('surge') or {}
        if played.get('rendered_with') == 'built-in synth':
            warnings.append(f'{r["track"]}: Surge XT preset {played.get("preset")} played on the built-in synth\'s '
                            f'{played.get("fallback")} instead ({played.get("reason")}).')
        share = (r.get('expressive') or {}).get('correction_out_of_range_pct')
        if share is not None and share > 2:
            warnings.append(f'{r["track"]}: for {share:g}% of its playing the dynamics sat between two recorded takes that '
                            'disagree in phase (the correction ran past 1.25 or under 0.8); play it in dynamics_mode "take" (the default), or keep a solo near one recorded dynamic.')
    measured = {'render': render_dir.name, 'sections': rows, **({'spans': span_rows} if extra else {}), 'tonal_balance': here['tonal_balance'],
                'side_minus_mid_db': here['side_minus_mid_db'], 'published_genre': genre, 'reference_comparison': comparison, 'stem_levels_lufs_ungated': stems,
                'top_end': top_end(p, tops),
                'lead_tracks': lead_tracks, 'lead_source': 'buses' if lead_bus else 'stems',
                'lead_presence': lead_presence(lead, accompaniment, regions) if lead is not None and accompaniment is not None else [],
                **({'lead_spans': carried_rows} if carried_rows else {}),
                'melody_groups': melody, 'reverb': mixed['reverb'],
                'warnings': warnings,
                'master': here['loudness'],
                'note': 'Measurements only; they do not establish how the music sounds.'}
    release()
    return measured
