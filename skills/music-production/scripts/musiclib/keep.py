"""Velocities kept across a revision (0.12, design B3.7).

Under version 2, `expression.apply` records beside each note's shaped values what it was shaped from
(`performance.notes[id].in`): a digest of the note itself (its id, pitch, onset and length, and its written velocity,
timing and gate before shaping) and one of its phrase (the notes sharing its `phrase` value with that label, or, without
one, the run between rests of a beat or more, cut where a section begins).  Given the previous song (`apply(..., keep=previous)`), a note whose two digests equal
the previous ones keeps its previous velocity, timing and gate exactly; every other note is shaped as without `keep`, so
an edit to a note's written velocity, timing or gate reshapes it and its phrase instead of being undone.

Then every pair of neighbours on one key, or on one string of a part played by string, that holds a kept note is checked
as played: their order kept and at least MIN_MS apart, or their written gap where that was smaller.  A pair that fails is
released (both notes take the values shaped now), and a pair that still fails takes its written timing, which the written
score validates by itself.  Each release is named in the report.  The guarantee is that and no more: a note inside an
edited phrase may move, as its arch is drawn again.  Without `keep` nothing here runs but the digests."""
import hashlib
import json
from pathlib import Path

MIN_MS = 15.0
SHAPED = ('velocity', 'timing_ms', 'gate')
DEFAULTS = {'timing_ms': 0, 'gate': 1}


def _digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':')).encode()).hexdigest()[:16]


def previous_song(keep):
    """The previous song as a project: `keep` itself, or the JSON file it names (none yet, on a script's first run:
    nothing is kept)."""
    if keep is None or isinstance(keep, dict):
        return keep
    path = Path(keep)
    return json.loads(path.read_text(encoding='utf-8-sig')) if path.is_file() else None


def written_of(track):
    """{note id: its velocity, timing and gate as written}, read before shaping."""
    perf = track['performance']['notes']
    return {n['id']: {k: perf[n['id']].get(k, DEFAULTS.get(k)) for k in SHAPED} for n in track['notes']}


def phrases(track, starts=()):
    """The part's phrases as lists of notes: those sharing a `phrase` value, and, of the notes without one, each run
    between rests of a beat or more, cut where a section begins (`starts`: the sections' first beats).  A part that never
    rests a beat (a piano's right hand) was one run from end to end, and an edit anywhere reshaped all of it (a checkpoint
    piece of 0.12)."""
    import bisect
    groups, run, end = {}, [], None
    section = lambda beat: bisect.bisect_right(starts, beat + 1e-9)
    for n in track['notes']:
        if n.get('phrase'):
            groups.setdefault(('phrase', n['phrase']), []).append(n)
    for n in sorted((n for n in track['notes'] if not n.get('phrase')), key=lambda n: (n['on'], n['pitch'])):
        if run and (n['on'] - end >= 1 - 1e-9 or section(n['on']) != section(run[0]['on'])):
            groups[('run', len(groups))] = run
            run = []
        run.append(n)
        end = n['on'] + n['duration'] if len(run) == 1 else max(end, n['on'] + n['duration'])
    if run:
        groups[('run', len(groups))] = run
    return list(groups.values())


def digests(track, written, starts=()):
    """{note id: {'note': the note's own digest, 'phrase': its phrase's}} (`starts`: the sections' first beats)."""
    own = {n['id']: _digest([n['id'], n['pitch'], n['on'], n['duration'], written[n['id']]]) for n in track['notes']}
    out = {}
    for group in phrases(track, starts):
        # the phrase's own label too (a run between rests has none): renaming a phrase reshapes it (b012b)
        whole = _digest([group[0].get('phrase'), sorted(own[n['id']] for n in group)])
        for n in group:
            out[n['id']] = {'note': own[n['id']], 'phrase': whole}
    return out


def _starts(track, clock):
    """{note id: (written seconds, played seconds)} as the renderer places them (swing, the note's timing, the part's
    offset, nothing before the piece's start: played.onset_seconds)."""
    from .played import onset_seconds, swung
    sw = track['performance'].get('swing')
    return {n['id']: (clock.seconds(swung(n['on'], sw, clock.beats_per_bar)), onset_seconds(track, n, clock))
            for n in track['notes']}


def _failing(track, clock, kept):
    """The neighbour pairs on one key or one string, one of them kept, whose order flips as played or that come nearer
    than MIN_MS, or than their written gap where that was smaller."""
    starts, out = _starts(track, clock), []
    keys = {}
    for n in track['notes']:
        keys.setdefault(('key', n['pitch']), []).append(n)
        if track.get('strings') and isinstance(n.get('string'), int):
            keys.setdefault(('string', n['string']), []).append(n)
    for group in keys.values():
        group.sort(key=lambda n: (n['on'], n['id']))
        for a, b in zip(group, group[1:]):
            if a['id'] not in kept and b['id'] not in kept:
                continue
            written = starts[b['id']][0] - starts[a['id']][0]
            played = starts[b['id']][1] - starts[a['id']][1]
            if written > 0 and played < min(MIN_MS / 1000, written) - 1e-9:
                out.append((a['id'], b['id'], round(played * 1000, 2)))
    return out


def carry(project, track, written, previous=None, record=True):
    """Keep what the previous song shaped where nothing a note was shaped from has changed; check the neighbours; write
    the digests (with `record`).  Returns {'kept', 'released'} for the report, or {} without a previous song."""
    from .played import Clock
    perf = track['performance']['notes']
    clock = Clock(project)
    ins = digests(track, written, [clock.bar_beat(s['start_bar']) for s in project['sections']])
    report = {}
    if previous is not None:
        fresh = {i: {k: perf[i].get(k, DEFAULTS.get(k)) for k in SHAPED} for i in ins}
        before = (previous.get('performance') or {}).get('notes') or {}
        kept = {i for i, d in ins.items() if isinstance(before.get(i), dict) and before[i].get('in') == d
                and 'velocity' in before[i]}
        for i in kept:
            perf[i].update({k: before[i].get(k, DEFAULTS.get(k)) for k in SHAPED})
        released, touched = [], set()
        for i, j, ms in _failing(track, clock, kept):          # released: both shaped as now
            for x in (i, j):
                perf[x].update(fresh[x])
                kept.discard(x)
            touched |= {i, j}
            released.append({'notes': [i, j], 'played_ms_apart': ms, 'now': 'shaped again'})
        for _ in range(3):                                      # still too near: their written timing
            still = _failing(track, clock, touched)
            for i, j, ms in still:
                for x in (i, j):
                    perf[x]['timing_ms'] = written[x]['timing_ms']
                    kept.discard(x)
                touched |= {i, j}
                released.append({'notes': [i, j], 'played_ms_apart': ms, 'now': 'written timing'})
            if not still:
                break
        report = {'kept': len(kept), 'released': released}
    if record:
        for i, d in ins.items():
            perf[i]['in'] = d
    return report
