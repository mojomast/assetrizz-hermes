"""The plan of a piece, as data in the project, read against the score written from it.

A plan (schema.md) says, before the notes: what identifies the piece, where its high point is and by what means, and
for each section the commitments that can be read off a score: which parts sound, which part leads and which answer
it, a part's register against where it last played, the harmony's pace and the dynamics against the section before.
`compare` reads each commitment in the score and names the difference (research/design-0.7.md, 5.1).

It compares what the plan states and nothing else.  A plan that says nothing of a section is not held to anything
there; a high point is not more notes or more parts by definition, so its means are shown and not judged; and what
differs is put as a question, since the score or the plan may be the one to change.  The margins are this project's
own and are named with every difference they decide."""
import statistics

from . import views
from .model import Clock

REGISTER_STEP = 2   # semitones the middle pitch of a part must move for `higher` or `lower` (ours)
VELOCITY_STEP = 3   # mean performed velocity a section must move for `louder` or `softer` (the margin of sections_alike)
PACE_STEP = 0.05    # chord changes a bar a section must move for `faster` or `slower` (ours)
EPS = 1e-6

def _moved(word, difference, step, up, down):
    """Whether a difference meets the plan's word: `up` when it rose by the step, `down` when it fell by it, `same`
    when it did neither."""
    if word == up:
        return difference >= step - EPS
    if word == down:
        return difference <= -step + EPS
    return abs(difference) < step - EPS


def _middle(track, lo, hi):
    """The median pitch of the notes a part begins between two beats, or None."""
    pitches = [n['pitch'] for n in track['notes'] if lo - EPS <= n['on'] < hi - EPS]
    return statistics.median(pitches) if pitches else None


TOGETHER = 1 / 96   # beats: notes begun this near each other are one attack of the top line (B2.1)


def _top_line_median(track, lo, hi):
    """The median pitch of a part's top line between two beats: of the notes begun within 1/96 beat of the first of
    them, the highest (0.12, B2.1); None where the part begins nothing there."""
    tops = []
    for n in sorted((n for n in track['notes'] if lo - EPS <= n['on'] < hi - EPS), key=lambda n: n['on']):
        if tops and n['on'] - tops[-1][0] <= TOGETHER + EPS:
            tops[-1][1] = max(tops[-1][1], n['pitch'])
        else:
            tops.append([n['on'], n['pitch']])
    return statistics.median(p for _, p in tops) if tops else None


def _place(clock, bar, beat, bars):
    """The beat of a written bar (from 1) and beat (quarter notes from 1), or None where the project has no such place;
    the first beat of the bar after its last is its end."""
    if bar == bars + 1 and abs(beat - 1) < EPS:
        return clock.bar_beat(bars)
    if not 1 <= bar <= bars or not 1 - EPS <= beat < 1 + clock.bar_length(bar - 1) - EPS:
        return None
    return clock.bar_beat(bar - 1) + beat - 1


def _at(pos):
    return f'bar {pos[0]} beat {pos[1]:g}'


def spans_of(p, clock=None):
    """{section id: [span]} for each section of the plan whose `leads` is a list of spans (0.12, B3.8), each span
    {'id': '<section>.<n>', 'section', 'part', 'from', 'to', 'beats': (lo, hi) or None, 'problem': text or None}:
    `beats` where it lies on this project's clock (a passage, cut by excerpt.py, counts its plan's bars in the piece:
    a span is cut to the passage), `problem` what keeps it from being read (a place the piece does not have, a span
    outside its section or overlapping the span before it; the part itself is not checked here)."""
    plan = p.get('plan') if isinstance(p.get('plan'), dict) else {}
    clock = clock or Clock(p)
    bars = p['clock']['bars']
    cut = plan.get('passage') if isinstance(plan.get('passage'), dict) else None
    offset = int(cut.get('first_bar', 1)) - 1 if cut else 0
    secs = {s['id']: (clock.bar_beat(s['start_bar']), clock.bar_beat(s['start_bar'] + s['bars'])) for s in p['sections']}
    out = {}
    for entry in plan.get('sections') or []:
        if not isinstance(entry, dict) or not isinstance(entry.get('leads'), list):
            continue
        name, rows, reached = entry.get('section'), [], None
        for n, span in enumerate(entry['leads'], 1):
            row = {'id': f'{name}.{n}', 'section': name, 'part': span['part'], 'from': list(span['from']), 'to': list(span['to']),
                   'beats': None, 'problem': None}
            rows.append(row)
            lo, hi = (span['from'][0] - offset, float(span['from'][1])), (span['to'][0] - offset, float(span['to'][1]))
            if cut:
                lo, hi = max(lo, (1, 1.0)), min(hi, (bars + 1, 1.0))
                if lo >= hi:
                    row['problem'] = 'it lies outside this passage'
                    continue
            a, b = _place(clock, *lo, bars), _place(clock, *hi, bars)
            if a is None or b is None:
                wrong = _at(span['from'] if a is None else span['to'])
                row['problem'] = (f'the piece has no {wrong} (bars 1 to {bars + offset}; a beat counts quarter notes from 1 within '
                                  'its bar, and the first beat of the bar after the last ends the piece)')
            elif name not in secs:
                row['problem'] = f'{name} is not a section of the piece'
            elif a < secs[name][0] - EPS or b > secs[name][1] + EPS:
                first = p['sections'][[s['id'] for s in p['sections']].index(name)]
                row['problem'] = (f'it runs outside {name} (bars {first["start_bar"] + 1 + offset} to '
                                  f'{first["start_bar"] + first["bars"] + offset})')
            elif reached is not None and a < reached - EPS:
                row['problem'] = 'it begins before the span before it ends'
            else:
                row['beats'] = (a, b)
                reached = b
        out[name] = rows
    return out


def lead_regions(p, clock=None):
    """[(from beat, to beat, part)] in time order where the plan names the part that leads: a section's `leads` part over
    the section, or each span of a section's list over its span (0.12, B3.8; a span spans_of cannot place is left out).
    The part is as the plan writes it, whether or not the project has it."""
    plan = p.get('plan') if isinstance(p.get('plan'), dict) else {}
    clock = clock or Clock(p)
    by_id = {s['id']: s for s in p['sections']}
    spans = None
    out = []
    for e in plan.get('sections') or []:
        if not isinstance(e, dict):
            continue
        lead, s = e.get('leads'), by_id.get(e.get('section'))
        if isinstance(lead, str) and lead and s is not None:
            out.append((clock.bar_beat(s['start_bar']), clock.bar_beat(s['start_bar'] + s['bars']), lead))
        elif isinstance(lead, list):
            spans = spans if spans is not None else spans_of(p, clock)
            out += [(*x['beats'], x['part']) for x in spans.get(e.get('section'), []) if x['beats']]
    return sorted(out)


def lead_of(regions, beat):
    """The part lead_regions names at a beat, or None where it names none."""
    for a, b, part in regions:
        if a - EPS <= beat < b - EPS:
            return part
    return None


def _velocity(p, lo, hi):
    """The mean performed velocity of every note begun between two beats, or None."""
    out = []
    for t in p['tracks']:
        played = (t.get('performance') or {}).get('notes') or {}
        out += [played[n['id']]['velocity'] for n in t['notes']
                if lo - EPS <= n['on'] < hi - EPS and n.get('id') in played and 'velocity' in played[n['id']]]
    return sum(out) / len(out) if out else None


def compare(p, clock=None):
    """The plan read against the score, or None for a project without one:

    {'identity', 'high_point': {'section', 'means', 'in_piece'} or None, 'commitments', 'kept', 'differences',
     'sections': [{'section', 'in_piece', 'what_differs', 'kept': [...], 'differs': [...], 'unread': [...]}]}

    A commitment is one statement that can be read: the set of parts that sound, the part that leads, each part that
    answers, each part's register, the harmony's pace, the dynamics.  `kept` names those the score holds; `differs`
    lists the others as {'what', 'planned', 'found', 'text'}; `unread` those that cannot be read, with the reason (a
    first section has no section before it; a project without `harmony` has no pace).  `what_differs` is the plan's
    own sentence on the section, carried along and not compared.  Where a section names the part that `leads`,
    `lead_top_line` describes that part's top line there (its median pitch; a description, never a commitment: 0.12,
    B2.1).  Where it names parts that carry the lead in turn (a list of spans, 0.12 B3.8), each span is a commitment
    `leads <part> <section>.<n>`, kept where the part sounds in the span (an attack, or a note held into it), and
    `lead_spans` describes each: its id, part, written bounds, attacks and top-line median (unread where the part only
    holds a note there); a span that cannot be placed in its section is a difference that says why."""
    plan = p.get('plan')
    if not isinstance(plan, dict):
        return None
    if isinstance(plan.get('passage'), dict):
        # A passage cut from the piece (excerpt.py): the plan is the piece's and is read against the piece.
        return {'identity': plan.get('identity'), 'high_point': None, 'sections': [], 'commitments': 0, 'kept': 0,
                'differences': 0, 'passage': dict(plan['passage'])}
    clock = clock or Clock(p)
    spans = views.spans(p, clock)
    order = [s[0] for s in spans]
    span = {s[0]: s for s in spans}
    rows = {r['section']: r['parts'] for r in views.parts_by_section(p, clock)}
    pace = views.harmony_pace(p, clock)
    # As counted: rounded to two places, 1/3 and 3/8 of a change a bar stood 0.05 apart, the step that counts as
    # faster, where they are 0.042 apart (the review of 0.7's code, F11).
    pace_of = {s['section']: s['changes'] / max(s['bars'], 1) for s in pace['sections']} if pace else None
    tracks = {t['id']: t for t in p['tracks']}
    timed = spans_of(p, clock)
    out = {'identity': plan.get('identity'), 'high_point': None, 'sections': [], 'commitments': 0, 'kept': 0, 'differences': 0}
    hp = plan.get('high_point')
    if isinstance(hp, dict):
        out['high_point'] = {'section': hp.get('section'), 'means': hp.get('means'), 'in_piece': hp.get('section') in span}
    for entry in plan.get('sections') or []:
        name = entry.get('section')
        row = {'section': name, 'in_piece': name in span, 'what_differs': entry.get('differs'), 'kept': [], 'differs': [], 'unread': []}
        out['sections'].append(row)
        if name not in span:
            continue
        _, lo, hi, _ = span[name]
        before = order[order.index(name) - 1] if order.index(name) else None
        sounding = rows.get(name, {})

        def settle(what, met, planned, found, text, unwritten=(), rest=None):
            """`unwritten`: the parts this commitment names that the project does not have; `rest`: what differs apart
            from them, where something does."""
            out['commitments'] += 1
            if met:
                row['kept'].append(what)
                out['kept'] += 1
            else:
                row['differs'].append({'what': what, 'planned': planned, 'found': found, 'text': text,
                                       **({'unwritten': list(unwritten)} if unwritten else {}), **({'rest': rest} if rest else {})})
                out['differences'] += 1

        def absent(part):
            return f'{part} is not a part of the project' if part not in tracks else None

        if 'sounds' in entry:
            planned, found = list(entry['sounds']), sorted(sounding)
            silent = [x for x in planned if x not in sounding]
            extra = [x for x in found if x not in planned]
            said = []
            if silent:
                said.append('planned to sound and silent: ' + ', '.join(x + (' (not a part of the project)' if x not in tracks else '') for x in silent))
            if extra:
                said.append('sounding and not in the plan: ' + ', '.join(extra))
            real = [x for x in silent if x in tracks]
            rest = [f'planned to sound and silent: {", ".join(real)}'] * bool(real) + [f'sounding and not in the plan: {", ".join(extra)}'] * bool(extra)
            settle('sounds', not silent and not extra, planned, found, '; '.join(said), [x for x in silent if x not in tracks], '; '.join(rest))
        lead = entry.get('leads')
        if isinstance(lead, str) and lead in tracks:
            middle = _top_line_median(tracks[lead], lo, hi)
            row['lead_top_line'] = {'part': lead, 'median_pitch': middle, 'kind': 'description'}
        for what, parts in (('leads', [lead] if isinstance(lead, str) else []), ('answers', list(entry.get('answers') or []))):
            for part in parts:
                attacks = sounding.get(part, {}).get('attacks', 0)
                verb = 'lead' if what == 'leads' else 'answer'
                why = absent(part) or (f'{part} only holds notes begun earlier' if part in sounding else f'{part} is silent')
                settle(f'{what} {part}', attacks > 0, part, attacks, f'{part} is planned to {verb} and has no attack in the section ({why})',
                       [part] if part not in tracks else ())
        if isinstance(lead, list):
            # 0.12 (B3.8): the parts that carry the lead in turn, each read within its own span
            row['lead_spans'] = []
            for x in timed.get(name, []):
                part, bounds = x['part'], f'{_at(x["from"])} to {_at(x["to"])}'
                what = f'leads {part} {x["id"]}'
                described = {'id': x['id'], 'part': part, 'from': x['from'], 'to': x['to'], 'kind': 'description'}
                row['lead_spans'].append(described)
                if x['problem']:
                    settle(what, False, bounds, None, f'{x["id"]} ({part}, {bounds}) cannot be read: {x["problem"]}')
                    continue
                if part not in tracks:
                    settle(what, False, part, None, f'{part} is planned to lead {x["id"]} ({bounds}) and is not a part of the project', [part])
                    continue
                a, b = x['beats']
                notes = tracks[part]['notes']
                attacks = sum(1 for n in notes if a - EPS <= n['on'] < b - EPS)
                held = any(n['on'] < a - EPS and n['on'] + n['duration'] > a + EPS for n in notes)
                described.update(attacks=attacks, median_pitch=_top_line_median(tracks[part], a, b))
                if not attacks and held:
                    described['median_unread'] = f'{part} only holds a note begun before the span'
                settle(what, attacks > 0 or held, part, attacks, f'{part} is planned to lead {x["id"]} ({bounds}) and is silent there')
        for part, word in (entry.get('register') or {}).items():
            what = f'register {part} {word}'
            if absent(part):
                settle(what, False, word, None, absent(part), [part])
                continue
            here = _middle(tracks[part], lo, hi)
            earlier = None
            for other in reversed(order[:order.index(name)]):
                earlier = _middle(tracks[part], span[other][1], span[other][2])
                if earlier is not None:
                    last = other
                    break
            if here is None:
                settle(what, False, word, None, f'{part} has no attack in the section, so it has no register there')
            elif earlier is None:
                row['unread'].append({'what': what, 'why': f'{part} plays in no section before this one'})
            else:
                moved = here - earlier
                settle(what, _moved(word, moved, REGISTER_STEP, 'higher', 'lower'), word, round(moved, 1),
                       f'{part} is planned {word} than in {last}; its middle pitch is {earlier:g} there and {here:g} here '
                       f'(a move of {REGISTER_STEP} semitones counts)')
        if 'harmony' in entry:
            word, what = entry['harmony'], f'harmony {entry["harmony"]}'
            if pace_of is None:
                row['unread'].append({'what': what, 'why': 'the project writes no harmony'})
            elif before is None:
                row['unread'].append({'what': what, 'why': 'the first section has none before it'})
            else:
                moved = pace_of[name] - pace_of[before]
                settle(what, _moved(word, moved, PACE_STEP, 'faster', 'slower'), word, round(moved, 2),
                       f'the harmony is planned {word} than in {before}; the chord changes {round(pace_of[before], 2):g} times a bar there '
                       f'and {round(pace_of[name], 2):g} here')
        if 'dynamics' in entry:
            word, what = entry['dynamics'], f'dynamics {entry["dynamics"]}'
            if word in ('builds', 'fades'):
                # 0.12 (B2.2): read within the section alone (a first section too), the notes begun in its last quarter in
                # beats against those of its first
                q = (hi - lo) / 4
                first, last = _velocity(p, lo, lo + q), _velocity(p, hi - q, hi)
                if first is None or last is None:
                    row['unread'].append({'what': what, 'why': 'a quarter of the section without notes has no written dynamics'})
                else:
                    moved = last - first
                    settle(what, _moved(word, moved, VELOCITY_STEP, 'builds', 'fades'), word, round(moved, 1),
                           f'the section is planned to {"build" if word == "builds" else "fade"}; the mean velocity written is '
                           f'{first:.0f} in its first quarter and {last:.0f} in its last (a move of {VELOCITY_STEP} counts; levels '
                           'and automation of the mix are not read)')
            elif before is None:
                row['unread'].append({'what': what, 'why': 'the first section has none before it'})
            else:
                here, earlier = _velocity(p, lo, hi), _velocity(p, span[before][1], span[before][2])
                if here is None or earlier is None:
                    row['unread'].append({'what': what, 'why': 'a section without notes has no written dynamics'})
                else:
                    moved = here - earlier
                    settle(what, _moved(word, moved, VELOCITY_STEP, 'louder', 'softer'), word, round(moved, 1),
                           f'the section is planned {word} than {before}; the mean velocity written is {earlier:.0f} there and '
                           f'{here:.0f} here (a move of {VELOCITY_STEP} counts; levels and automation of the mix are not read)')
    return out


ARC_MARGIN_DB = 1.0   # ours: a section planned lower that measures this much louder than the quietest high point is named


def arc(p, report):
    """The planned arc beside the render's levels (0.12, D4; a description, never a question), or None where no section of
    the plan gives an `intensity` (or the project is a passage, whose plan is the piece's).  {'sections': [{'section',
    'intensity', 'rms_dbfs'}], 'high_point': [every section with the largest intensity], 'louder_than_high_point':
    [{'section', 'intensity', 'rms_dbfs', 'above_db'}: planned lower and measured at least ARC_MARGIN_DB louder than the
    quietest high point], 'not_measured': [...], 'not_in_piece': [planned sections the piece does not have yet], 'margin_db',
    'kind': 'description'}; with no render, {'note': 'no render'}.  A section the plan gives no intensity is left out; one
    the piece does not have yet (a staged piece's unwritten coda) is ranked with the rest and not measured, so a high
    point still to be written is never replaced by the loudest section written so far (Astra's review b012c 14)."""
    plan = p.get('plan') if isinstance(p.get('plan'), dict) else {}
    if plan.get('passage'):
        return None
    planned = {e['section']: float(e['intensity']) for e in plan.get('sections') or [] if isinstance(e, dict) and 'intensity' in e}
    present = [s['id'] for s in p['sections']]
    rows = [sid for sid in present if sid in planned] + [sid for sid in planned if sid not in present]
    if not rows:
        return None
    if report is None:
        return {'note': 'no render', 'kind': 'description'}
    level = {s.get('id'): s.get('rms_dbfs') for s in report.get('sections') or [] if isinstance(s, dict)}
    rows = [{'section': sid, 'intensity': planned[sid], 'rms_dbfs': level.get(sid) if sid in present else None} for sid in rows]
    top = max(r['intensity'] for r in rows)
    high = [r for r in rows if r['intensity'] == top]
    heard = [r['rms_dbfs'] for r in high if r['rms_dbfs'] is not None]
    quietest = min(heard) if heard else None
    louder = [{**r, 'above_db': round(r['rms_dbfs'] - quietest, 1)} for r in rows
              if r['intensity'] < top and r['rms_dbfs'] is not None and quietest is not None and r['rms_dbfs'] - quietest >= ARC_MARGIN_DB - EPS]
    return {'sections': rows, 'high_point': [r['section'] for r in high], 'louder_than_high_point': louder,
            'not_measured': [r['section'] for r in rows if r['rms_dbfs'] is None],
            'not_in_piece': [r['section'] for r in rows if r['section'] not in present], 'margin_db': ARC_MARGIN_DB, 'kind': 'description'}


def questions(compared):
    """The questions a comparison raises, as (identifier, text): one for a project without a plan, one for a high
    point without its means or outside the piece, one for each section where plan and score differ."""
    from .review import identifier
    if compared is None:
        return [('plan.missing',
                 'The project has no plan. A plan says, before the notes, what identifies the piece, where its high point is and '
                 'by what means, and for each section which parts sound, which leads and what differs from the section before '
                 '(schema.md, plan); review then reads the score against it. Write one, or say in decisions why this piece '
                 'needs none.')]
    if compared.get('passage'):
        return []                              # the plan is the piece's; nothing of it is asked of a passage
    out = []
    hp = compared['high_point']
    if hp is None or not hp.get('section'):
        out.append(('plan.high_point', 'The plan names no high point. Say where it is and by what means it is one, or say in '
                                       'decisions that the piece has none (a loop that holds one level has none to name).'))
    elif not hp['in_piece']:
        out.append(('plan.high_point', f'The plan puts the high point in {hp["section"]}, which is not a section of the piece.'))
    elif not hp.get('means'):
        out.append(('plan.high_point',
                    f'The plan names {hp["section"]} as the high point and not by what means it is one. More parts or more notes '
                    'are one means among several (register, harmony, rhythm, dynamics, a part held back until then, a texture '
                    'that thins while the line climbs); say which this piece uses, so that the score can be read against it.'))
    unwritten = {}   # a part the plan names and the project does not have -> the sections that name it
    for s in compared['sections']:
        if not s['in_piece']:
            out.append((identifier('plan', s['section']), f'The plan has a section {s["section"]}, which the piece does not have.'))
        elif s['differs']:
            for d in s['differs']:
                for part in d.get('unwritten', ()):
                    unwritten.setdefault(part, {})[s['section']] = True
            differ = [d for d in s['differs'] if d.get('rest') or not d.get('unwritten')]
            if differ:
                out.append((identifier('plan', s['section']),
                            f'Plan and score differ in {s["section"]}: ' + '; '.join(d.get('rest') or d['text'] for d in differ)
                            + '. Change the score, or change the plan and say why in decisions (the plan as first written stays in '
                              'the rounds\' records).'))
    if unwritten:
        # One question for them all: a score reviewed before its other parts are written asked one per section (six runs
        # of 0.9.1), and the differences that are real were harder to see among them.
        out.append((identifier('plan.unwritten', *sorted(unwritten)), f'The plan names part{"s" if len(unwritten) != 1 else ""} the project does not have yet: '
                    + '; '.join(f'{part} ({", ".join(where)})' for part, where in unwritten.items())
                    + '. Write them, or change the plan and say why in decisions.'))
    return out


def describe(compared):
    """One line for the head of a review's summary: how much of the plan the score holds."""
    if compared is None:
        return ''
    if compared.get('passage'):
        cut = compared['passage']
        return (f'Plan: this project is a passage of the piece (its bars {cut.get("first_bar")} to '
                f'{cut.get("first_bar", 1) + cut.get("bars", 1) - 1}); the plan is the piece\'s and is read against the piece, not here.')
    n, kept = compared['commitments'], compared['kept']
    unread = sum(len(s['unread']) for s in compared['sections'])
    hp = compared['high_point']
    line = (f'Plan: the score holds {kept} of the {n} commitment{"s" if n != 1 else ""} the plan states'
            if n else 'Plan: it states no commitment that can be read off the score')
    if unread:
        line += f'; {unread} cannot be read'
    if hp and hp.get('section') and hp.get('means'):
        line += f'. High point: {hp["section"]}, by {hp["means"]} (shown, not judged)'
    return line + '.'


def changed(first, now):
    """What a plan no longer says as it first did: [{'where', 'first', 'now'}], comparing the identity, the high point
    and each section's commitments.  A plan changed after the score, to fit it, is not a plan carried out, so the
    first plan is kept by the rounds and the change is shown."""
    if not isinstance(first, dict) or not isinstance(now, dict):
        return []
    out = []
    for key in ('identity', 'high_point'):
        if first.get(key) != now.get(key):
            out.append({'where': key, 'first': first.get(key), 'now': now.get(key)})
    was = {s.get('section'): s for s in first.get('sections') or [] if isinstance(s, dict)}
    for s in now.get('sections') or []:
        old = was.pop(s.get('section'), None)
        if old != s:
            out.append({'where': f'section {s.get("section")}', 'first': old, 'now': s})
    out += [{'where': f'section {name}', 'first': old, 'now': None} for name, old in was.items()]
    return out
