"""Short summaries of what review, render, analyze, compare and audition found, printed by default.

Each is meant to answer what an agent decides next without opening the JSON: every review question, the failed
checks, the key figures beside their reference, what changed.  Long lists are cut to their first few entries, and each
summary ends with the file and the keys that hold the full figures, so a detail is fetched directly rather than
explored (Anthropic, Writing effective tools for agents, 2025: concise responses with sensible defaults and
truncation; Yang et al. 2024, SWE-agent: summarized results).  `--json` prints the full JSON instead.  The keys are
documented in references/outputs.md."""
import os
from pathlib import Path

from .files import joined
from .review import note_name

EXAMPLES = 5  # entries shown per list; the files hold all of them
SILENT_END = 3   # seconds under -60 dBFS at a file's end that a render's summary names (ours: tails of 12 s held 8 s of nothing)


def _rel(path):
    """A path relative to the working folder when that is shorter."""
    path = str(Path(path))
    try:
        rel = os.path.relpath(path)
    except ValueError:  # another drive on Windows
        return path
    return rel if len(rel) < len(path) else path


def _label(folder):
    """A render folder's name, or its round's name when it is the render inside a round's folder."""
    folder = Path(folder)
    return folder.parent.name if folder.name == 'render' and (folder.parent / 'round.json').is_file() else folder.name


def _signed(x, digits=1):
    return 'n/a' if x is None else f'{x:+.{digits}f}'


def _g(x):
    """A figure as written, or n/a where it was not measured (a render stopped before report.json has no master figures)."""
    return 'n/a' if x is None else f'{x:g}'


def _cut(text, length):
    """`text` up to `length` characters, ended at a word with three dots where it is longer (a reason was cut in the middle
    of a word: the walkthrough of 0.9.1)."""
    return text if len(text) <= length else text[:length].rsplit(' ', 1)[0].rstrip(' ,;:') + '...'


def _more(items, shown=EXAMPLES, count=None):
    """'; and N more' after the first `shown` of `items`; `count` is how many there are in all where the list keeps only
    the first of them (review keeps 40 examples of a finding)."""
    listed = min(shown, len(items))
    total = max(len(items), count or 0)
    return f'; and {total - listed} more' if total > listed else ''


def review(r, folder, since=None, plan_changed=None):
    """The score at a glance (views.describe), how much of the plan the score holds (plan.describe), every review
    question in full, the questions a decision answers, the questions new since the round before and those gone
    (`since`, from revision.since), what the plan no longer says as it first did (`plan_changed`, from the rounds),
    then where each counted finding is (its first examples)."""
    count = lambda n, word: f'{n} {word}{"s" if n != 1 else ""}'
    lines = [f'Review of {r["title"]}: {count(len(r["tracks"]), "part")}, {count(len(r["sections"]), "section")}, '
             f'{count(len(r["prompts"]), "question")}.']
    if r.get('views'):
        from .views import describe
        glance = describe(r['views'])
        if glance:
            lines += glance.split('\n')  # line by line: `joined` prints a line break inside a line as its escape
    for t in r['tracks']:
        s = t.get('strung')
        if s:   # a part played by string: where its notes lie on the neck (counted from the score; nothing is judged)
            used = ', '.join(f'{k}: {n}' for k, n in s['notes_by_string'].items() if n) or 'none'
            mutes = ', '.join(f'{n} {m}-muted' for m, n in s['muted'].items() if n)
            reach = s['widest_reach']
            lines.append(f'By string, {t["id"]}: notes on string {used} (1 the highest)'
                         + (f'; frets {s["lowest_fret"]} to {s["highest_fret"]}, {s["open_notes"]} on open strings' if s['lowest_fret'] is not None else '')
                         + (f'; {mutes}' if mutes else '')
                         + (f'; widest stretch between stopped notes sounding together: {reach["frets"]} frets (frets {reach["lowest_fret"]} '
                            f'and {reach["highest_fret"]}, {reach["at"]})' if reach else '') + '.')
    if r.get('one_recorded_dynamic'):
        # 0.12 (C2): a description, never a question
        lines.append('One recorded dynamic: ' + '; '.join(f'{x["part"]} ({x["preset"]})' for x in r['one_recorded_dynamic'])
                     + '. Their presets have one recorded dynamic where their banks record several for other instruments: a '
                       'crescendo written for them changes their level, not their tone, and the swells of version 2 pass them by.')
    if r.get('character_makeovers'):
        # 0.13 (B6): a description, never a question
        lines.append('Made over: ' + '; '.join(f'{k} ({v["makeover"]}: {v["purpose"]})' for k, v in r['character_makeovers'].items())
                     + '. Each is meant for the purpose it states (instrument-characters.md).')
    if r.get('character_past_measured'):
        # 0.13 (B4.3, Part G): a description, never a question
        lines.append('Characters past what is measured: ' + '; '.join(f'{k} ({", ".join(v)})' for k, v in r['character_past_measured'].items())
                     + '. The parameters named lie outside what was measured on real players for the family, or have no measurement behind them (instrument-characters.md).')
    if r.get('plan'):
        from .plan import describe as plan_line
        lines.append(plan_line(r['plan']))
    if plan_changed:
        lines.append('The plan no longer says what it first said of: ' + ', '.join(plan_changed[:8])
                     + (f', and {len(plan_changed) - 8} more' if len(plan_changed) > 8 else '')
                     + '. The plan as first written is kept in round.json (plan_first).')
    # Each question with its identifier, which is what a decision that answers it begins with.
    asked = r.get('questions') or [{'id': '', 'text': q} for q in r['prompts']]
    lines += [f'{k}. ' + (f'[{q["id"]}] ' if q.get('id') else '') + q['text'] for k, q in enumerate(asked, 1)] or ['No questions.']
    kept = r.get('answered') or []
    if kept:
        lines.append(f'Answered in decisions, not asked again ({len(kept)}): '
                     + '; '.join(f'{a["id"]} ({_cut(a["reason"], 90)})' for a in kept[:EXAMPLES]) + _more(kept)
                     + '. Each is in score_review.json under `answered` with what it counts now.')
    if since:
        was = f' since {since["previous"]}' if since.get('previous') else ' since the round before'
        ids = lambda xs: ', '.join(xs[:8]) + (f', and {len(xs) - 8} more' if len(xs) > 8 else '')
        lines.append(f'New{was}: ' + (ids(since['new']) if since['new'] else 'none') + '. Gone: ' + (ids(since['gone']) if since['gone'] else 'none')
                     + '. (By question identifier; a fix that raises a new question shows here.)')
        if since.get('answered_moved'):
            shown = [x['id'] if x['was'] is None else f'{x["id"]} (not there before)' if x['now'] is None else f'{x["id"]} ({x["was"]} -> {x["now"]})' for x in since['answered_moved']]
            lines.append(f'Answered in a decision, but moved{was}: ' + ids(shown) + '. The decision still answers it: check that it covers what is '
                         'there now (score_review.json, `answered`), and change the score or the decision.')
    st, lim = r.get('style'), r.get('limits') or {}
    if st:
        lent = ', '.join(f'{a} from {e}' for a, e in st['borrow'].items())
        lines.append(f'Style: {st["primary"]}' + (f', borrowing {lent}' if lent else '') + '.')
    if lim.get('ours'):
        set_by = sorted({row['set_by'] for row in lim['checks'].values() if row['set_by']})
        lines.append(f'Limits: {len(lim["ours"])} of the {len(lim["checks"])} checks use a default of this skill\'s own, '
                     f'not a published figure ({", ".join(lim["ours"])}); score_review.json lists each limit and its origin'
                     + (f'; set by the style map: {", ".join(set_by)}' if set_by else '') + '.')
    where = []

    def notes(x):
        return '/'.join(x.get('notes') or [note_name(p) for p in x.get('pitches', [])])

    v = r.get('vertical_minor_seconds_ninths') or {}
    wider = sum((v.get('wider') or {}).values())
    if wider and not v.get('count'):
        where.append(f'vertical_minor_seconds_ninths (0; {wider} more two octaves or more apart, not counted)')
    if v.get('count'):
        ex = v['examples']
        where.append(f'vertical_minor_seconds_ninths ({v["count"]}, {v["foreground_count"]} touching the foreground'
                     + (f'; {wider} more two octaves or more apart, not counted' if wider else '') + '): ' + '; '.join(
            f'{x["at"]} {"+".join(x["parts"])} {notes(x)}{" [" + ", ".join(i for i in x["ids"] if i) + "]" if any(x.get("ids") or []) else ""}{" (foreground)" if x.get("involves_foreground") else ""}'
            for x in ex[:EXAMPLES]) + _more(ex, count=v['count']))
    oc = r.get('outside_chord') or {}
    if oc.get('count'):
        ex = oc['examples']
        where.append(f'outside_chord ({oc["count"]}): ' + '; '.join(
            f'{x["at"]} {x["track"]} {x["note"]}{" [" + x["id"] + "]" if x.get("id") else ""} on {x["chord"]} ({x.get("approach")}, {x.get("departure")})' for x in ex[:EXAMPLES]) + _more(ex, count=oc['count']))
    par = r.get('parallel_fifths_octaves') or {}
    if par.get('count'):
        ex = par['examples']
        where.append(f'parallel_fifths_octaves ({par["count"]}): ' + '; '.join(
            f'{x["at"]} {"+".join(x["parts"])} {x["interval"]}' for x in ex[:EXAMPLES]) + _more(ex, count=par['count']))
    low = r.get('low_intervals') or {}
    if low.get('count'):
        ex = low['examples']
        where.append(f'low_intervals ({low["count"]}): ' + '; '.join(
            f'{x["at"]} {"+".join(x["parts"])} {x["interval"]} {notes(x)} (limit {x["limit"]})' for x in ex[:EXAMPLES]) + _more(ex, count=low['count']))
    st = r.get('transposed_samples') or {}
    if st.get('count'):
        ex = st['examples']
        where.append(f'transposed_samples ({st["count"]}): ' + '; '.join(
            f'{x["at"]} {x["track"]} {note_name(x["pitch"])} {x["semitones"]:+d} semitones' for x in ex[:EXAMPLES]) + _more(ex, count=st['count']))
    if where:
        lines += ['Where (first examples):'] + [f'- {w}' for w in where]
    lines.append(f'Full figures: {_rel(Path(folder) / "score_review.json")}: examples under the keys above, and '
                 'tracks, sections, repetition, stiffness, melody_sections, ' + ('loop_seam, ' if r.get('loop_seam') else '')
                 + 'views (the tables above in full) and '
                 'questions (each question with its identifier); notes.csv lists every note.')
    return joined(lines)


def tail_line(report):
    """What a draft's summary says where its master still sounds at its end (render.delivered), or None."""
    if 'tail_quiet' not in (report.get('delivery_needs') or ()):
        return None
    from .render import tail_advice
    state = report.get('tail') or {}
    advice = tail_advice(state)
    return (f'The master still sounds at its end ({state.get("last_50ms_dbfs", 0):g} dBFS in its last 50 ms; a delivered file '
            f'needs under -60): this draft goes on, a full render fails `tail_quiet`. ' + advice[0].upper() + advice[1:] + '.')


def performance_line(record):
    """One line of what version 2's defaults did (report.performance): the defaults applied, a part left as written because
    its defaults made it invalid, the tempo line withdrawn; None for version 1.  The walkthrough of 0.12's fourth build found a
    part's defaults dropped with nothing said outside effective.json."""
    if not isinstance(record, dict):
        return None
    skipped = record.get('skipped') or {}
    applied = sorted({str(name).split(' (')[0] for names in (record.get('applied') or {}).values() for name in names})
    dropped = [f'{part} ({str(why["defaults"])[:160]})' for part, why in skipped.items() if isinstance(why, dict) and 'defaults' in why]
    withdrawn = str((skipped.get('(piece)') or {}).get('tempo', ''))
    line = (('Performance (version 2' + (', the whole piece\'s' if record.get('passage') else '') + '): ')
            + (', '.join(applied) + ' applied' if applied else 'no default applied'))
    if dropped:
        line += '; left as written, their defaults making them invalid: ' + '; '.join(dropped)
    if withdrawn.startswith('withdrawn'):
        line += '; the tempo line ' + withdrawn[:200]
    return line + ' (effective.json says where and why).'


def render(report, folder):
    """The status and failed checks, the master against its target, limiting per section, what was made again."""
    m, mastering = report['master'], report.get('mastering') or {}
    stages = ', '.join(f'{k} {v:.1f}' for k, v in (report.get('stage_seconds') or {}).items() if v >= 1)
    lines = [f'Render{" (draft)" if report.get("draft") else ""} of {report["title"]}: {report["status"]} in '
             f'{report["runtime_seconds"]:.1f} s' + (f' ({stages})' if stages else '') + '.']
    target, ceiling = mastering.get('target_lufs'), mastering.get('true_peak_ceiling_dbtp')
    mp3 = report.get('mp3') or {}
    lines.append(f'Master: {m["integrated_lufs"]:g} LUFS' + (f' (target {target:g})' if target is not None else '') +
                 f', true peak {m["true_peak_dbtp"]:g} dBTP' + (f' (ceiling {ceiling:g})' if ceiling is not None else '') +
                 f', loudness range {m["lra_lu"]:g} LU' + (f'; the MP3 decodes to {mp3["mp3_true_peak_dbtp"]:g} dBTP' if mp3.get('mp3_true_peak_dbtp') is not None else '') + '.')
    if mp3.get('ceiling_met') is False:
        lines.append(f'The MP3 stays over the true-peak ceiling after its {mp3["encodes"]} encodes: {mp3["mp3_true_peak_dbtp"]:g} dBTP against '
                     f'{mp3["ceiling_dbtp"]:g} (its gain {mp3["gain_db"]:+g} dB); the master and the FLAC are within it.')
    if 'mp3_loudness' in (report.get('delivery_needs') or ()):
        lines.append(f'The MP3 decodes to {mp3["mp3_lufs"]:g} LUFS, more than 0.2 LU from the master plus its gain: material very bright '
                     'above 16 kHz loses some of it in the encoding; the master and the FLAC are the delivery.')
    if mp3.get('over_full_scale'):
        lines.append(f'The MP3 decodes to a true peak of {mp3["mp3_true_peak_dbtp"]:+g} dBTP, above full scale: it can clip '
                     'where it is decoded to fixed point. A lower target_lufs leaves the encoder room.')
    limiting = mastering.get('limiting_db') or {}
    if limiting:
        lines.append('Delivery limiting by section (dB): ' + ', '.join(f'{k} {max(v, 0.0) + 0.0:.1f}' for k, v in limiting.items()) + '.')
    if mastering.get('peak_held_db'):
        high = m.get('highest_sample') or {}
        lines.append(f'The gain was held {mastering["peak_held_db"]:g} dB under the target by the true peak (dynamics "wide")'
                     + (f'; the master\'s highest sample is at {high["seconds"]:g} s, ' + ('in the tail' if high.get('in_tail') else f'bar {high["bar"]}')
                        + ' (a sample peak, usually where the true peak is).' if high else '.'))
    buses = report.get('buses') or {}
    if buses.get('level_change_db'):
        lines.append('Each bus against the sum of its stems (dB): ' + ', '.join(f'{k} {v:+g}' for k, v in buses['level_change_db'].items()) + '.')
    ruled = buses.get('rules') or {}
    if ruled:
        rv = ruled.get('reverb')
        lead = ruled.get('lead_threshold_dbfs')
        lines.append('Mix rules 2' + (f': lead compressor threshold {lead:g} dBFS' if lead is not None else '')
                     + (f'; clarity C80 {rv["c80_written_db"]:+g} dB as written, asked {rv["c80_asked_db"]:+g}, the returns '
                        f'{rv["gain_db"]:+.1f} dB, now {rv["c80_db"]:+g}' + ('' if rv.get('c80_reached') else ': not reached')
                        if rv and rv.get('c80_db') is not None else '')
                     # A clarity that was asked and could not be set is said, never passed over.
                     + (f'; clarity C80 asked {rv["c80_asked_db"]:+g} dB: not reached, nothing that sounds is sent to a reverb'
                        if rv and rv.get('c80_db') is None else '') + '.')
    failed = [k for k, ok in report['checks'].items() if not ok]
    lines.append('Failed checks: ' + (', '.join(failed) if failed else 'none') + '.')
    performance = performance_line(report.get('performance'))
    if performance:
        lines.append(performance)
    if report.get('left_out'):
        lines.append('Left out of this draft: ' + '; '.join(report['left_out']) + '. Deliver a full render.')
    if report.get('earlier_delivery_removed'):
        lines.append("Removed, as an earlier full render's: " + ', '.join(report['earlier_delivery_removed']) + '.')
    if tail_line(report):
        lines.append(tail_line(report))
    if (report.get('silent_end_seconds') or 0) >= SILENT_END and (report.get('clock_tail_seconds') or 0) > 1:   # (a tail is at least 1 s)
        lines.append(f'The file ends in {report["silent_end_seconds"]:g} s under -60 dBFS: a shorter clock.tail_seconds would end it sooner.')
    lines.append(f'Parts: {report["stem_count"]}; raw synthesis from the cache {report["cache_hits"]}, processed stems from the '
                 f'cache {report.get("stems_reused", 0)} (stem_receipts.json names which).')
    chains = report.get('surge_fx') or {}
    if chains.get('bypassed'):
        lines.append('Played without their Surge XT Effects chains (mix.surge_fx): ' + '; '.join(f'{k} ({v})' for k, v in chains['bypassed'].items()) + '.')
    if chains.get('varies'):
        lines.append('Surge XT Effects set to vary, played once and kept with the part until its audio or chain changes: '
                     + '; '.join(f'{k} ({", ".join(v)})' for k, v in chains['varies'].items()) + '.')
    if chains.get('headphones_own_take'):
        lines.append('The headphone version played its own take of a chain that is not exact (the speaker stem\'s could not be '
                     'kept): ' + ', '.join(chains['headphones_own_take']) + '.')
    alone = [k for k in (chains.get('applied') or {}) if k.endswith(' (headphone version)')]
    if alone:
        lines.append('Surge XT Effects chains applied in the headphone version alone (the mix played those parts without them): '
                     + ', '.join(alone) + '.')
    # A chain is brought back to the level its part entered at; one that had moved it 12 dB or more usually has a setting at
    # an extreme (Surge's distortion with its drive at the lowest and both high cuts at 440 Hz lost 38 dB on noise bursts,
    # research/effects-0.11, 2026-11-28).
    moved = {k: v for k, v in (chains.get('applied') or {}).items() if v is not None and abs(v) >= 12}
    if moved:
        lines.append("Surge XT Effects chains that moved their part's level 12 dB or more before it was restored: "
                     + ', '.join(f'{k} {v:+g} dB' for k, v in moved.items()) + ': check a gain, drive or mix at an extreme.')
    loop = report.get('loop')
    if loop:
        lines.append(f'Loop: bars {loop["start_bar"] + 1}-{loop["end_bar"]}, {loop["length_samples"]} samples, loop.wav'
                     + (', loop.ogg' if 'ogg' in loop['files'] else '') + (f', {len(loop["layers"]["parts"])} layers' if loop.get('layers') else '') + '.')
        seam = ((loop.get('seam') or {}).get('abruptness') or {}).get('seam_step_vs_local_p999')
        if seam is not None and seam > 1:   # no check fails on it: a first note 6 ms early passed all of them (a 0.9.1 run, 1.69)
            lines.append(f'Loop seam: the step from the last sample to the first is {seam:g} times the 99.9th percentile of the steps '
                         'in the last 0.1 s, so it may click. A note performed before the first beat is a usual cause: listen to the seam.')
    heard = report.get('headphones')
    if heard:
        moving = sorted(k for k, v in heard['parts'].items() if v.get('lowest_degrees') != v.get('highest_degrees'))
        lines.append(f'Headphone version: {heard["file"]} and headphones.mp3, {heard["integrated_lufs"]:g} LUFS, true peak '
                     f'{heard["true_peak_dbtp"]:g} dBTP, ' + ('with' if heard['reflections'] else 'without') + ' the room\'s first reflections'
                     + (f'; moving: {", ".join(moving)}' if moving else '') + f'; left out of it: {", ".join(heard["left_out"])}. '
                     'For headphones only: the master is the delivery for loudspeakers.')
    bus = report.get('chain') == 'bus'   # (a room-chain render's report has no passes, limiting or buses)
    lines.append(f'Full figures: {_rel(Path(folder) / "report.json")}: checks, master, mastering' + (' (passes, limiting_db), ' if bus else ', ')
                 + 'sections, ' + ('buses (level_change_db), ' if bus else '') + ('loop, ' if report.get('loop') else '') + ('headphones (parts), ' if heard else '')
                 + ('surge_fx, ' if chains else '')
                 + 'stage_seconds, process_seconds; stem_receipts.json per part.')
    return joined(lines)


def sounds(found):
    """A catalog search, one line a patch: what tells two apart.  The JSON (--json) holds the rest of each patch's figures."""
    rows = found['shown']
    lines = [f'{found["count"]} patch{"es" if found["count"] != 1 else ""} match, {len(rows)} shown:']
    for x in rows:
        lines.append(f'  {x["id"]}: {x["character"] or "no word for its character"}; centroid {_g(x.get("centroid_hz"))} Hz, attack {_g(x.get("attack_s"))} s'
                     + (f', tail {x["tail_s"]:g} s' if x.get('tail_s') is not None else '') + (f' [{", ".join(x["flags"])}]' if x.get('flags') else ''))
    lines.append(found['note'] + ' --id <id> gives one patch with what its wheel and macros move; --json the full figures.')
    return joined(lines)


def top_end_line(r, shown=8):
    """One line on which parts carry the top of the mix (analysis.top_end), or '' where there is nothing to say."""
    rows = (r.get('top_end') or {}).get('by_part') or []
    if not rows:
        return ''
    def one(x):
        notes = ([f'low-pass {x["lowpass_hz"]:g} Hz'] if 'lowpass_hz' in x else []) + ([f'amp {x["amp"]}'] if 'amp' in x else [])
        return f'{x["part"]} {round(x["share_pct"], 1):g}%' + (f' ({", ".join(notes)})' if notes else '')   # (the shares are kept to six decimals: a figure printed here is rounded once)
    rest = rows[shown:]
    others = round(max(0.0, 100 - sum(x['share_pct'] for x in rows[:shown])), 1)   # what the shown leave, not the hidden rows' rounded shares added up
    return ('Top end (6-16 kHz) by part, from the stems: ' + ', '.join(one(x) for x in rows[:shown])
            + (f', the other {len(rest)} parts {others:g}%' if rest else '')
            + f'; drum parts {r["top_end"]["drums_share_pct"]:g}%.')


def arc(a):
    """The plan's arc beside the levels the render measured (0.12, D4): one line, a description."""
    if a.get('note'):
        return f'Arc: {a["note"]}.'
    absent = set(a.get('not_in_piece') or [])
    each = ', '.join(f'{r["section"]} {r["intensity"]:g} at ' + (f'{r["rms_dbfs"]:.1f} dBFS' if r['rms_dbfs'] is not None else
                     'not in the piece yet' if r['section'] in absent else 'not measured') for r in a['sections'])
    line = f'Arc, each section\'s planned intensity beside its level (RMS): {each}. High point: {", ".join(a["high_point"])}'
    if a['louder_than_high_point']:
        line += (f'; planned lower yet at least {a["margin_db"]:g} dB louder than the quietest high point: '
                 + ', '.join(f'{x["section"]} (+{x["above_db"]:g} dB)' for x in a['louder_than_high_point']))
    return line + '. A description, not a question.'


def analysis(r, path, render=None):
    """Per section: level, stereo and mono fold, the lead against the rest, the melody group; the tonal balance against
    published measurements and a reference; the balance suggestions and warnings."""
    m = r.get('master') or {}
    lines = [f'Analysis of {_label(render) if render else r["render"]}: master {_g(m.get("integrated_lufs"))} LUFS, true peak '
             f'{_g(m.get("true_peak_dbtp"))} dBTP, loudness range {_g(m.get("lra_lu"))} LU, peak to loudness {_g(m.get("plr_db"))} dB.']
    lead = {x['section']: x for x in r.get('lead_presence') or []}
    group = {x['region']: x for x in r.get('melody_groups') or []}
    lines.append('Per section: level LUFS (ungated) | L/R correlation | mono fold dB | lead minus accompaniment dB: level, '
                 f'median, 10th percentile, masked % (lead: {", ".join(r.get("lead_tracks") or []) or "none"}, from the '
                 f'{r.get("lead_source", "stems")}) | melody group minus the rest dB')
    regions = [s['section'] for s in r['sections']] + [k for k in group if k not in {s['section'] for s in r['sections']}]
    rows = {s['section']: s for s in r['sections'] + (r.get('spans') or [])}
    for k in regions:
        s, x, g = rows.get(k, {}), lead.get(k), group.get(k, {})
        own = (f'{_g(s.get("level_lufs_ungated"))} | {_g(s.get("lr_correlation"))} | {_signed(s.get("mono_sum_change_db"))}' if s else 'n/a | n/a | n/a')
        ld = (f'{_signed(x.get("lead_minus_accompaniment_level_db"))}, {_signed(x.get("lead_minus_accompaniment_db_median"))}, '
              f'{_signed(x.get("lead_minus_accompaniment_db_p10"))}, {x.get("masked_share_pct", "n/a")}%' if x else 'no lead')
        lines.append(f'  {k}: {own} | {ld} | {_signed(g.get("melody_group_minus_rest_db"))}')
    if r.get('lead_spans'):
        # 0.12 (B3.8): one line for each span of the plan, by its own id (rows sharing a section's id showed as one)
        lines.append('Lead spans of the plan, each carrier\'s stem against every other stem in its span: lead minus accompaniment dB: '
                     'level, median, 10th percentile, masked %')
        for x in r['lead_spans']:
            where = f'  {x["id"]} ({x["carrier"]} in {x["section"]}, bar {x["from"][0]} beat {x["from"][1]:g} to bar {x["to"][0]} beat {x["to"][1]:g})'
            if x.get('unread'):
                lines.append(f'{where}: not measured: {x["unread"]}')
            elif 'lead_minus_accompaniment_level_db' in x:
                lines.append(f'{where}: {_signed(x["lead_minus_accompaniment_level_db"])}, {_signed(x["lead_minus_accompaniment_db_median"])}, '
                             f'{_signed(x["lead_minus_accompaniment_db_p10"])}, {x["masked_share_pct"]}%')
            else:
                lines.append(f'{where}: the carrier sounds in {x.get("lead_active_frames", 0)} analysis frames there, under the 5 that are read')
    if r['sections'] and r['sections'][0].get('band_share_pct'):
        names = list(r['sections'][0]['band_share_pct'])
        lines.append(f'Power by band % ({" / ".join(names)} Hz): ' + '; '.join(
            f'{s["section"]} ' + '/'.join(f'{s["band_share_pct"][n]:g}' for n in names) for s in r['sections']))
    t = r['tonal_balance']
    lines.append(f'Tonal balance: {_g(t.get("slope_db_per_octave_100hz_4khz"))} dB per octave over 100 Hz-4 kHz; {t.get("reference", "")}; '
                 f'low end {_signed(t["low_end_vs_line_db"])} dB and top end {_signed(t["top_end_vs_line_db"])} dB off that line.')
    if top_end_line(r):
        lines.append(top_end_line(r))
    c = r.get('reference_comparison')
    if c:
        lines.append(f'Against {c["reference"]}: slope {_signed(c["slope_difference_db_per_octave"], 2)} dB per octave, octaves minus '
                     'the reference (dB) ' + ', '.join(f'{k} {v:+g}' for k, v in c['octaves_minus_reference_db'].items())
                     + f'; loudness {_signed(c.get("integrated_lufs_difference"))} LU, peak to loudness {_signed(c.get("plr_db_difference"))} dB, '
                     f'loudness range {_signed(c.get("lra_lu_difference"))} LU.')
    rv = r.get('reverb')
    if rv:
        lines.append(f'Reverb: early decay {_g(rv.get("early_decay_time_s"))} s'
                     + (f', clarity C80 {rv["clarity_c80_db"]:+g} dB (recommended for concert halls {rv["hall_c80_db"][0]:+g} to '
                        f'{rv["hall_c80_db"][1]:+g}' + (f'; the piece asks {rv["c80_asked_db"]:+g}' if rv.get('c80_asked_db') is not None else '') + ')'
                        if rv.get('clarity_c80_db') is not None else '') + '.')
    cuts = [(x['region'], b) for x in r.get('melody_groups') or [] for b in x.get('balance', [])[:3]]
    if cuts:
        lines.append('Parts close to the melody group (level minus the melody, the cut that puts each under it, dB): ' + '; '.join(
            f'{k} {b["track"]} {b["level_minus_melody_db"]:+g} (cut {b["suggested_cut_db"]:g})' for k, b in cuts[:12]) + _more(cuts, 12))
    lines += [f'Warning: {w}' for w in r.get('warnings') or []]
    lines.append(f'Full figures: {_rel(path)}: sections (band_share_pct, peak_dbfs, crest_db), ' + ('spans, ' if r.get('spans') else '') + 'lead_presence, '
                 + ('lead_spans, ' if r.get('lead_spans') else '') + 'melody_groups (balance), '
                 'stem_levels_lufs_ungated (each part per section), tonal_balance (third_octaves_db), reference_comparison, '
                 'side_minus_mid_db, reverb. Measurements only; they do not establish how the music sounds.')
    return joined(lines)


def compare(r, path):
    """The project's edits, what was synthesized again, and every file that changed, with where."""
    s = r['summary']
    lines = [f'Compare {_label(r["before"])} -> {_label(r["after"])}: master '
             + ' -> '.join('n/a' if x is None else f'{x:g}' for x in r.get('master_lufs', [])) + ' LUFS.']
    lines.append('Project changes: ' + ('; '.join(s.get('project') or []) or 'none') + '.')
    for key, label in (('synthesized_again', 'Synthesized again'), ('same_inputs_new_take', 'Same inputs, a new take (Surge XT)'),
                       ('changed_from_cache', 'Changed, taken from the cache'),
                       ('effects_played_anew', "Played anew through Surge XT Effects set to vary (part of a change there is the effect's own)"),
                       ('same_inputs_other_audio', 'Processed from the same inputs into other audio')):
        if s.get(key):
            lines.append(f'{label}: {", ".join(s[key])}.')
    changed = s.get('changed') or {}
    for group, entries in changed.items():
        for name, text in entries.items():
            lines.append(f'- {group} {name}: {text}')
    if not any(changed.values()):
        lines.append('No file changed.')
    same = s.get('identical') or {}
    lines.append('Identical: ' + (', '.join(f'{n} {g}' for g, n in same.items() if n) or 'none') + '.')
    if s.get('note'):
        lines.append(s['note'])
    if 'clip' in r:
        c = r['clip']
        if c is None:
            # No passage to play: the masters are identical, or differ only by one gain (a level-only change was said
            # to leave the masters alike: GPT Pro's eighth review of 0.4.0, Y04).
            m = (r.get('files', {}).get('master') or {}).get('master') or {}
            why = ('the masters are identical' if m.get('identical') else
                   f'no passage differs once the levels are matched (the master moved {m["level_db"]:+.2f} dB as a whole)'
                   if m.get('level_db') is not None else 'no passage of the masters differs')
            lines.append(f'Clip: not made, {why}')
        else:
            lines.append('Clip: ' + (f'not made: {c["error"]}' if c.get('error') else f'{_rel(c["file"])}, old then new'))
    lines += [f'Warning: {w}' for w in r.get('warnings') or []]
    lines.append(f'Full figures: {_rel(path)}: files.<stems|buses|returns|premix|master>.<name> (passages with seconds and '
                 'bar:beat, level_db, difference_db), project_changes, synthesis.')
    return joined(lines)


def audition(r, folder):
    """The order the versions play in, with each sound's measured level and brightness."""
    lines = [f'Audition of {r["track"]}, bars {r["bars"][0]}-{r["bars"][1]}{" alone" if r.get("solo") else ""}: '
             f'{_rel(Path(folder) / "audition.mp3")}, each {r["each_seconds"]:g} s, {r["gap_seconds"]:g} s apart, '
             f'all at {r["loudness_lufs"]:g} LUFS.']
    for v in r['versions']:
        b = v['part_brightness']
        extra = [x for x in (v.get('surge_character'), v.get('rendered_with') if v.get('fallback') else None) if x]
        controls = v.get('surge_controls') or {}
        if controls.get('wheel'):
            extra.append('mod wheel: ' + ', '.join(controls['wheel']))
        if controls.get('macros'):
            extra.append('macros: ' + '; '.join(f'{k} {(m.get("label") or "")} {", ".join(m.get("targets", [])[:2])}'.replace('  ', ' ')
                                                 for k, m in controls['macros'].items()))
        if v.get('performance_left_out'):
            extra.append('left out: ' + ', '.join(v['performance_left_out']))
        lines.append(f'{v["order"]}. {v["sound"]} ({v["engine"]}): part {v["part_rms_dbfs"]:g} dBFS RMS, centroid '
                     f'{b["centroid_hz"]:g} Hz, {b["above_2k_pct"]:g}% above 2 kHz, {b["above_5k_pct"]:g}% above 5 kHz'
                     + (f'; {"; ".join(extra)}' if extra else '') + (f' [fell back: {v.get("reason")}]' if v.get('fallback') else ''))
    lines.append(r['note'])
    lines.append(f'Full figures: {_rel(Path(folder) / "audition.json")}: versions (surge_controls, surge_character, '
                 'part_brightness); each version\'s render in its numbered folder.')
    return joined(lines)
