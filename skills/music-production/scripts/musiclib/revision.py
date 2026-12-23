"""One revision round in one command: validate the project, review the score, render a draft, analyze it and compare it
with the previous round, each step's short summary shown as soon as it is done.

The steps are those an agent chains on every revision, done in one call with one report, as Anthropic advises for
frequently chained multi-step tasks (Writing effective tools for agents, 2025).  Each step writes what its own command
writes, in the round's folder:

    <round>/review/      score_review.json, notes.csv, arrangement.md (studio.py review)
    <round>/render/      a draft render (studio.py render --draft), with analysis.json and compare_<previous>.json
    <round>/round.json   where each result is, the render's status and the seconds per step

The draft is the same audio as a full render; deliver a full render (studio.py render).  The cache is shared with the
other rounds and renders of the project: by default the folder `cache` next to the round."""
import os
import re
import time
from pathlib import Path

from . import files, summary
from .model import digest, load_project, save_json, validate

KIND = 'music-production round'  # in round.json: what made the folder (clean removes only what the tools made)


def render_folder(path):
    """A render folder, or the render inside a round's folder.  Neither may be a link: the commands that take one
    hold its work lock and write their report into it, and through a link both went wherever it led, as a round from
    elsewhere whose render/ is a link to another folder (GPT's security audit of 0.5, S03)."""
    path = Path(path)
    inner = path / 'render' if (path / 'round.json').is_file() else path
    for p in dict.fromkeys((path, inner)):
        if files.linked(p):
            raise ValueError(f'{p} is a link; give the folder itself (a render folder is never read or written through a link)')
    return inner


def since(reviewed, before):
    """The questions of this round that the round before did not ask, and those it asked that are gone, by
    identifier: {'new', 'gone', 'previous'}.  A question asked twice of two places counts twice.  None where there is
    no round before, where `before` is a render outside a round, or where that round's review has no identifiers (it
    was made by 0.6 or earlier): text is never compared, since a reworded question would then look new.  `answered_moved`
    (answered_moved below) names the answered questions whose figures moved."""
    if before is None or Path(before).name != 'render':
        return None
    earlier = Path(before).parent / 'review' / 'score_review.json'
    if not earlier.is_file():
        return None
    try:
        old = files.read_json(earlier)
    except (OSError, ValueError):
        return None
    if not isinstance(old, dict) or not isinstance(old.get('questions'), list):
        return None
    from collections import Counter
    was = Counter(q['id'] for q in old['questions'] if isinstance(q, dict) and isinstance(q.get('id'), str))
    now = Counter(q['id'] for q in reviewed['questions'])
    moved = answered_moved(old, reviewed)
    return {'new': sorted((now - was).elements()), 'gone': sorted((was - now).elements()), 'previous': Path(before).parent.name,
            **({'answered_moved': moved} if moved else {})}


def answered_moved(old, reviewed):
    """The questions a decision answers that have moved since the round before, [{'id', 'was', 'now'}]: a question whose
    text begins with its count now counts more (`was` and `now`), any other has different figures (both None).  A
    decision goes on answering its question whatever comes later, so a fault of the same kind stayed out of sight (four
    runs of 0.9.1: 0 questions over 19 collisions).  Counts, figures and places (review.place_digest) are compared and not
    the wording, so a question reworded by a new version has not moved.  One the round before neither asked nor answered is
    a finding come back under its decision (`was` 0)."""
    count = lambda text: int(m.group(1)) if (m := re.match(r'(\d+)\b', text)) else None
    figures = lambda text: re.findall(r'\d+(?:\.\d+)?', text)
    rows = lambda key: [q for q in (old.get(key) if isinstance(old.get(key), list) else []) if isinstance(q, dict)]   # (a record may have been edited)
    earlier = {}
    for q in rows('answered'):
        if isinstance(q.get('id'), str) and isinstance(q.get('text'), str):
            earlier.setdefault(q['id'], []).append(q)
    asked = {q['id'] for q in rows('questions') if isinstance(q.get('id'), str)}
    known = isinstance(old.get('answered'), list)
    out = []
    for q in reviewed['answered']:
        if not earlier.get(q['id']):
            # Nothing of it the round before, asked or answered: a finding come back, or new, under a decision already there.
            if known and q['id'] not in asked:
                out.append({'id': q['id'], 'was': 0, 'now': count(q['text'])})
        else:
            then = earlier[q['id']].pop(0)
            elsewhere = bool(then.get('places') and q.get('places') and then['places'] != q['places'])   # review.places
            if then.get('rule') and then.get('rule') == q.get('rule'):
                # 0.12 (B5, 0.11.0's #10): both rounds kept what they counted as fields (review.answer_fields), read here
                a, b = then.get('count'), q.get('count')
                if a is not None and b is not None:
                    if b > a:
                        out.append({'id': q['id'], 'was': a, 'now': b})
                    elif b == a and elsewhere:
                        out.append({'id': q['id'], 'was': None, 'now': None})
                elif elsewhere or then.get('figures') != q.get('figures'):
                    out.append({'id': q['id'], 'was': None, 'now': None})
                continue
            a, b = count(then['text']), count(q['text'])
            if a is not None and b is not None:
                if b > a:
                    out.append({'id': q['id'], 'was': a, 'now': b})
                elif b == a and elsewhere:
                    out.append({'id': q['id'], 'was': None, 'now': None})
            elif elsewhere or figures(then['text']) != figures(q['text']):
                out.append({'id': q['id'], 'was': None, 'now': None})
    return out


def first_plan(before):
    """The plan as first written, from the round of the render `before`: its `plan_first`, or its plan where that
    round was the first to have one; None where there is none.  A plan cut by an unreleased form of excerpt.py (it
    carries `outside_passage`) lost part of the piece's plan, so no round is carried on from it: taken for the first
    plan, it reported commitments as changed that the cut had dropped, round after round (the final review's second
    look, SR01)."""
    if before is None or Path(before).name != 'render':
        return None
    try:
        old = files.read_json(Path(before).parent / 'round.json')
    except (OSError, ValueError):
        return None
    if not isinstance(old, dict):
        return None
    first = old.get('plan_first') if isinstance(old.get('plan_first'), dict) else old.get('plan')
    if not isinstance(first, dict):
        return None
    if 'outside_passage' in first:
        raise ValueError(f'{Path(before).parent.name}: that round keeps a plan cut by an unreleased form of excerpt.py, which '
                         'lost part of the piece\'s plan, so no round is carried on from it. Start the rounds again without '
                         '--previous, or give a round of the whole piece as --previous.')
    return first


def keep_plan(record, p, before):
    """Put the round's plan into its record beside the plan as first written, which comes from the round before (its
    `plan_first`, or its plan where that round was the first to have one), and return where the two differ.  A plan
    changed after the score, to fit it, is not a plan carried out: the first one stays in every round's record, so it
    outlives the earlier rounds' folders, and the change is shown."""
    plan = p.get('plan')
    first = first_plan(before)
    if not isinstance(plan, dict):
        # A round whose project has no plan still carries the first one on: without it the plan written again a
        # round later was taken for the first (the review of 0.7's code, F05).  That the plan is gone is shown.
        if not isinstance(first, dict):
            return None
        record['plan_first'] = first
        record['plan_changed'] = ['the whole plan (the project has none now)']
        return record['plan_changed']
    from .plan import changed
    record['plan'] = plan
    record['plan_first'] = first if isinstance(first, dict) else plan
    moved = [m['where'] for m in changed(record['plan_first'], plan)]
    if moved:
        record['plan_changed'] = moved
    return moved


def revision_round(project_file, output, config_file, previous=None, cache=None, spans=(), reference=None, jobs=None,
                   show=print, clip=None):
    """Run a round into the new folder `output`, passing each step's summary to `show` as soon as the step is done (a
    failed render still leaves the review shown); returns the round's record, also saved as round.json.  With `clip`
    (an MP3 path) and a previous round, the comparison also writes the change old then new at one loudness."""
    from .analysis import analyze, load_reference, region_names
    from .audio import load_config
    from .compare import clip as make_clip, compare
    from .render import render, stopped
    from .review import review
    output = Path(output)
    files.fresh(output, 'outputs never overwrite, so choose a new folder')
    before = render_folder(previous) if previous else None
    if before is not None and not (before / 'report.json').is_file():
        raise ValueError(f'--previous {previous}: no render there (a round folder or a render folder)')
    if before is not None and stopped(before):
        raise ValueError(f'--previous {previous}: that render stopped before it finished ({stopped(before)}); name one that finished')
    first_plan(before)  # a round no round may be carried on from is refused before anything is written
    if clip is not None and (before is None or files.occupied(clip)):
        raise ValueError('--clip needs --previous: the clip plays the previous round, then this one' if before is None
                         else f'{clip} exists; outputs never overwrite, so choose a new path')
    started, seconds = time.monotonic(), {}
    mark = [started]

    def lap(name):
        now = time.monotonic()
        seconds[name] = round(now - mark[0], 2)
        mark[0] = now

    p = load_project(project_file)
    validation = validate(p)  # raises with the notes, bar and beat of what to change
    for name, first, last in spans:  # analyze would refuse them after the render
        if last > p['clock']['bars']:
            raise ValueError(f'--span {name}:{first}-{last}: the piece has {p["clock"]["bars"]} bars')
    region_names([s['id'] for s in p['sections']], spans)  # so would it two regions of one name
    cfg = load_config(config_file)
    ref = load_reference(reference, cfg) if reference else None  # a bad reference fails before the render
    lap('validate')
    output.mkdir(parents=True)
    with files.working(output):  # held for the whole round: clean leaves a round at work alone (files.working)
        # Paths relative to the round's folder: the record can be shared without the local folders and user name in them
        # (across two Windows drives no relative path exists, and the full one is kept).
        def here(path):
            try:
                return os.path.relpath(Path(path).resolve(), output.resolve()).replace(os.sep, '/')
            except ValueError:
                return str(Path(path).resolve())
        # 0.12 (B5, 0.11.0's #1): the project as validated is the round's input for every step: review read it and the
        # render re-read the file, so an edit saved meanwhile was rendered and not reviewed.  It is written into the
        # round's folder and rendered from there, and the record holds its digest.
        snapshot = output / 'round_input.json'
        save_json(snapshot, p)
        files.register(output, [snapshot])
        record = {'kind': KIND, 'title': p['title'], 'project': here(project_file), 'project_sha256': digest(p),
                  'input': snapshot.name, 'validation': validation,
                  'status': 'FAIL', 'failed': None, 'previous': here(before) if before is not None else None,
                  'review': 'review/score_review.json', 'render': 'render/report.json', 'analysis': None,
                  'compare': None, 'seconds': seconds}
        # The round's folder holds its record from the start, and whatever step stops the round, the record says which.
        save_json(output / 'round.json', record)
        files.register(output, [output / 'round.json'])
        step = 'review'
        try:
            reviewed = review(p, output / 'review', cfg)
            record['questions'] = len(reviewed['prompts'])
            changed = since(reviewed, before)
            if changed is not None:
                record['new_questions'], record['gone_questions'] = changed['new'], changed['gone']
                if changed.get('answered_moved'):
                    record['answered_moved'] = changed['answered_moved']
            moved = keep_plan(record, p, before)
            lap('review')
            show(summary.review(reviewed, output / 'review', changed, moved))
            step = 'render'
            # the configuration as read at the round's start (B5: an edit to the file during a round is not seen by half of it)
            rendered = render(snapshot, output / 'render', config_file,
                              Path(cache) if cache else output.parent / 'cache', jobs=jobs, draft=True, config=cfg)
            # the render's own status; the round's is written only once its last stage is done (0.12, B5: 0.11.0's #5,
            # a round whose analysis failed was left as DRAFT_PASS beside its failed step)
            record['render_status'] = rendered['status']
            lap('render')
            show(summary.render(rendered, output / 'render'))
            step = 'analyze'
            measured = analyze(output / 'render', spans, ref)
            save_json(output / 'render' / 'analysis.json', measured)
            files.register(output / 'render', [output / 'render' / 'analysis.json'])
            record['analysis'] = 'render/analysis.json'
            lap('analyze')
            show(summary.analysis(measured, output / 'render' / 'analysis.json', output / 'render'))
            if before is not None:
                step = 'compare'
                # The previous round's render, held while it is read, the clip's reading of its master included
                # (clean leaves it alone; it was let go before the clip, and a clean could take that master; found by
                # GPT Pro's fourth review of 0.4.0).
                with files.working(before):
                    compared = compare(before, output / 'render')
                    if clip is not None:
                        # As compare --clip: if the clip cannot be made, the comparison is still written and says why.
                        try:
                            compared['clip'] = make_clip(cfg, compared, clip)
                        except (ValueError, OSError, RuntimeError) as e:
                            compared['clip'] = {'error': str(e)}
                in_round = before.name == 'render' and (before.parent / 'round.json').is_file()
                name = before.parent.name if in_round else before.name
                compare_file = output / 'render' / f'compare_{name}.json'
                from .compare import portable
                save_json(compare_file, portable(compared, compare_file.parent))
                files.register(output / 'render', [compare_file])
                if isinstance(compared.get('clip'), dict) and compared['clip'].get('file'):
                    files.register_output(compared['clip']['file'])
                record['compare'] = f'render/{compare_file.name}'
                lap('compare')
                show(summary.compare(compared, compare_file))
            else:
                show('No previous round to compare with (--previous names one).')
            # 0.12 (D4): the plan's intensities beside the levels the render measured, a description
            from .plan import arc as planned_arc
            shape = planned_arc(p, rendered)
            if shape is not None:
                record['arc'] = shape
                show(summary.arc(shape))
            record['status'] = record['render_status']
        except BaseException as e:
            if step not in seconds:
                lap(step)  # the seconds up to the failure, under the step that failed
            record['failed'] = {'step': step, 'error': str(e) or type(e).__name__}
            raise
        finally:
            record['runtime_seconds'] = round(time.monotonic() - started, 2)
            save_json(output / 'round.json', record)
            files.register(output, [output / 'round.json'])
        show(f'Round {output.name}: {record["status"]} in {record["runtime_seconds"]:.1f} s ('
             + ', '.join(f'{k} {v:.1f}' for k, v in seconds.items()) + f'). Next round: --previous {output}')
        return record
