"""Swells by default (0.12, design C2): under version 2 a sustained part on a preset with at least two recorded dynamics
moves through them as its velocities rise and fall, as a sample library's long articulations take their dynamics along the
mod wheel (research/notes-0.12/swells.md).

A part takes it where it has notes, is pitched, plays a SoundFont preset at bank 0 whose program has two or more dynamic
layers in its bank (the bank-16+k presets layered.banks reads) and whose name is not a short articulation (spiccato,
pizzicato, staccato, marcato) nor a struck or plucked instrument (DECAYING); and where it plays forward, has no `key_map`, is not played by string, and writes no
`performance.dynamics`, no `dynamics_mode`, no CC1 and no crossfade legato (which reads a curve from its velocities
already).  Then its `performance.dynamics` is the curve layered.curve reads from its performed velocities (a point per
onset at its velocity, a chord's loudest, linear between), so the values read as the velocities they are.  The mode is left
at "take", layered's default: each note plays one recorded take, the level following the curve and the tone morphed toward
the neighbouring dynamic, so no two takes of a note sound together and comb-filter (the design named "crossfade"; the
choice is put to the owner).  The CC11 arc expression writes inside held notes is kept."""
import re

SHORT = re.compile(r'spicc|pizz|stacc|marcat|short', re.I)
# Struck and plucked instruments decay by themselves: no curve is drawn over their notes, whatever layers their banks hold
# (none of the shipped banks layers one; a bank someone adds may).
DECAYING = re.compile(r'timpan|glock|xylo|marim|vibraph|celest|harp|bell|chime|crotal|piano|guitar|mandolin|banjo|koto|kalimba|'
                      r'steel ?drum|music ?box|clavi|dulcimer|cimbalom|zither|sitar|shamisen|lute|ukulele|pluck|mallet|percuss|'
                      r'drum|cymbal|gong|tam-?tam|triangle|tambourin|block|snare|kick', re.I)


def eligible(t, fonts):
    """(the dynamic layers' banks, None) where a part takes the default; (None, why) where a sustained part with layers is
    left as written; (None, None) where the default does not concern the part."""
    from . import kits, layered
    from .review import unpitched
    font = (fonts or {}).get(t['id'])
    if not t['notes'] or t.get('engine') != 'soundfont' or unpitched(t) or not font:
        return None, None
    bank, program = kits.program_of(t)
    name = layered.preset_names(font['path']).get((bank, program))
    from .piano import TRUSTED as PIANOS
    if bank != 0 or not name or SHORT.search(name) or DECAYING.search(name) or name in PIANOS:   # (a piano: C3's, not this)
        return None, None
    layers = layered.banks(font['path'], program)[0]
    if len(layers) < 2:
        return None, None
    perf = t['performance']
    for test, why in ((t.get('reverse'), 'reversed: its notes play on their written spans'),
                      (t.get('key_map'), 'it has a key_map, and recorded dynamics play on a part\'s own keys'),
                      (t.get('strings'), 'played by string, which takes no dynamics curve'),
                      ('dynamics' in perf or 'dynamics_mode' in perf, 'its own dynamics are written'),
                      (any(len(x) == 3 and x[1] == 1 for x in perf.get('cc', [])), 'it writes CC1'),
                      ((perf.get('legato') or {}).get('mode') == 'crossfade', 'its crossfade legato reads a curve from its velocities already')):
        if test:
            return None, why
    return layers, None


def single_dynamic(project, fonts):
    """The sustained parts on a preset with one recorded dynamic in a bank that records several for other programs (the
    piccolo of vsco_extra): [{'part', 'preset'}].  review --config describes them (0.12, C2; a description, never a
    question): a crescendo written for one changes its level and not its tone, and the swells pass it by."""
    from . import kits, layered
    from .piano import TRUSTED as PIANOS
    from .review import unpitched
    out, rich = [], {}
    for t in project['tracks']:
        font = (fonts or {}).get(t['id'])
        if not t['notes'] or t.get('engine') != 'soundfont' or unpitched(t) or not font:
            continue
        bank, program = kits.program_of(t)
        names = layered.preset_names(font['path'])
        name = names.get((bank, program))
        if (bank != 0 or not name or SHORT.search(name) or DECAYING.search(name) or name in PIANOS
                or len(layered.banks(font['path'], program)[0]) >= 2):
            continue
        if font['path'] not in rich:   # does the bank record two dynamics or more for any instrument?
            rich[font['path']] = any(len(layered.banks(font['path'], p)[0]) >= 2 for p in {p for _, p in names})
        if rich[font['path']]:
            out.append({'part': t['id'], 'preset': name})
    return out


def apply(played, t, fonts, clock, record, note, switched_off):
    """Give an eligible part its curve, or note why it is left as written (perform's `note` and `switched_off`)."""
    layers, why = eligible(t, fonts)
    if layers is None:
        if why:
            note(record, 'skipped', t['id'], 'swells', why)
        return
    if switched_off(played, t, 'swells'):
        return note(record, 'skipped', t['id'], 'swells', 'switched off')
    from .layered import curve
    from .played import performed
    t['performance']['dynamics'] = [[round(b, 6), int(round(v))] for b, v in curve(t, performed(t, clock))]
    note(record, 'applied', t['id'], f'swells (a curve from its velocities over {len(layers)} recorded dynamics)')
