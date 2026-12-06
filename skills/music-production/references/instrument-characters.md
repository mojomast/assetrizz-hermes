# Instrument characters

A part's `character` (schema.md, render-side sound selection) gives a sampled solo line an instrument of its own: the
recorded takes of its preset are rebuilt from a harmonic-plus-noise model (spectral modeling synthesis: Serra 1989; Serra
and Smith 1990) with another body, another bow or breath noise and, where the instrument plays with one, another vibrato.
The notes, timing, velocities and level of the part stay as written; each note keeps its recorded attack, coloured like
the rest.

Use it on a **sustained solo line** (a melody or countermelody) on a listed preset, every piece its own: two pieces that
both use the Iowa violin then sound like two players on two instruments. Leave a section or a short, struck or plucked
part as it is: the model is for held notes.

## The presets that take one

| bank | preset | family | vibrato |
|---|---|---|---|
| `iowa_strings` | 0:40 Violin, 0:41 Viola, 0:42 Cello | strings | the seed may draw one |
| `iowa_strings` | 0:43 Double Bass | strings (read to 8 kHz) | the seed may draw one |
| `iowa_winds` | 0:71 E-flat Clarinet, 0:70 Bass Clarinet | clarinets | none drawn; a word or parameter may set one |
| `iowa_winds` | 0:73 Alto Flute, 0:74 Bass Flute | flutes, recorded with vibrato | its own, kept: no vibrato word or parameter |
| `iowa_brass` | 0:60 Horn, 0:57 Bass Trombone | brass | none drawn; a word or parameter may set one |
| `vsco` | 0:73 Flute | flutes | the seed may draw one |
| `vsco` | 0:40 Solo Violin | strings, recorded with vibrato | its own, kept: no vibrato word or parameter |
| `vsco` | 0:68 Oboe | oboes | the seed may draw one |
| `vsco` | 0:71 Clarinet | clarinets | none drawn; a word or parameter may set one |
| `vsco` | 0:56 Trumpet | brass | none drawn; a word or parameter may set one |
| `vcsl_winds` | 0:66 Tenor Sax | saxophones | the seed may draw one |
| `sax_bear` | 0:67 Bear Sax (a baritone) | saxophones (read to 8 kHz) | the seed may draw one |
| `cello_bigcat` | 0:42 Cello | strings | the seed may draw one |
| `erhu` | 0:110 Erhu | erhu | the seed may draw one |

`studio.py instruments --characters` lists them for the configuration at hand. A preset recorded with its own vibrato is
rebuilt colour-only: its vibrato is kept as played (its rate exactly, its width within a fifth on the takes measured,
the bass flute's lowest notes a little narrower), and the character changes its body, noise and fine structure. Which
families draw a vibrato is the skill's choice after common practice (strings, flutes, the oboe, saxophones and the erhu
play with one; clarinets and brass usually without); each family's takes were measured for a recorded vibrato before it
was listed.

## How a part's values are settled

Each layer goes over the one before:

1. the defaults (no change, but the seeded body's fine structure);
2. `seed`: a body of its own (the fine structure's modes), and each parameter that has a range measured for the preset's
   family drawn inside it, from the seed, the part's id and the parameter's name, so two parts of one piece differ and a
   revision that keeps the seed keeps the draws; a parameter with no measured range for the family is not drawn;
3. `words`, in their order, each scaled by its strength and added (a vibrato word on a vibrato that is none starts from 5.8
   Hz and 12 cents; at strength 0 a word moves nothing);
4. `params`, which replace.

A vibrato set by one of its two controls (`vibrato_hz` or `vibrato_cents`) takes the other from 5.8 Hz or 12 cents; an
explicit 0 turns it off. `validate` refuses a word or parameter the table does not know and a value past the accepted
range, as the render does.

No part takes a character by default: nothing measured shows that a rebuilt take sounds as good as the recording (the
takes are checked for level, seam and pitch, not for how they sound). Where the piece wants an instrument of its own,
give the part `{"seed": "<the title>"}`, so each piece has its own player; `character=None`, or no field, keeps the
recording as it is. (`start`'s script builds its song with `characters='auto'`, which writes seed characters only
while characters.json's `default_on` is true; it is false.)

## The words

| word | what it moves | basis |
|---|---|---|
| `warm` | more of 190-650 Hz, less above 1.3 kHz | the bands' meanings (Dünnwald 1991); the gains are the skill's choice |
| `dark` | less above 1.3 kHz | Dünnwald (1991); the skill's choice |
| `bright` | more of 1.3-6.4 kHz and the air | Dünnwald (1991): 1.3-4.2 kHz brilliance, 4.2-6.4 kHz clarity |
| `brilliant` | more of 1.3-4.2 kHz | Dünnwald (1991) |
| `nasal` | more of 650-1300 Hz | Dünnwald (1991): the band of nasality |
| `breathy`, `airy`, `rosiny` | more bow or breath noise (`airy` tilted up) | the skill's choice |
| `clean` | less noise | the skill's choice |
| `singing`, `nervous`, `wide`, `narrow`, `late` | the vibrato: wider and a little slower, faster, wider, narrower, later | the skill's choice inside the rates measured on string players (Geringer and Allen 2004) and singers (Seashore 1938; Prame 1994) |

## The parameters

| parameter | what it is | measured range (what the seed draws) | accepted range |
|---|---|---|---|
| `body_db` | five gains (dB) on 190-650, 650-1300, 1300-4200, 4200-6400 Hz and above | none: not drawn | ±12 |
| `fine_std_db` | the spread of the seeded body's fine structure (dB; 0: none) | none: 5, the skill's choice | 0-8 |
| `bow_noise_db` | the bow or breath noise against the recording's (dB) | none: not drawn | -40 to +12 |
| `bow_noise_tilt_db_oct` | that noise's tilt above 2 kHz (dB per octave) | none: not drawn | ±3 |
| `vibrato_hz`, `vibrato_cents` | the vibrato's rate and peak width | strings 5.5-8 Hz, 10-17.5 cents; flutes 4.2-5.3 Hz, 8.1-27.3 cents; others none | 3-9 Hz, 0-60 cents |
| `vibrato_onset_s`, `vibrato_ramp_s` | when it begins after the attack and how long it takes to its width | flutes 0.15-0.71 s, 0.05-0.93 s; others none (0.12 s and 0.2 s, the skill's choice) | 0-0.8 s, 0.05-1 s |

Where the ranges come from (no range rests on anyone's listening):
- the strings' vibrato: the rates and widths reviews give for string players in performance, 5.5-8 Hz and 0.2-0.35
  semitone from peak to trough, half of it as the peak ([Timmers and Desain 2000](https://www.mcg.uva.nl/mmm-2003/papers/mmm-35/mmm-35.html),
  after Seashore 1938, Sundberg 1987 and Meyer 1992);
- the flutes' vibrato, onset and ramp: measured here on the recorded vibrato of the Iowa alto and bass flutes, 69 takes by
  two players, the 5th to 95th percentile (the onset read from the note's start to half the vibrato's width);
- the oboe, the saxophones and the erhu: no measurement read yet, so the seed draws no vibrato for them (a word or a
  parameter still sets one);
- the body's bands and the noise: no measurement of how far instruments of one kind differ, recorded alike, has been read
  (the banks' two violins and two cellos differ by their rooms and microphones as much as by their instruments), so the
  seed does not move them; each seed still gives the part a body of its own through the fine structure's modes.

Outside the measured range, or away from the default where nothing was measured, `review` describes the part and asks
nothing.

## Makeovers

A makeover remakes the preset's takes far past a character's ranges. Choose one where the piece's purpose calls for it,
and state that purpose in the part: `"character": {"makeover": "glass", "purpose": "the dream sequence: an unreal,
glassy violin"}`. `review` lists every part made over with its purpose, and asks nothing. A makeover takes no words or
parameters (a `seed` changes its random detail) and never comes by default: `start` writes a seed alone.

| makeover | plays on | what it does | for | not for |
|---|---|---|---|---|
| `bigger` | the four Iowa strings | the body, estimated from the preset's own takes, moved 20% lower; a moderate vibrato; each note's recorded attack kept | a solo line thicker and darker than the instrument, still a real instrument | a line that needs the instrument's brilliance; a section |
| `toward_erhu` | the Iowa violin | each note 70% of the way to the erhu's spectrum at the nearest pitch the erhu holds, its bow noise likewise; an erhu's wide, slow vibrato; each note's recorded attack kept | an East Asian colour or a fusion piece on a violin line (for an erhu itself, the erhu preset) | a Western orchestral line meant to sound as one |
| `section` | the four Iowa strings | six players from one, each with its own tuning (within 9 cents), vibrato, body, bow noise and swell, entering up to 22 ms apart | a line played by a few players together, a chamber-sized group | a solo line; a full orchestral section (a section preset) |
| `breath` | the four Iowa strings | the tone turned to breath: the partials 18 dB down, their power given to noise shaped like them | a fantasy, dream, horror or ambient texture | a piece meant to sound like real players |
| `glass` | the four Iowa strings | partials stretched off the harmonic series by the stiff-string law (Fletcher 1964; B = 0.0015), the even ones 12 dB down, no bow noise, a slow narrow vibrato | a fantasy, science-fiction or music-box dream | a piece meant to sound like real players |

The four Iowa strings are `iowa_strings` 0:40 to 0:43 (violin, viola, cello, double bass). The section's tuning and entries are inside published measurements: its six voices' tunings scatter by 6 cents (a standard deviation), between the 0 or 5 cents that experienced listeners typically preferred and the 14 cents they typically chose as the most tolerable, in synthesized unison choir sections ([Ternström 1993](https://doi.org/10.1016/S0892-1997(05)80342-X)), and their fixed entries average 11.5 ms after the first, as professional string quartets average 3 and 12 ms after their leader ([Wing et al. 2014](https://doi.org/10.1098/rsif.2013.1125); the note-to-note scatter of those delays, a standard deviation of 24 to 28 ms, cannot be given inside one take). The other sizes (bigger's 20%, toward_erhu's 70% and its vibrato, breath's 18 dB, glass's stretch and 12 dB) have no published measurement behind them: they are the skill's choices from the 0.13 makeover trial. `toward_erhu` reads the `erhu` bank, which must be configured, and plays on the violin alone: the erhu holds no
note under D4, so it has no spectrum to move a lower instrument toward. Hear a makeover with `audition --sounds
soundfont:iowa_strings:0:40+character_file=glass.json`, the file in the project's folder holding the character.

## Costs

The first render of a part with a character builds its small bank: about 50 MB in the render's cache for the Iowa violin,
and tens of seconds (its 137 takes, eight at a time). `bigger` and `toward_erhu` first read the preset's takes for a
few seconds (`toward_erhu` the erhu's too), and `section` makes six voices of every take, about three times as long. Parts whose characters resolve
alike share one bank, and later renders reuse it. `clean` removes it with the renders that played it.

A character is rebuilt from the takes of the bank configured. Each take's own draws (the body's fine modes, the vibrato's
phase) are seeded from its samples, so on a lite bank (`--tier lite`) the same seed gives the same parameters but another
player of that kind: measured on one piece's violin, its third-octave bands came within 2.2 dB of the full bank's (1 dB
on average), where the same notes without a character differ between the tiers by far less.
