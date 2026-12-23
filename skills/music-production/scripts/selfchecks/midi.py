"""selfcheck.py's checks of one area (0.8 step 1.8). MIDI: the performed and the notated file, ports, controllers, bends, ticks, the bounded reader and inspect-midi.

Each check is defined in define(S), closed over the names it shares with the others (S: selfcheck.checks'
work folder, configuration, judging helpers and bank fixture, and with a configuration the example render's
project, cache and render), and selfcheck runs it in its place in one order (ROSTER).  Paths are the scripts
folder's (SCRIPTS), as they were when these checks lived in selfcheck.py."""
import copy
import numpy as np
import struct
from make_example import example
from musiclib import audio, midi
from musiclib.model import Clock, TPQ, cc_events, performed, validate
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]   # the skill's scripts folder, selfcheck.py's own


def define(S):
    """The checks of this area, {name: function}; those of the configuration's block only with one."""
    rejects, work = S['rejects'], S['work']
    def midi_roundtrip():
        p=example();path=work/'roundtrip.mid';routing=midi.write(p,path);m=midi.read(path);clock=Clock(p)
        for t,parsed in zip(p['tracks'],m['tracks'][1:]):
            expected=sorted([(n['tick'],n['end_tick'],n['pitch'],n['velocity']) for n in performed(t,clock)])
            actual=sorted([(n['tick'],n['end_tick'],n['pitch'],n['velocity']) for n in parsed['notes']])
            assert expected==actual and not parsed['unclosed'] and not parsed['stray_offs']
            assert any(e[1]>>4==11 and e[2:]==[64,0] for e in parsed['events'])
        return {'tracks':len(routing),'notes':sum(len(t['notes']) for t in m['tracks'])}
    def ports():
        p=example();base=copy.deepcopy(p['tracks'][0]);p['tracks']=[]
        for i in range(20):t=copy.deepcopy(base);t['id']='part_'+str(i);t['program']=i;p['tracks'].append(t)
        midi.write(p,work/'ports.mid');m=midi.read(work/'ports.mid');addresses=[(t['notes'][0]['port'],t['notes'][0]['channel']) for t in m['tracks'][1:]]
        assert len(set(addresses))==20 and all(ch!=9 for port,ch in addresses) and any(port==1 for port,ch in addresses)
        return {'distinct_melodic_addresses':20}
    def malformed_midi():
        path=work/'bad.mid';path.write_bytes(b'MThd'+struct.pack('>IHHH',6,0,1,960)+b'MTrk'+struct.pack('>I',1)+b'\x00')
        rejects(lambda:midi.read(path));path.write_bytes(b'not midi');rejects(lambda:midi.read(path))
        good=work/'roundtrip.mid';rejects(lambda:midi.read(good,max_bytes=10))
        # The skill reads its own exports back bounded by their size, not by the limits for MIDI from elsewhere: a
        # project may hold 500,000 notes, a million note events before its controllers, which is the million a file
        # from elsewhere may hold.  (Found by a review of 0.4.0.)
        p=example();p.pop('harmony',None);p['clock']['bars']=64;p['sections']=[{'id':'a','start_bar':0,'bars':64}];t=p['tracks'][0];p['tracks']=[t]
        t['notes']=[{'id':f'x{k}','on':round(k*.08,2),'duration':.05,'pitch':48+k%12} for k in range(3000)]
        t['performance']={'notes':{n['id']:{'velocity':80} for n in t['notes']},'cc':[]};validate(p);midi.write(p,work/'many.mid')
        rejects(lambda:midi.read(work/'many.mid',max_events=6000))
        assert sum(len(x['notes']) for x in midi.read_own(work/'many.mid')['tracks'])==3000
        return {'bad_cases_rejected':3,'own_export_read_by_its_size':True}
    def render_patch_and_key_map():
        p=example();d=p['tracks'][3];d['patch']={'bank':0,'program':0};d['key_map']={'36':48,'38':50};validate(p)
        midi.write(p,work/'export.mid');midi.write(p,work/'synth.mid',[d],single_stem=True,render=True)
        export=[t for t in midi.read(work/'export.mid')['tracks'] if t['name']=='drums'][0];synth=midi.read(work/'synth.mid')['tracks'][1]
        assert {n['channel'] for n in export['notes']}=={9} and {n['pitch'] for n in export['notes']}=={36,38}
        assert {n['channel'] for n in synth['notes']}=={0} and {n['pitch'] for n in synth['notes']}=={48,50}
        assert len(synth['notes'])==len(export['notes'])
        return {'export_channel':9,'render_channel':0,'mapped':{'36':48,'38':50}}
    def cc_modes():
        p=example();t=p['tracks'][0];t['performance']['cc']=[[0,11,20],[2,11,100],[2,64,127],[3.9,64,0]]
        step=cc_events(t);t['performance']['cc_mode']='linear';ramp=cc_events(t)
        assert step==[(0,11,20),(2,11,100),(2,64,127),(3.9,64,0)]
        values=[v for b,c,v in ramp if c==11];pedal=[(b,v) for b,c,v in ramp if c==64]
        assert len(values)>30 and values==sorted(values) and values[0]==20 and values[-1]==100 and pedal==[(2,127),(3.9,0)]
        return {'linear_cc11_events':len(values),'pedal_stays_switched':True}
    def bend_export():
        p=example();t=p['tracks'][0];t['performance']['bend_range']=12
        t['performance']['bend']=[[0,0],[1,0],[1.25,2],[2,2],[2,-1]]
        validate(p);midi.write(p,work/'bend.mid')
        track=next(x for x in midi.read(work/'bend.mid')['tracks'] if x['name']==t['id'])
        wheel=[(e[0],e[2]+128*e[3]) for e in track['events'] if e[1]>>4==14]
        rpn=[(e[2],e[3]) for e in track['events'] if e[1]>>4==11 and e[2] in (101,100,6)]
        assert rpn[:3]==[(101,0),(100,0),(6,12)],rpn
        assert wheel[0]==(0,8192) and max(v for _,v in wheel)==8192+round(2/12*8191) and min(v for _,v in wheel)<8192
        assert wheel[-1][1]==8192
        for bad in ([[0,0],[1,13]],[[1,0],[0,0]],[[0,0,1]]):
            q=copy.deepcopy(p);q['tracks'][0]['performance']['bend']=bad;rejects(lambda:validate(q))
        q=copy.deepcopy(p);q['tracks'][0]['performance']['bend_range']=30;rejects(lambda:validate(q))
        midi.write(p,work/'bend_score.mid',expressive=False)
        assert not any(e[1]>>4==14 for x in midi.read(work/'bend_score.mid')['tracks'] for e in x['events'])
        # The additive synth plays the curve the MIDI holds: no bend before its first point (a note on beats 0-2 under a
        # first point on beat 4 sounds its own pitch, as the wheel rests until then), and a ramp under a tempo change
        # reaches at a beat the value the MIDI gives that beat; controllers alike.  (Found by a review of 0.4.0.)
        from musiclib.model import bend_events,cc_events
        c=Clock({'clock':{'bars':2,'meter':[4,4],'tempo':[[0,60],[2,120]]},'sections':[]})
        a={'engine':'additive','performance':{'bend':[[4,2],[6,2]],'cc':[]}}
        assert np.all(audio.bend_curve(a,np.array([0.0,1.0,1.9]),c)==0) and audio.bend_curve(a,np.array([c.seconds(4)]),c)[0]==2
        a['performance'].update(bend=[[0,0],[4,2]],cc=[[0,11,0],[4,11,120]],bend_range=2);mid=np.array([c.seconds(2)])
        wheel_at=next(v for b,v in reversed(bend_events(a)) if b<=2);cc_at=next(v for b,ctl,v in reversed(cc_events(a)) if ctl==11 and b<=2)
        assert abs(audio.bend_curve(a,mid,c)[0]-(wheel_at-8192)/8191*2)<.01 and abs(audio.control(a,11,mid,c,100)[0]-cc_at)<1,(audio.bend_curve(a,mid,c),wheel_at,cc_at)
        return {'wheel_events':len(wheel),'rpn_range_semitones':12,'score_export_has_no_bend':True,'additive_follows_the_midi_curve':True}
    def slow_rubato_midi():
        p=example();p['clock']={'bars':2,'meter':[4,4],'tempo':[[0,30]],'rubato':{'final_beats':8,'final_ratio':.3}}
        p['sections']=[{'id':'a','start_bar':0,'bars':2}]
        for t in p['tracks']:
            keep=[n for n in t['notes'] if n['on']+n['duration']<=8][:2];t['notes']=keep
            t['performance']['notes']={n['id']:t['performance']['notes'][n['id']] for n in keep}
            t['performance'].pop('cc',None);t['mix'].pop('automation',None)
        p['tracks']=[t for t in p['tracks'] if t['notes']]
        validate(p);out=work/'slow.mid';midi.write(p,out);m=midi.read(out)
        slowest=60_000_000/max(v for _,v in m['tempos'])
        assert slowest<15 and sum(len(t['notes']) for t in m['tracks'])==sum(len(t['notes']) for t in p['tracks'])
        return {'slowest_bpm':round(slowest,2)}
    def drum_ports():
        p=example();kit=copy.deepcopy(next(t for t in p['tracks'] if t.get('drums')) if any(t.get('drums') for t in p['tracks']) else p['tracks'][0])
        kit.update(drums=True,program=0);a=copy.deepcopy(kit);a['id']='kit_a';b=copy.deepcopy(kit);b['id']='kit_b';b['program']=16
        p['tracks']=[x for x in p['tracks'] if not x.get('drums')]+[a,b];route=midi.write(p,work/'two_kits.mid')
        kits=[(r['port'],r['channel']) for r in route if r['track'] in ('kit_a','kit_b')]
        assert kits==[(0,9),(1,9)],kits
        return {'kits':kits}
    def no_overwrite():
        import subprocess,sys
        here=SCRIPTS;mid=work/'own.mid';midi.write(example(),mid);before=mid.read_bytes()
        done=subprocess.run([sys.executable,str(here/'studio.py'),'inspect-midi',str(mid),'--output',str(mid)],capture_output=True,text=True)
        assert done.returncode==2 and mid.read_bytes()==before,done.stderr
        return {'exit':done.returncode}
    def tick_rounding_is_stable():
        # A position within float error of a half tick takes the even tick, from either side, as round() does at an
        # exact half: one position computed along two paths lands on one tick.
        from musiclib.model import tick_of
        for v,want in ((7102.5,7102),(7103.5,7104),(7102.5+1e-9,7102),(7102.5-1e-9,7102),(1342.5000000000005,1342),(10.4,10),(10.6,11)):
            assert tick_of(v/TPQ)==want,(v,tick_of(v/TPQ))
        return {'values':7}
    def one_tempo():
        # FluidSynth leaves a small rounding behind at each tempo event, so a synthesis file with tempo changes is played
        # from its copy at one tempo (steady.py): the same messages in the same order, each at the time the file's own
        # tempo map gives it.  A file at one tempo is played as it is, also where it names that tempo twice (found by the
        # review b0121a), and what is no MIDI file is left to FluidSynth.
        from musiclib import steady
        from musiclib.surge import _seconds
        p=example();t=p['tracks'][0];beats=int(Clock(p).total_beats)
        t['performance'].update(cc_mode='linear',cc=[[0,11,20],[beats-1,11,100],[2,64,127],[3.9,64,0]],bend_range=12,bend=[[0,0],[1,0],[1.25,2],[2,2],[2,-1]])
        p['clock']['tempo']=[[round(k*.125,3),round(58+(k*7)%31+.37,2)] for k in range(beats*8)];validate(p)
        path=work/'tempo_line.mid';midi.write(p,path,[t],single_stem=True,render=True);data=path.read_bytes();moved=steady.one_tempo(data)
        out=work/'one_tempo.mid';out.write_bytes(moved);a,b=midi.read(path),midi.read(out)
        assert len(a['tempos'])==beats*8 and b['tempos']==[(0,500000)] and b['division']==steady.DIVISION==48000*500000//1000000,(len(a['tempos']),b['tempos'],b['division'])
        worst=0;events=0
        assert len(a['tracks'])==len(b['tracks'])
        for x,y in zip(a['tracks'],b['tracks']):
            assert [e[1:] for e in x['events']]==[e[1:] for e in y['events']] and x['name']==y['name'],x['name']
            worst=max([worst]+[abs(_seconds(e[0],a['tempos'],a['division'])-f[0]/48000) for e,f in zip(x['events'],y['events'])]);events+=len(x['events'])
        assert events>100 and worst<=.5/48000+1e-7,(events,worst)
        one=example();one['clock']['tempo']=[[0,108]];midi.write(one,work/'steady.mid',[one['tracks'][0]],single_stem=True,render=True)
        same=(work/'steady.mid').read_bytes();assert steady.one_tempo(same) is same and steady.one_tempo(b'not a MIDI file')==b'not a MIDI file'
        rejects(lambda:steady.one_tempo(data[:-40]))
        # A file written byte by byte and what its copy must be: running status, messages of one data byte, a system
        # exclusive, a first tempo event after the start (120 until it), two tempo events on one tick (the second
        # counts), lengths of one to four bytes; at 24,000 ticks a quarter note and 120 a tick of the file is one of the copy.
        head=lambda n,division:b'MThd'+(6).to_bytes(4,'big')+(1).to_bytes(2,'big')+n.to_bytes(2,'big')+division.to_bytes(2,'big')
        chunk=lambda *rows:b'MTrk'+sum(map(len,rows)).to_bytes(4,'big')+b''.join(rows)
        made=head(2,24000)+chunk(b'\x00\xff\x01\x02hi',b'\x7f\xff\x51\x03\x03\xd0\x90',b'\x00\xff\x51\x03\x07\xa1\x20',b'\x81\x80\x80\x00\xff\x51\x03\x0f\x42\x40',b'\x00\xff\x2f\x00')+chunk(
            b'\x00\xc0\x05',b'\x00\xd0\x40',b'\x7f\x90\x3c\x64',b'\x81\x00\x3e\x64',b'\x81\x7f\x3c\x00',b'\xff\x7f\x3e\x00',b'\x81\x80\x00\xf0\x03\x01\x02\xf7',
            b'\x81\xff\x7f\x90\x40\x64',b'\xff\xff\x7f\xef\x00\x40',b'\x81\x80\x80\x00\x80\x40\x00',b'\x00\xff\x2f\x00')
        moved_file=head(2,24000)+chunk(b'\x00\xff\x51\x03\x07\xa1\x20',b'\x00\xff\x01\x02hi',b'\x81\x80\x80\x7f\xff\x2f\x00')+chunk(
            b'\x00\xc0\x05',b'\x00\xd0\x40',b'\x7f\x90\x3c\x64',b'\x81\x00\x90\x3e\x64',b'\x81\x7f\x90\x3c\x00',b'\xff\x7f\x90\x3e\x00',b'\x81\x80\x00\xf0\x03\x01\x02\xf7',
            b'\x81\xff\x7f\x90\x40\x64',b'\x81\x84\x82\x7b\xef\x00\x40',b'\x82\x80\x80\x00\x80\x40\x00',b'\x00\xff\x2f\x00')
        assert steady.one_tempo(made)==moved_file
        for tracks in ((b'\x81\x80\x80\x80\x00\x90\x3c\x64',),(b'\x00\x3c\x64',),(b'\x00\x90\x3c',b'\x00\xff\x2f\x00')):
            rejects(lambda:steady.one_tempo(head(len(tracks),480)+b''.join(map(chunk,tracks))))
        two=example();midi.write(two,work/'two_tempos.mid',[two['tracks'][0]],single_stem=True,render=True);both=(work/'two_tempos.mid').read_bytes()
        assert len(midi.read(work/'two_tempos.mid')['tempos'])==2 and steady.one_tempo(both) is not both
        twice=example();twice['clock']['tempo']=[[0,108],[8,108]];midi.write(twice,work/'one_tempo_twice.mid',[twice['tracks'][0]],single_stem=True,render=True);named=(work/'one_tempo_twice.mid').read_bytes()
        assert [v for _,v in midi.read(work/'one_tempo_twice.mid')['tempos']]==[555556]*2 and steady.one_tempo(named) is named
        patterns=made[:9]+b'\x02'+made[10:];assert steady.one_tempo(patterns) is patterns   # format 2: patterns of their own times
        with steady.played(work/'no_such_file.mid') as given:assert given==work/'no_such_file.mid'
        # What FluidSynth is given: the copy, gone afterwards whether the run ends well or not; a file at one tempo itself.
        real=audio.run;seen=[]
        def fake(argv,folder,label,timeout=600):
            given=Path(argv[-1]);seen.append((given,midi.read_own(given)['tempos']));Path(argv[argv.index('-F')+1]).write_bytes(b'RIFF')
            if label=='stopped':raise RuntimeError('stopped')
            return ''
        audio.run=fake
        try:
            for source,label in ((path,'changes'),(path,'stopped'),(work/'steady.mid','one')):
                try:audio.fluidsynth({'fluidsynth':{'path':'x'}},'f.sf2',source,work/f'steady_{label}.wav',work,label)
                except RuntimeError:assert label=='stopped'
        finally:audio.run=real
        # by name: past 247 characters FluidSynth is given the same file in another spelling (files.for_program)
        assert [len(x[1]) for x in seen]==[1,1,1] and seen[0][0].name!=path.name!=seen[1][0].name and seen[2][0].name=='steady.mid',seen
        assert not seen[0][0].exists() and not seen[1][0].exists() and path.read_bytes()==data and len(midi.read(path)['tempos'])==beats*8
        return {'tempo_events':beats*8,'messages':events,'worst_move_us':round(worst*1e6,2)}
    found = {'performed_midi_roundtrip_and_pedal_release': midi_roundtrip, 'a_synthesis_file_with_tempo_changes_is_played_at_one_tempo': one_tempo, 'more_than_15_melodic_parts_have_distinct_ports': ports, 'bounded_untrusted_midi_reader': malformed_midi, 'render_patch_and_key_map_leave_export_authored': render_patch_and_key_map, 'cc_mode_linear_ramps_continuous_controllers_only': cc_modes, 'pitch_bend_exports_rpn_and_wheel': bend_export, 'slow_rubato_reads_back_from_its_midi': slow_rubato_midi, 'drum_parts_get_their_own_ports': drum_ports, 'inspect_midi_keeps_its_input': no_overwrite, 'tick_rounding_is_stable': tick_rounding_is_stable}
    return found
