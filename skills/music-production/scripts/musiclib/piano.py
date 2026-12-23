"""The piano by default (0.12, design C3): under version 2 a piano part is pedalled from its harmony and its melody voice
stands out of its chords (research/notes-0.12/piano.md).

A part is a piano where it is no kit and its preset, read from its configured bank, is one of TRUSTED by name (the default
bank's programs 0-5 among them; never a program number on another bank).  Without its own CC64:
- the sustain pedal is lifted at each change of chord symbol in the song's harmony (a restatement is no change), or, with no
  harmony, at each new lowest note of the part, and pressed again 60 ms later on the played clock, or at the next onset if
  that comes sooner: the method books' legato (syncopated) pedal, the old harmony cleared and the new one caught;
- it is up at a section on the grid (conductor's feel) and stays up there (never pressed on or after its first beat), and
  up when the part's last key is released as played (its gate shortening it).
In a part of role melody, and in a part where the plan's `leads` names it (over its section, or over its span where the
lead is carried in turn: plan.lead_regions), the highest of the notes begun within 1/96 beat of each other gains 8
velocity steps times the piece's depth (C6; none in a section on the grid, 1.3 times in one the plan calls "free"; to 127
at most), unless the chord's velocities already differ by 8 or more.  60 ms and 8 steps are this
skill's choice; no earlier attack is claimed for the melody."""
import bisect

TRUSTED = {'Grand Piano', 'Bright Grand Piano', 'Electric Grand', 'Honky-Tonk Piano', 'Tine Electric Piano',
           'FM Electric Piano', 'Grand Steinway B', 'Osiris Piano', 'Osiris Piano Pedal', 'Upright Piano', 'FM Piano TX81Z',
           'FM Piano 1 TX81Z'}
CATCH_S = .060        # the pedal pressed again this long after a change, on the played clock
MELODY_STEPS = 8
TOGETHER = 1 / 96


def is_piano(t, name):
    from .review import unpitched
    return t.get('engine') == 'soundfont' and not unpitched(t) and bool(t['notes']) and name in TRUSTED


def _changes(played, t, clock):
    """The beats the pedal is lifted at: each change of chord symbol where the song has harmony, else each new lowest note."""
    from . import harmony
    line = harmony.timeline(played, clock)
    if line:
        out, last = [], None
        for beat, chord in line:
            symbol = chord['sounding'] if chord else None
            if symbol != last:
                out.append(beat)
            last = symbol
        return out
    lowest = {}
    for n in t['notes']:
        b = round(n['on'], 6)
        lowest[b] = min(lowest.get(b, 999), n['pitch'])
    out, last = [], None
    for b in sorted(lowest):
        if lowest[b] != last:
            out.append(b)
        last = lowest[b]
    return out


def _on_grid(played):
    """beat -> whether the section holding it stays on the grid (the conductor's reading of style and plan `feel`)."""
    from . import conductor
    from .played import Clock
    clock = Clock(played)
    grid = conductor.grid_style(played)
    feel = {e.get('section'): e.get('feel') for e in ((played.get('plan') or {}).get('sections') or []) if isinstance(e, dict)}
    secs = played['sections']
    bounds = [clock.bar_beat(s['start_bar']) for s in secs]

    def at(beat):
        sid = secs[max(0, bisect.bisect_right(bounds, beat + 1e-9) - 1)]['id']
        return feel.get(sid) == 'grid' or (grid and feel.get(sid) != 'free')
    return at, bounds


def pedal(played, t, clock):
    """The part's CC64 events [[beat, 64, value]], or [] where every section it plays in stays on the grid."""
    onsets = sorted({round(n['on'], 6) for n in t['notes']})
    end = max(n['on'] + n['duration'] for n in t['notes'])
    # the last key released as played (played.performed: its gate in time, across a change of tempo too, its timing and
    # swing, never past the piece's end): the pedal does not hold a short final chord to its written end (b012c 5: a
    # cadence at gate .5 was held half a second longer; b012d 4: a gate read in beats missed a 120 to 60 BPM change)
    from .played import TPQ, performed
    try:
        released = max(n['end_tick'] for n in performed(t, clock)) / TPQ
    except ValueError:   # (a part validation refuses as played is refused later, with its own message)
        released = min(clock.total_beats, end)
    # a passage cut from a piece in which this part goes on after it keeps the pedal going to its end, as the piece's pedal
    # does there: changes up to the end lift and catch it, and it lifts at the end (b012f 2, b012g 5: by the part, not the
    # piece, since a part that ends in the passage lifts at its last key as in the piece)
    prep = (played.get('performance') or {}).get('prepared')
    if isinstance(prep, dict):
        goes_on = prep.get('continues')
        open_end = (t['id'] in goes_on) if isinstance(goes_on, list) else (
            prep.get('first_bar', 1) - 1 + prep.get('bars', 0) < prep.get('piece_bars', 10 ** 9))
    else:
        open_end = False
    if open_end:
        end = max(end, clock.total_beats)
        released = clock.total_beats
    grid_at, bounds = _on_grid(played)
    # a section on the grid that begins before the last release lifts the pedal, a key held into it by a long gate too
    # (b012d 4: a gate of 1.25 held the pedal down 4.75 beats into a grid section the written notes ended at)
    grid_edges = [e for e in bounds if onsets[0] < e < max(end, released) - 1e-9 and grid_at(e)]
    events = []
    for b in sorted(set(_changes(played, t, clock)) | {onsets[0]}):   # (caught at the part's first onset too)
        if b < onsets[0] - 1e-9 or b >= end - 1e-9 or grid_at(b):
            continue
        nxt = onsets[bisect.bisect_right(onsets, b + 1e-9)] if bisect.bisect_right(onsets, b + 1e-9) < len(onsets) else end
        down = min(clock.beat(clock.seconds(b) + CATCH_S), nxt)
        events.append([round(b, 6), 64, 0])
        # no catch on or past the start of a section on the grid, where the pedal stays up (b012c 5: a pickup's catch
        # fell on the section's first tick and held the pedal 4.75 beats into it), nor once every key is up
        edge = next((e for e in grid_edges if e > b + 1e-9), None)
        if (edge is None or down < edge - 1e-9) and down < released - 1e-9:
            events.append([round(down, 6), 64, 127])
    if not any(e[2] == 127 for e in events):
        return []
    for edge in grid_edges:                               # up where a section on the grid begins
        events.append([round(edge, 6), 64, 0])
    # never past the piece's last beat, where validation keeps a controller: a gate over 1 releases a last key after its
    # written end (the walkthrough of 0.12's fourth build: a gate of 1.02 put the lift at 48.0137 of 48 beats and the
    # part lost its defaults)
    last = clock.total_beats if open_end else min(clock.total_beats, max(released, max(e[0] for e in events)))
    events.append([round(last, 6), 64, 0])
    return sorted(events, key=lambda e: (e[0], e[2]))


def melody_voice(played, t, depth=1.0):
    """Raise the highest note of each chord the part plays where it leads (a part of role melody everywhere, another
    where the plan names it) by MELODY_STEPS times the depth and the section's feel (C6: none on the grid, 1.3 times
    where "free"); returns how many chords."""
    from .conductor import feel_factor
    from .plan import lead_of, lead_regions
    feel = feel_factor(played)
    regions = lead_regions(played)
    if t.get('role') != 'melody' and not any(part == t['id'] for _, _, part in regions):
        return 0
    leads_at = (lambda beat: True) if t.get('role') == 'melody' else (lambda beat: lead_of(regions, beat) == t['id'])
    perf, groups, raised = t['performance']['notes'], [], 0
    for n in sorted(t['notes'], key=lambda n: n['on']):
        if groups and n['on'] - groups[-1][0]['on'] <= TOGETHER + 1e-9:
            groups[-1].append(n)
        else:
            groups.append([n])
    for g in groups:
        steps = round(MELODY_STEPS * depth * feel(g[0]['on']))
        if len(g) < 2 or not leads_at(g[0]['on']) or steps <= 0:
            continue
        v = [perf[n['id']]['velocity'] for n in g]
        if max(v) - min(v) >= MELODY_STEPS:
            continue
        top = max(g, key=lambda n: n['pitch'])
        perf[top['id']]['velocity'] = min(127, perf[top['id']]['velocity'] + steps)
        raised += 1
    return raised


def apply(played, t, name, clock, record, note, switched_off):
    """C3 on one part (perform's `note` and `switched_off`)."""
    if not is_piano(t, name):
        return
    if switched_off(played, t, 'piano'):
        return note(record, 'skipped', t['id'], 'piano', 'switched off')
    perf = t['performance']
    said = []
    if any(len(x) == 3 and x[1] == 64 for x in perf.get('cc', [])):
        note(record, 'skipped', t['id'], 'piano pedal', 'its own pedal (CC64) is written')
    else:
        events = pedal(played, t, clock)
        if events:
            perf['cc'] = sorted(perf.get('cc', []) + events, key=lambda e: (e[0], e[1]))
            said.append(f'pedal at {sum(1 for e in events if e[2] == 127)} changes')
    chords = melody_voice(played, t, record['depth'])
    if chords:
        said.append(f'melody voice in {chords} chords')
    if said:
        note(record, 'applied', t['id'], f'piano ({", ".join(said)})')
