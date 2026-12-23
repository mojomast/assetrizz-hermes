"""Version 2's performance by default (0.12; research/design-0.12-detail.md, part C): the effective copy of a piece that the
render plays, made from the whole authored piece and its trusted preset metadata, with the record of what was applied or
skipped to each part and why.  The authored project is never changed: the copy is made, validated and played, while the
authored one keeps the project's identity, the snapshot, the score comparison and the written MIDI.  A version-1 project,
and a passage already prepared from its whole piece, play as they are.

The defaults themselves (the conductor's tempo line, swells, the piano, strums, drums) are added here one by one; each
records what it applied and what it skipped, so that the receipts say it on a cache hit as on a miss."""
import bisect
import copy
import hashlib
import re
from collections import defaultdict

# The names `performance.off` may hold: the defaults a project can turn off as a whole (schema.md).
OFF_NAMES = ('tempo', 'swells', 'piano', 'strum', 'drums')
# The defaults a part can turn off with `performance.defaults` (the conductor's tempo is one for the whole piece).
PART_DEFAULTS = ('swells', 'piano', 'strum', 'drums')


def version(project):
    """The performance version a project asks for: 2 where `performance.version` says so, else 1 (0.11's)."""
    perf = project.get('performance') or {}
    return perf.get('version', 1)


def prepared(project):
    """Whether a project is a passage already cut from its whole piece's effective copy (C0.1): played as it is."""
    # only the shape a passage is written with: a `prepared: true` typed by hand has no effect, as validation says
    # (Astra's review b012a)
    return isinstance((project.get('performance') or {}).get('prepared'), dict)


def depth(project):
    """C6: how far the defaults go, in [0.7, 1.0], the same on every render: drawn from the association's seed, or, without
    one, from a SHA-256 of the title."""
    seed = (project.get('association') or {}).get('seed')
    basis = f'seed:{seed}' if isinstance(seed, int) and not isinstance(seed, bool) else 'title:' + str(project.get('title', ''))
    x = int.from_bytes(hashlib.sha256(basis.encode('utf-8')).digest()[:8], 'big') / 2 ** 64
    return round(0.7 + 0.3 * x, 4)


def switched_off(project, track, name):
    """Whether a default is off for a part: off for the piece (`performance.off`), or for the part (`performance.defaults`
    false, or that default false in it)."""
    if name in (project.get('performance') or {}).get('off', []):
        return True
    own = (track.get('performance') or {}).get('defaults')
    return own is False or (isinstance(own, dict) and own.get(name) is False)


def effective(project, fonts=None, cfg=None):
    """(the copy to play, the record) for a version-2 project that is not a prepared passage; (the project itself, None)
    otherwise.  The record: {'version': 2, 'depth', 'off', 'applied': {part: [default, ...]}, 'skipped': {part: {default:
    reason}}}.  `fonts` gives each SoundFont part's resolved bank (audio.soundfont_for), the trusted preset metadata the
    defaults that depend on a sound read; `cfg` the configuration."""
    if version(project) != 2 or prepared(project):
        return project, None
    played, record = _build(project, fonts, True)
    try:
        _keep_valid(project, played, record)
    except ValueError as e:
        # The conductor's line, which no part owns, can leave the copy invalid where no part's default did: two notes of
        # a key two ticks apart played on one tick, a piece of 30 minutes made longer (Astra's review b012c 2).  The copy
        # is made again without it, the reason recorded; an error that stays without it is the error.
        if '(piece)' not in record['applied']:
            raise
        played, record = _build(project, fonts, False)
        record['skipped'].setdefault('(piece)', {})['tempo'] = f'withdrawn: with it the copy did not validate ({e})'
        _keep_valid(project, played, record)
    return played, record


def _build(project, fonts, tempo):
    """The effective copy and its record before they are checked; `tempo` False leaves the conductor's line out."""
    played = copy.deepcopy(project)
    # the switches in one order, so that the same switches give one key whatever order they were written in
    record = {'version': 2, 'depth': depth(project), 'off': sorted((project.get('performance') or {}).get('off', [])),
              'applied': {}, 'skipped': {}}
    from . import conductor
    from .played import Clock
    if tempo:
        conductor.draw(played, record, record['depth'])   # C1: the tempo line first, so the strums are bounded on its grid
    clock = Clock(played)
    from . import drumfeel, piano, swells
    for i, t in enumerate(played['tracks']):
        try:
            _strum_part(played, t, fonts, clock, record)
            swells.apply(played, t, fonts, clock, record, _note, switched_off)   # C2
            piano.apply(played, t, preset_name(t, fonts), clock, record, _note, switched_off)   # C3
            drumfeel.apply(played, t, (fonts or {}).get(t['id']), clock, record, _note, switched_off)   # C5
        except ValueError as e:
            # a default that cannot be drawn for a part (its notes refused as played on this clock) leaves the part as
            # written, said; the copy is then checked as a whole, and the conductor's line withdrawn if that is the cause
            # (Astra's review b012e 1: a swell met a grace note's collision before any fallback and the render stopped)
            played['tracks'][i] = copy.deepcopy(project['tracks'][i])
            record['applied'].pop(t['id'], None)
            record['skipped'].setdefault(t['id'], {})['defaults'] = f'left as written: a default could not be drawn ({e})'
    return played, record


def part_defaults(played, t, fonts, record):
    """The defaults one part takes (C2-C5: strum, swells, piano, drums), applied to `t` in `played` on its clock as it
    stands (a prepared passage's, the conductor's line already in it), each written in `record`: a sound auditioned on a
    saved passage takes what the whole piece would give it (Astra's review b012c 8)."""
    from .played import TPQ, Clock
    from . import drumfeel, piano, swells
    clock = Clock(played)
    prep = (played.get('performance') or {}).get('prepared')
    _strum_part(played, t, fonts, clock, record, int(prep.get('start_tick', 0)) / TPQ if isinstance(prep, dict) else 0.0)
    swells.apply(played, t, fonts, clock, record, _note, switched_off)
    piano.apply(played, t, preset_name(t, fonts), clock, record, _note, switched_off)
    drumfeel.apply(played, t, (fonts or {}).get(t['id']), clock, record, _note, switched_off)


def passage_record(project):
    """The record a passage prepared from a version-2 piece plays by (its effective.json and its report's `performance`):
    the whole piece's, kept in performance.prepared when the passage was cut, with the passage's place; None for anything
    else, and for a passage cut by an earlier build of 0.12, which kept none (Astra's review b012c 11)."""
    prep = (project.get('performance') or {}).get('prepared')
    if not isinstance(prep, dict) or not isinstance(prep.get('record'), dict):
        return None
    return {**prep['record'], 'passage': {'first_bar': prep['first_bar'], 'bars': prep['bars'],
                                          'note': 'cut from the whole piece as it plays: no default is applied again'}}


def _keep_valid(project, played, record):
    """C0.1: a default that leaves its part invalid is dropped for that part: the part goes back to its authored self,
    with the reason, and the copy is checked again (the conductor's line, which no part owns, stays)."""
    from .model import validate
    for _ in range(len(played['tracks']) + 1):
        try:
            validate(played, effective=True)
            return
        except ValueError as e:
            said = str(e)
            # the part a message names: validation begins with the part's id ("pad: ...", "pad dynamics value: ...",
            # "pad/n3 ...") or names it after a word ("pitch pad/n3")
            at = next((i for i, t in enumerate(played['tracks']) if re.match(re.escape(t['id']) + r'[ :/]', said)
                       or re.search(r'\s' + re.escape(t['id']) + r'[:/]', said)), None)
            if at is None or played['tracks'][at] == project['tracks'][at]:
                raise
            tid = played['tracks'][at]['id']
            played['tracks'][at] = copy.deepcopy(project['tracks'][at])
            record['applied'].pop(tid, None)
            record['skipped'].setdefault(tid, {})['defaults'] = f'left as written: with them the part did not validate ({said})'


def _note(record, kind, track_id, name, reason=None):
    """Write that a default was applied to a part, or skipped and why."""
    if kind == 'applied':
        record['applied'].setdefault(track_id, []).append(name)
    else:
        record['skipped'].setdefault(track_id, {})[name] = reason


def seed(project):
    """The piece's seed for the defaults' draws: the association's, or a number from the title (as `depth`)."""
    s = (project.get('association') or {}).get('seed')
    if isinstance(s, int) and not isinstance(s, bool):
        return s
    return int.from_bytes(hashlib.sha256(('title:' + str(project.get('title', ''))).encode('utf-8')).digest()[:6], 'big')


def preset_name(track, fonts):
    """The name of the preset a SoundFont part plays (its bank's own preset list, layered.preset_names), or None."""
    font = (fonts or {}).get(track['id'])
    if not font or track.get('engine') != 'soundfont':
        return None
    patch = track['patch'] if isinstance(track.get('patch'), dict) and track['patch'] else track
    from .layered import preset_names
    return preset_names(font['path']).get((patch.get('bank', 0), patch.get('program', 0)))


GUITAR = re.compile(r'guitar', re.I)
NOT_A_STRUMMED_GUITAR = re.compile(r'harmonic|bass', re.I)
# C4: milliseconds per string, our choice inside the 4-8 ms of a fast strum and the about 15 ms of a slow one that the
# guides give (research/design-0.12-detail.md, C4): 6 for a rhythm part at 100 BPM or more, 12 otherwise.
STRUM_MS_FAST, STRUM_MS_SLOW = 6.0, 12.0
STRUM_CLEAR_S = .015      # a strummed note stays this far before the next attack on its string or key
TIMING_LIMIT_MS = 99.0    # under validation's 100 ms for a note's timing


def _strum_part(played, t, fonts, clock, record, beat_offset=0.0):
    """C4: under version 2 a guitar preset's chords of three notes or more are strummed (expression.strum_offsets: down on
    the beat, up on the off-beat, by string where the notes have theirs, else by pitch), the delays added to the notes'
    own offsets and scaled by the depth.  Each chord is bounded on the played grid: no strummed note comes within 15 ms of
    the next attack on its string or key, nor past validation's timing limit; the spread is halved until it fits, and a
    chord where none fits is played as written."""
    if t.get('engine') != 'soundfont' or t.get('drums') or not t.get('notes'):
        return
    name = preset_name(t, fonts)
    if not name or not GUITAR.search(name) or NOT_A_STRUMMED_GUITAR.search(name):
        return
    if switched_off(played, t, 'strum'):
        return _note(record, 'skipped', t['id'], 'strum', 'switched off')
    if t.get('reverse'):
        return _note(record, 'skipped', t['id'], 'strum', 'reversed: its notes play on their written spans')
    if 'strum' in ((t.get('performance') or {}).get('shaped') or []):
        return _note(record, 'skipped', t['id'], 'strum', 'expression strummed it already')
    from .expression import rng_for, strum_offsets
    perf = t['performance']['notes']
    groups = defaultdict(list)
    for n in t['notes']:
        groups[round(n['on'], 6)].append(n)
    chords = [g for _, g in sorted(groups.items()) if len(g) >= 3]
    if not chords:
        return
    from .played import onset_seconds
    by_string = t.get('strings') and all('string' in n for n in t['notes'])
    # the key a note sounds on: two pitches a key_map sends to one key are one lane (Astra's review b012c: two written E2s
    # aliased onto one sample key swapped their order under the strum)
    from .model import key_map_pitches
    keys = key_map_pitches(t['id'], t['key_map']) if t.get('key_map') else {}
    lane = (lambda n: ('string', n['string'])) if by_string else (lambda n: ('key', keys.get(n['pitch'], n['pitch'])))
    onset = lambda n, extra=0.0: onset_seconds(t, n, clock, perf[n['id']].get('timing_ms', 0) + extra)   # as played (swing too)
    lanes = defaultdict(list)
    for n in t['notes']:
        lanes[lane(n)].append(onset(n))
    for v in lanes.values():
        v.sort()
    written = sorted((float(b), float(v)) for b, v in played['clock']['tempo'])
    beats = [b for b, _ in written]
    bpm_at = lambda beat: written[max(0, bisect.bisect_right(beats, beat + 1e-9) - 1)][1]
    from .conductor import feel_factor
    feel = feel_factor(played)
    piece_seed, struck, narrowed, kept, gridded = seed(played), 0, 0, 0, 0
    for g in chords:
        on = g[0]['on']
        if feel(on) == 0:                  # C6: a section on the grid keeps its chords as written
            gridded += 1
            continue
        ms = (STRUM_MS_FAST if t.get('role') == 'rhythm' and bpm_at(on) >= 100 else STRUM_MS_SLOW) * record['depth'] * feel(on)
        # down on the beat and up off it, and the draw, by the chord's place in the piece: `beat_offset` is where a saved
        # passage starts there (b012e 5: in 7/8 a saved bar strummed its chord the other way)
        at = on + beat_offset
        offsets, _ = strum_offsets(at, g, {'strum': ms, 'strum_grid': .5}, rng_for(piece_seed, f"{t['id']}:{float(at)}:render-strum"))
        scale, fits = 1.0, False
        for _ in range(10):
            fits = True
            for n in g:
                delay = offsets[n['id']][0] * scale
                nxt = next((x for x in lanes[lane(n)] if x > onset(n) + 1e-9), None)
                if ((nxt is not None and onset(n, delay) > nxt - STRUM_CLEAR_S)
                        or abs(perf[n['id']].get('timing_ms', 0) + delay) > TIMING_LIMIT_MS):
                    fits = False
                    break
            if fits:
                break
            scale /= 2
        if not fits:
            kept += 1
            continue
        narrowed += scale < 1
        for n in g:
            e = perf[n['id']]
            e['timing_ms'] = round(e.get('timing_ms', 0) + offsets[n['id']][0] * scale, 3)
            e['velocity'] = max(1, min(127, round(e['velocity'] * offsets[n['id']][1])))
        struck += 1
    on_grid = f', {gridded} on the grid' if gridded else ''
    if struck:
        _note(record, 'applied', t['id'], f'strum ({struck} chords, {narrowed} narrowed, {kept} as written{on_grid})')
    elif gridded and not kept:
        _note(record, 'skipped', t['id'], 'strum', 'every chord is in a section on the grid (its feel)')
    else:
        _note(record, 'skipped', t['id'], 'strum', f'no chord fits before its next attacks ({kept}{on_grid})')


def identity(record, track_id):
    """What a version-2 part's raw key adds to 0.11's layout (C0.2): the version, the depth, the defaults off for the
    piece and those applied to the part.  None for version 1, whose key keeps 0.11's layout."""
    if not record:
        return None
    return {'version': 2, 'depth': record['depth'], 'off': record['off'], 'applied': record['applied'].get(track_id, [])}


# What effective.json's notes are, and what the renderers change in them that it does not show: Astra's review b012a
# compared the index with the MIDI the renderers were given and found each of these (the file had said "as its audio
# plays them").
NOTES_ARE = ("the effective copy's notes as written, each placed on the played clock (string by string for a part "
             'played by string, over its written span for a reversed part), with the key a key_map sends it to')
NOT_SHOWN = (
    'notes joined by a slur, which the renderer plays as one attack, are listed apart',
    'notes a key_map sends to one key are listed as written, where the renderer ends the earlier at the next attack '
    'on that key and sounds two attacks at one moment once',
    "a layered part's passes and the overlaps of their crossfades",
    "a Surge part's keys as sent to the plugin (a patch built an octave low is played an octave up)",
    "a held pedal and a release, which sound past a note's written end",
)


def played_clock(folder, project):
    """The clock a render played: a version-2 render's tempo as its effective.json records it played (the effective copy's,
    with the conductor's line, C1), otherwise its project's own, rubato applied, as every render plays it.  Analysis, the
    roll and compare read a render's times through it."""
    from pathlib import Path
    from . import files
    from .played import Clock
    path = Path(folder) / 'effective.json'
    if not files.regular_file(path):
        return Clock(project)
    played = (files.read_json(path).get('clock') or {}).get('tempo_played')
    ok = (isinstance(played, list) and played and all(isinstance(x, list) and len(x) == 2 and all(
        isinstance(v, (int, float)) and not isinstance(v, bool) for v in x) for x in played) and played[0][0] == 0
        and all(1 <= v <= 1000 for _, v in played) and all(b1 < b2 for (b1, _), (b2, _) in zip(played, played[1:])))
    if not ok:
        raise ValueError(f'{path}: its played tempo is not a list of [beat, BPM] from beat 0 in order')
    return Clock({**project, 'clock': {**project['clock'], 'tempo': played, 'rubato': None}})


def index(project, clock, record):
    """effective.json (C0.1), for a version-2 render: the effective clock (with its meters by bar and each bar's first
    beat), and each part's notes as the effective copy writes them, placed on the played clock (played.sounded: string
    by string for a part played by string, over the written span for a reversed part), each with its written note id,
    written place and length, the key it sounds on through a `key_map`, and its played start and end in seconds and
    ticks.  They are written notes, not the events the renderers dispatched: `not_shown` says what the renderers change,
    so that a time the owner names is read against the notes there with that in mind."""
    from .model import key_map_pitches
    from .played import TPQ, sounded
    parts = []
    for t in project['tracks']:
        written = {n['id']: n for n in t['notes']}
        key_map = key_map_pitches(t['id'], t['key_map']) if t.get('key_map') else {}
        events = []
        for n in sounded(t, clock):
            w = written.get(n['id'], {})
            events.append({'id': n['id'], 'pitch': n['pitch'], **({'key': key_map[n['pitch']]} if n['pitch'] in key_map else {}),
                           'on': w.get('on'), 'duration': w.get('duration'),
                           'start_seconds': round(n['start_seconds'], 6), 'end_seconds': round(n['end_seconds'], 6),
                           'start_tick': n['tick'], 'end_tick': n['end_tick'], 'velocity': n.get('velocity')})
        parts.append({'id': t['id'], 'engine': t.get('engine'), 'reverse': bool(t.get('reverse')), 'strings': bool(t.get('strings')),
                      'events': events})
    c = project['clock']
    return {'version': 1, 'tpq': TPQ, 'performance': record, 'notes_are': NOTES_ARE, 'not_shown': list(NOT_SHOWN),
            'clock': {'bars': c['bars'], 'meter': c['meter'], **({'meters': c['meters']} if c.get('meters') else {}),
                      'bar_starts': [round(x, 6) for x in clock.bar_starts], 'tempo_written': c['tempo'],
                      'tempo_played': clock.tempo, 'rubato': c.get('rubato')},
            'parts': parts}
