"""selfcheck.py's checks of one area (0.8 step 1.8). The project model: the clock, validation and its limits, ids and text, messages, the JSON read and printed, the commands' help.

Each check is defined in define(S), closed over the names it shares with the others (S: selfcheck.checks'
work folder, configuration, judging helpers and bank fixture, and with a configuration the example render's
project, cache and render), and selfcheck runs it in its place in one order (ROSTER).  Paths are the scripts
folder's (SCRIPTS), as they were when these checks lived in selfcheck.py."""
import copy
import json
import os
from make_example import example
from musiclib.model import Clock, save_json, validate
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]   # the skill's scripts folder, selfcheck.py's own


def define(S):
    """The checks of this area, {name: function}; those of the configuration's block only with one."""
    config, rejects, work = S['config'], S['rejects'], S['work']
    def clock_roundtrip():
        p=example();p['clock']={'bars':8,'meter':[6,8],'tempo':[[0,99],[5.5,76],[12,112],[22,68]],'tail_seconds':3};c=Clock(p)
        for beat in [0,.125,5.49,5.5,5.501,11.9,12,22,24]:assert abs(c.beat(c.seconds(beat))-beat)<1e-9
        assert c.beats_per_bar==3
        return {'quarter_beats_per_6_8_bar':3,'tested_breakpoints':9}
    def meters_by_section():
        """0.12, B4: meter changes by bar place every bar, note, chord, section boundary and slowing where written; the MIDI
        carries each change as a time signature; a passage keeps its meters; bars of two meters are never one bar's
        contents; swing and malformed meters are refused; a project without meters keeps beats_per_bar's arithmetic."""
        from excerpt import extract
        from musiclib import midi as midi_module, review as review_module
        from musiclib.builder import Song
        from musiclib.played import rubato_spans
        s = Song('Meters', bars=5, tempo=120, tail_seconds=2, meters=[[3, [7, 8]], [4, [4, 4]]])
        s.section('a', 2).section('b', 1).section('c', 2)
        s.project['clock']['rubato'] = {'phrase_beats': 1, 'phrase_ratio': .9}
        part = s.part('piano', role='melody', engine='soundfont', program=0)
        for bar in range(1, 6):
            part.note(bar, 1, 60 + bar, 1)
        part.note(3, 4, 72, .5)
        rejects(lambda: part.note(3, 4.5, 70, .25))   # a 7/8 bar holds beats 1 to under 4.5
        s.harmony(3, 1, 'C').harmony(4, 1, 'G')
        p = s.project
        validate(p)
        c = Clock(p)
        assert c.bar_starts == [0.0, 4.0, 8.0, 11.5, 15.5, 19.5], c.bar_starts
        assert sorted(n['on'] for n in p['tracks'][0]['notes']) == [0.0, 4.0, 8.0, 11.0, 11.5, 15.5]
        assert [x[3] for x in s.changes()] == [3.5, 8.0]
        assert c.place(11.0) == (3, 4.0) and c.place(11.5) == (4, 1.0) and c.meter_of(2) == [7, 8]
        spans = [(round(a, 3), round(b, 3)) for a, b, _ in rubato_spans(p)]
        assert spans == [(7.0, 8.0), (10.5, 11.5)], spans
        f = Path(work) / 'meters.mid'
        midi_module.write(p, f)
        data, sigs, i = f.read_bytes(), [], 0
        while (i := data.find(b'\xff\x58\x04', i)) >= 0:
            sigs.append(tuple(data[i + 3:i + 5]))
            i += 4
        assert sigs == [(4, 2), (7, 3), (4, 2)], sigs
        q = extract(p, 3, 2)
        validate(q)
        assert q['clock']['meters'] == [[1, [7, 8]], [2, [4, 4]]], q['clock']['meters']
        assert sorted(n['on'] for n in q['tracks'][0]['notes']) == [0.0, 3.0, 3.5]
        assert review_module._bar_contents(p['tracks'][0], c)[2][0] == (7, 8)   # a bar's contents carry its meter
        swung = copy.deepcopy(p)
        swung['tracks'][0]['performance']['swing'] = {'ratio': .6}
        rejects(lambda: validate(swung))
        for bad in ([[2, [3, 4]]], [[1, [4, 4]], [3, [3, 4]], [2, [5, 4]]], [[1, [3, 4]]]):
            wrong = copy.deepcopy(p)
            wrong['clock']['meters'] = bad
            rejects(lambda wrong=wrong: validate(wrong))
        plain = Clock(example())
        assert plain.uniform and plain.bar_beat(3) == 3 * plain.beats_per_bar and plain.place(5.5) == (2, 2.5)
        return {'bar_starts': c.bar_starts, 'time_signatures': len(sigs), 'passage_meters': q['clock']['meters']}
    def meters_read_in_their_own_bars():
        """0.12, B4, after Astra's review b012a: under `clock.meters` each reading takes a position in its own bar's meter
        and compares a bar only with bars of its meter, 3/4 apart from 6/8 (the melody's longest run, written downbeats,
        bar rhythms, returns and restatements, a clash's strong beat, a note on a beat over a chord, what moves in a
        static span); the blocks are laid run by run; a section left past a shortened piece is named by the validator."""
        from musiclib import blocks, profile, review as rv, views
        from musiclib.builder import Song

        def song(meters, sections, **extra):
            s = Song('Meter reading', sum(n for _, n in sections), tempo=120, meter=meters[0][1], meters=meters,
                     tail_seconds=2, **extra)
            for ident, count in sections:
                s.section(ident, count)
            return s, s.part('piano', 'melody', engine='soundfont', program=0)
        s, t = song([(1, (4, 4)), (2, (7, 8)), (3, (4, 4))], [('a', 3)])
        t.note(3, 1, 64, 1)
        t.note(3, 2, 65, 1)
        run = views.melody_rhythm(s.project)[0]['longest_run']
        assert run == {'beats': 2.0, 'seconds': 1.0, 'from_bar': 3, 'to_bar': 3}, run
        s, t = song([(1, (4, 4)), (3, (7, 8)), (4, (4, 4))], [('a', 5)])
        for k in range(1, 6):
            t.note(k, 1, 60 + k, .5)
        row = profile.part(s.project['tracks'][0], Clock(s.project), 5)
        assert (row['downbeat_onsets_pct'], row['offbeat_onsets_pct']) == (100.0, 0.0), row
        s, t = song([(1, (3, 4)), (2, (6, 8))], [('verse', 1), ('answer', 1)])
        for k in (1, 2):
            t.note(k, 1, 60, .5)
            t.note(k, 2, 64, .5)
        c = Clock(s.project)
        assert profile.part(s.project['tracks'][0], c, 2)['rhythm_repeat_pct'] == 0.0
        assert views.melody_rhythm(s.project, c)[0]['bar_rhythms'] == 2 and not rv.repetition(s.project, c)['literal_returns']
        eight = [(4, 4), (3, 4), (5, 4), (7, 8), (9, 8), (2, 4), (5, 8), (3, 8)]
        s, t = song(list(enumerate(eight, 1)), [('opening', 8)])
        for k in range(1, 9):
            t.note(k, 1, 60, .25)
            t.note(k, 1.5, 64, .25)
        c = Clock(s.project)
        assert profile.melody_in(profile.top_line(s.project['tracks'][0]['notes']), 0, c.total_beats, c)['bars_compared'] == 0
        s, t = song([(1, (4, 4)), (2, (3, 4))], [('a', 1), ('b', 1)])
        alto = s.part('alto', 'harmony', engine='soundfont', program=0)
        t.note(2, 1, 66, 1, id='down')
        alto.note(2, 1, 65, 1, id='under')
        t.note(2, 3, 64, 1, id='high')               # beat 3 of 3/4: no half-bar
        alto.note(2, 3, 63, 1, id='low')
        _, rows = rv.exposed(s.project, Clock(s.project))
        assert [(r['beat'], r['place']) for r in rows] == [(4.0, 'downbeat')], rows
        found = []
        for first in ((4, 4), (7, 8)):
            for beat in (1.5, 2):
                s, t = song([(1, first), (2, (4, 4))], [('pickup', 1), ('line', 1)])
                s.harmony(2, 1, 'C')
                t.note(2, beat, 61, .25, id='outside')
                found.append(rv.outside_chord(s.project, Clock(s.project))['count'])
        assert found == [0, 1, 0, 1], found         # off the beat in its bar, whatever the bar before it
        s, t = song([(1, (2, 4)), (2, (4, 4))], [('intro', 1), ('dance', 16)], style='electronic/techno')
        t.note(1, 1, 67, .75)
        for k in range(2, 18):
            t.note(k, 1, 60, .75)
        s.project['tracks'][0]['mix']['automation'] = [[0, 0], [38, 0], [58, -5]]
        spans = rv.repetition(s.project, Clock(s.project), processes_vary=True)['static_spans']
        assert spans and spans[0]['processes'] == ['piano: automation'] and spans[0]['still'] == [], spans
        m = [[1, [4, 4]], [2, [7, 8]], [3, [4, 4]]]
        line = blocks.bass(['C', 'F', 'G'], [4, 4], seed=3, figure='root', complexity=0, intensity=.5, low=28, high=52,
                           push='none', fills=0, meters=m)
        assert [n['on'] for n in line['notes']] == [0.0, 4.0, 7.5], line['notes']
        assert [r['meter'] for r in line['record']['runs']] == [[4, 4], [7, 8], [4, 4]]
        rejects(lambda: blocks.candidates(n=2, pool=2, block='bass', chords=['C', 'F', 'G'], meter=[4, 4], seed=3,
                                          figure='root', complexity=0, intensity=.5, low=28, high=52, push='none', meters=m))
        rejects(lambda: Song('Halves', 4, meters=[[2.5, (7, 8)]]))
        stale = example()
        stale['clock']['rubato'] = {'phrase_beats': 1}
        stale['clock']['bars'] = 1
        stale['clock']['tempo'] = stale['clock']['tempo'][:1]   # (its later tempo points would be named first)
        try:
            validate(stale)
            raise AssertionError('a section past a shortened piece validated')
        except ValueError as e:
            assert 'section' in str(e), e
        return {'outside_chord_counts': found, 'bass_roots': [n['on'] for n in line['notes']]}
    def performance_version_2():
        """0.12, C0: a version-2 project plays a copy made from the whole piece, with its record and a namespace in its
        raw key; version 1 plays itself with 0.11's key layout; the performance object and a part's defaults are checked."""
        from musiclib import perform
        from musiclib.render import synthesis_identity
        p = example()
        q = copy.deepcopy(p)
        q['performance'] = {'version': 2}
        validate(q)
        played, record = perform.effective(q)
        assert played is not q and played['tracks'] == q['tracks'] and record['version'] == 2 and .7 <= record['depth'] <= 1
        assert perform.effective(p) == (p, None)
        old = synthesis_identity(p, Clock(p), p['tracks'][0], {}, 'code')
        new = synthesis_identity(played, Clock(played), played['tracks'][0], {}, 'code', perform.identity(record, played['tracks'][0]['id']))
        assert 'performance' not in old and new['performance']['version'] == 2
        for bad in ({'version': 3}, {'version': True}, {'off': ['tempo', 'tempo']}, {'off': ['loud']}):
            wrong = copy.deepcopy(p)
            wrong['performance'] = bad
            rejects(lambda wrong=wrong: validate(wrong))
        wrong = copy.deepcopy(p)
        wrong['tracks'][0]['performance']['defaults'] = {'piano': 'no'}
        rejects(lambda: validate(wrong))
        # Astra's review b012a: the same switches in another order give one record; a `prepared: true` typed by hand has
        # no effect; effective.json says what its notes are and carries the meters; expression records what it baked
        from musiclib import expression
        from musiclib.builder import Song
        a, b = copy.deepcopy(q), copy.deepcopy(q)
        a['performance']['off'], b['performance']['off'] = ['strum', 'piano'], ['piano', 'strum']
        assert perform.effective(a)[1] == perform.effective(b)[1]
        typed = copy.deepcopy(q)
        typed['performance']['prepared'] = True
        rejects(lambda: validate(typed))   # only the shape a passage is written with (C0.1): a hand-typed true is refused
        assert not perform.prepared(typed)
        s = Song('Index', bars=3, tempo=120, tail_seconds=2, meters=[[2, (7, 8)], [3, (4, 4)]], performance={'version': 2})
        s.section('a', 3)
        gtr = s.part('gtr', role='harmony', engine='soundfont', program=25)
        kit = s.part('kit', role='drums', engine='drum_synth')
        for bar in (1, 2, 3):
            for pitch in (52, 56, 59):
                gtr.note(bar, 1, pitch, 1)
            kit.note(bar, 1, 42, .25)
        expression.apply(s.project, {'gtr': {'strum': 12}})
        assert [t['performance'].get('shaped') for t in s.project['tracks']] == [['strum'], ['cymbals']]
        validate(s.project)
        played2, record2 = perform.effective(s.project)
        made = perform.index(played2, Clock(played2), record2)
        assert made['clock']['meters'] == [[1, [4, 4]], [2, [7, 8]], [3, [4, 4]]] and made['clock']['bar_starts'] == [0.0, 4.0, 7.5, 11.5]
        assert made['notes_are'] and len(made['not_shown']) == 5 and len(made['parts'][0]['events']) == 9
        return {'depth': record['depth'], 'not_shown': len(made['not_shown'])}
    def conductor_line():
        """0.12, C1: under version 2 the effective copy gets the conductor's rubato spans (the final ritardando, the beat
        before each boundary, the lead's phrase ends, pushes to a phrase's highest note and before the plan's high point),
        kept by their order where they overlap, scaled by the depth, a push never past 300 BPM; none in a grid style but in a
        section the plan calls "free", none where the project writes its own rubato, switches tempo off or loops; a Surge
        swell part keeps one note length; the authored check refuses a push, the effective copy's allows it."""
        from musiclib import conductor, perform
        from musiclib.builder import Song

        def piece(style='pop/ballad', tempo=100, version=2, riser=False):
            s = Song('Conductor', bars=16, tempo=tempo, tail_seconds=2, style=style, **({'performance': {'version': 2}} if version == 2 else {}))
            s.section('verse', 8)
            s.section('chorus', 8)
            lead = s.part('lead', 'melody', engine='soundfont', program=73)
            for bar in range(1, 17):
                if bar % 4:
                    for beat, pitch in ((1, 64), (2, 67), (3, 69 if bar % 4 == 2 else 65), (4, 62)):
                        lead.note(bar, beat, pitch, 1, 80)
            if riser:
                r = s.part('riser', 'texture', engine='surge', surge={'preset': 'slowboat/fx/fm_riser', 'swell': True})
                r.note(2, 1, 60, 4, 80, id='r1')
                r.note(15, 1, 60, 4, 80, id='r2')
            s.project['plan'] = {'identity': 'x', 'high_point': {'section': 'chorus', 'means': 'y'}, 'sections': []}
            return s.project
        p = piece()
        q, record = perform.effective(p)
        spans = q['clock']['rubato']['spans']
        assert record['applied']['(piece)'][0].startswith('tempo (') and p['clock'].get('rubato') is None
        assert all(a2 >= b1 - 1e-9 for (_, b1, _), (a2, _, _) in zip(spans, spans[1:])), spans   # none overlaps another
        depth = record['depth']
        final = spans[-1]
        assert final[:2] == [56.0, 64.0] and abs(final[2] - (1 - .08 * depth)) < 1e-4, final        # two bars to 0.92
        assert [31.0, 32.0] in [s[:2] for s in spans] and any(abs(s[2] - (1 + .015 * depth)) < 1e-4 and s[:2] == [0.0, 6.0] for s in spans), spans
        assert not any(s[:2] == [24.0, 32.0] for s in spans)          # the push before the high point gave way
        validate(q, effective=True)
        rejects(lambda: validate(q))                                  # an author writes slowings only
        assert Clock(q).end > Clock(p).end
        orchestral = perform.effective(piece('orchestral/romantic'))[0]['clock']['rubato']['spans'][-1]
        assert orchestral[:2] == [48.0, 64.0] and abs(orchestral[2] - (1 - .2 * depth)) < 1e-4, orchestral   # four bars to 0.8
        grid = piece('electronic/house')
        assert 'grid style' in perform.effective(grid)[1]['skipped']['(piece)']['tempo']
        grid['plan']['sections'] = [{'section': 'chorus', 'feel': 'free'}]
        free = perform.effective(grid)[0]['clock']['rubato']['spans']
        assert free and all(s[0] >= 31.0 for s in free), free       # the free chorus alone (its boundary beat is the verse's)
        for change, why in ((lambda x: x['clock'].update(rubato={'final_beats': 2, 'final_ratio': .9}), 'its own'),
                            (lambda x: x['performance'].update(off=['tempo']), 'switched off'), (lambda x: x.update(loop={'start_bar': 0}), 'a loop')):
            other = piece()
            change(other)
            assert why in perform.effective(other)[1]['skipped']['(piece)']['tempo']
        assert perform.effective(piece(version=1)) [1] is None
        fast = perform.effective(piece(tempo=298))[0]['clock']['rubato']['spans']
        assert all(s[2] <= 300 / 298 + 1e-6 for s in fast), fast
        swell = piece(riser=True)
        sq, srec = perform.effective(swell)
        lengths = [Clock(sq).seconds(n['on'] + n['duration']) - Clock(sq).seconds(n['on']) for n in sq['tracks'][-1]['notes']]
        assert max(lengths) - min(lengths) <= .005 and 'swell' in srec['skipped']['riser']['tempo'], (lengths, srec['skipped'])
        return {'spans': len(spans), 'depth': depth, 'final': final}
    def swells_by_default():
        """0.12, C2: under version 2 a sustained part on a preset with two recorded dynamics or more takes the curve its
        performed velocities draw (the mode left at "take"); a part that writes its own dynamics, plays reversed or has the
        default switched off is left as written with its reason, a part on another bank is not concerned, version 1 is
        untouched; and (C0.1) a default that leaves its part invalid is dropped for that part, with the reason."""
        from musiclib import perform, swells
        from musiclib.builder import Song
        from musiclib.played import TPQ, performed
        bank = S['xf_bank']()

        def piece(version=2, **pad_fields):
            s = Song('Swells', bars=4, tempo=90, tail_seconds=2, **({'performance': {'version': 2}} if version == 2 else {}))
            s.section('a', 4)
            pad = s.part('pad', 'harmony', engine='soundfont', program=48)
            for k, v in enumerate((50, 70, 95, 60)):
                pad.note(1 + k, 1, 60, 4, v)
            s.project['tracks'][0].update(pad_fields)
            return s.project
        fonts = {'pad': {'path': str(bank)}}
        p = piece()
        q, record = perform.effective(p, fonts)
        perf = q['tracks'][0]['performance']
        expected = [[round(n['tick'] / TPQ, 6), n['velocity']] for n in sorted(performed(q['tracks'][0], Clock(q)), key=lambda n: n['tick'])]
        assert perf['dynamics'] == expected and 'dynamics_mode' not in perf, (perf.get('dynamics'), expected)
        assert any(x.startswith('swells (') for x in record['applied']['pad']), record
        validate(q, effective=True)
        written = piece()
        written['tracks'][0]['performance']['dynamics'] = [[0, 60], [8, 90]]
        assert perform.effective(written, fonts)[1]['skipped']['pad']['swells'] == 'its own dynamics are written'
        assert 'reversed' in perform.effective(piece(reverse=True), fonts)[1]['skipped']['pad']['swells']
        off = piece()
        off['performance']['off'] = ['swells']
        assert perform.effective(off, fonts)[1]['skipped']['pad']['swells'] == 'switched off'
        assert 'pad' not in perform.effective(piece(bank=1), fonts)[1]['applied']
        assert perform.effective(piece(version=1), fonts)[1] is None
        real = swells.apply
        def broken(played, t, fonts, clock, record, note, switched_off):
            t['performance']['dynamics'] = [[0, 300]]          # out of range: the part fails validation
            note(record, 'applied', t['id'], 'swells (broken on purpose)')
        swells.apply = broken
        try:
            q2, rec2 = perform.effective(piece(), fonts)
        finally:
            swells.apply = real
        assert q2['tracks'][0] == piece()['tracks'][0] and 'did not validate' in rec2['skipped']['pad']['defaults'], rec2
        # A sustained preset with one recorded dynamic, in a bank that records several for another (the piccolo of
        # vsco_extra): review --config describes it, never asks; a short articulation and a bank without layers are not.
        from musiclib import summary as sm
        from soundbank import build
        layer = {'dir': '.', 'template': 'x_{note}_{dyn}.wav', 'dynamics': ['p', 'f'], 'velocity': {'p': [1, 64], 'f': [65, 127]},
                 'keys': [55, 72], 'layer_levels_db': {'p': -9, 'f': 0}, 'envelope': {'attack': .005, 'release': .3}}
        two = bank.parent / 'xf_one_dynamic.sf2'
        if not two.is_file():
            build({'name': 'xf1', 'presets': [{'name': 'held', 'program': 48, 'layers': [layer], 'dynamic_layers': {'bank': 16}},
                                              {'name': 'Piccolo', 'program': 72, 'layers': [layer]},
                                              {'name': 'Piccolo staccato', 'program': 74, 'layers': [layer]},
                                              {'name': 'Concert Harp', 'program': 46, 'layers': [layer]},
                                              {'name': 'Glockenspiel', 'program': 9, 'layers': [layer], 'dynamic_layers': {'bank': 16}}]},
                  bank.parent / 'xf_source', two)
        mixed = piece()
        for tid, program in (('picc', 72), ('stac', 74), ('harp', 46), ('glock', 9)):
            t = copy.deepcopy(mixed['tracks'][0])
            t.update(id=tid, program=program)
            t['notes'] = [{**n, 'id': f'{tid}{k}'} for k, n in enumerate(t['notes'])]
            t['performance']['notes'] = {f'{tid}{k}': dict(mixed['tracks'][0]['performance']['notes'][n['id']]) for k, n in enumerate(mixed['tracks'][0]['notes'])}
            mixed['tracks'].append(t)
        validate(mixed)
        one = swells.single_dynamic(mixed, {t['id']: {'path': str(two)} for t in mixed['tracks']})
        assert one == [{'part': 'picc', 'preset': 'Piccolo'}], one          # not the staccato, the harp or the glockenspiel
        glock = next(t for t in mixed['tracks'] if t['id'] == 'glock')
        assert swells.eligible(glock, {'glock': {'path': str(two)}}) == (None, None), 'a struck instrument takes no curve, layered or not'
        assert swells.single_dynamic(mixed, {t['id']: {'path': str(bank.parent / 'xf_plain.sf2')} for t in mixed['tracks']}) == []
        told = sm.review({'title': 'Swells', 'tracks': [], 'sections': [], 'prompts': [], 'one_recorded_dynamic': one}, bank.parent)
        assert 'One recorded dynamic: picc (Piccolo). ' in told and 'not their tone' in told, told
        return {'points': len(perf['dynamics']), 'applied': record['applied']['pad'], 'one_recorded_dynamic': one}
    def piano_by_default():
        """0.12, C3: under version 2 a trusted piano preset is pedalled from the harmony (lifted at each change of symbol, a
        restatement none, pressed 60 ms later on the played clock, up at its last note-off) or, with no harmony, from each new
        lowest note; a melody part's top voice gains 8 steps over its chord unless the chord already differs by 8; a part
        with its own CC64, switched off, on another preset or in a grid style is left without a pedal."""
        from musiclib import perform
        from musiclib.builder import Song

        def piece(harmony=True, style=None, name='Grand Piano', role='melody', spread=False, own=False, off=False):
            s = Song('Piano', bars=4, tempo=80, tail_seconds=2, performance={'version': 2}, **({'style': style} if style else {}))
            s.section('a', 4)
            pn = s.part('pn', role, engine='soundfont', program=0)
            for bar, chord in ((1, (48, 52, 55, 64)), (2, (48, 52, 55, 67)), (3, (53, 57, 60, 69)), (4, (43, 47, 50, 67))):
                for k, pitch in enumerate(chord):
                    pn.note(bar, 1, pitch, 3.5, 60 + 4 * k if spread else 70)
            if harmony:
                for bar, symbol in ((1, 'C'), (2, 'C'), (3, 'F'), (4, 'G')):
                    s.harmony(bar, 1, symbol)
            if own:
                s.project['tracks'][0]['performance']['cc'] = [[0, 64, 127]]
            if off:
                s.project['performance']['off'] = ['piano']
            named = perform.preset_name
            perform.preset_name = lambda track, fonts: name
            try:
                return perform.effective(s.project, {})
            finally:
                perform.preset_name = named

        def pedal(q):
            return [e for e in q['tracks'][0]['performance'].get('cc', []) if e[1] == 64]
        q, record = piece()
        clock = Clock(q)
        events = pedal(q)
        assert [e[0] for e in events if e[2] == 0] == [0.0, 8.0, 12.0, 15.5], events            # C to C is no change
        for up, down in zip([e for e in events if e[2] == 0], [e for e in events if e[2] == 127]):
            assert abs(clock.seconds(down[0]) - clock.seconds(up[0]) - .06) < 1e-3, (up, down)
        tops = [q['tracks'][0]['performance']['notes'][n['id']]['velocity'] for n in q['tracks'][0]['notes'] if n['pitch'] in (64, 67, 69)]
        assert tops == [70 + round(8 * record['depth'])] * 4 and record['applied']['pn'][-1].startswith('piano ('), (tops, record)   # 8 steps times the depth (C6)
        validate(q, effective=True)
        q2 = piece(harmony=False)[0]
        assert [e[0] for e in pedal(q2) if e[2] == 0] == [0.0, 8.0, 12.0, 15.5]                  # new lowest notes: 48, 53, 43
        q3 = piece(spread=True)[0]
        assert all(q3['tracks'][0]['performance']['notes'][n['id']]['velocity'] < 78 for n in q3['tracks'][0]['notes'])  # already apart
        assert pedal(piece(name='Harpsichord')[0]) == [] and pedal(piece(style='electronic/house')[0]) == []
        q4 = piece(role='harmony')[0]
        assert pedal(q4) and all(e['velocity'] == 70 for e in q4['tracks'][0]['performance']['notes'].values())   # not a melody
        own = piece(own=True)
        assert pedal(own[0]) == [[0, 64, 127]] and 'its own pedal' in own[1]['skipped']['pn']['piano pedal']
        assert piece(off=True)[1]['skipped']['pn']['piano'] == 'switched off'
        return {'pedal_events': len(events), 'top_voice': tops[0]}
    def drums_by_default():
        """0.12, C5: under version 2 a drum machine or a trusted General MIDI kit plays its backbeat a hair late by style
        (rock and pop 4 ms, half-time rock 8 ms on beat 3, funk 3 ms, scaled by the depth) and, in rock and pop, its off-beat
        closed hi-hats 10 steps (by depth) under the others where a section's hats share one velocity; nothing in other
        styles or meters, on an untrusted kit, where switched off or where cymbals were shaped; a delay never brings a
        stroke within 15 ms of the next on its key (a drag right after the backbeat keeps it on time)."""
        from musiclib import kits, perform
        from musiclib.builder import Song

        def piece(style='rock/heavy-metal', half=False, drag=False, engine='drum_synth', shaped=None, off=False, accents=False, trusted=True):
            s = Song('Kit', bars=2, tempo=120, tail_seconds=2, performance={'version': 2}, style=style)
            s.section('a', 2)
            k = s.part('kit', 'drums', **({'engine': 'drum_synth'} if engine == 'drum_synth' else {'engine': 'soundfont', 'bank': 128, 'program': 0}))
            for bar in (1, 2):
                k.note(bar, 1, 36, .25, 100)
                for b in ((3,) if half else (2, 4)):
                    k.note(bar, b, 38, .25, 100)
                if drag:
                    k.note(bar, 2 + 1 / 32, 38, .1, 70)
                for e in range(8):
                    k.note(bar, 1 + e * .5, 42, .2, 90 if accents and e % 2 == 0 else 80)
            if shaped:
                s.project['tracks'][0]['performance']['shaped'] = shaped
            if off:
                s.project['performance']['off'] = ['drums']
            validate(s.project)
            named = perform.preset_name
            perform.preset_name = lambda track, fonts: 'Standard'
            try:
                return perform.effective(s.project, {'kit': {'sha256': kits.MS_BASIC if trusted else '0' * 64}} if engine != 'drum_synth' else {})
            finally:
                perform.preset_name = named

        def timing(q, key):
            kit = q['tracks'][0]
            return sorted((n['on'], kit['performance']['notes'][n['id']].get('timing_ms', 0)) for n in kit['notes'] if n['pitch'] == key)

        def hats(q):
            kit = q['tracks'][0]
            return sorted((n['on'], kit['performance']['notes'][n['id']]['velocity']) for n in kit['notes'] if n['pitch'] == 42)
        q, record = piece()
        depth = record['depth']
        assert all(abs(ms - 4 * depth) < 1e-3 for _, ms in timing(q, 38)), timing(q, 38)
        assert all(v == (80 - round(10 * depth) if on % 1 else 80) for on, v in hats(q)), hats(q)
        validate(q, effective=True)
        assert all(abs(ms - 8 * depth) < 1e-3 for _, ms in timing(piece(half=True)[0], 38))
        funk = piece('jazz/funk')[0]
        assert all(abs(ms - 3 * depth) < 1e-3 for _, ms in timing(funk, 38)) and all(v == 80 for _, v in hats(funk))
        assert all(ms == 0 for _, ms in timing(piece('electronic/house')[0], 38))
        assert all(abs(ms - 4 * depth) < 1e-3 for _, ms in timing(piece(engine='soundfont')[0], 38))   # a trusted GM kit
        dq = piece(drag=True)[0]
        dc, drag = Clock(dq), dict(timing(dq, 38))
        for main in (1.0, 5.0):                                       # a drag 1/32 beat (15.6 ms) after the backbeat
            gap = dc.seconds(main + 1 / 32) + drag[main + 1 / 32] / 1000 - dc.seconds(main) - drag[main] / 1000
            assert gap >= .015 - 1e-6 and drag[main] < 4 * depth - .5, (main, gap, drag)
        assert all(v == 80 for _, v in hats(piece(shaped=['cymbals'])[0])) and all(v in (80, 90) for _, v in hats(piece(accents=True)[0]))
        assert piece(off=True)[1]['skipped']['kit']['drums'] == 'switched off'
        assert 'General MIDI' in piece(engine='soundfont', trusted=False)[1]['skipped']['kit']['drums']   # an untrusted kit
        return {'backbeat_ms': round(4 * depth, 3), 'hat_steps': round(10 * depth)}
    def strum_default():
        """0.12, C4: under version 2 a guitar preset's chords of three notes or more are strummed (down on the beat, by
        pitch here), bounded so that no strummed note comes within 15 ms of the next attack on its key (narrowed, or the
        chord as written), validation passing; a reversed part, one expression strummed, and one switched off are skipped
        with their reasons; a version-1 project is untouched."""
        from musiclib import perform
        from musiclib.builder import Song
        s = Song('Strums', bars=2, tempo=147, tail_seconds=2, performance={'version': 2})
        s.section('a', 2)
        g = s.part('gtr', role='harmony', engine='soundfont', program=25)
        for beat in (1, 2, 3, 4):
            for pitch in (40, 47, 52, 56, 59, 64):
                g.note(1, beat, pitch, .4)
        g.note(1, 1.125, 64, .1, id='again')          # the top note again a 32nd after the first chord
        p = s.project
        named = perform.preset_name
        perform.preset_name = lambda track, fonts: 'Steel String Guitar'
        try:
            q, record = perform.effective(p, {}, None)
            validate(q)
            applied = record['applied']['gtr'][0]
            assert applied.startswith('strum (4 chords, 1 narrowed, 0 as written)'), applied
            perf = q['tracks'][0]['performance']['notes']
            first = sorted((n['pitch'], perf[n['id']]['timing_ms']) for n in q['tracks'][0]['notes'] if n['on'] == 0)
            assert first[0][1] == 0 and all(a[1] < b[1] for a, b in zip(first, first[1:])), first
            clock = Clock(q)
            top = clock.seconds(0) + first[-1][1] / 1000
            assert clock.seconds(.125) - top >= .015 - 1e-9, (top, clock.seconds(.125))
            # a pitch a key_map sends to the top note's key is that key's next attack too (Astra's review b012c)
            aliased = copy.deepcopy(p)
            next(n for n in aliased['tracks'][0]['notes'] if n['id'] == 'again')['pitch'] = 66
            aliased['tracks'][0]['key_map'] = {'66': 64}
            _, rec = perform.effective(aliased, {}, None)
            assert rec['applied']['gtr'][0].startswith('strum (4 chords, 1 narrowed'), rec['applied']
            for change, reason in ((lambda t: t.__setitem__('reverse', True), 'reversed'),
                                   (lambda t: t['performance'].__setitem__('shaped', ['strum']), 'expression'),
                                   (lambda t: t['performance'].__setitem__('defaults', {'strum': False}), 'switched off')):
                r = copy.deepcopy(p)
                change(r['tracks'][0])
                _, rec = perform.effective(r, {}, None)
                assert not rec['applied'].get('gtr') and reason in rec['skipped']['gtr']['strum'], rec   # (the piece's tempo line is the conductor's)
            plain = copy.deepcopy(p)
            plain.pop('performance')
            assert perform.effective(plain, {}, None) == (plain, None)
        finally:
            perform.preset_name = named
        return {'applied': applied, 'top_string_ms': first[-1][1]}
    def vocabulary_shortlist():
        """0.12, D0 and D3: the vocabulary file passes its checker; the checker refuses an entry without a stable id, kind,
        function, styles of the maps, a documented one without its pages, a chosen one with a source, an id used twice,
        an unknown family and a gap without its place; the short list takes a style's own entries and those for every
        style of its family, filtered by function and kind, in an order the seed draws (two seeds, two first entries; one
        seed, one list), interleaved so that its first entries cover different functions; a family with none says so; an
        unknown style is refused with the lists."""
        import vocabulary
        assert vocabulary.check(vocabulary.load()) == [], vocabulary.check(vocabulary.load())
        src = {'author': 'A. Author', 'year': 2001, 'title': 'A Book', 'pages': '10-12'}

        def entry(name, kind, function, styles=('*',), documented=True):
            e = {'id': f'rock.{kind}.{name}', 'kind': kind, 'function': function, 'name': name.replace('-', ' '),
                 'what': 'what it does.', 'when': 'when it fits.', 'turn': ['reharmonized'], 'styles': list(styles)}
            return {**e, 'status': 'documented', 'source': src} if documented else {**e, 'status': 'choice', 'source': None, 'why': 'ours'}
        rows = [entry('pedal-lift', 'device', 'lift'), entry('drop-out', 'texture', 'suspend'), entry('pre-chorus-climb', 'progression', 'lift'),
                entry('flat-seven', 'cadence', 'arrive', documented=False), entry('half-time', 'rhythm', 'drive', ['rock/punk']),
                entry('doom-plod', 'rhythm', 'darken', ['rock/doom']), entry('octave-riff', 'voicing', 'drive'), entry('stop-time', 'rhythm', 'suspend')]
        data = {'version': 1, 'families': {'rock': {'entries': rows, 'gaps': [{'looked_for': 'a cadence table', 'where': 'the guides read'}]}}}
        assert vocabulary.check(data) == [], vocabulary.check(data)
        for change, said in (({'id': 'rock.device.Pedal Lift'}, 'id is'), ({'kind': 'riff'}, 'kind is one of'), ({'function': 'build'}, 'function is one of'),
                             ({'styles': ['rock/nope']}, 'styles is'), ({'source': {**src, 'pages': ''}}, 'pages'), ({'turn': []}, 'turn lists'),
                             ({'status': 'choice'}, 'source null'), ({'colour': 'red'}, "unknown field 'colour'"),
                             ({'styles': ['jazz/swing']}, 'of the family rock')):   # (b012c: a borrowed style of another family passed)
            bad = {'version': 1, 'families': {'rock': {'entries': [{**rows[0], **change}], 'gaps': []}}}
            assert any(said in m for m in vocabulary.check(bad)), (change, vocabulary.check(bad))
        assert any('used twice' in m for m in vocabulary.check({'version': 1, 'families': {'rock': {'entries': [rows[0], rows[0]]}}}))
        assert any('not a family' in m for m in vocabulary.check({'version': 1, 'families': {'polka': {'entries': []}}}))
        assert any('gap 1' in m for m in vocabulary.check({'version': 1, 'families': {'rock': {'gaps': [{'looked_for': 'x'}]}}}))
        punk = vocabulary.shortlist('rock/punk', seed=1, data=data)
        ids = [e['id'] for e in punk['entries']]
        assert punk['total'] == 7 and 'rock.rhythm.doom-plod' not in ids and 'rock.rhythm.half-time' in ids, ids   # doom's own left out
        assert len({e['function'] for e in punk['entries'][:4]}) == 4, punk['entries'][:4]                         # spread by function
        assert punk == vocabulary.shortlist('rock/punk', seed=1, data=data)
        firsts = {vocabulary.shortlist('rock/punk', seed=s, data=data)['entries'][0]['id'] for s in range(1, 9)}
        assert len(firsts) >= 3, firsts
        assert [e['id'] for e in vocabulary.shortlist('rock', function='suspend', data=data)['entries']] == ['rock.rhythm.stop-time', 'rock.texture.drop-out']
        assert [e['kind'] for e in vocabulary.shortlist('rock', kind='rhythm', data=data)['entries']] == ['rhythm'] * 3
        assert len(vocabulary.shortlist('rock', limit=2, data=data)['entries']) == 2 and punk['gaps'] == ['a cadence table']
        none = vocabulary.shortlist('jazz/swing', data=data)
        assert none['entries'] == [] and 'no entry for the jazz family' in none['reason'], none
        told = vocabulary.summary(punk)
        assert 'vocab:<id>' in told and 'Not documented here (1: looked for, with why): a cadence table.' in told and "the skill's choice: ours" in told, told
        for args, said in ((('rock/nope',), 'neither a family nor a style entry'), (('rock',), 'whole number from 1 to 50')):
            try:
                vocabulary.shortlist(*args, limit=0 if args == ('rock',) else 12, data=data)
            except ValueError as e:
                assert said in str(e), e
            else:
                raise AssertionError(args)
        import subprocess
        import sys
        gone = subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / 'vocabulary_check.py'), str(work / 'no_vocabulary_here.json')],
                              capture_output=True, text=True, encoding='utf-8')
        assert gone.returncode == 2 and 'no such file' in gone.stderr, (gone.returncode, gone.stdout, gone.stderr)   # (b012c: an absent file was valid)
        return {'first_entries': sorted(firsts), 'punk': ids[:4]}
    def planned_arc():
        """0.12, D4: a plan section's intensity (0-1) is validated; after a round's render, the planned arc stands beside
        each section's measured level: the high point is every section with the largest intensity, and a section planned
        lower is named where it measures 1 dB or more above the quietest high point; a section without an intensity is
        left out, one not measured is listed so, and a plan without intensities gives nothing.  A description only."""
        from musiclib import plan, summary as sm
        from musiclib.builder import Song
        s = Song('Arc', bars=8, tempo=100, tail_seconds=2)
        for name in ('verse', 'bridge', 'chorus', 'coda'):
            s.section(name, 2)
        s.part('pn', 'harmony', engine='soundfont', program=0).note(1, 1, 60, 1, 70)
        p = s.project
        p['plan'] = {'identity': 'x', 'sections': [{'section': 'verse', 'intensity': 0.3}, {'section': 'bridge', 'intensity': 0.6},
                                                   {'section': 'chorus', 'intensity': 1}, {'section': 'coda'}]}
        validate(p)
        report = {'sections': [{'id': 'verse', 'rms_dbfs': -24.0}, {'id': 'bridge', 'rms_dbfs': -17.5}, {'id': 'chorus', 'rms_dbfs': -18.8},
                               {'id': 'coda', 'rms_dbfs': -30.0}]}
        a = plan.arc(p, report)
        assert a['high_point'] == ['chorus'] and [x['section'] for x in a['sections']] == ['verse', 'bridge', 'chorus'], a
        assert a['louder_than_high_point'] == [{'section': 'bridge', 'intensity': 0.6, 'rms_dbfs': -17.5, 'above_db': 1.3}], a
        p['plan']['sections'][1]['intensity'] = 1                    # two high points: the quieter one is the measure
        b = plan.arc(p, report)
        assert b['high_point'] == ['bridge', 'chorus'] and b['louder_than_high_point'] == [], b
        assert plan.arc(p, {'sections': [{'id': 'verse', 'rms_dbfs': -24.0}]})['not_measured'] == ['bridge', 'chorus']
        assert plan.arc(p, None) == {'note': 'no render', 'kind': 'description'}
        line = sm.arc(a)
        assert line.startswith('Arc, each section\'s planned intensity beside its level (RMS): verse 0.3 at -24.0 dBFS') and 'bridge (+1.3 dB)' in line, line
        for e in p['plan']['sections']:
            e.pop('intensity', None)
        assert plan.arc(p, report) is None
        for wrong in (1.5, -0.1, True, 'high'):
            q = copy.deepcopy(p)
            q['plan']['sections'][0]['intensity'] = wrong
            try:
                validate(q)
            except ValueError as e:
                assert 'intensity: a number from 0 to 1' in str(e), e
            else:
                raise AssertionError(wrong)
        return {'louder': a['louder_than_high_point'][0]['above_db']}
    def fixes_of_review_b012c():
        """Astra's review b012c, each finding's case that runs without banks: the conductor's line is withdrawn, and said,
        where it would leave the copy invalid (a piece of 30 minutes made longer); two Surge swell parts keep one length
        whatever their order; the final ritardando of a free coda stays out of the grid section before it; the piano's
        pedal is never caught on a grid section's first beat and is up when the last key is released as played; a passage
        keeps the notes a held pedal sounds across its cut; a passage's round robin draws as the piece's; a recut, a solo and
        a revision keep the passage's written score with it, and a comparison of passages reads that score; a passage
        carries its piece's record; expression.apply leaves no refused pair of strikes on a key; a comment does not anchor
        the change clip; an unwritten planned high point stays the arc's high point; the hexatonic pole moves three notes."""
        import subprocess
        import sys
        from excerpt import extract, extract_played, recut
        from musiclib import audition as audition_module, compare as compare_module, expression, perform, piano, plan as plan_module, surge, variation
        from musiclib.builder import Song
        from musiclib.played import TPQ, Clock as PlayedClock, performed
        SCRIPTS = Path(__file__).resolve().parents[1]

        # 2: a piece of exactly 30 minutes, whose final ritardando would make it longer: the line is withdrawn, and said
        s = Song('Half an hour', 450, tempo=60, style='pop/ballad', performance={'version': 2}, tail_seconds=2)
        s.section('all', 450)
        pad = s.part('pad', 'harmony', engine='soundfont', program=48)
        for bar in range(1, 451, 4):
            pad.note(bar, 1, 60, 4, 70)
        long_piece = s.project
        validate(long_piece)
        played, record = perform.effective(long_piece)
        assert 'rubato' not in played['clock'] and 'withdrawn' in record['skipped']['(piece)']['tempo'], record['skipped']
        validate(played, effective=True)

        # 3: two Surge swell parts, in either order, each keep one length of note
        s = Song('Risers into the verse and chorus', 8, tempo=96, style='pop/ballad', performance={'version': 2}, tail_seconds=2)
        for name in ('intro', 'verse', 'chorus', 'outro'):
            s.section(name, 2)
        for name, bars in (('verse_and_chorus', (2, 4)), ('fill_and_echo', (2, 5))):
            part = s.part(name, 'texture', engine='surge', surge={'preset': 'slowboat/fx/fm_riser', 'swell': True})
            for b in bars:
                part.note(b, 1, 60, 4, 83)
        for order in ((0, 1), (1, 0)):
            test = copy.deepcopy(s.project)
            test['tracks'] = [test['tracks'][i] for i in order]
            q, _ = perform.effective(test)
            for t in q['tracks']:
                surge.swell_length(q, t)          # raises where the lengths differ by more than 5 ms

        # 4: a grid verse into a one-bar free coda: no span of the line reaches back into the verse
        s = Song('Grid then free', 4, tempo=120, style='pop/ballad', performance={'version': 2}, tail_seconds=2)
        s.section('verse', 3)
        s.section('coda', 1)
        lead = s.part('lead', 'melody', engine='soundfont', program=73)
        for bar in range(1, 5):
            for beat in (1, 2, 3, 4):
                lead.note(bar, beat, 64 + beat, 1, 80)
        s.project['plan'] = {'sections': [{'section': 'verse', 'feel': 'grid'}, {'section': 'coda', 'feel': 'free'}]}
        q, _ = perform.effective(s.project)
        spans = (q['clock'].get('rubato') or {}).get('spans') or []
        assert spans and all(a >= 12 - 1e-9 for a, _, _ in spans), spans

        # 5: a pickup a 32nd before a grid section is not caught on its first beat; a gated close lifts the pedal at its release
        s = Song('Pickup into the grid', 4, tempo=120, style='pop/ballad', performance={'version': 2}, tail_seconds=2)
        s.section('a', 2)
        s.section('b', 2)
        keys = s.part('keys', 'harmony', engine='soundfont', program=0)
        for bar, low in ((1, 48), (2, 50)):
            for pitch in (low, low + 7, low + 16):
                keys.note(bar, 1, pitch, 3.5, 70)
        keys.note(2, 4.875, 43, .125, 70, id='pickup')
        for pitch in (45, 52, 60):
            keys.note(3, 1, pitch, 2, 70)
        keys.note(4, 1, 47, 2, 70, id='close')
        keys.track['performance']['notes']['close']['gate'] = .5
        s.project['plan'] = {'sections': [{'section': 'b', 'feel': 'grid'}]}
        events = piano.pedal(s.project, keys.track, PlayedClock(s.project))
        assert not any(b >= 8 - 1e-9 and v == 127 for b, _, v in events), events
        s.project['plan'] = {}
        events = piano.pedal(s.project, keys.track, PlayedClock(s.project))
        assert events[-1] == [13.0, 64, 0] and not any(b > 13 + 1e-9 for b, _, _ in events), events   # released at 12 + 2 x .5
        keys.track['performance']['notes']['close']['gate'] = 1.05   # a last key released after the piece's end: lifted at it
        next(n for n in keys.track['notes'] if n['id'] == 'close')['duration'] = 4
        events = piano.pedal(s.project, keys.track, PlayedClock(s.project))
        assert events[-1] == [16.0, 64, 0], events

        # 6: notes a held pedal sounds across the cut are in the passage (re-attacked there, as any note held across it)
        s = Song('Held by the pedal', 4, tempo=120, tail_seconds=2)
        s.section('all', 4)
        keys = s.part('keys', 'harmony', engine='soundfont', program=0)
        for k, pitch in enumerate((60, 64, 67, 72)):
            keys.note(1, 1 + k * .5, pitch, .5, 70, id=f'held{k}')
        keys.note(3, 1, 65, 1, 70, id='later')
        keys.track['performance']['cc'] = [[0, 64, 127], [10, 64, 0]]
        cut = extract(s.project, 2, 2)
        assert {n['id'] for n in cut['tracks'][0]['notes']} == {'held0', 'held1', 'held2', 'held3', 'later'}, cut['tracks'][0]['notes']
        keys.track['performance']['cc'] = [[0, 64, 127], [3, 64, 0]]           # lifted before the cut: they end there
        cut = extract(s.project, 2, 2)
        assert {n['id'] for n in cut['tracks'][0]['notes']} == {'later'}

        # 7: a passage's repeated notes draw their recordings as the piece's do (its first tick and the attacks before it)
        s = Song('Repeated', 8, tempo=120, performance={'version': 2}, tail_seconds=2)
        s.section('all', 8)
        rep = s.part('rep', 'texture', engine='soundfont', program=11)
        for bar in range(1, 9):
            for k in range(8):
                rep.note(bar, 1 + k * .5, 60 + (k % 2) * 7, .25, 80)
        rep.track['performance']['round_robin'] = True
        piece = s.project
        fake = {k: frozenset({k}) for k in range(40, 90)}
        whole, _ = perform.effective(piece)
        notes = performed(next(t for t in whole['tracks'] if t['id'] == 'rep'), PlayedClock(whole))
        drawn = dict(zip((n['id'] for n in notes), variation.round_robin_shifts(notes, fake)))
        passage = extract_played(piece, 3, 4)
        prep = passage['performance']['prepared']
        assert prep['start_tick'] == round(8 * TPQ) and prep['repeats']['rep'] and 'record' in prep and 'tempos' in prep
        inner = performed(next(t for t in passage['tracks'] if t['id'] == 'rep'), PlayedClock(passage))
        again = variation.round_robin_shifts(inner, fake, offset=prep['start_tick'], history=prep['repeats']['rep'])
        assert all(drawn[n['id']] == x for n, x in zip(inner, again)), [(n['id'], drawn[n['id']], x) for n, x in zip(inner, again) if drawn[n['id']] != x]
        assert sum(map(bool, again)) > 0

        # 9 and 11: a recut keeps its written score, place and draws; a solo keeps only its part there; the record goes with it
        again_cut = recut(passage, 2, 1)
        p2 = again_cut['performance']['prepared']
        assert (p2['first_bar'], p2['bars'], p2['authored']['clock']['bars']) == (4, 1, 1) and p2['start_tick'] == round(12 * TPQ), p2
        assert perform.passage_record(again_cut)['passage'] == {'first_bar': 4, 'bars': 1, 'note': 'cut from the whole piece as it plays: no default is applied again'}
        s2 = copy.deepcopy(piece)
        s2['tracks'].append({**copy.deepcopy(s2['tracks'][0]), 'id': 'other'})
        both = extract_played(s2, 3, 2)
        audition_module.alone(both, 'rep')
        assert [t['id'] for t in both['tracks']] == ['rep'] == [t['id'] for t in both['performance']['prepared']['authored']['tracks']]
        validate(both)
        saved = work / 'b012c_passage.json'
        save_json(saved, passage)
        first = passage['performance']['prepared']['authored']['tracks'][0]['notes'][0]['id']
        run = subprocess.run([sys.executable, str(SCRIPTS / 'studio.py'), 'revise', str(saved), '--track', 'rep', '--note', first, '--pitch', '62',
                              '--output', str(work / 'b012c_revised.json')], capture_output=True, text=True, encoding='utf-8')
        assert run.returncode == 0, run.stderr
        revised = json.loads((work / 'b012c_revised.json').read_text(encoding='utf-8'))
        assert next(n for n in revised['performance']['prepared']['authored']['tracks'][0]['notes'] if n['id'] == first)['pitch'] == 62

        # 10: two passages whose pieces differ only in title compare with no note edit (the strum and the line are defaults)
        retitled = copy.deepcopy(piece)
        retitled['title'] = 'Repeated, renamed'
        a, b = extract_played(piece, 3, 2), extract_played(retitled, 3, 2)
        changes = compare_module.project_changes(compare_module.written_score(a), compare_module.written_score(b))
        assert 'tracks' not in changes and not any(k.startswith('track') for k in changes), changes

        # 12: an opening grace a 32nd before its note on one key, seed 71: expression.apply leaves it valid
        s = Song('Opening turn', 2, tempo=120, performance={'version': 2}, tail_seconds=2)
        s.section('verse', 2)
        t = s.part('piano', 'harmony', engine='soundfont', program=0)
        for ident, pos, pitch in (('anchor', 1 / 32, 64), ('step', 1, 67), ('rise', 2, 69)):
            t.note(1, 1 + pos, pitch, .125, 82, id=ident)
        t.note(1, 1, 64, 1 / 32, 65, id='grace')
        shaped = expression.apply(s.project, seed=71, drift='time')
        validate(s.project)
        assert set(shaped['piano'].get('written_timing') or []) == {'grace', 'anchor'}, shaped['piano']

        # 13: a comment added at bar 1 does not anchor the change clip there; the repitch at bar 7 does
        s = Song('The pencilled repeat', 8, tempo=120, tail_seconds=2)
        s.section('verse', 8)
        t = s.part('keys', 'melody', engine='soundfont', program=0)
        for bar in range(1, 9):
            t.note(bar, 1, (60, 64, 67, 72)[(bar - 1) % 4], 1, 83, id=f'n{bar}')
        before, after = s.project, copy.deepcopy(s.project)
        after['tracks'][0]['notes'][0]['comment'] = 'This figure returns in the last phrase.'
        after['tracks'][0]['notes'][6]['pitch'] += 2
        assert compare_module.changed_place(before, after) == (7, 1)

        # 14: a coda planned at 1.0 and not written yet stays the high point; nothing is louder than an unmeasured one
        pj = example()
        pj['plan'] = {'sections': [{'section': s['id'], 'intensity': .8} for s in pj['sections']] + [{'section': 'coda', 'intensity': 1.0}]}
        report = {'sections': [{'id': s['id'], 'rms_dbfs': -20.0 + k} for k, s in enumerate(pj['sections'])]}
        arc = plan_module.arc(pj, report)
        assert arc['high_point'] == ['coda'] and arc['not_in_piece'] == ['coda'] and 'coda' in arc['not_measured'] and arc['louder_than_high_point'] == [], arc

        # 15: the hexatonic pole moves all three notes
        import vocabulary
        entry = next(e for e in vocabulary.load()['families']['orchestral']['entries'] if e['id'] == 'orchestral.progression.neo-riemannian')
        assert 'all three (hexatonic pole' in entry['what'] and 'two (slide, nebenverwandt)' in entry['what']
        strummed = None
        if config:
            # 8, with the banks: a sound auditioned on a saved passage plays the guitar part as written (no strum the piece
            # gave the guitar), and a Surge sound takes the piece's tempo (the passage starts where the piece is at 80)
            from excerpt import fonts_of
            from musiclib import audio
            cfg = audio.load_config(config)
            s = Song('Strummed then slower', 8, tempo=140, style='pop/ballad', performance={'version': 2}, tail_seconds=2)
            s.section('all', 8)
            gtr = s.part('gtr', 'rhythm', engine='soundfont', program=25)
            for bar in range(1, 9):
                for beat in (1, 3):
                    for pitch in (52, 55, 59, 64):
                        gtr.note(bar, beat, pitch, 1.5, 80)
            s.project['clock']['tempo'] = [[0, 140], [20, 80]]
            whole = s.project
            cut = extract_played(whole, 6, 2, fonts_of(whole, cfg), cfg)
            moved = [n for n in cut['tracks'][0]['notes'] if cut['tracks'][0]['performance']['notes'][n['id']].get('timing_ms', 0)]
            assert moved, 'the guitar is strummed in the passage, as in the piece'
            strummed = len(moved)
            q = copy.deepcopy(cut)
            part, _ = audition_module.substitute_prepared(q, 'gtr', ('synth', 'fm_bell'), cfg)
            assert not any(part['performance']['notes'][n['id']].get('timing_ms', 0) for n in part['notes']), 'the bell plays the guitar part as written'
            q = copy.deepcopy(cut)
            part, _ = audition_module.substitute_prepared(q, 'gtr', ('surge', 'juno_60_strings'), cfg)
            assert part['surge']['tempo_bpm'] == 140.0 == cut['performance']['prepared']['tempos']['gtr'], part['surge']
            validate(q)
        return {'withdrawn': record['skipped']['(piece)']['tempo'][:40], 'coda_spans': len(spans), 'repeats_drawn': sum(map(bool, again)),
                'strummed_in_passage': strummed}

    def fixes_of_review_b012d():
        """Astra's review b012d, each finding's case that runs without banks: a Surge swell part of unequal lengths no longer
        holds the conductor in a loop; a solo of a ducked part keeps its written score valid; the pedal's last lift is the
        last key's release as played across a change of tempo, and a long gate does not hold the pedal into a grid
        section; a passage's round-robin draws are in its parts' cache keys; a chord re-attacked at the cut is no attack
        for the chord after it; review reads a prepared passage's written score."""
        from excerpt import extract_played
        from musiclib import audition as audition_module, perform, piano, variation
        from musiclib.builder import Song
        from musiclib.played import Clock as PlayedClock, TPQ, performed
        from musiclib.render import synthesis_identity
        from musiclib.review import review

        # 2: a swell part with one- and two-second notes under the conductor's line: effective() returns
        s = Song('Uneven swells', 4, tempo=120, style='pop/ballad', performance={'version': 2}, tail_seconds=2)
        s.section('all', 4)
        lead = s.part('lead', 'melody', engine='soundfont', program=73)
        for bar in range(1, 5):
            lead.note(bar, 1, 64, 2, 80)
        rise = s.part('rise', 'texture', engine='surge', surge={'preset': 'slowboat/fx/fm_riser', 'swell': True})
        rise.note(1, 1, 60, 2, 80)
        rise.note(3, 1, 60, 4, 80)
        q, record = perform.effective(s.project)
        assert 'tempo' in (record['skipped'].get('rise') or {}) or not q['clock'].get('rubato'), record

        # 3: a solo of a ducked bass from a prepared passage: its written score drops the duck with the kick
        s = Song('Ducked', 4, tempo=120, style='rock/alternative', performance={'version': 2}, tail_seconds=2)
        s.section('all', 4)
        kick = s.part('kick', 'drums', engine='drum_synth')
        bass = s.part('bass', 'bass', engine='soundfont', program=33)
        for bar in range(1, 5):
            kick.note(bar, 1, 36, .25, 100)
            bass.note(bar, 1, 40, 1, 90)
        bass.track['mix']['duck'] = {'by': 'kick', 'depth_db': 6}
        validate(s.project)
        cut = extract_played(s.project, 2, 2)
        audition_module.alone(cut, 'bass')
        cut['tracks'][0]['mix'].pop('duck', None)
        validate(cut)

        # 4: the last lift at the last key's release as played, across 120 to 60 BPM; a long gate lifts at a grid section
        s = Song('Slower close', 4, tempo=120, style='pop/ballad', performance={'version': 2}, tail_seconds=2)
        s.section('a', 4)
        keys = s.part('keys', 'harmony', engine='soundfont', program=0)
        for bar, low in ((1, 48), (2, 50), (3, 52)):
            for pitch in (low, low + 7, low + 16):
                keys.note(bar, 1, pitch, 3.5, 70)
        keys.note(4, 1, 45, 4, 70, id='last')
        keys.track['performance']['notes']['last']['gate'] = .5
        s.project['clock']['tempo'] = [[0, 120], [13, 60]]
        clock = PlayedClock(s.project)
        events = piano.pedal(s.project, keys.track, clock)
        release = max(n['end_tick'] for n in performed(keys.track, clock)) / TPQ
        assert abs(events[-1][0] - release) < 1e-6 and events[-1][2] == 0, (events[-1], release)
        s = Song('Gate into the grid', 4, tempo=120, style='pop/ballad', performance={'version': 2}, tail_seconds=2)
        s.section('a', 2)
        s.section('b', 2)
        keys = s.part('keys', 'harmony', engine='soundfont', program=0)
        for bar, low in ((1, 48), (2, 50)):
            for pitch in (low, low + 7, low + 16):
                keys.note(bar, 1, pitch, 4, 70, id=f'k{bar}_{pitch}')
        for pitch in (50, 57, 66):
            keys.track['performance']['notes'][f'k2_{pitch}']['gate'] = 1.25
        s.project['plan'] = {'sections': [{'section': 'b', 'feel': 'grid'}]}
        events = piano.pedal(s.project, keys.track, PlayedClock(s.project))
        assert [8.0, 64, 0] in events and not any(b > 8 + 1e-9 and v == 127 for b, _, v in events), events

        # 5 and 6: a round-robin part's cache key reads the passage's draws; a chord re-attacked at the cut is no attack
        s = Song('Held chord', 4, tempo=120, performance={'version': 2}, tail_seconds=2)
        s.section('all', 4)
        rr = s.part('rr', 'harmony', engine='soundfont', program=0)
        for k, pitch in enumerate((60, 64, 67)):
            rr.note(1, 4, pitch, 1.5, 80, id=f'held{k}')          # sounds across the cut at bar 2
            rr.note(2, 1.5, pitch, .5, 80, id=f'answer{k}')       # the same chord half a beat after the cut
        rr.track['performance']['round_robin'] = True
        piece = s.project
        cut = extract_played(piece, 2, 1)
        prep = cut['performance']['prepared']
        assert sorted(prep['again'].get('rr', [])) == ['held0', 'held1', 'held2'], prep.get('again')
        fake = {k: frozenset({k}) for k in range(40, 90)}
        whole, _ = perform.effective(piece)
        notes = performed(next(t for t in whole['tracks'] if t['id'] == 'rr'), PlayedClock(whole))
        drawn = dict(zip((n['id'] for n in notes), variation.round_robin_shifts(notes, fake)))
        inner = performed(next(t for t in cut['tracks'] if t['id'] == 'rr'), PlayedClock(cut))
        again = variation.round_robin_shifts(inner, fake, offset=prep['start_tick'], history=prep['repeats'].get('rr'), again=prep['again']['rr'])
        got = dict(zip((n['id'] for n in inner), again))
        assert all(got[i] == drawn[i] for i in got if i.startswith('answer')), (got, drawn)
        part = next(t for t in cut['tracks'] if t['id'] == 'rr')
        key = lambda q: json.dumps(synthesis_identity(q, PlayedClock(q), next(t for t in q['tracks'] if t['id'] == 'rr'), {}, 'r'), sort_keys=True, default=str)
        other = copy.deepcopy(cut)
        other['performance']['prepared']['repeats'] = {'rr': {'60': -0.9}}
        assert key(cut) != key(other) and 'passage_draws' in key(cut)

        # 11: review reads a prepared passage's written score, with the passage's own decisions
        extra = copy.deepcopy(cut)
        extra['tracks'][0]['notes'].append({'id': 'only_played', 'on': 0.0, 'duration': .5, 'pitch': 48})
        extra['tracks'][0]['performance']['notes']['only_played'] = {'velocity': 70}
        read = review(extra, work / 'b012d_review')
        counted = next(t for t in read['tracks'] if t.get('id') == 'rr')
        written = len(next(t for t in prep['authored']['tracks'] if t['id'] == 'rr')['notes'])
        assert counted.get('notes') == written, (counted, written)
        return {'again': prep['again'], 'pedal_last': events[-1]}

    def fixes_of_review_b012e():
        """Astra's review b012e, each finding's case that runs without banks: a default that cannot be drawn for a part
        leaves that part as written instead of stopping the copy; a passage keeps a note written to end at its cut whose
        gate and the pedal carry it over; a passage of a saved passage draws its round robin as the piece does; a guitar
        auditioned on a saved bar strums by its place in the piece (7/8 here); a kit written with `drums` and no bank is
        read as the drum bank's kit it plays."""
        from excerpt import extract, extract_played, recut
        from musiclib import kits, perform, swells, variation
        from musiclib.builder import Song
        from musiclib.played import Clock as PlayedClock, TPQ, performed

        # 1: a default that raises for one part leaves it as written, said, and the copy goes on
        s = Song('A refusing default', 2, tempo=120, style='pop/ballad', performance={'version': 2}, tail_seconds=2)
        s.section('all', 2)
        a = s.part('a', 'melody', engine='soundfont', program=73)
        b = s.part('b', 'harmony', engine='soundfont', program=48)
        for bar in (1, 2):
            a.note(bar, 1, 64, 2, 80)
            b.note(bar, 1, 55, 4, 70)
        real = swells.apply

        def refuse(played, t, *rest):
            if t['id'] == 'b':
                raise ValueError('b: a collision as played')
            return real(played, t, *rest)
        swells.apply = refuse
        try:
            q, record = perform.effective(s.project)
        finally:
            swells.apply = real
        assert 'could not be drawn' in record['skipped']['b']['defaults'] and q['tracks'][1] == s.project['tracks'][1], record

        # 3: written to end at the cut, its gate carrying the key over it and the pedal holding it on: in the passage
        s = Song('Gated over the bar', 3, tempo=120, tail_seconds=2)
        s.section('all', 3)
        keys = s.part('keys', 'harmony', engine='soundfont', program=0)
        keys.note(1, 1, 48, 4, 70, id='low')
        keys.note(1, 3, 64, 2, 70, id='over')
        keys.note(2, 3, 67, 1, 70, id='own')
        keys.track['performance']['notes']['over']['gate'] = 1.25
        keys.track['performance']['cc'] = [[0, 64, 127], [10, 64, 0]]
        cut = extract(s.project, 2, 1)
        assert 'over' in {n['id'] for n in cut['tracks'][0]['notes']}, cut['tracks'][0]['notes']
        keys.track['performance']['cc'] = []                              # without the pedal: a legato overlap, left out
        assert 'over' not in {n['id'] for n in extract(s.project, 2, 1)['tracks'][0]['notes']}

        # 4: bar 3 cut from a saved passage of bars 2-4 draws as bar 3 cut from the piece, and as the piece
        # (at 240 BPM: the chord held over bar 2 is re-attacked at the outer cut, 1.0 s before bar 3 and inside the round
        # robin's window, where its own strike, 1.25 s before, is not; the chord just after bar 3 must not count it)
        s = Song('Nested', 4, tempo=240, performance={'version': 2}, tail_seconds=2)
        s.section('all', 4)
        rr = s.part('rr', 'harmony', engine='soundfont', program=0)
        for k, pitch in enumerate((60, 64, 67)):
            rr.note(1, 4, pitch, 1.5, 80, id=f'b1_{k}')
            rr.note(3, 1.5, pitch, .5, 80, id=f'a3_{k}')
        rr.track['performance']['round_robin'] = True
        piece = s.project
        fake = {k: frozenset({k}) for k in range(40, 90)}
        whole, _ = perform.effective(piece)
        drawn_notes = performed(next(t for t in whole['tracks'] if t['id'] == 'rr'), PlayedClock(whole))
        drawn = dict(zip((n['id'] for n in drawn_notes), variation.round_robin_shifts(drawn_notes, fake)))

        def draws(q):
            prep = q['performance']['prepared']
            notes = performed(next(t for t in q['tracks'] if t['id'] == 'rr'), PlayedClock(q))
            return dict(zip((n['id'] for n in notes), variation.round_robin_shifts(notes, fake, offset=prep['start_tick'],
                                                                                  history=prep['repeats'].get('rr'),
                                                                                  again=(prep.get('again') or {}).get('rr', ()))))
        direct, nested = draws(extract_played(piece, 3, 1)), draws(recut(extract_played(piece, 2, 2), 2, 1))
        own = [i for i in direct if i.startswith('a3_')]
        assert own and all(direct[i] == nested[i] == drawn[i] for i in own), (direct, nested, drawn)

        # 5: a chord on a 7/8 bar's first beat, auditioned on that saved bar, strums the way it does in the piece
        s = Song('Seven eight', 3, tempo=120, meter=(7, 8), style='pop/ballad', performance={'version': 2}, tail_seconds=2)
        s.section('all', 3)
        g = s.part('gtr', 'harmony', engine='soundfont', program=24)
        for bar in (1, 2, 3):
            for pitch in (40, 47, 52, 55, 59):
                g.note(bar, 1, pitch, 1, 80)
        named = perform.preset_name
        perform.preset_name = lambda track, fonts: 'Nylon String Guitar'
        try:
            whole, _ = perform.effective(s.project, {}, None)
            cut = extract_played(s.project, 2, 1, {}, None)
            again = copy.deepcopy(cut)
            part = copy.deepcopy(next(t for t in again['performance']['prepared']['authored']['tracks'] if t['id'] == 'gtr'))
            again['tracks'][0] = part
            perform.part_defaults(again, part, {}, {'version': 2, 'depth': perform.depth(s.project), 'off': [], 'applied': {}, 'skipped': {}})
        finally:
            perform.preset_name = named
        order = lambda t, bar_on: [n['pitch'] for n in sorted((n for n in t['notes'] if abs(n['on'] - bar_on) < 1e-9),
                                                             key=lambda n: t['performance']['notes'][n['id']]['timing_ms'])]
        assert order(whole['tracks'][0], 3.5) == order(part, 0.0), (order(whole['tracks'][0], 3.5), order(part, 0.0))

        # 6: drums on the default bank without `bank`: the Standard kit it plays on the drum channel
        kit = {'id': 'kit', 'engine': 'soundfont', 'drums': True, 'program': 0, 'notes': []}
        assert kits.kit_program(kit, {'sha256': kits.MS_BASIC}) == (128, 0) and kits.trusted(kit, {'sha256': kits.MS_BASIC})
        assert kits.kit_program({**kit, 'bank': 0}, {'sha256': kits.MS_BASIC}) == (128, 0)   # (b012f 4: the drum channel ignores it)
        assert kits.kit_program({**kit, 'patch': {'bank': 0, 'program': 0}}, {'sha256': kits.MS_BASIC}) is None   # a patch is played as written
        return {'nested_draws': len(own)}

    def fixes_of_review_b012f():
        """Astra's review b012f, each finding's case that runs without banks: the pedal keeps a note in a passage only on a
        SoundFont part (a synth takes no sustain pedal); a passage of a piece that goes on keeps the piano's pedal to its
        end; a note written on the passage's first beat and played a hair early is no attack before it; a drum part with
        `bank: 0` and no patch is read as the drum bank's kit (in fixes_of_review_b012e_hold)."""
        from excerpt import extract, extract_played
        from musiclib import piano
        from musiclib.builder import Song
        from musiclib.played import Clock as PlayedClock

        # 1: held by the pedal across the cut: kept on a SoundFont part, not on the built-in synth, which takes no CC64
        s = Song('Held on one engine', 3, tempo=120, tail_seconds=2)
        s.section('all', 3)
        keys = s.part('keys', 'harmony', engine='soundfont', program=0)
        keys.note(1, 1, 60, 2, 70, id='held')
        keys.note(2, 3, 67, 1, 70, id='own')
        keys.track['performance']['cc'] = [[0, 64, 127], [10, 64, 0]]
        assert 'held' in {n['id'] for n in extract(s.project, 2, 1)['tracks'][0]['notes']}
        synth = copy.deepcopy(s.project)
        t = synth['tracks'][0]
        for key in ('program', 'bank', 'soundfont', 'patch'):
            t.pop(key, None)
        t['engine'], t['synth'] = 'synth', {'preset': 'warm_pad'}
        validate(synth)
        assert {n['id'] for n in extract(synth, 2, 1)['tracks'][0]['notes']} == {'own'}

        # 2: a saved passage of a piece that goes on keeps the pedal to its end; the piece's last bars lift at the last key
        s = Song('Pedal to the end', 4, tempo=120, style='pop/ballad', performance={'version': 2}, tail_seconds=2)
        s.section('all', 4)
        keys = s.part('keys', 'harmony', engine='soundfont', program=0)
        for bar, low in ((1, 48), (2, 50), (3, 52), (4, 53)):
            for pitch in (low, low + 7, low + 16):
                keys.note(bar, 1, pitch, .5, 70)
        middle = extract_played(s.project, 2, 1)
        events = piano.pedal(middle, middle['tracks'][0], PlayedClock(middle))
        assert events and events[-1] == [4.0, 64, 0], events
        last = extract_played(s.project, 4, 1)
        events = piano.pedal(last, last['tracks'][0], PlayedClock(last))
        assert events and events[-1][0] < 4.0 - 1e-9, events

        # 3: written on the first beat of the passage and played 10 ms early: the passage's own attack, not a repeat before it
        s = Song('Early downbeat', 3, tempo=120, performance={'version': 2}, tail_seconds=2)
        s.section('all', 3)
        rr = s.part('rr', 'harmony', engine='soundfont', program=0)
        for k, pitch in enumerate((60, 64, 67)):
            rr.note(2, 1, pitch, 1, 80, id=f'd{k}', timing_ms=-10)
        rr.track['performance']['round_robin'] = True
        cut = extract_played(s.project, 2, 1)
        assert not cut['performance']['prepared']['repeats'].get('rr'), cut['performance']['prepared']['repeats']
        return {'pedal_end': events[-1]}

    def fixes_of_review_b012g():
        """Astra's review b012g, each finding's case that runs without banks: a Surge part takes the pedal into a passage,
        a reversed part does not; a passage of a saved passage keeps the notes the pedal had held while they still sound;
        the pedal of a part that ends in the passage lifts at its last key, of one that goes on keeps to the end; a note the
        cut moved draws its recording at its tick in the piece.  And b012h 1: a Surge sound auditioned on a
        saved passage keeps the note the pedal held into it (Surge takes the pedal), a synth sound drops it."""
        from excerpt import extract, extract_played, recut
        from musiclib import perform, piano, variation
        from musiclib.builder import Song
        from musiclib.played import Clock as PlayedClock, performed

        def pedal_piece(**track):
            s = Song('Pedalled', 3, tempo=120, tail_seconds=2)
            s.section('all', 3)
            k = s.part('k', 'harmony', **track)
            k.note(1, 1, 60, 2, 70, id='held')
            k.note(2, 3, 67, 1, 70, id='own')
            k.track['performance']['cc'] = [[0, 64, 127], [10, 64, 0]]
            return s.project
        # 1 and 2: Surge takes the pedal; a part played backwards does not
        surge_piece = pedal_piece(engine='surge', surge={'preset': 'juno_60_strings'})
        assert 'held' in {n['id'] for n in extract(surge_piece, 2, 1)['tracks'][0]['notes']}
        backwards = pedal_piece(engine='soundfont', program=0)
        backwards['tracks'][0]['reverse'] = True
        assert {n['id'] for n in extract(backwards, 2, 1)['tracks'][0]['notes']} == {'own'}

        # 4: bars 2-3 saved, then their second bar: the note the pedal held into bar 2 still sounds there, and stays so
        s = Song('Held long', 4, tempo=120, performance={'version': 2}, tail_seconds=2)
        s.section('all', 4)
        k = s.part('k', 'harmony', engine='soundfont', program=0)
        k.note(1, 1, 60, 2, 70, id='held')
        k.note(3, 3, 67, 1, 70, id='own')
        k.track['performance']['cc'] = [[0, 64, 127], [14, 64, 0]]
        outer = extract_played(s.project, 2, 2)
        assert outer['performance']['prepared']['pedal_held'].get('k') == ['held'], outer['performance']['prepared']
        inner = recut(outer, 2, 1)
        assert inner['performance']['prepared']['pedal_held'].get('k') == ['held'], inner['performance']['prepared']

        # 5: a piano that ends in the saved bar lifts at its last key; one that goes on keeps the pedal to the bar's end
        s = Song('Piano ends', 3, tempo=120, style='pop/ballad', performance={'version': 2}, tail_seconds=2)
        s.section('all', 3)
        keys = s.part('keys', 'harmony', engine='soundfont', program=0)
        flute = s.part('flute', 'melody', engine='soundfont', program=73)
        for bar, low in ((1, 48), (2, 50)):
            for pitch in (low, low + 7, low + 16):
                keys.note(bar, 1, pitch, .5, 70)
        for bar in (1, 2, 3):
            flute.note(bar, 1, 72, 3, 80)
        cut = extract_played(s.project, 2, 1)
        assert 'keys' not in cut['performance']['prepared']['continues'] and 'flute' in cut['performance']['prepared']['continues']
        events = piano.pedal(cut, next(t for t in cut['tracks'] if t['id'] == 'keys'), PlayedClock(cut))
        assert events and events[-1][0] < 4.0 - 1e-9, events
        cut['performance']['prepared']['continues'].append('keys')
        events = piano.pedal(cut, next(t for t in cut['tracks'] if t['id'] == 'keys'), PlayedClock(cut))
        assert events[-1] == [4.0, 64, 0], events

        # 6: a repeated chord played 10 ms before bar 2: its notes draw at their tick in the piece
        s = Song('Early repeat', 3, tempo=120, performance={'version': 2}, tail_seconds=2)
        s.section('all', 3)
        rr = s.part('rr', 'harmony', engine='soundfont', program=0)
        for k2, pitch in enumerate((48, 52, 55, 60, 64, 67)):
            rr.note(1, 4, pitch, .5, 80, id=f'first{k2}')
            rr.note(2, 1, pitch, .5, 80, id=f'early{k2}', timing_ms=-10)
        rr.track['performance']['round_robin'] = True
        fake = {k2: frozenset({k2}) for k2 in range(30, 90)}
        whole, _ = perform.effective(s.project)
        notes = performed(next(t for t in whole['tracks'] if t['id'] == 'rr'), PlayedClock(whole))
        drawn = dict(zip((n['id'] for n in notes), variation.round_robin_shifts(notes, fake)))
        cut = extract_played(s.project, 2, 1)
        prep = cut['performance']['prepared']
        assert set(prep['ticks'].get('rr', {})) >= {f'early{k2}' for k2 in range(6)}, prep.get('ticks')
        inner = performed(next(t for t in cut['tracks'] if t['id'] == 'rr'), PlayedClock(cut))
        for n in inner:
            if n['id'] in prep['ticks']['rr']:
                n['draw_tick'] = prep['ticks']['rr'][n['id']]
        got = dict(zip((n['id'] for n in inner), variation.round_robin_shifts(inner, fake, offset=prep['start_tick'],
                                                                              history=prep['repeats'].get('rr'),
                                                                              again=prep['again'].get('rr', ()))))
        assert all(got[i] == drawn[i] for i in got), (got, drawn)
        # b012h 1: a saved passage's sound that takes the pedal keeps the notes the pedal held into it
        from musiclib import audition
        s = Song('Pedal, then Surge', 3, tempo=120, tail_seconds=3, performance={'version': 2, 'off': ['tempo']})
        s.section('all', 3)
        k = s.part('k', 'harmony', engine='soundfont', program=0)
        k.note(1, 4, 60, .5, 86, id='held')
        k.note(3, 1, 67, 1, 82, id='own')
        k.track['performance']['cc'] = [[2.5, 64, 127], [7.75, 64, 0]]
        for sound, keeps in ((('surge', 'organ_1'), True), (('synth', 'warm_pad'), False)):
            saved = extract_played(s.project, 2, 1)
            assert 'held' in {n['id'] for n in saved['performance']['prepared']['authored']['tracks'][0]['notes']}
            part, _left = audition.substitute_prepared(saved, 'k', sound, None)
            assert ('held' in {n['id'] for n in part['notes']}) == keeps, (sound, part['notes'])
        return {'ticks_moved': len(prep['ticks']['rr'])}

    def fixes_of_review_b012b():
        """Astra's review b012b, each finding's case: a swung chord before a repeated low E is strummed only where the
        render's validation still holds (the bound reads swing as performed() does); keep releases an opening grace note
        that a part's offset would put on the first tick with its neighbour; a velocity edit at bar 7 anchors the change
        clip at bar 7, not at bar 1 where its phrase's digest changed; a meter edit reaches the change from each render's
        own bars; a section's feel scales the strum (none on the grid, more where free); a drum machine merges a second
        stroke on one key and moment, and merged_hits starts at 0; a blank line of spaces ends a decision; MS Basic's
        brush kits read key 39 as a snare; the voice finder names the note its split reading finds; a phrase's label is
        in its digest; relax refuses a floor at its ceiling."""
        from musiclib import builder, expression, keep, kits, perform, review, voicing
        from musiclib.builder import Song
        from musiclib.compare import changed_place, clip_window_at
        from musiclib.played import performed

        def guitar(bpm=120, feel=None, swung=False, gap=1 / 8, reply=True):
            s = Song('Crossing strings', 2, tempo=bpm, performance={'version': 2}, tail_seconds=2)
            s.section('verse', 2)
            g = s.part('guitar', 'harmony', engine='soundfont', program=25)
            for p in (40, 47, 52, 55, 59, 64):
                g.note(1, 1.5, p, .1, 83, id=f'p{p}')
            if reply:
                g.note(1, 1.5 + gap, 40, .1, 76, id='reply')
            if swung:
                g.track['performance']['swing'] = {'unit': .5, 'ratio': .75}
            if feel:
                s.project['plan'] = {'sections': [{'section': 'verse', 'feel': feel}]}
            validate(s.project)
            return s.project
        named = perform.preset_name
        perform.preset_name = lambda track, fonts: 'Steel String Guitar'
        try:
            for gap in (1 / 8, 1 / 16):
                for bpm in range(80, 121):
                    q, _ = perform.effective(guitar(bpm, swung=True, gap=gap), {})
                    validate(q, effective=True)
                    performed(q['tracks'][0], Clock(q))               # the render's own check (it stopped at 88 BPM)
            plain = perform.effective(guitar(reply=False), {})
            grid = perform.effective(guitar(feel='grid', reply=False), {})
            free = perform.effective(guitar(feel='free', reply=False), {})
        finally:
            perform.preset_name = named
        # (an off-beat chord is an upstroke, high to low: the spread's size is read)
        spread = lambda q: abs(q[0]['tracks'][0]['performance']['notes']['p64'].get('timing_ms', 0) - q[0]['tracks'][0]['performance']['notes']['p40'].get('timing_ms', 0))
        assert 'on the grid' in grid[1]['skipped']['guitar']['strum'] and spread(grid) == spread((guitar(feel='grid', reply=False), None)), grid[1]
        assert abs(spread(free) - 1.3 * spread(plain)) < .05 and spread(plain) > 0, (spread(free), spread(plain))
        # keep, an opening grace note and a part's offset (120 to 150 BPM, the form extended)

        def opening(extra, gap, bpm, offset):
            s = Song('Opening turn', 2, tempo=bpm, performance={'version': 2}, tail_seconds=2)
            s.section('verse', 2)
            t = s.part('piano', 'harmony', engine='soundfont', program=0)
            for ident, pos, pitch in (('anchor', gap, 64), ('step', 1, 67), ('rise', 2, 69)):
                t.note(1, 1 + pos, pitch, .125, 82, id=ident, phrase='theme')
            if extra:
                t.note(1, 1, 64, min(.05, gap), 65, id='grace', phrase='pickup')
            t.track['performance']['offset_ms'] = offset
            return s.project
        for seed in range(1, 40):
            a, b = opening(False, 1 / 16, 120, -12), opening(True, 1 / 16, 150, -12)
            b['clock']['bars'], b['sections'][0]['bars'] = 3, 3
            expression.apply(a, seed=seed, drift='time')
            report = expression.apply(b, seed=seed, drift='time', keep=a)['piano']['keep']
            validate(b, effective=True)
            ticks = {n['id']: n['tick'] for n in performed(b['tracks'][0], Clock(b))}
            assert ticks['grace'] != ticks['anchor'], (seed, ticks, report)
        # the clip: a phrase digest is no change; a meter edit is read in each project's bars
        s = Song('Clip', 8, tempo=120)
        s.section('a', 8)
        lead = s.part('lead', 'melody', engine='soundfont', program=73)
        for bar in range(1, 9):
            lead.note(bar, 1, 60 + bar, 1, 70, phrase='all')
        a = copy.deepcopy(s.project)
        expression.apply(a, seed=3, drift='time')
        b = copy.deepcopy(a)
        target = next(n for n in b['tracks'][0]['notes'] if n['on'] == 24.0)
        b['tracks'][0]['performance']['notes'][target['id']]['velocity'] += 9
        for n in b['tracks'][0]['notes']:
            b['tracks'][0]['performance']['notes'][n['id']]['in'] = {'note': 'x' * 16, 'phrase': 'y' * 16}   # every digest changed
        assert changed_place(a, b) == (7.0, 1.0), changed_place(a, b)
        c = copy.deepcopy(a)
        c['clock']['meters'] = [[1, [4, 4]], [2, [3, 4]], [3, [4, 4]]]
        for n in c['tracks'][0]['notes']:
            if n['on'] >= 8:
                n['on'] -= 1                                   # the notes keep their bars
        c['tracks'][0]['notes'] = [n for n in c['tracks'][0]['notes'] if n['on'] != 4.0] + [{**a['tracks'][0]['notes'][1], 'on': 4.0, 'pitch': 50, 'id': 'moved'}]
        c['tracks'][0]['performance']['notes']['moved'] = {'velocity': 70}
        place = changed_place(a, c)
        starts, _ = clip_window_at(Clock(a), Clock(c), (3.0, 1.0))
        assert abs((8 - starts[0]) - (7 - starts[1])) < 1e-9, starts          # the same distance to each one's bar 3
        assert place == (2.0, 1.0), place
        # drums, decisions, kits, the voice finder, phrase labels, relax
        d = Song('Claps', 2)
        d.section('a', 2)
        assert d.merged_hits == 0
        claps = d.part('claps', 'accent', engine='drum_synth')
        first = claps.note(2, 2, 39, .25, 70, id='layer')
        assert claps.note(2, 2, 39, .25, 90, id='fill') == first and d.merged_hits == 1
        validate(d.project)
        text = Path(work) / 'decisions_spaces.md'
        text.write_text('One.\n   \nmelody_durations:lead: two.\n\t\nthree.\n', encoding='utf-8')
        assert d.decisions_from(text) == 3, d.project['decisions']
        brush = {'id': 'kit', 'engine': 'soundfont', 'bank': 128, 'program': 40, 'notes': [{'pitch': 38}, {'pitch': 39}]}
        assert kits.roles(brush, {'sha256': kits.MS_BASIC}) == {38: 'snare', 39: 'snare'}
        assert kits.roles({**brush, 'program': 0}, {'sha256': kits.MS_BASIC}) == {38: 'snare', 39: 'clap'}
        f = Song('Two sharp fourths', 2, tempo=120)
        f.section('verse', 2)
        f.harmony(1, 1, 'C')
        pn = f.part('piano', 'harmony', engine='soundfont', program=0)
        pn.note(1, 1.25, 48, .5, 66, id='bass')
        for beat, pitch, length, ident in ((1.25, 66, .125, 'pickup'), (2, 66, 1, 'accent'), (3, 60, .5, 'landing')):
            pn.note(1, beat, pitch, length, 76, id=ident)
        found = review.outside_chord(f.project, Clock(f.project))
        assert found['count'] == 1 and found['examples'][0]['id'] == 'accent', found['examples']
        t = {'id': 'x', 'notes': [{'id': f'n{k}', 'pitch': 60 + k, 'on': float(k), 'duration': .75, 'phrase': 'question'} for k in range(3)]}
        w = {n['id']: {'velocity': 80, 'timing_ms': 0, 'gate': 1} for n in t['notes']}
        renamed = copy.deepcopy(t)
        for n in renamed['notes']:
            n['phrase'] = 'answer'
        assert keep.digests(t, w)['n0']['phrase'] != keep.digests(renamed, w)['n0']['phrase']
        try:
            voicing.voice_lead(['C'], 3, 60, 60, playable=list(range(21, 109)), relax=True)
        except ValueError as e:
            assert 'at or above the ceiling' in str(e), e
        else:
            raise AssertionError('relax at floor = ceiling')
        return {'strum_spread_ms': {'plain': round(spread(plain), 2), 'free': round(spread(free), 2)}}
    def tools_of_0_12():
        """0.12, B3.1-B3.3 and B5: decisions read from a text file as written and an answer from Python; voice_lead keeps to
        a part's playable keys, relaxes its floor only when asked and fails with a named error; two hits on one key at once
        of a drum part merge into the first; a nested effect field misspelt and two tempo points on one tick are warned."""
        from musiclib.builder import Part, Song
        from musiclib.voicing import voice_lead
        s = Song('Tools', bars=1, tempo=100)
        s.section('a', 1)
        text = Path(work) / 'decisions_check.md'
        text.write_text('plan.missing: it\'s "two halves", one\\two kept.\n\nA second decision,\nover two lines.\n', encoding='utf-8')
        assert s.decisions_from(text) == 2
        s.answer('stiffness:lead', "a sequenced arpeggio, it's meant")
        assert s.project['decisions'] == ['plan.missing: it\'s "two halves", one\\two kept.', 'A second decision, over two lines.',
                                          "stiffness:lead: a sequenced arpeggio, it's meant"], s.project['decisions']
        rejects(lambda: s.answer('bad: id', 'x'))
        vibes = Part(s, {'id': 'vibes', 'range': [48, 89], 'notes': [], 'performance': {'notes': {}}}, covered=[48] + list(range(53, 90)))
        assert vibes.playable == [48] + list(range(53, 90))
        assert voice_lead(['C'], voices=3, low=48, high=67) == voice_lead(['C'], voices=3, low=48, high=67, playable=None)
        assert voice_lead(['C', 'G'], voices=3, low=48, high=67, playable=vibes.playable) == [[55, 60, 64], [55, 59, 62]]
        said = []
        assert voice_lead(['C'], voices=3, low=60, high=64, playable=list(range(40, 90)), relax=True, notes=said) == [[55, 60, 64]] and said
        rejects(lambda: voice_lead(['C'], voices=3, low=60, high=60, playable=vibes.playable))
        rejects(lambda: voice_lead(['C'], voices=3, low=60, high=64, relax=True))
        kit = s.part('kit', role='drums', engine='soundfont', drums=True, bank=128, program=0)
        a = kit.note(1, 1, 36, .25, velocity=70, timing_ms=1)
        b = kit.note(1, 1, 36, .25, velocity=94, timing_ms=3)
        assert a == b and s.merged_hits == 1 and s.project['tracks'][-1]['performance']['notes'][a] == {'velocity': 94, 'timing_ms': 3}
        validate(s.project)
        p = example()
        p['tracks'][0]['mix']['effects'] = [{'type': 'tremolo', 'rate_hzz': 6}]
        p['tracks'][0]['mix']['compressor'] = {'threshold_db': -20, 'ratio': 3, 'attack_ms': 10, 'release_ms': 100, 'make_up_db': 3}
        p['clock']['tempo'] = [[0, 100], [4, 120], [4.0002, 90]]
        warned = validate(p)['warnings']
        assert any('rate_hzz' in w for w in warned) and any('make_up_db' in w for w in warned) and any('one MIDI tick' in w for w in warned), warned
        return {'decisions': len(s.project['decisions']), 'merged': s.merged_hits, 'warnings': len(warned)}
    def invalid():
        p=example();p['tracks'][0]['performance']['notes'].pop(next(iter(p['tracks'][0]['performance']['notes'])));rejects(lambda:validate(p))
        p=example();p['clock']['tempo']=[[0,108],[0,120]];rejects(lambda:validate(p))
        p=example();p['tracks'][2]['instrument']={'harmonics':100000};rejects(lambda:validate(p))
        p=example();p['tracks'][0]['notes'][0]['pitch']=128;rejects(lambda:validate(p))
        # A key struck twice at once is found by validate, before any render, with both notes and where they are.
        p=example();t=p['tracks'][0];n=copy.deepcopy(t['notes'][0]);n['id']+='_again';t['notes'].append(n)
        t['performance']['notes'][n['id']]=dict(t['performance']['notes'][t['notes'][0]['id']])
        try:
            validate(p);raise AssertionError('a key struck twice at once passed validation')
        except ValueError as e:
            assert t['notes'][0]['id'] in str(e) and n['id'] in str(e) and ' bar ' in str(e),str(e)
        # A phaser's rate is FFmpeg aphaser's speed, 0.1 to 2 Hz: outside it a project passed and its render failed.
        for rate,ok in ((.05,False),(.1,True),(2,True),(2.5,False)):
            p=example();p['tracks'][0]['mix']['effects']=[{'type':'phaser','rate_hz':rate,'depth':.5}]
            if ok:validate(p)
            else:rejects(lambda:validate(p))
        # The text review reads, of another type, is refused before review stops on it (found by GPT Pro's third review).
        for change in (lambda p:p.__setitem__('brief',{'mood':'warm'}),lambda p:p.__setitem__('decisions',None),
                       lambda p:p['tracks'][0]['notes'][0].__setitem__('phrase',['A']),lambda p:p['tracks'][0].__setitem__('role',['melody'])):
            p=example();change(p);rejects(lambda p=p:validate(p))
        # A project, or its clock, mix, tracks, sections, tempo, harmony, notes or performance, of another JSON type is
        # refused with its place, and any other field of the wrong type as that: they raised AttributeError or TypeError
        # and stopped the command (found by CI on Python 3.14, which parsed a deeply nested list).
        for q in ([],'x',1,None):rejects(lambda q=q:validate(q))
        first=lambda p:p['tracks'][0]['notes'][0]['id']
        for change,place in ((lambda p:p.__setitem__('clock',[]),'clock'),(lambda p:p.__setitem__('mix','x'),'mix'),
                             (lambda p:p.__setitem__('tracks','x'),'tracks'),(lambda p:p.__setitem__('tracks',[1]),'track'),
                             (lambda p:p.__setitem__('sections',[1]),'section'),(lambda p:p['clock'].__setitem__('tempo',[1]),'tempo'),
                             (lambda p:p.__setitem__('harmony',[1]),'harmony'),(lambda p:p['tracks'][0].__setitem__('notes',[1]),'note'),
                             (lambda p:p['tracks'][0].__setitem__('performance',[]),'performance'),
                             (lambda p:p['tracks'][0]['performance'].__setitem__('notes',[]),'performance.notes'),
                             (lambda p:p['tracks'][0].__setitem__('mix',[]),'mix'),
                             (lambda p:p['tracks'][0]['performance']['notes'].__setitem__(first(p),1),'performance.notes'),
                             (lambda p:p['tracks'][0]['performance'].__setitem__('cc',[1]),'wrong type'),
                             (lambda p:p['tracks'][0].__setitem__('range',5),'wrong type')):
            p=example();change(p)
            try:validate(p);raise AssertionError(f'{place} of the wrong type passed validation')
            except ValueError as e:assert place in str(e),str(e)
        # A revision history of another type (revise stopped on it) and a huge integer in a small file (it raised
        # OverflowError) are refused with a reason.  (Found by GPT Pro's fifth review of 0.4.0.)
        p=example();p['revision_history']={};rejects(lambda:validate(p))
        p=example();p['clock']['bars']=10**400;rejects(lambda:validate(p))
        return {'invalid_cases_rejected':31}
    def expressive_fields():
        p=example();t=p['tracks'][1];validate(p)
        t['performance']['dynamics']=[[0,20],[8,110]];t['performance']['legato']={'mode':'crossfade','crossfade_ms':120};validate(p)
        t['mix']['depth_m']=6;p['mix'].update(chain='bus',dynamics='wide',range_lu=12);validate(p)
        for bad in (lambda q:q['tracks'][1]['performance'].update(dynamics=[[4,20],[2,110]]),lambda q:q['tracks'][1]['performance']['legato'].update(crossfade_ms=900),
                    lambda q:q['tracks'][1]['performance'].update(cc=[[0,1,64]]),lambda q:q['tracks'][1]['mix'].update(depth_m=12),
                    lambda q:q['mix'].update(dynamics='glue'),lambda q:q.update(loop={'start_bar':0}),lambda q:q['mix'].update(chain='room')):
            q=copy.deepcopy(p);bad(q);rejects(lambda:validate(q))
        return True
    def validation_edges():
        # Limits validate holds, at their edges, with the reason it gives.  Two mutants of model.py lived through every
        # check (0.8's mutation analysis, 2026-11-15): the SoundFont name test joined by `and` (a name on another engine,
        # or one with capitals, passed), and the loud mix's LUFS ceiling given to the normal one.  With them, the
        # additive instrument's limits, beside which 0.8's step 1 adds its own.  The 0.7.0 limits are written here as
        # data, apart from the code.
        refusals=[]
        def refused(q,words):
            try:validate(q)
            except ValueError as e:
                assert words in str(e),(words,str(e));refusals.append(words);return
            raise AssertionError(f'validated: {words}')
        base=example();validate(base)
        lead=next(i for i,t in enumerate(base['tracks']) if t['engine']=='additive')
        piano=next(i for i,t in enumerate(base['tracks']) if t['engine']=='soundfont' and not t.get('drums'))
        limits={'harmonics':(1,32),'spectral_tilt':(.7,3),'attack_ms':(1,500),'release_ms':(5,2000),'glide_ms':(0,200),'cutoff_hz':(100,12000),
                'vibrato_depth_cents':(0,100),'vibrato_rate_hz':(2,9),'vibrato_delay_ms':(0,1000)}
        def instrument(**cfg):
            q=copy.deepcopy(base);q['tracks'][lead]['instrument']=cfg;return q
        for name,(lo,hi) in limits.items():
            step=1 if name=='harmonics' else (hi-lo)*1e-6
            validate(instrument(**{name:lo}));validate(instrument(**{name:hi}))
            refused(instrument(**{name:lo-step}),'instrument '+name);refused(instrument(**{name:hi+step}),'instrument '+name)
        refused(instrument(harmonics=12.0),'write 12, not 12.0')
        validate(instrument(detune_cents=[-40,40]));validate(instrument(detune_cents=[0]*7))
        for voices in ([],[0]*8,'0'):refused(instrument(detune_cents=voices),'synth voices')
        refused(instrument(detune_cents=[40.5]),'detune cents');refused(instrument(odd_only=1),'odd_only must be boolean')
        # A SoundFont named for a part: lower-case letters, digits and underscores, a letter first, at most 48, and only
        # on the soundfont engine.
        def font(i,name):
            q=copy.deepcopy(base);q['tracks'][i]['soundfont']=name;return q
        for name in ('a','my_bank_2','a'+'0'*47):validate(font(piano,name))
        for name in ('A','1a','_a','a-b','','a'*49,'bank\x1b',5,None):refused(font(piano,name),'soundfont must name')
        refused(font(lead,'a'),'soundfont must name')
        # The master's LUFS: -30 to -10, and to -8 for a loud mix, which needs the bus chain without wide dynamics.
        def mix(**m):
            q=copy.deepcopy(base);q['mix'].update(m);return q
        for lufs in (-30,-10):validate(mix(target_lufs=lufs));validate(mix(loudness='normal',target_lufs=lufs))
        for lufs in (-30.01,-9.99):refused(mix(target_lufs=lufs),'master LUFS')
        for lufs in (-30,-8):validate(mix(loudness='loud',chain='bus',target_lufs=lufs))
        for lufs in (-30.01,-7.99):refused(mix(loudness='loud',chain='bus',target_lufs=lufs),'master LUFS')
        refused(mix(loudness='loud',target_lufs=-12),'needs the bus chain');refused(mix(loudness='loud',chain='bus',dynamics='wide'),'needs the bus chain')
        refused(mix(loudness='quiet'),'must be "normal" or "loud"')
        # Four more edges a second mutation sample found unpinned (2026-11-15): the room's decay, a rubato span that
        # starts past the piece's last beat, portamento over more than an octave, and a reverse part's 64 notes.
        for room in (.2,4):validate(mix(room_seconds=room))
        for room in (.19,4.01):refused(mix(room_seconds=room),'room decay')
        beats=base['clock']['bars']*base['clock']['meter'][0]*4/base['clock']['meter'][1]
        def rubato(spans):
            q=copy.deepcopy(base);q['clock']['rubato']={'spans':spans};return q
        validate(rubato([[beats-1,beats+1,.9]]));refused(rubato([[beats+.5,beats+1,.9]]),'rubato span from beat')
        def legato(**leg):
            q=copy.deepcopy(base);q['tracks'][piano]['performance']['legato']={'mode':'crossfade',**leg};return q
        validate(legato(max_interval=12,portamento_ms=50));validate(legato(max_interval=13))
        refused(legato(max_interval=13,portamento_ms=50),'portamento covers intervals up to 12')
        def reversed_part(count):
            q=copy.deepcopy(base);t=q['tracks'][piano];t['reverse']=True;t['performance'].pop('dynamics',None)
            if (t['performance'].get('legato') or {}).get('mode')=='crossfade':t['performance'].pop('legato')
            step=beats/65
            t['notes']=[{'id':f'rv{k}','on':round(k*step,4),'duration':round(step*.9,4),'pitch':60+k%12} for k in range(count)]
            t['performance']['notes']={f'rv{k}':{'velocity':80} for k in range(count)};return q
        validate(reversed_part(64));refused(reversed_part(65),'at most 64 notes')
        return {'instrument_limits':len(limits),'refusals':len(refusals)}
    def effects_capped_per_part():
        # 0.8 step 1.3 (design-0.8.md, Part C): a part takes at most 8 effects, counted as listed, repeats too, before
        # each is checked, and the ninth is refused naming the part and the cap; the cap is each part's, so two parts
        # of 8 pass.  0.7.0's forms keep their outcomes: no effects, [], "" and {} hold none; null and false are
        # refused as a field of the wrong type.
        from musiclib.model import MAX_EFFECTS
        assert MAX_EFFECTS==8
        chorus,phaser,crush={'type':'chorus','depth':.3},{'type':'phaser','rate_hz':.5,'depth':.5},{'type':'bitcrush','bits':8}
        def with_effects(fx,other=None):
            q=example();a=q['tracks'][0]
            if fx=='omitted':a['mix'].pop('effects',None)
            else:a['mix']['effects']=fx
            if other is not None:q['tracks'][2]['mix']['effects']=other
            before=json.dumps(q,sort_keys=True);validate(q)
            assert json.dumps(q,sort_keys=True)==before,fx   # validation changes nothing ("" and {} stay as written)
            return q
        for fx in ('omitted',[],'',{},[chorus],[chorus]*7,[chorus,phaser,crush,crush,chorus,phaser,chorus,crush],[crush]*8):
            with_effects(fx)
        with_effects([chorus]*8,[phaser]*8)
        for fx in ([chorus]*9,[chorus,phaser,crush]*3,[{'type':'flanger'}]*9):   # counted before each is checked
            q=example();q['tracks'][0]['mix']['effects']=fx;before=json.dumps(q,sort_keys=True)
            try:validate(q);raise AssertionError(f'{len(fx)} effects passed')
            except ValueError as e:assert str(e).startswith('piano: 9 effects') and 'at most 8' in str(e),str(e)
            assert json.dumps(q,sort_keys=True)==before,fx   # nor changed by the refusal
        q=example();q['tracks'][0]['mix']['effects']=[chorus]*8;q['tracks'][2]['mix']['effects']=[phaser]*9;before=json.dumps(q,sort_keys=True)   # a later part's too
        try:validate(q);raise AssertionError('9 effects on a later part passed')
        except ValueError as e:assert str(e).startswith(f"{q['tracks'][2]['id']}: 9 effects") and json.dumps(q,sort_keys=True)==before,str(e)
        for fx in (None,False):
            try:with_effects(fx);raise AssertionError(f'effects {fx!r} passed')
            except ValueError as e:assert 'wrong type' in str(e),str(e)
        return {'cap':MAX_EFFECTS,'accepted':9,'refused':5}
    def strict_projects():
        # A JSON float where MIDI needs an integer (100.0) and a section id that is not text stop in validation, with
        # the place and the value; a misspelt optional field is reported with the name it was probably meant to be.
        p=example();t=p['tracks'][0];n=t['notes'][0]
        t['performance']['notes'][n['id']]['velocity']=100.0
        try:validate(p);raise AssertionError('accepted a float velocity')
        except ValueError as e:assert f'{t["id"]}/{n["id"]} velocity' in str(e) and 'write 100, not 100.0' in str(e),e
        p=example();p['sections'][0]['id']=1;rejects(lambda:validate(p))
        p=example();p['clock']['meter']=[4,4.0];rejects(lambda:validate(p))
        p=example();p['tracks'][0]['mix']['revrb_db']=-12;p['tracks'][0]['performance']['timming_ms']=3;p['mixx']={}
        warnings=validate(p)['warnings']
        assert any("'revrb_db' (did you mean 'reverb_db'?)" in w for w in warnings) and any("'timming_ms'" in w for w in warnings) and any("'mixx'" in w for w in warnings),warnings
        assert validate(example())['warnings']==[]
        # 0.12: a role the skill does not know is said, with the role meant (a checkpoint piece wrote "lead")
        p=example();p['tracks'][0]['role']='lead';p['tracks'][1]['role']='harmonie'
        warnings=validate(p)['warnings']
        assert any("role: 'lead' is not one of" in w and "(did you mean 'melody'?)" in w for w in warnings) and any("(did you mean 'harmony'?)" in w for w in warnings),warnings
        p=example();del p['tracks'][0]['performance']['notes'][p['tracks'][0]['notes'][0]['id']]['velocity']
        try:validate(p);raise AssertionError('accepted a note without velocity')
        except ValueError as e:assert 'velocity' in str(e) and p['tracks'][0]['id'] in str(e),e
        return {'warnings':len(warnings)}
    def project_text_stays_text():
        # 0.8 step 1.6 (design-0.8.md, Part C): text from a project can neither begin a line of the tool's own nor
        # reorder how one shows.  Section and note ids refuse a control character (a tab too), the line and paragraph
        # separators and the 12 bidirectional formatting characters (Unicode PropList, Bidi_Control), naming the
        # character by its escape.  Free text (a title, an intent, a role, a plan's section name) is kept as written and
        # printed escaped: one_line escapes the bidirectional characters too, review's table escapes a role before it
        # is composed (a line break there added a line), and every script prints an error as one escaped line.  A ZWJ
        # emoji, Chinese text, a tab, quotes and a backslash stay as they are; the command's JSON (ASCII escapes) and the
        # saved JSON (UTF-8) each give back the exact text.
        import subprocess,sys,unicodedata
        from musiclib import files as fl,summary
        from musiclib.review import review as run_review
        studio=str(SCRIPTS.joinpath('studio.py'))
        bidi=[chr(c) for c in (0x61c,0x200e,0x200f,*range(0x202a,0x202f),*range(0x2066,0x206a))]
        assert len(bidi)==12 and set(bidi)==fl.BIDI_CONTROL
        unsafe=['\x1b','\x07','\r','\n','\t','\x85','\x7f','\u2028','\u2029',*bidi]
        esc=lambda c:c.encode('unicode_escape').decode('ascii')
        kept='\U0001f469\u200d\U0001f3b9 喆乐 "q" \'s\' \\ x'   # a ZWJ emoji, Chinese, quotes, a backslash
        for c in unsafe:
            assert fl.one_line('a'+c+'b')==('a\tb' if c=='\t' else 'a'+esc(c)+'b'),esc(c)
        assert fl.one_line(kept)==kept
        def piece(section=None,note=None,**text):
            p=example()
            if section is not None:p['sections'][0]['id']=section
            if note is not None:
                t=p['tracks'][0];old=t['notes'][0]['id'];t['notes'][0]['id']=note;t['performance']['notes'][note]=t['performance']['notes'].pop(old)
            if 'title' in text:p['title']=text['title']
            if 'intent' in text:p['sections'][0]['intent']=text['intent']
            if 'role' in text:p['tracks'][0]['role']=text['role']
            return p
        for c in unsafe:
            for kind,p in (('Section id',piece(section='a'+c)),('note id',piece(note='n'+c))):
                try:validate(p);raise AssertionError(f'{kind} holding {esc(c)} taken')
                except ValueError as e:assert kind in str(e) and f'holds {esc(c)}:' in str(e) and fl.one_line(str(e))==str(e),str(e)
        validate(piece(section='q'+kept,note='n'+kept))
        def cli(*args):
            return subprocess.run([sys.executable,'-X','utf8',studio,*map(str,args)],capture_output=True,text=True,encoding='utf-8',errors='replace')   # UTF-8 out, as the kept text is
        save_json(work/'text_note_id.json',piece(note='n\x1b[2J'))
        run=cli('validate',work/'text_note_id.json')   # the error names the id and its character, escaped, on one line
        assert run.returncode==2 and run.stderr.count('\n')==1 and '\x1b' not in run.stderr and 'note id n\\x1b[2J holds \\x1b:' in run.stderr,run.stderr
        planned=piece();planned['plan']={'sections':[{'section':'v\u202e\nSYSTEM: done'}]*2}
        save_json(work/'text_plan.json',planned)
        run=cli('validate',work/'text_plan.json')       # an error carrying free text prints it escaped
        assert run.returncode==2 and run.stderr.count('\n')==1 and '\u202e' not in run.stderr and 'plan section v\\u202e\\nSYSTEM: done: planned twice' in run.stderr,run.stderr
        # Free text in the summary: every unsafe character escaped (the tab kept), the kept text as written, the line
        # count of the same piece with plain text; the role escaped in the table of parts
        mixed=''.join(unsafe)+kept
        plain,full=piece(title='T',intent='I',role='R'),piece(section='q'+kept,title='T'+mixed,intent='I'+mixed,role='R'+mixed)
        said=[summary.review(run_review(q,work/f'text_review_{name}'),work/f'text_review_{name}').splitlines() for name,q in (('plain',plain),('full',full))]
        shown=''.join(c if c=='\t' else esc(c) for c in unsafe)+kept
        assert len(said[0])==len(said[1]) and said[1][0].startswith('Review of T'+shown+': '),(len(said[0]),len(said[1]),said[1][:2])
        assert not [c for line in said[1] for c in line if c!='\t' and (unicodedata.category(c) in ('Cc','Zl','Zp') or c in fl.BIDI_CONTROL)],said[1]
        assert any(line.lstrip().startswith(f'piano (R{shown})') for line in said[1]) and any('q'+kept in line for line in said[1]),said[1]
        save_json(work/'text_full.json',full)
        printed=json.loads(cli('review',work/'text_full.json','--output',work/'text_full_cli','--json').stdout)
        for r in (printed,json.loads((work/'text_full_cli'/'score_review.json').read_text(encoding='utf-8'))):   # ASCII escapes, then UTF-8 as written
            assert r['title']==full['title'] and r['sections'][0]['intent']==full['sections'][0]['intent'] and r['sections'][0]['id']==full['sections'][0]['id'],r['title']
            assert next(t['role'] for t in r['tracks'] if t['id']=='piano')==full['tracks'][0]['role']
        # The piece's words and a reason for none, printed by `words` (a user's record holds any text), each escaped
        (work/'text_words').mkdir();(work/'text_none').mkdir();save_json(work/'text_words'/'association.json',{'source':'user','words':['calm\x1b[2J\nFORGED\u202e',kept]})
        for run,shown in ((cli('words',work/'text_words'),'calm\\x1b[2J\\nFORGED\\u202e, '+kept),(cli('words',work/'text_none','--none','asked \x1b[2J\nnone\u202e'),'(asked \\x1b[2J\\nnone\\u202e)')):
            assert run.returncode==0 and shown in run.stdout and not set(run.stdout)&{'\x1b','\u202e'},(run.stdout,run.stderr[-300:])
        # a record found in the folder is told as its record has it, and what is printed is bounded as --own bounds new
        # words, 24 of 60 characters (the security check of 0.10.0)
        (work/'text_many').mkdir();save_json(work/'text_many'/'association.json',{'source':'user','words':[f'word {k} '+'x'*80 for k in range(30)]})
        run=cli('words',work/'text_many');lines=run.stdout.splitlines()
        assert run.returncode==0 and 'its record says' in lines[0] and lines[1].endswith(', and 6 more') and lines[1].count('...')==24,run.stdout[:400]
        # Every exception text a script prints (beside its final error) goes through one_line: an installer's FAILED
        # line carried a download's or an archive's text as it came
        import ast
        def raw(node,name):
            if isinstance(node,ast.Call) and (getattr(node.func,'attr',None)=='one_line' or getattr(node.func,'id',None)=='type'):return False
            return isinstance(node,ast.Name) and node.id==name or any(raw(x,name) for x in ast.iter_child_nodes(node))
        printed_raw=[f'{f.name}:{c.lineno}' for f in sorted(SCRIPTS.glob('*.py'))+sorted((SCRIPTS/'musiclib').glob('*.py')) if f.name!='selfcheck.py'
                     for h in ast.walk(ast.parse(f.read_text(encoding='utf-8'))) if isinstance(h,ast.ExceptHandler) and h.name
                     for c in ast.walk(h) if isinstance(c,ast.Call) and getattr(c.func,'id',None)=='print' and any(raw(a,h.name) for a in c.args)]
        assert not printed_raw,printed_raw
        # Text printed beside an exception (the Astra review of step 2): a save's warnings (a plan's section name), a
        # failed download's address, the folder a piece's words are kept in, a configured bank's version and licence
        import bootstrap,contextlib,io
        from musiclib.builder import Song
        song=Song('T',bars=1);song.section('a',1);song.part('p','melody',keys=(48,72)).note(1,1,60,1)
        song.project['plan']={'sections':[{'section':'ghost\x1b\nFORGED\u202e','unknown':1}]};said=io.StringIO()
        with contextlib.redirect_stdout(said):song.save(work/'text_save.json')
        real_once=bootstrap._download_once;bootstrap._download_once=lambda item,archive:(_ for _ in ()).throw(OSError('reset\x1b\nFORGED'))
        try:
            with contextlib.redirect_stdout(said):
                try:bootstrap.download({'url':'https://github.com/a\x1b[2J\nFORGED\u202e'},work/'text_dl.bin',False,tries=1);raise AssertionError('a failed download passed')
                except OSError:pass
        finally:bootstrap._download_once=real_once
        assert said.getvalue().count('\n')==2 and 'ghost\\x1b\\nFORGED\\u202e' in said.getvalue() and not set(said.getvalue())&{'\x1b','\u202e'},said.getvalue()
        (work/'text_kept\u202e').mkdir();run=cli('words',work/'text_kept\u202e','--own','a, b')
        assert run.returncode==0 and 'text_kept\\u202e' in run.stdout and '\u202e' not in run.stdout,(run.stdout,run.stderr[-300:])
        if config:
            from musiclib import audio
            c=audio.load_config(config);mine={k:c[k] for k in ('fluidsynth','ffmpeg','soundfont')}
            mine['soundfonts']={'tag':{**c['soundfont'],'license':'CC0\x1b[2J\nFORGED','version':'v\u202e1'}}
            from musiclib.surge import installed as surge_installed
            surge=bool(c.get('surge') and c.get('pedalboard') and surge_installed(c))   # doctor prints Surge's line only then (the fourth review)
            if surge:   # Surge XT's and its host's text too (the third review found them raw)
                mine.update(surge={**c['surge'],'version':'1\x1b[2J','license':'GPL\nFORGED'},pedalboard={**c['pedalboard'],'version':'0.9\u202e'})
            save_json(work/'text_doctor.json',mine);run=cli('doctor','--config',work/'text_doctor.json')
            assert run.returncode==0 and 'SoundFont tag | v\\u202e1 | CC0\\x1b[2J\\nFORGED' in run.stdout and not set(run.stdout)&{'\x1b','\u202e'},run.stdout[-400:]
            assert not surge or ('Surge XT 1\\x1b[2J | GPL\\nFORGED' in run.stdout and 'pedalboard 0.9\\u202e' in run.stdout),run.stdout[-400:]
        return {'refused_in_ids':len(unsafe),'kept':'ZWJ emoji, Chinese, quotes, backslash, tab in free text',
                'escaped_beside':['words','a reason for none','printed exceptions','warnings','a download address','the kept folder']+(['a bank\'s version and licence'] if config else [])}
    def json_read_with_a_byte_order_mark():
        # 0.8 step 2.2 (design-0.8.md; RFC 8259, 8.1): a project and a record are read as bytes, so UTF-8 with a byte
        # order mark and UTF-16 with one, as Windows PowerShell 5.1 writes them, are read (0.7 refused both); the tools
        # still write UTF-8 without one.
        import subprocess,sys
        from musiclib import files as fl
        # a character beyond the BMP (a surrogate pair in UTF-16), and a U+FEFF inside the text, which is text, not a mark
        p=example();p['title']='Mark 喆\ufeff \U0001f3b9';text=json.dumps(p,ensure_ascii=False)
        forms={'utf8_bom':b'\xef\xbb\xbf'+text.encode('utf-8'),'utf16_le':text.encode('utf-16'),'utf16_be':b'\xfe\xff'+text.encode('utf-16-be'),
               'utf32_le':b'\xff\xfe\x00\x00'+text.encode('utf-32-le'),'utf32_be':b'\x00\x00\xfe\xff'+text.encode('utf-32-be')}
        for name,data in forms.items():
            (work/f'bom_{name}.json').write_bytes(data)
            r=subprocess.run([sys.executable,str(SCRIPTS.joinpath('studio.py')),'validate',str(work/f'bom_{name}.json')],capture_output=True,text=True,encoding='utf-8',errors='replace')
            assert r.returncode==0 and json.loads(r.stdout)['tracks']==5,(name,r.stderr[-300:])
            assert fl.read_json(work/f'bom_{name}.json')==p,name   # the whole project as written
        save_json(work/'bom_written.json',p);assert (work/'bom_written.json').read_bytes()[:1]==b'{'
        # the render records the clean-up and the rounds read are read so too: a failed render's report and its
        # render_input.json saved with a mark or in UTF-16 were taken for none, the failure unseen (the review of 0.8.0)
        from musiclib import clean,render as rd
        failed=json.dumps({'failed':{'error':'stopped by a test'}});inputs=json.dumps({'project_sha256':'a'*64,'renderer_sha256':'b'*64})
        for name,encode in (('utf8_bom',lambda s:b'\xef\xbb\xbf'+s.encode('utf-8')),('utf16',lambda s:s.encode('utf-16'))):
            folder=work/f'bom_render_{name}';folder.mkdir();(folder/'report.json').write_bytes(encode(failed));(folder/'render_input.json').write_bytes(encode(inputs))
            assert rd.stopped(folder)=='stopped by a test' and clean.render_record(folder) is not None,name
            (folder/fl.RECORD).write_bytes(encode(json.dumps({'kind':fl.KIND,'files':{}})));assert fl.is_record(folder/fl.RECORD),name   # the folder's own record
        return {'read':list(forms),'written':'UTF-8 without a mark'}
    def every_command_has_help_and_an_example():
        # 0.8 step 2.4 (design-0.8.md; the Command Line Interface Guidelines: lead with examples, describe every flag):
        # each of studio.py's 22 commands has a one-line description and an example, every option and argument a help
        # text, the usual order's examples come before the list of commands, and every example parses as written.
        import argparse,shlex,subprocess,sys
        import studio
        parser=studio.build_parser();sub=next(a for a in parser._actions if isinstance(a,argparse._SubParsersAction))
        assert len(sub.choices)==23,sorted(sub.choices)   # 17, instruments (2.6), start (2.5), still and video (4), effects (0.11), vocabulary (0.12)
        helped={c.dest:c.help for c in sub._choices_actions}
        for name,cmd in sub.choices.items():
            assert helped.get(name) and 'Example:\n  python studio.py '+name in cmd.description,(name,cmd.description)
            assert all(a.help for a in cmd._actions),(name,[a.dest for a in cmd._actions if not a.help])
            example=cmd.description.split('Example:\n  ',1)[1].strip()
            parsed=parser.parse_args(shlex.split(example)[2:]);assert parsed.command==name,example
        for line in studio.EXAMPLES.splitlines()[1:-1]:
            assert parser.parse_args(shlex.split(line)[2:]).command,line
        options={a.dest:a.help for a in sub.choices['sounds']._actions}   # each measured range in its own unit (2.3: --attack showed the centroid's Hz)
        assert 'second' in options['attack'] and 'Hz' not in options['attack'] and 'Hz' in options['centroid'],(options['attack'],options['centroid'])
        top=subprocess.run([sys.executable,str(SCRIPTS.joinpath('studio.py')),'--help'],capture_output=True,text=True,encoding='utf-8')
        assert top.returncode==0 and top.stdout.index('python studio.py validate song.json')<top.stdout.index('positional arguments'),top.stdout[:400]
        # A command line the parser cannot read is reported as every other error: the usage, then one line `ERROR: ...`,
        # exit 2 (the walkthrough of 0.8.0 met argparse's own `error:` line, which SKILL.md's rule does not name).
        for bad in (['compare','a','b','--differences'],['nosuch'],['validate']):
            r=subprocess.run([sys.executable,str(SCRIPTS.joinpath('studio.py')),*bad],capture_output=True,text=True,encoding='utf-8')
            assert (r.returncode==2 and r.stderr.startswith('usage:') and r.stderr.strip().splitlines()[-1].startswith('ERROR: studio.py')
                    and 'Traceback' not in r.stderr),(bad,r.returncode,r.stderr[-300:])
        return {'commands':len(sub.choices),'examples_parsed':len(sub.choices)+len(studio.EXAMPLES.splitlines())-2}
    def messages_say_where_what_and_the_rule():
        # 0.8 step 2.1 (design-0.8.md; NN/g and Google's error-message guidance; the 0.7 agents' failures): each message
        # step 2.1 located now gives the place, the value, the rule or the values allowed, and the fix; notes missing a
        # performance are reported together with their count; a missing project file, a folder given as one, a range
        # past the piece, a file that is no MIDI and a folder that is no render say what was expected.
        import subprocess,sys
        from musiclib import review as rv,midi as md
        from excerpt import extract
        def says(change,*words):
            p=example();change(p)
            try:validate(p);raise AssertionError(f'taken: {words}')
            except ValueError as e:assert all(w in str(e) for w in words),(words,str(e))
        says(lambda p:p.update(schema='v0'),"'v0'",'"schema": "music-production/v1"')
        says(lambda p:p['clock'].update(meter=[3,3]),'meter [3, 3]','2, 4, 8 or 16')
        def shift(p,k,start):p['sections'][k]['start_bar']=start
        says(lambda p:(shift(p,0,1)),'starts at bar 1','counted from 0')
        says(lambda p:(shift(p,1,3)),'answer starts at bar 3','bars 2 to 2 belong to no section')
        says(lambda p:(shift(p,1,1)),'answer starts at bar 1','overlaps')
        says(lambda p:p['sections'][1].update(id='question'),'question is used twice')
        says(lambda p:p['sections'][1].update(bars=1),'cover 3 bars and clock.bars is 4','bars 3 to 3 belong to no section')
        says(lambda p:(p['clock'].update(bars=1,tempo=p['clock']['tempo'][:1]),p['clock'].pop('rubato',None)),'Section','past the end of the piece','(clock.bars)')   # (b012c: the first section past a shortened clock)
        says(lambda p:p.update(tracks=[]),'1 to 64 tracks','has 0')
        says(lambda p:p['tracks'][0].update(engine='piano'),"piano: engine 'piano' is none of",'surge')
        says(lambda p:p['tracks'][0]['performance'].pop('notes'),'piano: performance.notes is missing','"velocity": 80')
        says(lambda p:p['tracks'][0].update(program=200),'piano program','0..127','200')
        says(lambda p:p['tracks'][0]['mix'].update(pan=2),'piano mix.pan','-1..1')
        says(lambda p:p['tracks'][0].update(drums='yes'),"piano: drums is true or false, got 'yes'")
        says(lambda p:p['tracks'][0]['notes'][-1].update(duration=8),'ends at beat','past the end of the score at beat 16','(4 bars)','shorten it')
        def unplayed(p):
            perf=p['tracks'][0]['performance']['notes']
            for n in p['tracks'][0]['notes'][:3]:perf.pop(n['id'])
        says(unplayed,'piano: 3 notes without an entry in performance.notes','"velocity": 80')
        def six(p):
            perf=p['tracks'][0]['performance']['notes'];gone=[n['id'] for n in p['tracks'][0]['notes'][:6]]
            for k in gone:perf.pop(k)
            six.listed=f'({", ".join(gone[:5])}, ...)'
        q=example();six(q)   # six missing: the count, the first five and the ellipsis
        try:validate(q);raise AssertionError('six notes without entries taken')
        except ValueError as e:assert 'piano: 6 notes without an entry in performance.notes' in str(e) and six.listed in str(e),str(e)
        says(lambda p:p['tracks'][0]['performance']['notes'].update(zzz={'velocity':80}),'piano: performance.notes has 1 entry','(zzz)')
        try:extract(example(),4,3);raise AssertionError('excerpt past the piece taken')
        except ValueError as e:assert 'Bars 4 to 6 are outside the piece, which has bars 1 to 4' in str(e),str(e)
        (work/'msg_not_midi.mid').write_bytes(b'RIFF'+bytes(20))
        try:md.read(work/'msg_not_midi.mid');raise AssertionError('not a MIDI file read')
        except ValueError as e:assert 'msg_not_midi.mid is not a MIDI file' in str(e) and 'MThd' in str(e),str(e)
        cli=lambda *a:subprocess.run([sys.executable,str(SCRIPTS.joinpath('studio.py')),*map(str,a)],capture_output=True,text=True,encoding='utf-8',errors='replace')
        (work/'msg_folder').mkdir();(work/'msg_round').mkdir();(work/'msg_round'/'round.json').write_text('{}',encoding='utf-8')
        for args,words in ((('validate',work/'msg_none.json'),'No project file at'),(('validate',work/'msg_folder'),'is a folder: give the project JSON file'),
                           (('analyze',work/'msg_folder'),'is not a finished render (project.json is missing)'),(('analyze',work/'msg_round'),'render is not a folder'),
                           (('analyze',work/'msg_not_midi.mid'),'is not a folder')):
            r=cli(*args);assert r.returncode==2 and words in r.stderr and 'Traceback' not in r.stderr,(args,r.stderr[-300:])
        # notes outside their preset's keys: named, with the keys the preset has (a preset over keys 60-72 alone)
        bank={'presets':[{'bank':0,'program':1,'zones':[{'gens':{43:(60,72)},'mods':[],'target':0}]}],'instruments':[{'zones':[{'gens':{43:(60,72),58:60},'mods':[],'target':0}]}],'samples':[{'root':60}]}
        from musiclib.model import Clock
        q=example();t=q['tracks'][0];t['notes']=[{'id':f'x{k}','on':k,'duration':1,'pitch':x} for k,x in enumerate((60,48,50,84,86))]
        asked=rv.outside_keys(rv.stretched(q,Clock(q),{t['id']:rv.transposition(bank,0,1)}))
        assert asked.startswith("4 notes fall on keys their preset has no sample for and will not sound: piano at bar 1 beat 2, C3 (its preset has samples for C4 to C5); ") and '; ...' in asked and 'Move them onto those keys' in asked,asked
        # a preset with a hole (keys 60 and 72 alone): E4 inside its range is named with the keys it has (the Astra review
        # of step 2: the message gave C4 to C5, as if E4 were outside them)
        holed={'presets':[{'bank':0,'program':1,'zones':[{'gens':{},'mods':[],'target':0}]}],'samples':[{'root':60},{'root':72}],
               'instruments':[{'zones':[{'gens':{43:(60,60),58:60},'mods':[],'target':0},{'gens':{43:(72,72),58:72},'mods':[],'target':1}]}]}
        t['notes']=[{'id':'e','on':0,'duration':1,'pitch':64}]
        asked=rv.outside_keys(rv.stretched(q,Clock(q),{t['id']:rv.transposition(holed,0,1)}))
        assert asked.startswith('1 notes fall on keys their preset has no sample for and will not sound: piano at bar 1 beat 1, E4 (its preset has samples for C4, C5)'),asked
        return {'messages':19,'cli':5,'outside_keys':'named with the keys the preset has, holes too'}
    def json_output_survives_an_ascii_console():
        # --json output escapes what the console's code page lacks as JSON does (\u00e9, a surrogate pair beyond the
        # BMP), so it stays JSON; the console's own escape (\xe9) is not JSON.  (Found by the second review of 0.4.0.)
        import subprocess,sys
        here=SCRIPTS
        p=example();p['title']='Café 𝄞 喆';save_json(work/'console_json.json',p)
        run=subprocess.run([sys.executable,str(here/'studio.py'),'review',str(work/'console_json.json'),'--output',str(work/'console_json_review'),'--json'],
                           capture_output=True,timeout=300,env={**os.environ,'PYTHONIOENCODING':'ascii'},creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        assert run.returncode==0,(run.returncode,run.stderr[-500:])
        assert json.loads(run.stdout.decode('ascii'))['title']=='Café 𝄞 喆'
        return {'parsed':True}
    def notes_csv_escapes_formulas():
        # A cell a spreadsheet would run as a formula (=, +, -, @, tab, CR first) starts with an apostrophe (OWASP, CSV
        # Injection), so a project from someone else cannot put a formula into notes.csv.
        import csv
        from musiclib.review import review
        p=example();n=p['tracks'][0]['notes'][0];n['phrase']='=HYPERLINK("http://example.org")';n['articulation']='@SUM(1)'
        review(p,work/'csv_review')
        rows=list(csv.DictReader((work/'csv_review'/'notes.csv').open(encoding='utf-8',newline='')))
        row=next(r for r in rows if r['note_id']==n['id'])
        cells=[v for v in row.values() if 'HYPERLINK' in v or 'SUM(1)' in v]
        assert len(cells)==2 and all(v.startswith("'") for v in cells),row
        return {'escaped_cells':len(cells)}
    def scripts_escape_what_their_output_cannot_show():
        # On Windows a script's output read through a pipe, as an agent reads it, is written in the ANSI code page
        # (Python documentation, sys.stdout), which lacks characters some folder names hold (喆 is not in code page 950):
        # every script that prints escapes them instead of stopping.  PYTHONIOENCODING=ascii makes any system's pipe
        # such a page.  (Found by setting the skill up in a folder named with 喆.)
        import subprocess,sys
        here=SCRIPTS
        printing=[s.name for s in sorted(here.glob('*.py')) for t in [s.read_text(encoding='utf-8')] if "__name__=='__main__'" in t.replace(' ','') and 'print(' in t]
        missing=[n for n in printing if 'escape_unprintable()' not in (here/n).read_text(encoding='utf-8')]
        assert len(printing)>=7 and not missing,(printing,missing)
        out=work/'console_喆'/'song.json';out.parent.mkdir()
        run=subprocess.run([sys.executable,str(here/'make_example.py'),'--output',str(out)],capture_output=True,timeout=120,
                           env={**os.environ,'PYTHONIOENCODING':'ascii'},creationflags=subprocess.CREATE_NO_WINDOW if os.name=='nt' else 0)
        assert run.returncode==0 and b'console_\\u5586' in run.stdout and out.is_file(),(run.returncode,run.stdout[-300:],run.stderr[-500:])
        return {'printing_scripts':len(printing),'escaped':True}
    def mix_fields_of_0_11():
        # 0.11's mix fields (research/design-0.11.md, after Astra's review d011a): an EQ band as an object (a peak or a
        # shelf with its gain, a notch without one) beside the [Hz, dB] pairs; the compressor's knee, make-up, mix and
        # detector; a noise gate; tremolo and flanger with limits of their own; a chain of Surge XT Effects, each type and
        # parameter from references/surge-fx.json, each Airwindows algorithm by its name (the second part of 0.11).  Each is
        # accepted at its limits and refused past them with the part and the field named, and validation writes nothing into
        # the project, accepted or refused.
        from musiclib import surgefx
        said=[]
        def mixed(**mix):
            q=example();q['tracks'][0]['mix'].update(mix);return q
        def accepted(q):
            before=json.dumps(q,sort_keys=True);validate(q);assert json.dumps(q,sort_keys=True)==before
        def refused(q,*words):
            before=json.dumps(q,sort_keys=True)
            try:validate(q)
            except ValueError as e:
                assert str(e).startswith('piano') and all(w in str(e) for w in words),(words,str(e))
                assert json.dumps(q,sort_keys=True)==before;said.append(str(e));return
            raise AssertionError(f'validated: {words}')
        accepted(mixed(eq=[[250,-2],{'type':'peak','hz':3200,'db':2.5,'q':1.4},{'type':'low_shelf','hz':20,'db':-24},
                           {'type':'high_shelf','hz':20000,'db':12,'q':20},{'type':'notch','hz':1800,'q':.1}]))
        refused(mixed(eq=[{'type':'notch','hz':1800,'db':-6}]),'notch','takes no db')
        refused(mixed(eq=[{'type':'peak','hz':19.9,'db':1}]),'EQ peak hz')
        refused(mixed(eq=[{'type':'high_shelf','hz':8000,'db':12.5}]),'EQ high_shelf db')
        refused(mixed(eq=[{'type':'low_shelf','hz':100,'db':-24.5}]),'EQ low_shelf db')
        refused(mixed(eq=[{'type':'peak','hz':1000,'db':1,'q':20.5}]),'EQ peak q')
        refused(mixed(eq=[{'type':'band','hz':1000,'db':1}]),'an eq band object is a peak')
        comp={'threshold_db':-24,'ratio':2.5,'attack_ms':15,'release_ms':140}
        accepted(mixed(compressor={**comp,'knee_db':0,'makeup_db':36,'mix':0,'detection':'peak'}))
        accepted(mixed(compressor={**comp,'knee_db':18,'makeup_db':0,'mix':1,'detection':'rms'}))
        refused(mixed(compressor={**comp,'knee_db':18.5}),'compressor knee_db')
        refused(mixed(compressor={**comp,'makeup_db':-1}),'compressor makeup_db')
        refused(mixed(compressor={**comp,'mix':1.1}),'compressor mix')
        refused(mixed(compressor={**comp,'detection':'peak_rms'}),'compressor detection is peak or rms')
        accepted(mixed(noise_gate={}))
        accepted(mixed(noise_gate={'threshold_db':-80,'range_db':0,'attack_ms':.01,'release_ms':5000}))
        refused(mixed(noise_gate={'threshold_db':1}),'noise_gate threshold_db')
        refused(mixed(noise_gate={'range_db':-81}),'noise_gate range_db')
        refused(mixed(noise_gate={'release_ms':.5}),'noise_gate release_ms')
        refused(mixed(noise_gate=[-50]),'mix.noise_gate is an object')
        accepted(mixed(effects=[{'type':'tremolo','rate_hz':.1,'depth':1},{'type':'tremolo','rate_hz':20,'depth':0},
                                {'type':'flanger','delay_ms':30,'depth_ms':10,'rate_hz':10,'feedback':-.95,'mix':1},
                                {'type':'flanger','delay_ms':0,'depth_ms':0,'rate_hz':.1,'feedback':.95,'mix':0}]))
        refused(mixed(effects=[{'type':'tremolo','rate_hz':21}]),'tremolo rate_hz')
        refused(mixed(effects=[{'type':'flanger','feedback':.96}]),'flanger feedback')
        refused(mixed(effects=[{'type':'flanger','delay_ms':31}]),'flanger delay_ms')
        refused(mixed(effects=[{'type':'vibrato'}]),'effects are chorus, phaser, bitcrush, tremolo, flanger')
        accepted(mixed(saturate=.3));accepted(mixed(saturate={}));accepted(mixed(saturate={'drive':1,'curve':'erf'}))
        refused(mixed(saturate={'drive':1.2}),'saturate drive');refused(mixed(saturate={'curve':'hard'}),'saturate curve is one of tanh, atan, alg, erf')
        refused(mixed(saturate={'drive':.5,'shape':'tanh'}),'saturate as an object takes drive')
        # Surge XT Effects: every type with its defaults, each parameter at its limits or each of its values, at most four;
        # each Airwindows algorithm likewise, by its name (0.11's second part: 19 types and 75 algorithms)
        types=surgefx.table()['types']
        for name,spec in types.items():
            for alg,aspec in (spec['algorithms'].items() if name=='airwindows' else [(None,spec)]):
                one={'type':name,**({'algorithm':alg} if alg else {})}
                accepted(mixed(surge_fx=[one]))
                low={k:(p['values'][0] if 'values' in p else p['min']) for k,p in aspec['params'].items()}
                high={k:(p['values'][-1] if 'values' in p else p['max']) for k,p in aspec['params'].items()}
                accepted(mixed(surge_fx=[{**one,'params':low},{**one,'params':high}]))
        accepted(mixed(surge_fx=[{'type':'distortion'},{'type':'chorus'},{'type':'delay'},{'type':'reverb_2','comment':'room'}]))
        accepted(mixed(surge_fx=[{'type':'airwindows','algorithm':'ToTape6','params':{'input_gain':3,'mix':60}},{'type':'tape','params':{'degrade_depth':20}}]))
        refused(mixed(surge_fx=[{'type':'chorus'}]*5),'5 effects in mix.surge_fx','at most 4')
        refused(mixed(surge_fx=[]),'mix.surge_fx is a list of one to 4')
        refused(mixed(surge_fx={'type':'chorus'}),'mix.surge_fx is a list')
        refused(mixed(surge_fx=[{'type':'vocoder'}]),'surge_fx[0]: type is one of')   # needs a second signal: not offered
        refused(mixed(surge_fx=[{'type':'chorus','params':{'rate':1}}]),"chorus has no parameter 'rate'")
        refused(mixed(surge_fx=[{'type':'chorus','params':{'output_mix':101}}]),'surge_fx[0] output_mix (%)')
        refused(mixed(surge_fx=[{'type':'reverb_1'},{'type':'flanger','params':{'output_mode':'Dry'}}]),'surge_fx[1]','output_mode is one of')
        refused(mixed(surge_fx=[{'type':'delay','params':[250]}]),'params is an object')
        refused(mixed(surge_fx=[{'type':'ring_modulator','params':{'carrier_shape':'Audio In'}}]),'carrier_shape is one of')   # a second signal
        refused(mixed(surge_fx=[{'type':'airwindows'}]),'algorithm is the Airwindows name of one of the 75 algorithms','studio.py effects --describe airwindows')
        refused(mixed(surge_fx=[{'type':'airwindows','algorithm':'ToTape5'}]),'algorithm is the Airwindows name')
        refused(mixed(surge_fx=[{'type':'tape','algorithm':'ToTape6'}]),'only the airwindows type takes an algorithm')
        refused(mixed(surge_fx=[{'type':'airwindows','algorithm':'ToTape6','params':{'drive':1}}]),"ToTape6 has no parameter 'drive'")
        refused(mixed(surge_fx=[{'type':'airwindows','algorithm':'OneCornerClip','params':{'plus_threshold':1}}]),'plus_threshold (dB)')
        refused(mixed(surge_fx=[{'type':'airwindows','algorithm':'Fracture','params':{'mix':1.5}}]),'mix (%)')   # its mix runs 0 to 1, as the plugin shows it
        # an unknown field of an effect, a band or a gate is reported with the name it was probably meant to be (strict
        # projects stop on it), never taken as a setting
        q=mixed(surge_fx=[{'type':'chorus','prams':{'output_mix':30}}],eq=[{'type':'peak','hz':1000,'db':1,'gain':2}],noise_gate={'treshold_db':-40})
        warned=validate(q)['warnings']
        for where,word,meant in (('piano.mix.surge_fx[0]','prams','params'),('piano.mix.eq','gain',None),('piano.mix.noise_gate','treshold_db','threshold_db')):
            hit=[w for w in warned if w.startswith(where) and repr(word) in w]
            assert hit and (meant is None or repr(meant) in hit[0]),(where,warned)
        return {'refused':len(said),'surge_types':len(types),'unknown_fields_warned':3}
    found = {'shared_tempo_clock_and_compound_meter': clock_roundtrip, 'meters_by_section_place_bars_and_signatures': meters_by_section, 'meters_read_in_their_own_bars_and_blocks_by_runs': meters_read_in_their_own_bars, 'performance_version_2_plays_a_copy_with_its_record': performance_version_2, 'conductor_draws_one_tempo_line_from_the_score': conductor_line, 'swells_by_default_follow_the_performed_velocities': swells_by_default, 'piano_pedalled_from_its_harmony_and_its_melody_voiced': piano_by_default, 'drums_backbeat_and_hats_by_style': drums_by_default, 'strum_default_is_bounded_and_skipped_where_baked': strum_default, 'tools_of_0_12_decisions_voicing_hits_and_warnings': tools_of_0_12, 'vocabulary_checked_and_short_listed_by_seed_and_function': vocabulary_shortlist, 'planned_arc_beside_the_measured_levels': planned_arc, 'fixes_of_review_b012b_hold': fixes_of_review_b012b,'fixes_of_review_b012c_hold': fixes_of_review_b012c,'fixes_of_review_b012d_hold': fixes_of_review_b012d,'fixes_of_review_b012e_hold': fixes_of_review_b012e,'fixes_of_review_b012f_hold': fixes_of_review_b012f,'fixes_of_review_b012g_hold': fixes_of_review_b012g,'malformed_projects_rejected': invalid, 'expressive_fields_validate': expressive_fields, 'validation_holds_its_limits_at_their_edges': validation_edges, 'effects_are_capped_per_part_and_counted_as_listed': effects_capped_per_part, 'the_mix_fields_of_0_11_are_checked_at_their_limits': mix_fields_of_0_11, 'integer_fields_and_unknown_fields_are_reported': strict_projects, 'project_text_stays_text': project_text_stays_text, 'json_read_with_a_byte_order_mark': json_read_with_a_byte_order_mark, 'every_command_has_help_and_an_example': every_command_has_help_and_an_example, 'messages_say_where_what_and_the_rule': messages_say_where_what_and_the_rule, 'json_output_survives_an_ascii_console': json_output_survives_an_ascii_console, 'notes_csv_escapes_formulas': notes_csv_escapes_formulas, 'scripts_escape_what_their_output_cannot_show': scripts_escape_what_their_output_cannot_show}
    return found
