# What the commands write

Read this when a command's summary points to a figure you need in full. `review`, `render`, `analyze`, `compare` and
`audition` print a short summary that ends with the file and the keys below, and `round` prints those of its steps (of its
validation only the time: the result is `validation` in round.json). `validate` prints its result as JSON, `sounds` one
line a patch and `effects` one line a tool: with `--json` its search gives `count` (the tools that fit), `rows` (each `id`,
`kinds`, `where`, `needs`, `summary` and `why`; the last `nothing`), `treatments` (what the style's map documents for the role)
and `style` (with `borrowed_from`, the family whose map they are, where the style's family borrows it for the role), and `--describe` the catalog's entry with `controls` (a Surge XT effect's or algorithm's, each with its unit, limits and default; `null` for the skill's own tools, whose `fields` names where schema.md gives them) and the `sources` cited. `--json` prints the whole file instead (`round` prints its round.json, `clean` its report). Levels are dB, loudness LUFS (ITU-R BS.1770), true peak dBTP, positions bar:beat counted from 1 unless a
key says seconds or samples.

Contents: [round.json](#roundjson) · [report.json](#reportjson-render) · [stem_receipts.json](#stem_receiptsjson-render) ·
[score_review.json](#score_reviewjson-review) · [analysis.json](#analysisjson-analyze) · [compare](#compare_namejson-compare) ·
[audition.json](#auditionjson-audition) · [profile.json](#profilejson-profile) · [clean](#clean-its-report) · [files.json](#filesjson-every-folder) ·
[what stays local](#what-stays-local)

## round.json

`studio.py round` writes `review/` and `render/` (a draft, with `analysis.json` and `compare_<previous>.json`) and
`round.json`, from the moment the round's folder is made (so the file's being there does not say the round is done:
until it is, `status` reads `FAIL` with `failed` null and there is no `runtime_seconds`; wait for the command itself
to end, or for `runtime_seconds`, which a round that failed has too: then `failed` says where): `kind` and `title` (what made the folder and of which piece),
`status` (the render's; `FAIL` if it did not finish), `failed` (null, or the `step` that stopped the round and its
`error`), `questions` (how many review questions), `new_questions` and `gone_questions` (with `--previous` a round
made by this version: the identifiers of the questions this round asks that the round before did not, and of those
it asked that are gone; a fix that raises another question shows in the first), `answered_moved` (where there are any:
the questions a decision answers whose figures or places moved since that round, as `id`, `was` and `now`, the two counts
where the question begins with one and more are counted now, else null; for a question that round neither asked nor
answered `was` is 0 and `now` its count, or null where it begins with no count; the decision still answers them, so check that it covers what is there), `project` and `previous` (relative
to the round's folder), the
relative paths `review`, `render`, `analysis`, `compare`, `seconds` per step and `runtime_seconds`. With `--clip`, the comparison's `clip` names the old-then-new MP3
(or why it was not made). A round's folder can stand for its render wherever a command takes a render folder;
`compare` of two rounds names its report after the first, and `analyze` of a round needs `--output` (the round wrote
its `analysis.json`).
With a `plan` in the project, the round also records `plan` (the plan as it stands in this round), `plan_first` (the
plan as first written, carried from round to round so that it outlives the earlier rounds' folders) and, where the
two differ, `plan_changed` (`identity`, `high_point`, `section <id>`). A round whose project has no plan any more
still carries `plan_first` on, and its `plan_changed` says the whole plan is gone.
Where a section of the plan gives an `intensity` (0.12), the round's last stage records `arc`, a description: `sections`
(each planned section's `intensity` beside the render's `rms_dbfs` for it), `high_point` (every section with the largest
intensity), `louder_than_high_point` (a section planned lower that measures at least `margin_db`, 1 dB, this skill's
margin, above the quietest high point, with `above_db`), `not_measured` and `not_in_piece` (a planned section the piece does not have yet, such as a staged piece's unwritten coda: ranked with the others, so a high point still to be written stays the high point); the summary prints it in one line. Never a question.

## report.json (render)

| Key | What it holds |
|---|---|
| `status` | `TECHNICAL_PASS_AUDITION_PENDING` (a full render), `DRAFT_PASS` (a draft: deliver a full render), `FAIL` |
| `failed` | only in a render that stopped before its report: `after_stage` (the last stage it finished, as in `stage_seconds`), `part` (the first part that stopped, or null) and `error`; such a report holds `status`, `title`, `draft`, `stage_seconds` and `runtime_seconds` besides. `--previous`, `compare` and `analyze --reference` refuse it |
| `draft`, `left_out` | whether it is a draft, and what a draft leaves out (master.flac, in a bus-chain render the MP3 check, a loop's Ogg copies and layers) |
| `earlier_delivery_removed` | only in a draft taken up (`--resume`) in a folder that held a full render: that render's `master.flac`, `loop.ogg` and layer files, which the draft removed as an earlier master's; a full render makes them again |
| `delivery_needs`, `tail` | where the master still sounds in its last 50 ms (the check `tail_quiet`, under −60 dBFS): `tail` gives `last_50ms_dbfs`, `falling_db_per_second` (a line through the last second's level), `rises_at_the_end` (the last fifth of a second rises by 3 dB a second or more: a note or an echo that begins there, or a level that is raised) and `more_seconds_estimated` (how much longer `clock.tail_seconds` would have to be, to the next half second; null where the level falls by less than 3 dB a second or rises at the end). A full render fails on it. A draft passes and lists `tail_quiet` in `delivery_needs`, and its summary says so at every draft until the tail is long enough |
| `checks` | every delivery check, true or false: finite audio, no clipping, the true-peak ceiling, the exact length, 48 kHz 24-bit stereo, a quiet tail, the MIDI note count, the MP3's loudness, the buses and returns adding up to the premix, the loop's points and cues |
| `master`, `premaster` | the delivered master and the mix before mastering: `integrated_lufs`, `true_peak_dbtp`, `lra_lu` (loudness range, EBU Tech 3342), `sample_peak_dbfs`, `clipped_samples`, `frames`, `seconds`, `sha256`; the master also `highest_sample`: where its highest sample lies (`seconds`, and `bar`, or `in_tail` past the last bar) |
| `silent_end_seconds`, `clock_tail_seconds` | how long the file ends under -60 dBFS, and the project's tail (not for a loop, which folds its tail); from 3 s, on a tail longer than the least of 1 s, the summary says a shorter `clock.tail_seconds` would end it sooner |
| `mastering` | the bus chain's record: `target_lufs`, `mixed` (after the master chain), `passes` (each delivery pass: gain, limiter ceiling, loudness, true peak), `limiting_db` (level the clipper and limiter took per section), `true_peak_ceiling_dbtp` (−1, or −2 above −14 LUFS), `limiter_dbfs`; with `dynamics: "wide"` also `peak_held_db` and `lra_lu` and no `limiting_db`, and with `mix.range_lu` also `range`. With `mix.rules: 2` also `rules`. A wide master under version 2 has no limiter at all: its `limiter_dbfs` and its pass's `limit_dbfs` are `null`, and it has none of the fields that follow. A glue or loud master under version 2 has `limiter_dbtp` (the true peak the limiter aimed at) in place of `limiter_dbfs`, and `limiter`: `release_ms`, `lookahead_ms`, `share_of_time_pct` (how much of the piece it worked in) and `deepest_db`; each pass then holds `limit_dbtp` and `taken_db` (the level the clipper and limiter took, which the gain put back) |
| `buses` | `assignment` (part to bus), `spaces` (part to reverb), `returns` (the reverb and delay returns in `returns/`; the `bus_*.wav` beside them are not listed), `level_change_db` (each bus against the sum of its stems, also in bus_level_change_db.json), `sum_minus_premix_peak_dbfs`. With `mix.rules: 2` also `rules`, what the mix set from the project, kept in `returns/mix_rules.json` too: `lead_threshold_dbfs` (the lead bus's compressor threshold, 6 dB over the loudest lead part's written level; `null` without a lead part and in a wide mix, where no bus compresses) and `reverb` (`null`, or with `mix.c80_db` the returns' `gain_db` and `c80_asked_db`, `c80_written_db`, `c80_db` and `c80_reached`) |
| `sections` | per section: `start_seconds`, `end_seconds`, `rms_dbfs`, `side_mid_db`, `active_tracks` |
| `mp3` | `mp3_lufs`, `mp3_true_peak_dbtp`, `matches` (within 0.2 LU of the master's loudness plus `gain_db`, the gain the encode took to meet the ceiling: a master at -0.85 LUFS encoded with -0.31 dB is matched against -1.16), `encodes` and `gain_db` (0.12: the MP3 is encoded again, at most three times, while its decoded true peak is over the ceiling), `ceiling_dbtp`, `ceiling_met`, `over_full_scale` (the decoded MP3's true peak above 0 dBTP, named in the summary); none in a draft |
| `headphones` | with `mix.headphones`: `file` (headphones.wav, beside it headphones.mp3), `integrated_lufs`, `true_peak_dbtp`, `reflections` (whether the room's first reflections are in), `responses` (the head responses' source and licence), `parts` (per part: `points`, 1 or 3, with `side_db` where its two channels differ; `by`, how its place is given; `lowest_degrees` and `highest_degrees`, clockwise from straight ahead and not wrapped at 360), `left_out` (what of the mix the headphone version does without), `limiting_db`. Its own stems, buses and returns are in `headphones/`; `process_seconds` has its FFmpeg runs under `headphone version`. `compare` compares `headphones.wav` where either render has one |
| `loop` | a game loop: `start_sample`, `end_sample`, `length_samples`, `bpm`, `bar_beats` and `beat_count` (null where the tempo changes), `sections` (cue points), `files`, `gain_db`, `seam` (meter, timbre, pitch, abruptness and volume across the loop point; `seam.abruptness.folded_tail_lufs` is every lap of the tail that lies over the loop's first second), `layers` |
| `surge_fx` | parts with `mix.surge_fx`: `applied` (part to `level_change_db`) and `bypassed` (part to the reason); a headphone version whose chain did otherwise than its part's is in either as "<part> (headphone version)", from the receipts, also where a stem came from the cache; `varies` (part to the effects and controls set to vary, where any is) and `headphones_own_take` (parts whose headphone version ran such a chain again, the stem's take not kept) |
| `cache_hits`, `stems_reused`, `stem_count` | parts whose raw synthesis, and whose processed stem, came from the cache |
| `stage_seconds`, `process_seconds`, `runtime_seconds` | seconds per stage (they add up to the runtime) and in FFmpeg by kind |
| `validation`, `dependencies`, `project_sha256`, `renderer_sha256` | the project's validation, the tools and banks with their hashes; `dependencies.character_banks` names, by part, the small bank a part with a `character` played (its cache entry's `key`, its `sha256` and the configured bank it was `derived_from`) |

## stem_receipts.json (render)

One entry per part: `track`, `cache_key` (its cache entry), `cache_hit` (raw synthesis from the cache), `stem_key` (the
key of what its processed stem depends on: the same key and other audio is a part processed anew into other samples),
`stem_reused` (processed stem from the cache), `gain_db` and `reference_level_dbfs` (the gain that set its level), `filter_chain`
(the FFmpeg processing), `raw_sha256`, `stem_sha256`, `same_pitch_retrigger_trims`, and where they apply `soundfont`,
`expressive` (crossfaded dynamics), `surge` (`rendered_with`, the fallback and why), `amp` (a part through `mix.amp`: `voice`, `drive`, `input_gain_db`, `bank_measured`, `input_peak` and `fold_loss_db`), `strung` (a part played by string: `passes`, `strings`, the counts `open`, `palm`, `dead` and `ended_by_next_stroke`, and `tail_seconds`), `automation_points` (the
automation, applied after the chain), `nearly_silent` (an audition's context part kept at its own level), `stage`
(depth and early reflections), `production` (what each production tool did), `surge_fx` (a part with `mix.surge_fx`: `state`, `applied` or `bypassed` with its `reason`; applied, `chain`, each effect with every parameter as the plugin showed it (an Airwindows effect with its `algorithm` and its knobs by the table's names), `level_change_db`, by how much the chain moved the part's level before it was brought back, and `repeat`: `exact` (the same samples each run), `rounding` (Tape last in its chain: within −120 dBFS) or `varies`, with `varies` naming the effects and controls (`tape (before another effect)` where an effect follows Tape, which can enlarge its difference) and, for a chain that is not exact, `take_reused` (whether the take kept in the part's cache entry played) and `take_key` (the take's key, which a later render checks before it uses the stem again); `cached` false where a run failed and the stem was not kept), `surge_fx_headphones` (where the headphone version's chain did otherwise than the stem's), `surge_fx_headphones_own_take` (where the headphone version ran a chain that is not exact again, the stem's take not kept or read), `unlocked_cache` (the cache's drive could
not lock the entry, or the entry's folder could not be made there for want of permission, so the part was made in the
render's own `unlocked_cache/` folder: none of the cache's files was read or written, and trying for the lock made at
most the entry's folder and its `entry.lock`; the folder is the render's own, which `clean` takes with the render by
its record, never as a cache), `cache_rejected` (`raw` or `stem`: why a cached take or processed stem was not used
and was made again; before one is used its own header must say float32 stereo at 48 kHz with its data inside the
file, and its length be the render's frames exactly, or for FluidSynth, layered and Surge XT takes, whose tails vary,
at most 31 minutes; only the render that found it says so) and `seconds`: `waiting` (for another render's hold on the same cache entry, or for
memory while other parts held it), `synthesis` and `processing`.

## score_review.json (review)

The summary opens with the score at a glance: the parts sounding in each section, the harmony's pace and the melody's rhythm, each figure with its rule, and each part's processing beside what its style's map documents for its role. Then come its questions, each with an identifier: where the score departs from the plan, where nothing changes, where a rhythm or harmony part plays the chorus as it played the verse (with the count of each such part's bar rhythms and chords by section above them), where parts move as blocks or never push, notes outside the written chord that are not resolved by step, parallel fifths and octaves between independent parts, close intervals under their low interval limits, a synth sound whose attack the notes end inside or that dies away under held harmony (`sound_attack`, `sound_decay`), and, with Surge XT installed, built-in synth presets a Surge patch covers.

Each check's figures sit under its own key, its examples too (`vertical_minor_seconds_ninths.examples`, `outside_chord.examples`); there is no `examples` at the top level.

| Key | What it holds |
|---|---|
| `prompts` | every review question, as the summary prints them |
| `association` questions | `association.missing` (the project records none), `association.whole` (words without the whole made of them), `association.gives` (the whole gave the music fewer than three levels); a project with `"association": {"none": "..."}` is asked none of them |
| `answered` | the questions a decision answers and that are therefore not asked: `id`, the question's `text` with what it counts now, the `reason` (the decision after the identifier and its colon), and where the question counts places (collisions, parallels, close intervals, notes outside the chord, transposed samples) `places`, a digest of them, so that a round can tell a fault that moved at the same count (`answered_moved` in round.json). An identifier holds no colon followed by a space, and the names in it are joined by plus signs: in a name a per cent sign is written `%25` and a plus sign `%2B`, and a space after a colon `%20` (a section named `answer: reprise` gives `plan:answer:%20reprise`; the sections `a+b` and `c` give `sections_alike:a%2Bb+c`), so no two questions about different names share an identifier. The identifier a decision answers is the text before its first colon and space, that one and no other, in every round; the summary prints each question's identifier in brackets |
| `plan` | null for a project without a plan, else the plan read against the score: `identity`; `high_point` (`section`, `means`, `in_piece`); `commitments`, `kept` and `differences` (counts of the statements that can be read off a score); and per planned section `kept` (the commitments the score holds), `differs` (each with `what`, `planned`, `found` and the sentence the question prints), `unread` (what cannot be read and why: a first section has none before it, a project without `harmony` has no pace) and `what_differs` (the plan's own sentence, compared with nothing); a section whose `leads` names one part adds `lead_top_line` (that part's top-line median, a description), and one whose `leads` is a list of spans adds `lead_spans`, a description of each span: `id` (`<section>.<n>`), `part`, the written `from` and `to`, and where the span can be read `attacks` and `median_pitch` (its top line; `median_unread` says why where the part only holds a note there) |
| `questions` | the same questions, each with its `text` and an `id` that does not depend on the wording: the kind of question and, after a colon, the part, the parts or the section it is about (`vertical`, `outside_chord.melody`, `sections_alike:verse+chorus`, `stiffness:keys`, `restatement:chorus`, `sound_attack:pad`, `sound_decay:pad`). Rounds and versions are compared by these |
| `views` | the score at a glance, which the summary prints before the questions. `parts_by_section`: per section the parts that sound in it, attacked there or held into it, each with `attacks`, `held_in`, `notes_per_bar`, `low` and `high`, `velocity`; `part_sets`: how many different sets of parts the sections have. `harmony_pace`: `entries` of `harmony`, `changes` (a chord that differs from the one before it, however it is spelled; the same chord written again is none), `changes_per_bar`, `kinds` (triad, added, seventh, extended, altered) and the same by section. `melody_rhythm`: for each part with the role `melody`, `syncopated_pct` and `pushes_pct` by the rule of `stiffness`, `longest_run` (the longest stretch it sounds without a rest of half a beat: `beats`, `seconds`, `from_bar`, `to_bar`), `bar_rhythms`, and by section its attacks, syncopations, pushes, rests and phrases. `accompaniment` (0.11): for each other pitched part, `bars`, `rhythms` (how many sets of attack positions its bars have, to the same grid), `rhythm` (the commonest, as beats from 1) and `rhythm_share` (of the bars it plays in), `attacks`, `chords` (two or more notes attacked at one position), `shapes` (their semitones above the lowest note: 0-7-12 is a power chord with its octave), `shape` and `shape_share`, `kind` and `kind_share` (octave, power, triad, sus, seventh or added, in any inversion) and `kinds`, `register` (the median pitch attacked) and `length` (the median written length, in beats); `sections`, the same for each section of 4 bars or more in whose bars it attacks in 3 of 4, there `rhythm_share` of the section's bars, so a bar it rests in counts against it; `short`, the same for each shorter section it attacks in (no comparison reads them, but a stretch played the same through them must hold there too); `absent`, the sections of 4 bars or more where it attacks in fewer, and the shorter ones where it does not attack (the summary prints the rhythm and harmony parts). `treatment` (0.11): `style` (the entry governing the mix) and per part `tools` (the processing catalog's ids its mix and kit use, as written), `kinds`, `character_tools` (how many of them change its character: colour, modulation, lo-fi, noise, sound design), `preset_effects` (a Surge XT part, whose preset's own effects are not read), `stand_ins` (its tools of the skill's own that stand in for a plugin's where Surge XT Effects is missing, the chorus, phaser, flanger, saturation or tape wobble, each with the plugin tools its catalog entry's `prefer` names) and `documented`, what the style's map documents for its role: each `kind`, `how` (usual, often, documented), `context` (what it was applied to), `source`, `none` (little or none of it) and `has` (whether the part has a tool of that kind), and `borrowed_from` where the style's family borrows another family's map for the role (`treatments_from` in style-maps.json); the summary prints each part's tools once, then the documented entries once for each role, then the stand-ins. They describe the score; none is a question or a mark |
| `tracks` | per part: notes, pitch range, duration values, velocity range, key gaps, step share, phrase labels; for a Surge or built-in synth part `sound`, what `sound_attack` and `sound_decay` read: `what` it plays, `attack_s` (seconds to half its level), `decays` (whether it dies 12 dB away within 1.2 s held), `from` (the catalog's held probe note, or its envelope), a figure null where nothing gives it (a Surge part that Surge XT plays with `swell`, macros or `velocity_to_cutoff`, or with its mod wheel moved on a patch whose wheel moves anything, has neither, as the catalog measured the patch at its saved settings with the wheel at rest, and neither has one on a patch whose envelopes a note's velocity, its key or another source that differs from note to note moves (the catalog's `per_note`), as it measured one note at velocity 100; one that plays its fallback is read from the fallback's envelope) |
| `sections` | per section: seconds, active parts, onsets by role |
| `vertical_minor_seconds_ninths` | `count` (two notes of pitched parts a minor second or a minor ninth apart that sound together half a beat or more, one of them lasting three quarters of a beat or more, as written), `foreground_count`, `by_parts`, `examples` (the first 40 by beat, each `at`, `parts`, `pitches`, `ids` (the two notes, the lower pitch first), `overlap_beats`); `wider` (`two_octaves`, `three_octaves_or_more`: the same semitone further apart, not counted and not asked about); `exposed_count` and `exposed` (the counted clashes that begin on a downbeat or a half-bar and sound a beat or more as written; the 40 longest, longest first, each with `semitones` and `place`; up to five are asked one by one as `clash:<part>.<note>+<part>.<note>`) |
| `outside_chord` | `count` and `examples` of the notes not resolved by step (each `at`, `track`, `note`, `id` and `struck` (the note and where it begins: a note held into a chord is named `at` the chord's beat, which is not where the note is written), `chord`, `approach`, `departure`: the motion into and out of the note in its voice, such as `a rest` or `leap up`), `not_resolved_by_step` (by melody, bass and accompaniment), `tracks` (each part's notes outside the chord counted by kind: passing, neighbour, suspension and the rest), `unparsed_symbols`. In a chordal part a pitch repeated across a rest of up to a beat is read as one held voice, so a gap between the repeats is not seen; a second reading splits the repeat at a rest of half a beat or more, and a note is listed only where both readings find it unresolved (from 0.12: a neighbour figure such as C4-B♭3-C4 had read as `a rest, leap up`) |
| `parallel_fifths_octaves` | `count`, `by_pair`, `examples` (each `at`, `parts`, `interval`, `pitches`), `octaves_in_doublings` |
| `low_intervals` | `count`, `by_parts`, `furthest_below`, `examples` (each `at`, `parts`, `interval`, `notes`, `limit`) |
| `repetition` | `static_spans`, `part_loops`, `literal_returns`, `arrivals_thinner_than_before`, `sections_alike`, `energy` per section |
| `stiffness` | `block_chord_parts`, `parts`, `no_pushes_anywhere` |
| `melody_sections` | per section: phrases (a phrase ends at a rest of half a beat or at a note held a beat and a half), the longest of them (`longest_without_breath_*`: a guess at phrasing, not a measure of rest, which `views.melody_rhythm.longest_run` is), leaps, bars restated, the peak and where it falls |
| `transposed_samples`, `cannot_render` | with `--config`: notes played from samples far from their pitch, notes outside a preset, parts the banks cannot play |
| `one_recorded_dynamic` | with `--config`, only where there is one: the sustained parts (`part`, `preset`) whose preset has one recorded dynamic where its bank records several for other instruments (the piccolo of `vsco_extra`): a crescendo written for one changes its level, not its tone, and the swells of version 2 pass it by. A description, never a question |
| (question `bend:<part>`) | notes that `performance.bend` keeps a quarter-tone (50 cents) or more off their written pitch through most of the time they sound: a scoop written as one point ramps across the notes before it, and a bend not brought back leaves the notes after it off. A note's own short scoop or a vibrato about its pitch is not counted, nor a part whose engine or `reverse` plays no wheel; a held bend or a long glide that is meant is answered by a decision |
| (question `piano:<part>`) | with `--config` and the `vcsl` bank installed: a piano part played on another piano than the Steinway grand ([piano-and-chamber.md](piano-and-chamber.md)); it has no field of its own, and a decision that begins with its identifier answers it. It is asked of the project's own banks only: a bank that someone configured themselves, the default bank included, may hold anything at any program |
| (question `unchanging:<part>`) | a rhythm or harmony part that plays a chorus (an arrival section: chorus, hook, drop, refrain, sabi and the like) as a verse or build of its own approach was (a verse, the A- or B-melo, a pre-chorus, after the arrival before it): the same commonest bar rhythm in 90% of the section's bars in each, chords in both or neither and then of the same kind in 90% of them, the median pitch within 7 semitones and the median note length within 1.5 times; or one rhythm and chord shape, about one register and length, through every section of its stretch, a short one too (none it rests in or plays otherwise between), of two kinds of section or more (verse1, Verse 2 and Verse II are one kind). Counted from `views.accompaniment`; the numbers are this skill's. Asked only where the style governing the form says its sections differ in texture (the pop, J-pop and rock families: Summach 2012; Koozin 2011); not of a part whose loop `repetition` asks about, nor over sections where every part repeats one block (`static_texture`). In riff-based rock (heavy metal, thrash, doom, extreme metal, metalcore, nu metal, power metal, punk and progressive, where math rock is written) it is not asked where the bass or the kit changes between the sections it compares (each boundary into an arrival, for a part unchanged throughout): the commonest bar of the bass (its attack positions) or of the kit (each stroke's role and position) differs between the two and takes at least half the bars of each. A riff carried on while the drums shift makes a new section in metal (Hudson 2021, [2.1.1]); punk and progressive are this skill's extension. The kit's roles come from the key that plays (through `key_map`), on a drum machine or a kit that follows the General MIDI drum map (the default bank's Standard, Room, Power, Electronic, TR-808, Jazz and Brush kits, read where `review --config` says which bank a part plays); any other kit is no witness. Of the 126 rhythm and harmony parts of the 0.9.1 gallery's 25 pieces and three others, it asked of 5: a rhythm guitar in each of the four J-pop and J-rock band pieces, whose verse and chorus were alike, and a ballad's piano |
| (question `treatment:<part>+<kind>+<family>`) | built, asked of no family in 0.11 (style-maps.json's `treatment_part` asks false): a part without a tool of a kind that its style's map calls usual for its role. On the same 28 projects it asked 4 parts, an acoustic piano and strings about an electric piano's tremolo, none rightly; it waits for entries that say which instrument they concern. The description (`views.treatment`) is there for every piece |
| `loop_seam` | a game loop's seam from the score. The pitches are the keys as written: a `performance.bend` is not read into them. |

`notes.csv` lists every note with its bar, beat, pitch, velocity, timing and performed seconds (its header alone for a score without a note); `arrangement.md` is
the sections, the authored decisions and the questions as a page.

Stems, `returns/` and `premix.wav` are 32-bit float WAV, which Python's `wave` module refuses: read them with
`samples, info = musiclib.audio.read_wav(path)` (the rate is `info['sample_rate']`).

## analysis.json (analyze)

| Key | What it holds |
|---|---|
| `sections`, and with `--span` `spans` | per section (per span) of the master: `level_lufs_ungated`, `peak_dbfs`, `crest_db`, `band_share_pct` (six bands), `lr_correlation`, `mono_sum_change_db` |
| `lead_presence` | per section and span: `lead_active_frames` (the analysis frames in which the lead sounds within 35 dB of its loudest; a frame is a window of 4096 samples, about 85 ms, one every 1024 samples, about 21 ms, counted in the section where its centre falls, so one near a section's edge hears up to 43 ms of the next), and where there are five or more `lead_minus_accompaniment_level_db`, its band-wise `_db_median` and `_db_p10`, `masked_share_pct`; a section where the lead rests (an instrumental intro, a break) has `lead_active_frames` alone, so read the others with a default; the list is empty where the render has no lead (no part on the lead bus or of role `melody`) or no other part to set it against |
| `lead_tracks`, `lead_source` | what `lead_presence` took as the lead: the lead bus (`buses`), or where no part is on it, and on the room chain, the stems of role `melody` (`stems`) |
| `lead_spans` | only where the plan hands the lead from part to part inside a section (`leads` as a list of spans, [schema.md](schema.md)): one row per span, `id` (`<section>.<n>`), `section`, the written `from` and `to`, `carrier`, and the figures of `lead_presence` for the carrier's stem against the sum of every other stem in the span, its frames counted against the carrier's loudest frame in the span; `unread` says why a span has none (a span review cannot place, a part the project does not have, a carrier silent on its stem there, or nothing else sounding). The sections keep their own `lead_presence` rows |
| `melody_groups` | per section and span: `melody_group` (the melody and the parts doubling it), `melody_group_minus_rest_db`, `balance` (parts close to it: `level_minus_melody_db`, `suggested_cut_db`) |
| `stem_levels_lufs_ungated` | each part's level per section and span |
| `tonal_balance` | `slope_db_per_octave_100hz_4khz`, `low_end_vs_line_db`, `top_end_vs_line_db`, `third_octaves_db`, the published range it is read against |
| `published_genre` | with a `style` whose mix axis has a published measurement: the `genre`, its mean `slope` (Pestana et al. 2013), `set_by` (the entry or family it comes from), the `master_slope` and their `difference`; null otherwise ([measuring.md](measuring.md)) |
| `top_end` | which parts carry the top: `band_hz` (6 to 16 kHz), `by_part` (each part's `share_pct` of the stems' power in the band, the largest first, with `drums` (a drum part: the `drums` flag, a drum machine, the role or a kit's patch, wherever the mix sends it), a `lowpass_hz` under the band's top and the `amp` voice it plays through, where it has them) and `drums_share_pct`. A stem's power is its two channels' power added; the shares are rounded, the order and the drums' share are the powers' own. From the stems, so before the buses, the shared reverbs and the master: where the top comes from, not how loud it is |
| `reference_comparison` | with `--reference`: the slope, low and top end, each octave, width, loudness, peak to loudness and loudness range minus the reference's |
| `reverb` | a bus-chain render with reverb, from the project and the spaces' impulse responses: `early_decay_time_s` (of the spaces in use, weighted by what the parts send into each), `clarity_c80_db` (the mix taken as one room; `analyze` needs the render's `project.json`) with `hall_c80_db` (the range Barron recommends for concert halls) and, where the project asks one, `c80_asked_db`, and `spaces` |
| `master`, `side_minus_mid_db`, `warnings` | `integrated_lufs`, `true_peak_dbtp`, `lra_lu`, `plr_db`; width per band; what the analysis flags |

How to read these is in [measuring.md](measuring.md). At its peak `analyze` holds about ten float64 copies of the
song (9.7 measured on songs of one to four minutes with 14 parts): about 0.46 GB a minute of music. `analyze` and
`compare` read a render folder's own files only and refuse one holding links, or one that is itself a link (the
render inside a round too); a report's bus names are the mix's six or it is refused; no WAV longer than 31 minutes, the
longest a render can be, is read, a reference included.

## `compare_<name>.json` (compare)

`summary` holds what the printed summary shows: `project` (the edits; a field holding a list or an object is named down to
what changed in it, `surge_fx[1].params.output_mix`, up to eight places), `synthesized_again`, `same_inputs_new_take`
(Surge XT parts with unchanged inputs, a new take), `changed_from_cache` (parts whose audio differs and that the later
render took from the cache, where an earlier render had put it: another version of the part, or an earlier take of a Surge XT part), `effects_played_anew` (parts whose later stem played a Surge XT Effects chain set to vary anew, no take kept from before, each with what makes it vary: part of a change there is the effect's own), `same_inputs_other_audio` (parts processed from the same inputs, their `stem_key` the same, into other samples), `changed` (one line per changed file) and `identical` (counts).
`files.<stems|buses|returns|premix|master>.<name>` (and `files.headphones.headphones` where either render has a headphone version; `{"added": true}` or `{"removed": true}` for a file only one render has) holds per file `identical`, or `level_db` (the one gain that
matches the two files; null where matching by it leaves more than half the file's power, as in a part rewritten), `passages` (each
`start_s`, `end_s`, `from`, `to` and, in a file that mixes parts, `follows_part_levels`), `difference_db` and `difference_peak_dbfs`;
`project_changes` the edits field by field (the decisions and the revision history are not among them: they change no sound), `processing` the summary's two lists of the processing, `synthesis` the parts in five lists (the summary's three, `reused` for
those the later render took from the cache, `same_audio_synthesized_again` for those it synthesized to the same audio), `master_lufs` both masters' loudness, and `clip`
the A/B clip (`levels_lufs`: the two excerpts' loudness as cut, before the louder is brought to the quieter's level). Where notes changed, both excerpts reach the change from one distance: the earliest changed note (`anchor`, bar:beat, each note's place read in its own project's bars; a removed one at its old place, a moved one at the earlier of its two; a change to `performance.notes[id].in`, the digests `keep` reads, is no change) less the larger of the spans of beats that 1.5 s covers before it in each render, so each has at least 1.5 s before the change; `written_start` is the start in the later render's bars, and `written_starts` in each render's own (one bar:beat unless a meter changed between the start and the change); `starts_s` gives each excerpt's start in its own render (a version-2 render's played tempo as effective.json records it). Where no note changed (a mix edit, a new part, a retake) both start 1.5 s before the master's first change, as before 0.12. `before`, `after` and the clip's `file` are relative to the report's folder.

## audition.json (audition)

`versions` in playing order: `sound`, `engine`, `master_lufs` (the version's render, its ring-out included),
`cut_lufs` (the cut the MP3 plays, before the versions are matched), `part_rms_dbfs`, `part_brightness` (`centroid_hz`,
`above_2k_pct`, `above_5k_pct`), and where they apply `surge_character`, `surge_controls` (what the mod wheel and
macros move), `rendered_with`, `fallback` and `reason`, `performance_left_out` (what the sound cannot take, and with
`--solo` a duck on a part left out), and `character_figures` (0.13), read on the part's longest held note that sounds
through its middle, in its raw take: `note` (the key played), `held_s`, `noise_db_vs_tone`, `vibrato_cents_spread` and
`vibrato_hz` (none for a swing under 5 cents), `distance_db_from_recording` (the mean absolute third-octave difference from
the version with no character), and for a part with a character its `params` and `past_measured` (what lies outside the ranges measured for its family, or has no measurement behind it); they describe,
and the note's figures are left out where no note holds a quarter second. Also `kind`, `title`, `project` (relative to the audition's folder), `track`,
`bars`, `solo`, `status` (`RUNNING` from the start, then `PASS`, or `FAIL` with `failed`: the `version` that stopped it
and its `error`), `each_seconds`, `gap_seconds`, `loudness_lufs` (the level every cut plays at: the quietest cut's,
lower where the peak guard turned them all down) and `fallbacks`. Each version's render and its `cut.wav` are in its
numbered folder.

## profile.json (profile)

`studio.py profile` describes the written score, by part and by section: descriptors after Yang and Lerch (2020), which show what
changed and not what is better.

| Key | What it holds |
|---|---|
| `title`, `bars`, `meter`, `tempo`, `seconds`, `parts_with_notes`, `notes`, `notes_per_bar`, `melody_part`, `note` | the piece as a whole |
| `parts` | by part id: `role`, `notes` (0 and nothing more for a part without notes), `notes_per_bar`, `ioi_beats` and `lengths_beats` (the four commonest gaps between onsets and note lengths, in beats, each with its share in %), `offbeat_onsets_pct`, `downbeat_onsets_pct`, `rhythm_repeat_pct`, `polyphony_max`, `velocity` (`mean`, `sd`, `range`). A drum part adds `drum_keys`. A pitched part adds `register` (`low`, `high`, `median`, `span`), `pitch_classes_used`, `pitch_class_entropy_bits` and `top_line` (`notes`, `mean_abs_interval`, `repeats_pct`, `steps_pct`, `leaps_pct`, `largest_leap`, `direction_changes_pct`, `recurring_cells_pct`; null for a line under three notes) |
| `sections` | per section: `section`, `bars`, `notes_per_bar` (by part id), `onsets_per_second`, `melody_median`, `melody_high`, and `melody` (null under four notes): `phrases`, `longest_without_breath_beats`, `longest_without_breath_s`, `leaps`, `bars_restated`, `bars_compared`, `peak`, `peak_times`, `peak_first_at_pct`, `phrase_starts_beats` |

## clean (its report)

`studio.py clean` writes nothing of its own; `--json` prints its report: `dry_run` (true unless `--remove` was given),
`listed` (each folder it takes files from, or would: `kind` render, round, audition, review or cache entry, `path`, `bytes`,
`whole` whether the folder goes (with any empty folder in it; clean touches no other empty folder), and `kept_inside`, the first 20 of what stays in it: files no tool recorded or changed
since, and the folders inside it that stay, ending in `/`),
`bytes`, `kept` (the folders kept: a round by its own folder, which stays whole with its render) and `cache_entries_kept`, `left_alone` (folders of another piece, whose piece cannot be read, with no
files.json (made before 0.4.0), a render, round or audition at work, or inside one, a folder of which nothing can go
(`why` names what stays in it: a file no tool recorded, a take a kept render plays), a cache that cannot be shown to be this piece's or whose entries a render that stays may play (`kind` cache), cache entries holding files renders did not write there or that changed since: `kind`,
`path`, `title`, `why`) and `not_removed` (what was held open or in use by a render, with the
`error` and, for a folder, `bytes_removed`, what of it did go).  A render, round or audition holds its folder's lock file `work.lock` while it runs and removes it when it
ends, `analyze` and `compare` hold the renders they read, and clean takes the same lock before it looks inside a
folder, keeping it, and those of the tool folders holding it, until it is done there; its dry run looks at each lock
without creating any.

## files.json (every folder)

Every folder a command writes holds `files.json`: `kind` (`music-production files`) and `files`, each file the tools
wrote there by its path relative to the folder, with its size, modification time and file number (`st_ino`). `clean`
removes a file only while that record lists it unchanged, as Ninja's clean tool removes only the outputs its build log
names (Ninja manual); a file put in such a folder, or changed since, stays, and so does a copy put in a file's place,
even one that keeps its size and time. A folder copied elsewhere, rather than moved, is so not the tools' any more:
`clean` leaves it and `--resume` refuses it. Installed banks and tools keep one in the runtime folder: an installer
replaces only what it recorded there and sets anything else aside as `<name>.replaced-<time>`.

While a render works, its folder and each cache entry it writes also hold `files.journal`, appended line by line: each
new file's name before the file is made and again, with its file number, once it is made (the render writes every file
under a new name of its own and gives it its name when it is whole), and each file's size, time and number before it
takes its name, as a database logs a change before it makes it (PostgreSQL documentation, Write-Ahead Logging). A
killed render so leaves only files its record or its journal proves: `--resume` removes those half written and takes
up the rest, and `clean` removes them with the recorded files. A name alone proves nothing: the journal proves the
file it noted, by its number, so a file put later under a name it holds, a copy even, is not the render's, and a
render killed in the instant between making a new file and noting it made leaves that file unproven. `--resume` names
such a file and stops, and `clean` leaves it. A file the render made stays the render's whatever is written into it
afterwards, as the programs it runs write their output into the file made for them: the temporary files of a render
(`.<name>.<random part>`) are its working space, so copy elsewhere what a stopped render left under such a name and is
worth keeping, before the next `--resume` or `clean`. A program the killed render had started (FluidSynth, FFmpeg, the
Surge host) can run on to its end and hold its new file meanwhile, which Windows will not let go: that file stays, the
journal naming it, until the next render or `clean` removes it. One case more leaves a file nothing proves: a
`--resume` or `clean` run before such a program has opened its output removes the file the render made for it, and the
program then makes another under that name (FluidSynth opens its output once its SoundFont is loaded: 0.1 to 6 seconds
after it starts on the three banks we measured, on one machine). That file stays too, named, until it is removed by
hand; the master is the same. The journal goes when the render ends and its record lists everything. A cache entry
keeps a `files.json` of its own, of what renders wrote in it, and `clean` removes an entry by it; an entry of 0.4.0,
which has none, goes by the names renders gave their files, its key and its receipt, as before. A render killed before
its first file, `render_input.json` (which names the piece too), leaves a folder `clean` cannot tell for a render's:
it stays, and `--resume` takes it up.

## What stays local

The records meant to be shared name files relative to their folders: round.json, the comparisons, audition.json and
the receipts. The logs (`logs/`, and each process's `*.process.json` with its command line) and the configuration
hold the full local paths, which can include your user name: share a render folder without them. Delivered audio
carries no tags from the files it was made from (every FFmpeg output is written with `-map_metadata -1`), only
FFmpeg's encoder tag and, in a loop's OGG, its `LOOPSTART` and `LOOPLENGTH`.
