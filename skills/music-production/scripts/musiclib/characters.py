"""A small bank per use (0.13, B2): the presets a part with a `character` plays, copied out of its configured bank into a
SoundFont of their own, their sustained takes rebuilt, kept in the render's cache and played in the part's place.

Outside the synthesis closure (render.SYNTHESIS): render.py calls `build` once, after the output is claimed and before any
part is synthesized, and plays each such part from the bank `build` gives for its track id.  Every check before (the
bank's safety, what layered can play, the performance's copy) sees the configured bank, whose presets, zones and layers
the small bank keeps.

**What is copied** (`presets_of`): the part's own preset and, for its program, the dynamic-layer presets (banks 16 to 31)
and the legato presets (32 to 47) that layered.py plays.  With them, the instruments their zones name and the samples those
zones name, a stereo half's partner too.  Generators and modulators go across as read; the global zones stay global; the
indices are remapped.  A take not rebuilt goes across as the 16-bit words it was (sf2.sample_words: the float path moved
72 of 126 words by one step in Astra's probe, d013a); a compressed (SF3) source's take as its decoded frames.  Loops are
written from each take's own start (sf2.sample_loop), so a PCM source's position in its chunk is taken off exactly once.
A bank with 24-bit (sm24) data is refused: the Iowa and VSCO builds are 16-bit.

**Where it is kept.** A cache entry like a part's (render.make_stem): `<cache>/<the key's first 20 characters>/bank.sf2`
with its receipt, under the entry's lock (render.entry_lock), written inside the entry's journal and listed in its record,
so `clean` removes it by what renders prove they wrote, and only where no render it keeps names its key (the stem receipt's
`character.key`, clean.keys_played).  Where the entry cannot be locked, the bank is made in the render's own
unlocked_cache/, as a part is.  The key holds the configured bank's SHA-256, the presets, the character and this module's
code, so any change makes the bank again."""
import concurrent.futures
import contextlib
import hashlib
import json
import os
from pathlib import Path

import numpy as np

from . import files, sf2
from .model import digest, file_hash, save_json

CACHE = 'character-bank-2'
BANK_FILE = 'bank.sf2'


def patch_of(track):
    """(bank, program) as the part plays it: its patch, else its bank and program, and on the drum channel the kit at
    bank 128, as midi.py routes a drum part with no patch (Astra's review b013a: such a part's small bank held the piano)."""
    patch = track.get('patch')
    bank, program = (patch or track).get('bank', 0), (patch or track).get('program', 0)
    if track.get('drums') and (patch is None or bank == 128):
        return 128, program
    return bank, program


def presets_of(bank, track):
    """Indices of the presets a part plays: its own and, for a part layered.py plays (dynamics, crossfade legato), the
    consecutive dynamic layers from bank 16 and legato layers from bank 32 of its program, as layered.banks finds them
    (every bank from 16 to 47 brought presets nothing plays, and their takes: b013a)."""
    from . import layered
    b0, program = patch_of(track)
    have = {(x['bank'], x['program']): i for i, x in enumerate(bank['presets'])}
    keep = [have[(b0, program)]] if (b0, program) in have else []
    if isinstance(track.get('performance'), dict) and layered.wanted(track):
        for start in (layered.LAYER_BANK, layered.LEGATO_BANK):
            k = start
            while (k, program) in have:
                if have[(k, program)] not in keep:
                    keep.append(have[(k, program)])
                k += 1
    return keep


def _parts(bank, keep):
    """(instrument indices, sample indices, {sample: new index}) the kept presets reach, each in the order first named."""
    if bank['sm24']:
        raise ValueError(f'{bank["path"]}: a bank with 24-bit (sm24) samples takes no character in 0.13')
    instruments, seen = [], set()
    for i in keep:
        for z in bank['presets'][i]['zones']:
            if z['target'] is not None and z['target'] not in seen:
                seen.add(z['target'])
                instruments.append(z['target'])
    order, index = [], {}

    def add(s):
        if s not in index:
            index[s] = len(order)
            order.append(s)
    for i in instruments:
        for z in bank['instruments'][i]['zones']:
            if z['target'] is not None:
                add(z['target'])
    k = 0
    while k < len(order):   # a stereo half brings its partner (SoundFont 2.04, 7.10: types 2, 4 and 8 are linked)
        s = bank['samples'][order[k]]
        if sf2.stereo_type(s) in (2, 4, 8) and 0 <= s['link'] < len(bank['samples']):
            add(s['link'])
        k += 1
    return instruments, order, index


def _zones(zones, terminal, mapping, key):
    """sf2.write's form of a header's zones: a first zone without its terminal generator is the global zone; any other
    zone without one is ignored, as players ignore it (SoundFont 2.04, 7.3 and 7.9)."""
    glob, out = None, []
    for j, z in enumerate(zones):
        gens = dict(z['gens'])
        if z['target'] is None:
            if j == 0:
                glob = (gens, list(z['mods']))
            continue
        gens.pop(terminal, None)
        out.append({'gens': gens, 'mods': list(z['mods']), key: mapping[z['target']]})
    return glob, out


HEADROOM_DB = 6.0


def headroom(bank, keep):
    """{sample index: generator-48 steps} for each compressed take the presets `keep` reach: a lite bank's takes are
    raised to full scale with their zones attenuated by as much (sf3.normalized), and decoded they pass it (by up to
    0.4 dB at quality 6, measured on 200 takes of five banks), so a take read for a small bank is lowered by up to
    HEADROOM_DB, as far as every zone playing it can lower its attenuation, and those zones attenuate that much less: the
    take plays at its level, and a rebuild has room before the peak guard (without it, rebuilt lite takes came back up
    to 3 dB under the recording, cut by the guard, and a decoded take was clipped where it passed full scale).  A
    stereo pair shares the smaller room.  PCM takes: none."""
    instruments, order, _ = _parts(bank, keep)
    room = {}
    for i in instruments:
        zones = bank['instruments'][i]['zones']
        glob = dict(zones[0]['gens']) if zones and zones[0]['target'] is None else {}
        for z in zones:
            if z['target'] is not None and sf2.compressed(bank['samples'][z['target']]):
                have = dict(z['gens']).get(48, glob.get(48, 0))
                room[z['target']] = min(room.get(z['target'], have), have)
    most = int(HEADROOM_DB * 10 / sf2.EMU_ATTENUATION)
    steps = {s: max(0, min(most, int(r))) for s, r in room.items()}
    for s in list(steps):
        smp = bank['samples'][s]
        if sf2.stereo_type(smp) in (2, 4) and smp['link'] in steps:
            steps[s] = steps[smp['link']] = min(steps[s], steps[smp['link']])
    return {s: v for s, v in steps.items() if v}


def attenuation_db(bank, keep):
    """{sample index: dB} the least attenuation (generator 48, as FluidSynth applies it) of the zones of the presets
    `keep` that play each take: a lite take's raise to full scale (sf3.normalized) is in it."""
    instruments, _, _ = _parts(bank, keep)
    out = {}
    for i in instruments:
        zones = bank['instruments'][i]['zones']
        glob = dict(zones[0]['gens']) if zones and zones[0]['target'] is None else {}
        for z in zones:
            if z['target'] is not None:
                db = dict(z['gens']).get(48, glob.get(48, 0)) * sf2.EMU_ATTENUATION / 10
                out[z['target']] = min(out.get(z['target'], db), db)
    return out


def take_float(bank, s, ffmpeg, shift=None):
    """A take as floats for a small bank: a PCM take as stored; a compressed take decoded, lowered by its `shift` steps
    (headroom), never clipped."""
    if sf2.compressed(bank['samples'][s]):
        x = np.asarray(sf2.load_sample(bank, s, ffmpeg), dtype=np.float64)
        return x * 10 ** (-(shift or {}).get(s, 0) * sf2.EMU_ATTENUATION / 200)
    return sf2.sample_words(bank, s).astype(np.float64) / 32768.0


def subset(bank, keep, ffmpeg=None, take=None, shift=None):
    """sf2.write's samples, instruments and presets for the presets `keep` of `bank` (indices).  `take(index, sample,
    words)` may give a sample new int16 words of the same length (a rebuilt take); without it every take is copied.
    `shift` (headroom): a compressed take lowered by its steps, and its zones attenuating that much less."""
    instruments, order, index = _parts(bank, keep)
    imap = {i: k for k, i in enumerate(instruments)}
    samples = []
    for s_index in order:
        s = bank['samples'][s_index]
        if sf2.compressed(s):
            x = take_float(bank, s_index, ffmpeg, shift)
            words = np.clip(np.round(x * 32768.0), -32768, 32767).astype('<i2')
        else:
            words = sf2.sample_words(bank, s_index)
        if take is not None:
            new = np.asarray(take(s_index, s, words))
            if new.dtype != np.int16 or new.shape != words.shape:
                raise ValueError(f'a rebuilt take of {s["name"]!r} is not int16 words of its length')
            words = new
        stereo = sf2.stereo_type(s) in (2, 4, 8)
        samples.append({'name': s['name'], 'data': words, 'rate': s['rate'], 'root': s['root'], 'correction': s['correction'],
                        'loop': sf2.sample_loop(bank, s_index), 'type': sf2.stereo_type(s),
                        'link': index.get(s['link'], 0) if stereo else 0})
    insts = []
    for i in instruments:
        glob, zones = _zones(bank['instruments'][i]['zones'], 53, index, 'sample')
        if shift:
            targets = [z['target'] for z in bank['instruments'][i]['zones'] if z['target'] is not None]
            for z, target in zip(zones, targets):
                if shift.get(target):
                    z['gens'][48] = z['gens'].get(48, (glob[0] if glob else {}).get(48, 0)) - shift[target]
        insts.append({'name': bank['instruments'][i]['name'], 'global': glob[0] if glob else {}, 'mods': glob[1] if glob else [],
                      'zones': zones})
    presets = []
    for i in keep:
        p = bank['presets'][i]
        glob, zones = _zones(p['zones'], 41, imap, 'instrument')
        presets.append({'name': p['name'], 'bank': p['bank'], 'program': p['program'], 'global': glob[0] if glob else {},
                        'mods': glob[1] if glob else [], 'zones': zones})
    return samples, insts, presets


def estimate_bytes(bank, keep):
    """The bytes a small bank of these presets will hold, from the source's tables without building it: 16-bit frames,
    each take's 46-word pad, and the tables (render.too_large judges a part with a character by this, d013b)."""
    _, order, _ = _parts(bank, keep)
    return sum(2 * sf2.sample_frames(bank, s) + 92 for s in order) + 65536


TABLE_FILE = Path(__file__).resolve().parents[2] / 'references' / 'characters.json'
_table = {}


def table():
    """The character table (references/characters.json), read once per process."""
    if 'value' not in _table:
        _table['value'] = json.loads(TABLE_FILE.read_text(encoding='utf-8'))
    return _table['value']


def listed(track, bank):
    """The table's entry for the preset a part plays, or None: its configured name, bank and program, and the preset's own
    name in the bank (a different file configured under the same name is not taken for the listed one)."""
    b0, program = patch_of(track)
    name = next((x['name'] for x in bank['presets'] if (x['bank'], x['program']) == (b0, program)), None)
    return next((e for e in table()['presets'] if (e['soundfont'], e['bank'], e['program']) == (track.get('soundfont', 'default'), b0, program)
                 and e['name'] == name), None)


def listed_by_patch(track):
    """The table's entry for a part's bank name, bank and program alone, without reading the bank (a score-only review:
    the configured file's preset name cannot be checked there)."""
    b0, program = patch_of(track)
    return next((e for e in table()['presets'] if (e['soundfont'], e['bank'], e['program']) == (track.get('soundfont', 'default'), b0, program)), None)


def default_on():
    """Whether new pieces' sustained solo parts take a seed character (characters.json's `default_on`): the builder's
    characters='auto' reads it."""
    return bool(table().get('default_on'))


def listed_found(found):
    """Whether a preset the builder found (an instruments.search row: bank name, patch, preset name) is on the list."""
    return any(e['soundfont'] == found.get('bank') and (e['bank'], e['program']) == (found['patch']['bank'], found['patch']['program'])
               and e['name'] == found.get('preset') for e in table()['presets'])


def makeovers_of(soundfont, bank, program):
    """The makeovers a preset takes (B6: characters.json's `makeovers`, each with the presets it plays on)."""
    return [k for k, m in table()['makeovers'].items() if [soundfont, bank, program] in [list(x) for x in m['presets']]]


def listing(config_file):
    """The presets that take a character, and whether the configuration has each (its bank configured, the preset there by
    its name): studio.py instruments --characters."""
    from . import audio
    cfg = audio.load_config(config_file) if config_file else None
    rows = []
    for e in table()['presets']:
        row = {'soundfont': e['soundfont'], 'patch': {'bank': e['bank'], 'program': e['program']}, 'preset': e['name'], 'family': e['family'],
               'vibrato': table()['families'][e['family']]['vibrato'], 'makeovers': makeovers_of(e['soundfont'], e['bank'], e['program']),
               'configured': False}
        entry = (cfg or {}).get('soundfonts', {}).get(e['soundfont'])
        if entry:
            try:
                bank = sf2.read(entry['path'])
                row['configured'] = any((x['bank'], x['program'], x['name']) == (e['bank'], e['program'], e['name']) for x in bank['presets'])
            except (OSError, ValueError):
                row['configured'] = False
        rows.append(row)
    return rows


def listing_summary(rows):
    words = {'idiomatic': 'the seed may draw a vibrato', 'none': 'no vibrato drawn', 'recorded': 'recorded with its own vibrato, kept'}
    lines = [f'{"configured " if r["configured"] else "not configured "}{r["soundfont"]} {r["patch"]["bank"]}:{r["patch"]["program"]} '
             f'{r["preset"]} ({r["family"]}; {words[r["vibrato"]]}' + (f'; makeovers: {", ".join(r["makeovers"])}' if r['makeovers'] else '') + ')'
             for r in rows]
    return chr(10).join(lines + ['A part on one of these takes "character": {"seed": "<the title>"}; a makeover takes '
                                 '{"makeover": "<name>", "purpose": "<what it is for here>"} (references/instrument-characters.md).'])


def supported():
    return ', '.join(f'{e["soundfont"]} {e["bank"]}:{e["program"]} ({e["name"]})' for e in table()['presets'])


def _fraction(*parts):
    """A number in [0, 1) from a hash of `parts` (as blocks.seed draws)."""
    return int.from_bytes(hashlib.sha256(json.dumps(parts, ensure_ascii=False).encode('utf-8')).digest()[:8], 'big') / 2 ** 64


def _words(character):
    out = []
    for w in ([character['words']] if isinstance(character.get('words'), str) else character.get('words', [])):
        name, _, strength = w.partition(':')
        out.append((name, float(strength) if strength else 1.0))
    return out


def resolve(character, family, part_id):
    """The parameters a character gives one part, each layer over the one before (B3.2): the default; the seed's draw
    inside each range measured for the part's family (`measured`: the family's group in the parameter's `measured`; a
    parameter or family with none is not drawn; the vibrato only for a family that plays with one; 0.13 Part G: no range
    rests on listening); the words in their order, each
    scaled by its strength and added; `params`, which replace.  A vibrato word on a vibrato that is none starts from the
    table's centre.  Values are clipped to the makeover range.  A makeover (B6) replaces them all: {'makeover': its name}
    and the seed where one is given (makeover.py)."""
    if character.get('makeover'):
        return {'makeover': character['makeover'], **({'seed': character['seed']} if character.get('seed') is not None else {})}
    T = table()
    P = T['parameters']
    out = {k: (list(v['default']) if isinstance(v['default'], list) else v['default']) for k, v in P.items()}
    seed = character.get('seed')
    if seed is not None:
        for k, v in P.items():
            span = (v.get('measured') or {}).get(family.get('measured'))
            if not span or (k.startswith('vibrato') and family['vibrato'] != 'idiomatic'):
                continue
            lo, hi = span
            if k == 'body_db':
                out[k] = [lo + (hi - lo) * _fraction(seed, part_id, k, i) for i in range(5)]
            else:
                out[k] = lo + (hi - lo) * _fraction(seed, part_id, k)
    for name, strength in _words(character):
        word = T['words'][name]
        if word.get('vibrato') and strength > 0 and not out.get('vibrato_hz'):
            out.update(T['vibrato_centre'])
        for k, d in word['deltas'].items():
            if isinstance(d, list):
                out[k] = [a + strength * b for a, b in zip(out[k], d)]
            else:
                out[k] = (out[k] or 0) + strength * d
    for k, v in character.get('params', {}).items():
        out[k] = list(v) if isinstance(v, list) else v
    # a vibrato given by one of its two controls takes the other from the table's centre (b013b: a width alone, or a
    # rate alone, played no vibrato)
    hz, cents = out.get('vibrato_hz'), out.get('vibrato_cents')
    if (hz is None) != (cents is None) and (hz or cents):   # (an explicit 0 is no vibrato, and stays so)
        for k, v in T['vibrato_centre'].items():
            if out.get(k) is None:
                out[k] = v
    for k, v in P.items():
        lo, hi = v['makeover']
        if isinstance(out[k], list):
            out[k] = [min(hi, max(lo, float(x))) for x in out[k]]
        elif out[k] is not None:
            out[k] = min(hi, max(lo, float(out[k])))
    return out


def past_measured(params, family=None):
    """The parameters a resolved character sets outside the range measured for its family, or away from their default
    where nothing was measured for that family (review describes them, B4.3; 0.13 Part G: measured, not heard); the
    vibrato's onset and ramp only where a vibrato plays.  A makeover is past them by design, and is named so (b013c: its
    receipt said nothing while toward_erhu played a 28-cent vibrato and glass a 4.6 Hz one)."""
    if params.get('makeover'):
        return ['makeover']
    group = (family or {}).get('measured')
    vibrating = bool(params.get('vibrato_hz')) and bool(params.get('vibrato_cents'))
    out = []
    for k, v in table()['parameters'].items():
        x = params.get(k)
        if x is None or (k in ('vibrato_onset_s', 'vibrato_ramp_s') and not vibrating):
            continue
        values = x if isinstance(x, list) else [x]
        span = (v.get('measured') or {}).get(group)
        if span:
            lo, hi = span
            off = any(not (lo - 1e-9 <= y <= hi + 1e-9) for y in values)
        else:
            base = v['default'] if isinstance(v['default'], list) else [v['default']] * len(values)
            off = any(abs(y - (d or 0.0)) > 1e-9 for y, d in zip(values, base))
        if off:
            out.append(k)
    return out


def fields(tid, c):
    """Refuse what the table does not know in a character, wherever it is read (validate and render): a word or a
    parameter not in the table, a strength outside 0 to 1, a value past the makeover range or of the wrong shape (body_db
    five gains, the others one number), a makeover not in the table (b013b: validate passed "warmer", "vibrato_rate" and
    a value past its range, which only the render refused)."""
    T = table()
    for name, strength in _words(c):
        if name not in T['words']:
            raise ValueError(f'{tid}: character word {name!r} is not in the table; the words: {", ".join(sorted(T["words"]))}')
        if not 0 <= strength <= 1:
            raise ValueError(f'{tid}: the strength of {name!r} is from 0 to 1')
    for k, v in c.get('params', {}).items():
        if k not in T['parameters']:
            raise ValueError(f'{tid}: character parameter {k!r} is not in the table; the parameters: {", ".join(T["parameters"])}')
        if (k == 'body_db') != isinstance(v, list) or (k == 'body_db' and len(v) != 5):
            raise ValueError(f'{tid}: character.params.{k} takes ' + ('five gains (dB), one for each band' if k == 'body_db' else 'one number'))
        lo, hi = T['parameters'][k]['makeover']
        if any(not (lo <= float(x) <= hi) for x in (v if isinstance(v, list) else [v])):
            raise ValueError(f'{tid}: character.params.{k} is from {lo} to {hi}')
    if 'makeover' in c:
        if c['makeover'] not in T['makeovers']:
            raise ValueError(f'{tid}: character.makeover {c["makeover"]!r} is not in the table; the makeovers: {", ".join(T["makeovers"])}')
        # B6 (the owner, 2026-12-03): an agent may make a part over, for a purpose the part states
        purpose = c.get('purpose')
        if not isinstance(purpose, str) or not purpose.strip() or len(purpose) > 300:
            raise ValueError(f'{tid}: character.makeover {c["makeover"]!r} needs character.purpose: one sentence (up to 300 characters) on what '
                             f'it is for in this piece; it is for {T["makeovers"][c["makeover"]]["use"]}, not for {T["makeovers"][c["makeover"]]["not_for"]}')
        mixed = [k for k in ('words', 'params', 'toward') if k in c]
        if mixed:
            raise ValueError(f'{tid}: a makeover replaces the character\'s own changes, so it takes no {", ".join(mixed)}')
    elif 'purpose' in c:
        raise ValueError(f'{tid}: character.purpose goes with a makeover (character.makeover)')


def needed(needs, cfg, tid):
    """The configured bank a makeover reads beside the part's own (toward_erhu: the erhu's), as (its configuration entry,
    the bank read), with the preset there by its name; refused where the configuration has neither."""
    from . import audio
    try:
        source = audio.soundfont_for(cfg, {'id': tid, 'soundfont': needs['soundfont']})[1]
        bank = sf2.read(source['path'])
    except (OSError, ValueError) as e:
        raise ValueError(f'{tid}: this makeover reads the {needs["soundfont"]} bank ({needs["name"]}, {needs["bank"]}:{needs["program"]}): {e}')
    if not any((x['bank'], x['program'], x['name']) == (needs['bank'], needs['program'], needs['name']) for x in bank['presets']):
        raise ValueError(f'{tid}: this makeover reads {needs["name"]} ({needs["bank"]}:{needs["program"]}) of the {needs["soundfont"]} bank, '
                         'which the configured file does not hold')
    return source, bank


def check(p, fonts, cfg=None):
    """Refuse, before the output is claimed, a part that cannot have its character (B2.3): what the table does not know
    (fields), a preset not on the table's list, a bank with 24-bit samples, vibrato parameters or words on takes that hold
    a vibrato, a makeover on a preset it does not play on or without the bank it reads (given `cfg`), and what this build
    does not make (`toward`)."""
    T = table()
    banks = {}
    for t in p['tracks']:
        c = t.get('character')
        if c is None or t['id'] not in fonts:
            continue
        source = fonts[t['id']]
        bank = banks.get(source['path']) or sf2.read(source['path'])
        banks[source['path']] = bank
        entry = listed(t, bank)
        if entry is None:
            raise ValueError(f'{t["id"]}: {t.get("soundfont", "default")} {":".join(map(str, patch_of(t)))} takes no character; '
                             f'the presets that do: {supported()}')
        if bank['sm24']:
            raise ValueError(f'{t["id"]}: its bank holds 24-bit samples, which take no character')
        family = T['families'][entry['family']]
        fields(t['id'], c)
        for name, strength in _words(c):
            if T['words'][name].get('vibrato') and family['vibrato'] == 'recorded':
                raise ValueError(f'{t["id"]}: {entry["name"]} is recorded with its own vibrato, so it takes no vibrato word ({name})')
        for k in c.get('params', {}):
            if k.startswith('vibrato') and family['vibrato'] == 'recorded':
                raise ValueError(f'{t["id"]}: {entry["name"]} is recorded with its own vibrato, so it takes no vibrato parameter ({k})')
        if 'toward' in c:
            raise ValueError(f'{t["id"]}: character.toward is not built in this version (a makeover such as toward_erhu is)')
        if c.get('makeover'):
            mk = T['makeovers'][c['makeover']]
            here = [t.get('soundfont', 'default'), *patch_of(t)]
            if here not in [list(x) for x in mk['presets']]:
                raise ValueError(f'{t["id"]}: the makeover {c["makeover"]!r} plays on ' + ', '.join(f'{s} {b}:{q}' for s, b, q in mk['presets'])
                                 + f', not on {here[0]} {here[1]}:{here[2]}' + (f' ({mk["presets_note"]})' if mk.get('presets_note') else ''))
            if mk.get('needs') and cfg is not None:
                needed(mk['needs'], cfg, t['id'])


def take_seed(words, params):
    """A take's own seed (B3.2): from its PCM's SHA-256 and the resolved character, so a take comes out the same however
    many workers build it and whatever else in the bank changes."""
    return int.from_bytes(hashlib.sha256(hashlib.sha256(np.ascontiguousarray(words).tobytes()).digest()
                                         + json.dumps(params, sort_keys=True).encode('utf-8')).digest()[:8], 'big')


def key_of(source, keep_names, params, family_name, decoder=None, needs=None):
    """The entry's whole key: what the small bank depends on (the resolved parameters, so parts that resolve alike share
    one bank, and the model's and this module's code), for a compressed source the FFmpeg that decodes it (b013a: two
    decoders gave two banks under one key), and for a makeover its code and the bank it reads (`needs`: its SHA-256)."""
    here = Path(__file__)
    key = {'cache': CACHE, 'source_sha256': source['sha256'], 'presets': keep_names, 'params': params,
           'family': family_name, 'table_family': table()['families'][family_name],
           'code': file_hash(here), 'model': file_hash(here.with_name('sms.py')), 'decoder': decoder}
    if params.get('makeover'):
        key.update(makeover_code=file_hash(here.with_name('makeover.py')), needs=needs)
    return digest(key)


def wanted(p, fonts, decoder_sha256=None, cfg=None):
    """{key: what to build} for the parts that carry a character, one entry for parts whose small banks would be alike.
    A makeover that reads another bank finds it in `cfg` (without one, as for a size estimate, it is left unread)."""
    banks, out = {}, {}
    for t in p['tracks']:
        if t.get('character') is None or t['id'] not in fonts:
            continue
        source = fonts[t['id']]
        bank = banks.get(source['path']) or sf2.read(source['path'])
        banks[source['path']] = bank
        keep = presets_of(bank, t)
        entry = listed(t, bank)
        if not keep or entry is None:
            raise ValueError(f'{t["id"]}: {t.get("soundfont", "default")} {":".join(map(str, patch_of(t)))} takes no character; '
                             f'the presets that do: {supported()}')
        names = [[bank['presets'][i]['bank'], bank['presets'][i]['program']] for i in keep]
        family = table()['families'][entry['family']]
        params = resolve(t['character'], family, t['id'])
        compressed = any(sf2.compressed(bank['samples'][s]) for s in _parts(bank, keep)[1])
        mk = table()['makeovers'].get(params.get('makeover') or '')
        needs = None
        if mk and mk.get('needs') and cfg is not None:
            src, ref = needed(mk['needs'], cfg, t['id'])
            needs = {'soundfont': mk['needs']['soundfont'], 'path': src['path'], 'sha256': src['sha256']}
            compressed = compressed or any(sf2.compressed(x) for x in ref['samples'])   # its decoder shapes the bank too
        key = key_of(source, names, params, entry['family'], decoder_sha256 if compressed else None, needs and needs['sha256'])
        w = out.setdefault(key, {'source': source, 'bank': bank, 'keep': keep, 'names': names, 'params': params, 'family': family,
                                 'family_name': entry['family'], 'character': t['character'], 'needs': needs,
                                 'shift': headroom(bank, keep) if compressed else {}, 'tracks': []})
        w['tracks'].append(t['id'])
    return out


def sized_fonts(p, fonts):
    """`fonts` with each character part's entry carrying the small bank's estimated `bytes` (render.part_memory)."""
    out = dict(fonts)
    for w in wanted(p, fonts).values():
        size = estimate_bytes(w['bank'], w['keep'])
        for tid in w['tracks']:
            out[tid] = {**fonts[tid], 'bytes': size}
    return out


def _take_words(bank, s, ffmpeg):
    """A take's 16-bit words: as stored, or a compressed (SF3) take's decoded frames."""
    if sf2.compressed(bank['samples'][s]):
        x = sf2.load_sample(bank, s, ffmpeg)
        return np.clip(np.round(np.asarray(x, dtype=np.float64) * 32768.0), -32768, 32767).astype('<i2')
    return sf2.sample_words(bank, s)


def _mapped(fn, jobs_list, workers):
    """fn over jobs_list, `workers` processes at a time (in this process for one)."""
    if workers == 1:
        return list(map(fn, jobs_list))
    with concurrent.futures.ProcessPoolExecutor(workers) as pool:
        return list(pool.map(fn, jobs_list, chunksize=1))


def middle_take(ss, words, att):
    """Of the takes `ss` at one root, the one of middle loudness as it plays: its words' level less the attenuation of
    its zones (`att`, attenuation_db).  A lite take is raised to full scale with its zones attenuated by as much, so its
    words alone rank the dynamics wrongly (b013d: `bigger` read the mf take from the SF2 and the p take from the SF3)."""
    def played(k):
        return 10 * np.log10(float(np.mean((words[k].astype(np.float64) / 32768) ** 2)) + 1e-30) - att.get(k, 0.0)
    return sorted(ss, key=played)[len(ss) // 2]


def stereo_mean(left, right, att_left, att_right):
    """A stereo pair read as one take: the mean of its halves at the balance they play at, each lowered by its zones'
    attenuation beyond the pair's smaller one (a lite pair's halves are raised to full scale each on its own; b013d: the
    mean of the raised halves moved a second harmonic on the quieter half from -20 dB to 0 dB)."""
    low = min(att_left, att_right)
    n = min(len(left), len(right))
    return .5 * (left[:n] * 10 ** (-(att_left - low) / 20) + right[:n] * 10 ** (-(att_right - low) / 20))


def makeover_context(w, words, ffmpeg, workers):
    """What `bigger` and `toward_erhu` read before any take is made (makeover.contexts): of the part's own preset, the
    take of middle loudness at each root as it plays (middle_take); for toward_erhu every take of the erhu preset it
    names, a stereo pair read as one (stereo_mean)."""
    from . import makeover
    bank, name, family = w['bank'], w['params']['makeover'], w['family']
    by_root = {}
    for s in _parts(bank, w['keep'][:1])[1]:
        if sf2.stereo_type(bank['samples'][s]) != 2:
            by_root.setdefault(bank['samples'][s]['root'], []).append(s)
    looped = lambda b, s: (lambda lp: lp if lp[1] > lp[0] else None)(sf2.sample_loop(b, s))
    jobs_list = []
    att = attenuation_db(bank, w['keep'][:1])
    for root, ss in sorted(by_root.items()):
        s = middle_take(ss, words, att)
        jobs_list.append((('own', root), take_float(bank, s, ffmpeg, w.get('shift')), bank['samples'][s]['rate'], root, looped(bank, s), family))
    refs_of = {}
    if name == 'toward_erhu':
        need = table()['makeovers'][name]['needs']
        eb = sf2.read(w['needs']['path'])
        pi = next(i for i, x in enumerate(eb['presets']) if (x['bank'], x['program'], x['name']) == (need['bank'], need['program'], need['name']))
        efam = table()['families']['erhu']
        eatt = attenuation_db(eb, [pi])
        for s in _parts(eb, [pi])[1]:
            smp = eb['samples'][s]
            if sf2.stereo_type(smp) == 2:
                continue   # a right half: read with its left
            x = _take_words(eb, s, ffmpeg).astype(np.float64) / 32768
            if sf2.stereo_type(smp) == 4 and 0 <= smp['link'] < len(eb['samples']):
                r = _take_words(eb, smp['link'], ffmpeg).astype(np.float64) / 32768
                x = stereo_mean(x, r, eatt.get(s, 0.0), eatt.get(smp['link'], 0.0))
            refs_of[('erhu', s)] = smp['root']
            jobs_list.append((('erhu', s), x, smp['rate'], smp['root'], looped(eb, s), efam))
    specs, refs = {}, {}
    for key, spec in _mapped(makeover.survey_job, jobs_list, workers):
        if key[0] == 'own':
            specs[key[1]] = spec
        else:
            refs.setdefault(refs_of[key], []).append(spec)
    return makeover.contexts(name, specs, refs)


def rebuilt(w, ffmpeg, jobs):
    """{sample index: rebuilt int16 words} for every take of one small bank, built `jobs` at a time in processes of their
    own (sms.rebuild_job, or makeover.rebuild_job for a makeover).  A stereo half takes its partner's seed, so both halves
    carry one vibrato and one body."""
    from . import makeover, sms
    bank, params, family = w['bank'], w['params'], w['family']
    _, order, _ = _parts(bank, w['keep'])
    words = {s: _take_words(bank, s, ffmpeg) for s in order}
    seeds = {}
    for s in order:
        sample = bank['samples'][s]
        partner = sample['link'] if sf2.stereo_type(sample) == 2 and sample['link'] in words else s   # a right half: its left's seed
        seeds[s] = take_seed(words[partner], params)
    name = params.get('makeover')
    workers = max(1, min(jobs or 1, len(order), os.cpu_count() or 1))
    ctx = makeover_context(w, words, ffmpeg, workers) if name in makeover.NEEDS_SURVEY else {}
    jobs_list = []
    for s in order:
        sample = bank['samples'][s]
        loop = sf2.sample_loop(bank, s)
        loop = loop if loop[1] > loop[0] else None
        x = take_float(bank, s, ffmpeg, w.get('shift'))   # a PCM take as stored; a compressed one decoded with its headroom
        if name:
            jobs_list.append((s, x, sample['rate'], sample['root'], loop, name, seeds[s], family, makeover.for_take(name, ctx, sample['root'])))
        else:
            jobs_list.append((s, x, sample['rate'], sample['root'], loop, params, seeds[s], family, family['vibrato'] == 'recorded'))
    out, stats = {}, {}
    for s, y, st in _mapped(makeover.rebuild_job if name else sms.rebuild_job, jobs_list, workers):
        out[s], stats[s] = y, st
    return out, stats


def build(p, fonts, cfg, cache, output, jobs=None, copy_only=False, hold=None):
    """{track id: the small bank's entry} for every part with a character: `path`, `sha256`, `key` (its cache entry's
    folder name), `derived_from` (the configured bank's SHA-256), `presets`, `params` (resolved), `past_measured` and
    `reused`.  Its takes are rebuilt by the SMS model (sms.py) with the part's resolved character; `copy_only` copies them
    as they are (a check of the copy itself)."""
    from .render import ENTRY_KEY, check_entry, entry_lock   # render imports this module
    entries = {}
    # in the order of their keys, the same in every render: entries held to a render's end and taken in its parts' order
    # let two renders sharing two banks each hold one and wait for the other for ever (b013b)
    for key, w in sorted(wanted(p, fonts, cfg['ffmpeg']['sha256'], cfg).items()):
        if copy_only:
            key = digest({'copy_only': key})
        folder = Path(cache) / key[:ENTRY_KEY]
        if files.linked(folder):
            raise ValueError(f'Cache entry {folder} is a link; remove it and render again')
        # The entry is held from its lookup to the render's end (`hold`: render.py's own stack), so clean leaves a bank
        # the render's parts still play alone (b013a: clean removed one while the render built the next); the journal is
        # held while the bank is written.
        with contextlib.ExitStack() as local, contextlib.ExitStack() as stack:
            held = (hold or local.enter_context)(entry_lock(folder))
            if held:
                stack.enter_context(files.journaled(folder))
            else:
                folder = Path(output) / files.UNLOCKED_CACHE / key[:ENTRY_KEY]
                folder.mkdir(parents=True, exist_ok=True)
            check_entry(folder)
            kept = files.adopt(folder) if held else None
            try:
                bank_file, receipt = folder / BANK_FILE, folder / 'receipt.json'
                try:
                    old = files.read_json(receipt) if files.regular_file(receipt) else {}
                except (OSError, ValueError):
                    old = {}   # a damaged receipt: the bank is made again
                reused = (isinstance(old, dict) and old.get('identity') == key and files.regular_file(bank_file)
                          and file_hash(bank_file) == old.get('sha256'))
                if reused:
                    sha, cut = old['sha256'], old.get('peak_cuts', 0)
                else:
                    take, cut = None, 0
                    if not copy_only:
                        done, stats = rebuilt(w, cfg['ffmpeg']['path'], jobs)
                        take = lambda k, s, words: done[k]
                        cut = sum(1 for st in stats.values() if st.get('cut_db'))
                    samples, insts, presets = subset(w['bank'], w['keep'], cfg['ffmpeg']['path'], take, w.get('shift'))
                    sf2.write(bank_file, f'character {key[:ENTRY_KEY]}', samples, insts, presets,
                              comment=f'presets of the bank {w["source"]["sha256"][:16]} with a character (music-production)')
                    sha = file_hash(bank_file)
                    save_json(receipt, {'kind': 'character bank', 'key': key[:ENTRY_KEY], 'identity': key, 'sha256': sha,
                                        'derived_from': w['source']['sha256'], 'presets': w['names'], 'character': w['character'],
                                        'params': w['params'], 'family': w['family_name'], 'copied': copy_only, 'peak_cuts': cut,
                                        'headroom_takes': len(w.get('shift') or {}),
                                        **({'reads': {k: w['needs'][k] for k in ('soundfont', 'sha256')}} if w.get('needs') else {})})
            finally:
                if held:
                    with contextlib.suppress(OSError):
                        files.register_tree(folder, keep=kept)
                        files.drop_journal(folder)
        entry = {'path': str(bank_file), 'sha256': sha, 'key': key[:ENTRY_KEY], 'derived_from': w['source']['sha256'],
                 'presets': w['names'], 'params': w['params'],
                 'past_measured': past_measured(w['params'], table()['families'].get(w['family_name'])),
                 'peak_cuts': cut, 'reused': bool(reused), **({} if held else {'unlocked_cache': True}),
                 **({'reads': {k: w['needs'][k] for k in ('soundfont', 'sha256')}} if w.get('needs') else {})}
        for tid in w['tracks']:
            entries[tid] = entry
    return entries
