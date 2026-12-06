"""The conductor's tempo line (0.12, design C1): under version 2 the effective copy is given explicit `clock.rubato` spans
drawn from the score, one line for every part, as a conductor shapes the tempo of a whole band.

- The final ritardando: to 0.8 over the last four bars in the orchestral and horror (film) families, to 0.92 over the last
  two in every other style and in a project without one.
- 0.97 over the beat before each section boundary.
- 0.985 over the last half beat of each of the lead part's phrases (the notes sharing a `phrase` value, or the runs between
  rests of a beat or more: keep.phrases).
- The push toward a goal: over a lead phrase, a span rising to 1.015 toward its highest note (the longest of equals, the
  first of those) and ending there, as the KTH rules' phrase arch shapes tempo with an accelerando into the phrase and a
  ritardando out of it (Friberg 1995; Friberg, Bresin and Sundberg 2006); over the two written bars before the plan's high
  point, a span rising to 1.01.

The ratios are this skill's choice: the KTH summary gives the arch's amount as a matter of style and taste, and the
ritardandi it cites from measured performances (Repp 1992) are larger than these, kept small so that a pop or band piece is
not pulled about (research/notes-0.12/tempo.md).  The depth (perform.depth, C6) scales every ratio's distance from 1; a plan
section's `feel` "free" scales it by 1.3 more, and "grid" leaves the section without spans; a grid style (every electronic
style but ambient, every beats style) has none but where a section says "free".  On overlap the final ritardando is kept,
then the boundaries, then the phrase ends, then the pushes, the larger push first; a span overlapping a kept one is left
out, never merged.  No tempo point is written, so the written tempo map, the score's MIDI and a Surge part's synced
parameters (surge.part_tempo reads `clock.tempo`) keep the written tempo; a Surge swell part, whose notes must share one
length, has the spans over its notes withdrawn where they would break that."""
import bisect

FINAL_BROAD, FINAL_NARROW = (0.8, 4), (0.92, 2)   # (ratio, bars)
BROAD_FAMILIES = ('orchestral', 'horror')
BOUNDARY = (0.97, 1.0)                            # (ratio, beats before the boundary)
PHRASE_END = (0.985, 0.5)                         # (ratio, beats at the phrase's end)
PUSH_PHRASE, PUSH_HIGH_POINT = 1.015, 1.01
FREE = 1.3
MAX_RATIO = 1.02                                  # the effective copy's check (model.validate, effective=True)
MAX_BPM = 300.0
MAX_SPAN, MAX_SPANS = 32.0, 512
SWELL_SPREAD_S = .005
ORDER = {'final': 0, 'boundary': 1, 'phrase end': 2, 'push': 3}


def style_entry(project):
    style = project.get('style')
    return style if isinstance(style, str) else (style.get('primary') or '') if isinstance(style, dict) else ''


def grid_style(project):
    entry = style_entry(project)
    return entry.split('/')[0] == 'beats' or (entry.split('/')[0] == 'electronic' and entry != 'electronic/ambient')


def why_not(project):
    """Why the line is not drawn for a project, or None."""
    if project['clock'].get('rubato'):
        return 'the project writes its own clock.rubato'
    if 'tempo' in (project.get('performance') or {}).get('off', []):
        return 'switched off'
    if 'loop' in project:
        return 'a loop: its seam keeps the written tempo'
    free = any(isinstance(e, dict) and e.get('feel') == 'free' for e in ((project.get('plan') or {}).get('sections') or []))
    if grid_style(project) and not free:
        return f'a grid style ({style_entry(project)}): the tempo stays on the grid where no section of the plan says "free"'
    return None


def feel_factor(project):
    """beat -> C6's multiplier for the defaults that play inside a part (the strum's milliseconds, the drums' offsets and
    steps, the piano's melody step): 0 in a section on the grid (the plan's `feel` "grid", or a section of a grid style the
    plan does not call "free"), FREE in one the plan calls "free", 1 elsewhere (design C6; Astra's review b012b found the
    strum the same in "grid" and "free")."""
    from .played import Clock
    clock = Clock(project)
    grid = grid_style(project)
    feel = {e.get('section'): e.get('feel') for e in ((project.get('plan') or {}).get('sections') or []) if isinstance(e, dict)}
    secs = project['sections']
    bounds = [clock.bar_beat(s['start_bar']) for s in secs]

    def at(beat):
        f = feel.get(secs[max(0, bisect.bisect_right(bounds, beat + 1e-9) - 1)]['id']) if secs else None
        return FREE if f == 'free' else 0.0 if (f == 'grid' or grid) else 1.0
    return at


def _leads(project):
    """(beat -> the part that leads there, the parts that may): the plan's (a section's `leads` part, or the part whose
    span carries the lead there: plan.lead_regions, 0.12 B3.8) where it names a part with notes, else the first melody
    part with notes."""
    from .plan import lead_of, lead_regions
    tracks = {t['id'] for t in project['tracks'] if t['notes']}
    melody = next((t['id'] for t in project['tracks'] if t.get('role') == 'melody' and t['notes']), None)
    regions = [r for r in lead_regions(project) if r[2] in tracks]
    return (lambda beat: lead_of(regions, beat) or melody), sorted({r[2] for r in regions} | ({melody} if melody else set()))


def candidates(project, depth):
    """Every span the score asks for, before their overlaps are settled: [(kind, from, to, ratio)]."""
    from . import keep
    from .played import Clock
    clock = Clock(project)
    total = clock.total_beats
    grid = grid_style(project)
    feel = {e.get('section'): e.get('feel') for e in ((project.get('plan') or {}).get('sections') or []) if isinstance(e, dict)}
    secs = project['sections']
    bounds = [clock.bar_beat(s['start_bar']) for s in secs]

    def section_at(beat):
        return secs[max(0, bisect.bisect_right(bounds, beat + 1e-9) - 1)]['id']

    def on(sid):
        return feel.get(sid) == 'free' if grid else feel.get(sid) != 'grid'

    def slow(ratio, sid):
        return 1 - (1 - ratio) * depth * (FREE if feel.get(sid) == 'free' else 1)

    def fast(ratio, sid):
        return min(MAX_RATIO, 1 + (ratio - 1) * depth * (FREE if feel.get(sid) == 'free' else 1))
    out = []
    last = secs[-1]['id']
    if on(last):
        ratio, bars = FINAL_BROAD if style_entry(project).split('/')[0] in BROAD_FAMILIES else FINAL_NARROW
        out.append(('final', max(0.0, clock.bar_beat(project['clock']['bars'] - bars)), total, slow(ratio, last)))
    for before, s in zip(secs, secs[1:]):
        if on(before['id']):
            b = clock.bar_beat(s['start_bar'])
            out.append(('boundary', b - BOUNDARY[1], b, slow(BOUNDARY[0], before['id'])))
    lead_at, leaders = _leads(project)
    for tid in leaders:
        track = next(t for t in project['tracks'] if t['id'] == tid)
        for group in keep.phrases(track, bounds):
            first = min(group, key=lambda n: n['on'])
            end = max(n['on'] + n['duration'] for n in group)
            home = section_at(first['on'])
            if lead_at(first['on']) != tid:   # a phrase is the lead's where it begins where the part leads
                continue
            if on(section_at(end - 1e-6)) and end < total - 1e-6:
                out.append(('phrase end', end - PHRASE_END[1], end, slow(PHRASE_END[0], section_at(end - 1e-6))))
            top = max(n['pitch'] for n in group)
            goal = sorted((n for n in group if n['pitch'] == top), key=lambda n: (-n['duration'], n['on']))[0]
            if goal['on'] > first['on'] + 1e-6 and on(home):
                out.append(('push', first['on'], goal['on'], fast(PUSH_PHRASE, home)))
    hp = ((project.get('plan') or {}).get('high_point') or {}).get('section')
    where = next((s for s in secs if s['id'] == hp), None)
    if where is not None and where['start_bar'] >= 2:
        before = section_at(clock.bar_beat(where['start_bar']) - 1e-6)
        if on(before):
            out.append(('push', clock.bar_beat(where['start_bar'] - 2), clock.bar_beat(where['start_bar']), fast(PUSH_HIGH_POINT, before)))

    def inside(a, b):
        """The span's part that lies in the sections the line is drawn in, up to its end: a span reaching back into a
        section on the grid starts where that section ends (b012c 4: a two-bar final ritardando of a one-bar free coda
        slowed the grid verse before it)."""
        k = max(0, bisect.bisect_right(bounds, b - 1e-6) - 1)
        if not on(secs[k]['id']):
            return None
        while k > 0 and bounds[k] > a + 1e-9 and on(secs[k - 1]['id']):
            k -= 1
        return max(a, bounds[k]) if bounds[k] > a + 1e-9 else a
    kept = []
    for kind, a, b, ratio in out:
        a2 = inside(a, b)
        if a2 is not None and b - a2 > 1e-9:
            kept.append((kind, a2, b, ratio))
    return kept


def settle(project, found):
    """The spans kept: the final ritardando, the boundaries, the phrase ends, then the pushes (the larger first), each left
    out where it overlaps one kept; a span over 32 beats keeps its last 32; a push no faster than 300 BPM; past 512 spans
    the latest phrase ends go."""
    tempo = sorted((float(b), float(v)) for b, v in project['clock']['tempo'])
    beats = [b for b, _ in tempo]

    def fastest(a, b):
        i, j = max(0, bisect.bisect_right(beats, a + 1e-9) - 1), bisect.bisect_left(beats, b - 1e-9)
        return max(v for _, v in tempo[i:max(j, i + 1)])
    kept = []
    for kind, a, b, ratio in sorted(found, key=lambda x: (ORDER[x[0]], -x[3] if x[0] == 'push' else 0, x[1])):
        a = max(a, b - MAX_SPAN)
        if kind == 'push':
            ratio = min(ratio, MAX_BPM / fastest(a, b))
            if ratio <= 1 + 1e-9:
                continue
        if b - a <= 1e-9 or any(a < kb - 1e-9 and ka < b - 1e-9 for _, ka, kb, _ in kept):
            continue
        kept.append((kind, round(a, 6), round(b, 6), round(ratio, 5)))
    while len(kept) > MAX_SPANS:
        latest = max((k for k in kept if k[0] == 'phrase end'), key=lambda k: k[1], default=None) or max(kept, key=lambda k: k[1])
        kept.remove(latest)
    return sorted(kept, key=lambda k: k[1])


def _swell_breaks(project, spans, track):
    """Whether a Surge swell part's notes stop sharing one length (within 5 ms) under these spans."""
    from .played import Clock
    clock = Clock({**project, 'clock': {**project['clock'], 'rubato': {'spans': [[a, b, r] for _, a, b, r in spans]}}})
    lengths = [clock.seconds(n['on'] + n['duration']) - clock.seconds(n['on']) for n in track['notes']]
    return bool(lengths) and max(lengths) - min(lengths) > SWELL_SPREAD_S


def draw(played, record, depth):
    """Write the line into the effective copy `played` and say what was done in `record` (perform.effective's)."""
    reason = why_not(played)
    if reason:
        record['skipped'].setdefault('(piece)', {})['tempo'] = reason
        return
    spans = settle(played, candidates(played, depth))
    swellers = [t for t in played['tracks'] if t.get('engine') == 'surge' and (t.get('surge') or {}).get('swell') and t['notes']]
    changed = True
    while changed:   # until no swell part breaks: spans withdrawn for one part can break another's lengths (b012c 3)
        changed = False
        for t in swellers:
            if _swell_breaks(played, spans, t):
                over = [(n['on'], n['on'] + n['duration']) for n in t['notes']]
                left = [s for s in spans if not any(s[1] < e - 1e-9 and a < s[2] - 1e-9 for a, e in over)]
                if len(left) < len(spans):   # (only a withdrawal is a change: notes of unequal written lengths break with no
                    spans = left             # span over them, and the loop ran on forever: Astra's review b012d 2)
                    record['skipped'].setdefault(t['id'], {})['tempo'] = ('the conductor\'s spans withdrawn over its notes: a '
                                                                          'swell part plays one length of note')
                    changed = True
    if not spans:
        record['skipped'].setdefault('(piece)', {})['tempo'] = 'no span the score asks for'
        return
    played['clock']['rubato'] = {'spans': [[a, b, r] for _, a, b, r in spans]}
    count = {k: sum(1 for s in spans if s[0] == k) for k in ORDER}
    record['applied'].setdefault('(piece)', []).append(
        f'tempo ({len(spans)} spans: {count["final"]} final, {count["boundary"]} boundaries, {count["phrase end"]} phrase ends, '
        f'{count["push"]} pushes)')
