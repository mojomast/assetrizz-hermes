"""The kits that follow the General MIDI drum map, and the role each key a part writes plays on them (0.12: review's
witnesses in riff-based rock, design B2.3; the drum defaults of version 2, C5).

A drum machine (`drum_synth`) plays drums.KEYS itself.  A sampled kit is read only where its bank's file and its bank
and program are on GM_KITS, each checked against its zone names on the General MIDI keys that name the core roles (kick 35
and 36, rim 37, snare 38 and 40, clap 39, toms 41, 45, 48 and 50, hi-hats 42, 44 and 46, crash 49, ride 51;
research/notes-0.12/kits.md): the default bank's Orchestra kit (128:48) plays timpani from key 41 up and its marching kits
have keys of their own, and the kits of the other configured banks are orchestral, world or effects kits, but for the
rock kit this skill builds (`rusty`, its one preset at 0:0).  Any other kit gives no roles, and a key that a part's
`key_map` sends outside the map abstains."""
from .drums import KEYS
from .played import kit_patch

MS_BASIC = '5ea2375e8bd7d8e71def1036978c1621e85b66934169b6a2744b27b9b3c2d99c'   # MuseScore's MS Basic.sf3, the default bank
RUSTY = 'e362ab09bdf5be216e07d196c936b10049170594250690c9f5a7df5b1f5f2183'      # the rusty build (soundbank-lock.json)
# MS Basic's Standard 0-7, Room 8-15, Power 16-19, Electronic 24, TR-808 25, Jazz 32-36 and Brush 40-42 on bank 128; the
# Big Rusty Kit at 0:0 (a part plays it with `drums`), its kick on 35-36, snare 38 and 40, hi-hats 42, 44 and 46, toms
# 41-50, crash 49 and 57, ride 51, 53 and 59 (0.12, checked 2026-11-30)
GM_KITS = {MS_BASIC: frozenset((128, p) for p in [*range(0, 20), 24, 25, *range(32, 37), 40, 41, 42]),
           RUSTY: frozenset({(0, 0)})}
# keys a trusted kit plays as another role than the General MIDI map names: MS Basic's Brush kits (128:40-42) play a
# second brush snare on 39, the map's clap (their zones read Brush Snr 1, Brush Snr 2 and Brush Swirl on 38-40; Astra's
# review b012b found 38 to 39 read as a change from snare to clap)
ROLE_OVERRIDES = {(MS_BASIC, (128, p)): {39: 'snare'} for p in (40, 41, 42)}


def program_of(track):
    """(bank, program) as the renderer reads a sampled part: its `patch` names them where it has one."""
    patch = track.get('patch') if isinstance(track.get('patch'), dict) and track['patch'] else None
    source = patch or track
    return source.get('bank', 0), source.get('program', 0)


def kit_program(track, font=None):
    """The (bank, program) a sampled kit plays that GM_KITS holds for its bank, or None: its own, or, for a part with
    `drums` and no `patch`, which plays on the MIDI drum channel with no bank select sent (midi.write), the drum bank's
    (128) program, as FluidSynth selects it whatever `bank` the part writes (Astra's reviews b012e 6 and b012f 4: a kit
    written with no bank, or with the `bank: 0` the example writes, was not read as the Standard kit it plays, and a
    question was asked and the drum default skipped)."""
    from .editions import full_of   # a lite edition is read as its full bank (0.13, C3)
    kits = GM_KITS.get(full_of((font or {}).get('sha256')), ())
    own = program_of(track)
    if own in kits:
        return own
    implicit = track.get('drums') and not (isinstance(track.get('patch'), dict) and track['patch'])
    return (128, own[1]) if implicit and (128, own[1]) in kits else None


def trusted(track, font=None):
    """Whether a part's kit follows the General MIDI drum map: a drum machine always; a sampled kit only on GM_KITS,
    `font` being the configuration's entry for the part's bank (audio.soundfont_for), and never without one."""
    if track.get('engine') == 'drum_synth':
        return True
    if not (kit_patch(track) or (track.get('engine') == 'soundfont' and track.get('drums'))) or not font:
        return False
    return kit_program(track, font) is not None


def roles(track, font=None):
    """{written key: role} for the keys of a part's notes where its kit is trusted(), else None.  A key is read as the
    key it plays, through the part's `key_map`; one sent outside drums.KEYS is left out."""
    if not trusted(track, font):
        return None
    mapped = {int(k): v for k, v in (track.get('key_map') or {}).items()}
    from .editions import full_of
    over = ROLE_OVERRIDES.get((full_of((font or {}).get('sha256')), kit_program(track, font)), {}) if track.get('engine') != 'drum_synth' else {}
    out = {}
    for n in track['notes']:
        key = mapped.get(n['pitch'], n['pitch'])
        if key in KEYS:
            out[n['pitch']] = over.get(key, KEYS[key])
    return out
