"""The writing vocabulary (0.12, design D): for each family of the style maps, the progressions, cadences, voicings,
devices, textures and rhythms its sources document, each marked documented (with the source and pages it rests on) or
the skill's choice (with why), in references/vocabulary.json; read-only and outside musiclib, so that the renderer's
identity (render.engine_hash) does not change with it.

A family's entries are never padded: where its sources run out it stops and lists its gaps (what was looked for, where,
and that it was not found), which are shown beside a short list and never in it.

shortlist(style, ...) gives the entries for a style entry ("rock/punk") or a family ("rock"): an entry names the style
entries it is for, or "*" for every style of its family.  They are filtered by function and kind, put in an order the
piece's seed draws (documented and chosen entries alike, each marked which it is), then interleaved by function, so that
the first few cover different functions (lift, darken, arrive, drive and the rest) rather than one: a fixed order put the
same entries first in every piece, and agents take from the top (the owner, 2026-11-30).  The same seed gives the same
list.  A device a piece uses is recorded as `vocab:<id>` in a decision, which the sameness count reads.

check(data) lists what makes a vocabulary file invalid; vocabulary_check.py runs it on the file."""
import json
import re
from pathlib import Path

import numpy as np

HERE = Path(__file__).resolve().parent
FILE = HERE.parent / 'references' / 'vocabulary.json'
MAPS = HERE.parent / 'references' / 'style-maps.json'
KINDS = ('progression', 'cadence', 'voicing', 'device', 'texture', 'rhythm')
FUNCTIONS = ('lift', 'darken', 'suspend', 'arrive', 'drive', 'release', 'colour', 'contrast')
ENTRY = {'id', 'kind', 'function', 'name', 'what', 'when', 'turn', 'styles', 'status', 'source', 'why', 'example', 'comment'}
SOURCE = {'author', 'year', 'title', 'pages', 'publisher', 'url', 'note'}
GAP = {'looked_for', 'where', 'note'}
LIMIT, MOST = 12, 50


def maps():
    """(the families, the style entries) of the style maps."""
    m = json.loads(MAPS.read_text(encoding='utf-8'))
    return list(m['families']), sorted(m['styles'])


def load(path=None):
    """The vocabulary file as data (an absent file is an empty vocabulary)."""
    path = Path(path) if path else FILE
    if not path.is_file():
        return {'version': 1, 'families': {}}
    return json.loads(path.read_text(encoding='utf-8'))


def _text(x):
    return isinstance(x, str) and bool(x.strip())


def check(data, families=None, styles=None):
    """What makes `data` an invalid vocabulary: a list of messages, empty where it is valid."""
    if families is None or styles is None:
        families, styles = maps()
    bad = []
    if not isinstance(data, dict) or data.get('version') != 1 or not isinstance(data.get('families'), dict):
        return ['the file is {"version": 1, "families": {family: {"entries": [...], "gaps": [...]}}}']
    bad += [f'unknown top-level field {k!r}' for k in set(data) - {'version', 'families', 'note'}]
    seen = set()
    for fam, body in data['families'].items():
        if fam not in families:
            bad.append(f'{fam}: not a family of the style maps ({", ".join(families)})')
            continue
        if not isinstance(body, dict) or not isinstance(body.get('entries', []), list) or not isinstance(body.get('gaps', []), list):
            bad.append(f'{fam}: {{"entries": [...], "gaps": [...]}}')
            continue
        bad += [f'{fam}: unknown field {k!r}' for k in set(body) - {'entries', 'gaps', 'note'}]
        for n, e in enumerate(body.get('entries', []), 1):
            where = f'{fam} entry {n}'
            if not isinstance(e, dict):
                bad.append(f'{where}: an object')
                continue
            where = f'{fam} {e.get("id", f"entry {n}")}'
            bad += [f'{where}: unknown field {k!r}' for k in set(e) - ENTRY]
            if e.get('kind') not in KINDS:
                bad.append(f'{where}: kind is one of {", ".join(KINDS)}')
            if e.get('function') not in FUNCTIONS:
                bad.append(f'{where}: function is one of {", ".join(FUNCTIONS)}')
            if not (isinstance(e.get('id'), str) and re.fullmatch(rf'{re.escape(fam)}\.{re.escape(str(e.get("kind")))}\.[a-z0-9]+(-[a-z0-9]+)*', e['id'])):
                bad.append(f'{where}: id is "{fam}.<kind>.<name in lower case and hyphens>", stable once written')
            elif e['id'] in seen:
                bad.append(f'{where}: the id is used twice')
            else:
                seen.add(e['id'])
            for key in ('name', 'what', 'when'):
                if not _text(e.get(key)):
                    bad.append(f'{where}: {key} is text')
            if not (isinstance(e.get('turn'), list) and e['turn'] and all(_text(x) for x in e['turn'])):
                bad.append(f'{where}: turn lists one way to vary it or more')
            st = e.get('styles')
            if not (isinstance(st, list) and st and (st == ['*'] or all(s in styles for s in st))):
                bad.append(f'{where}: styles is ["*"] (every style of its family) or style entries of the maps')
            elif st != ['*'] and any(s.split('/')[0] != fam for s in st):
                # an entry is for styles of its own family (Astra's review b012c: a borrowed child style passed)
                bad.append(f'{where}: its styles are of the family {fam}, not {", ".join(s for s in st if s.split("/")[0] != fam)}')
            if 'example' in e and not _text(e['example']):
                bad.append(f'{where}: example is text')
            if e.get('status') == 'documented':
                src = e.get('source')
                if not isinstance(src, dict) or not all(_text(src.get(k)) for k in ('author', 'title', 'pages')) or not isinstance(src.get('year'), int):
                    bad.append(f'{where}: a documented entry names its source: author, year (a number), title and pages')
                else:
                    bad += [f'{where}: source has an unknown field {k!r}' for k in set(src) - SOURCE]
            elif e.get('status') == 'choice':
                if e.get('source') is not None or not _text(e.get('why')):
                    bad.append(f'{where}: a chosen entry has source null and says why it is the skill\'s choice (why)')
            else:
                bad.append(f'{where}: status is "documented" (with its source) or "choice" (with why)')
        for n, g in enumerate(body.get('gaps', []), 1):
            if not isinstance(g, dict) or not _text(g.get('looked_for')) or not _text(g.get('where')) or set(g) - GAP:
                bad.append(f'{fam} gap {n}: {{"looked_for": what was looked for, "where": where, "note": optional}}')
    return bad


def _family_of(style, families, styles):
    if style in families:
        return style, None
    if style in styles:
        return style.split('/')[0], style
    raise ValueError(f'--style {style!r} is neither a family nor a style entry of the maps; the families: {", ".join(families)}; '
                     f'the entries: {", ".join(styles)}')


def shortlist(style, function=None, kind=None, seed=None, limit=LIMIT, data=None):
    """The short list for a style (an entry or a family): {'style', 'family', 'entries', 'total', 'gaps'}, or with no
    entry {'entries': [], 'reason', 'gaps'}."""
    families, styles = maps()
    family, entry = _family_of(style, families, styles)
    if function is not None and function not in FUNCTIONS:
        raise ValueError(f'--function {function!r}: one of {", ".join(FUNCTIONS)}')
    if kind is not None and kind not in KINDS:
        raise ValueError(f'--kind {kind!r}: one of {", ".join(KINDS)}')
    if not isinstance(limit, int) or not 1 <= limit <= MOST:
        raise ValueError(f'--limit is a whole number from 1 to {MOST}')
    data = data if data is not None else load()
    body = (data.get('families') or {}).get(family) or {}
    gaps = [g['looked_for'] + (f' ({g["note"]})' if g.get('note') else '') for g in body.get('gaps', [])]
    found = [e for e in body.get('entries', [])
             if (entry is None or e['styles'] == ['*'] or entry in e['styles'])
             and (function is None or e['function'] == function) and (kind is None or e['kind'] == kind)]
    found.sort(key=lambda e: e['id'])
    if not found:
        why = (f'the vocabulary has no entry for the {family} family yet' if not body.get('entries')
               else 'no entry of the family fits ' + ', '.join(x for x in (f'the style {entry}' if entry else '',
                                                                             f'the function {function}' if function else '',
                                                                             f'the kind {kind}' if kind else '') if x))
        return {'style': style, 'family': family, 'entries': [], 'reason': why, 'gaps': gaps}
    if seed is not None:
        rng = np.random.default_rng(seed)
        found = [found[i] for i in rng.permutation(len(found))]
    by, order = {}, []
    for e in found:                               # interleaved by function, in the order each function first comes
        if e['function'] not in by:
            order.append(e['function'])
        by.setdefault(e['function'], []).append(e)
    spread = []
    while any(by.values()):
        for f in order:
            if by[f]:
                spread.append(by[f].pop(0))
    rows = [{k: e[k] for k in ('id', 'kind', 'function', 'name', 'what', 'when', 'turn', 'status', 'source', 'why', 'example') if k in e}
            for e in spread[:limit]]
    return {'style': style, 'family': family, 'seed': seed, 'entries': rows, 'total': len(found), 'gaps': gaps}


def summary(found):
    """The short list in lines, one an entry."""
    if not found['entries']:
        lines = [f'No vocabulary entries: {found["reason"]}.']
    else:
        lines = [f'Vocabulary for {found["style"]}: {len(found["entries"])} of {found["total"]} entries, in the order the seed drew'
                 + (f' ({found["seed"]})' if found.get('seed') is not None else ' (no --seed: by id)') + ', interleaved by function:']
        for e in found['entries']:
            mark = (f'documented: {e["source"]["author"]} {e["source"]["year"]}, {e["source"]["pages"]}' if e['status'] == 'documented'
                    else f'the skill\'s choice: {e["why"]}')
            lines.append(f'- {e["id"]} [{e["function"]}, {e["kind"]}] {e["name"]}: {e["what"]} When: {e["when"]} '
                         f'Turn it: {"; ".join(e["turn"])}. ({mark})')
        lines.append('Documented: the source gives the technique or observation named; "When" and "Turn it" are the source\'s where it '
                     'gives them, else this skill\'s suggestions. Record a device the piece uses as vocab:<id> in a decision. '
                     'A baseline, not a limit.')
    if found.get('gaps'):
        lines.append(f'Not documented here ({len(found["gaps"])}: looked for, with why): ' + '; '.join(found['gaps']) + '.')
    return '\n'.join(lines)
