# Style map: folk and roots traditions

Dance-tune and string-band traditions of Europe and North America: Celtic music, klezmer, bluegrass and country. Read
[style-maps.md](style-maps.md) first for the axes and for combining entries; the instruments are in
[soundbanks.md](soundbanks.md). Bagpipes (0:109), accordion (0:21), banjo (0:105) and mandolin (16:25) are General MIDI
presets of the default bank and nothing more; there is no concertina, bouzouki, cimbalom or pedal steel.

Contents: [Shared by the family](#shared-by-the-family) · [Celtic](#celtic) · [Klezmer](#klezmer) ·
[Bluegrass](#bluegrass) · [Country](#country) · [Sources](#sources)

Source tags: WP is Wikipedia, read on 9 November 2026, by article.

## Shared by the family

- **The fiddle.** Every entry here has it: the `vsco` solo violin (0:40) and the `iowa_strings` violin play it, with
  `performance.legato` and short notes for the bowing.
- **Stand-ins**, this skill's choice: the `vcsl_world` strumstick, a fretted dulcimer, for plucked folk strings; the
  `vcsl_winds` recorders and ocarina for a whistle; the `vcsl` and `vcsl_world` harps; the `vcsl_world` frame drums for
  the bodhrán. Name each in `decisions`.
- **The spectrum.** Number ones tagged folk slope −1.18 on Pestana et al. (2013)'s log-log measure over 100 Hz–10 kHz
  (jazz −1.29, pop −0.94): acoustic music falls away at the top. `analyze` sets the master beside it
  ([performance-and-mix.md](performance-and-mix.md), Brightness and air).

For the family, `review` keeps every default: no source read describes a limit to change.

## Celtic

The folk music of the Celtic nations: dance tunes on fiddle, pipes, whistle, flute and harp, the strathspey in
Scotland, harp melodies with a sung counter-melody in Wales. `folk/celtic`

| Axis | Traits | From |
|---|---|---|
| `tempo` | no source read | |
| `harmony` | no source read | |
| `melody` | in the Welsh cerdd dant, a counter-melody sung over a harp melody | WP Celtic music |
| `rhythm` | reels; strathspeys in Highland Scotland and Cape Breton, thought to mimic the rhythms of Scottish Gaelic | WP Celtic music |
| `timbre` | fiddle, Celtic harp and the Irish bouzouki; tin whistle, flute, and the uilleann pipes or the Highland bagpipe; concertina and accordion; bodhrán and bones; the mandolin in recent Scottish groups; the fiddle with piano in the Maritimes | WP Celtic music |
| `form` | no source read | |
| `mix` | no source read | |

- **In this skill**: the fiddle, a flute or recorder, the harps, a frame drum; the piano for the Maritimes' fiddle
  accompaniment. No pipes.
- **Neighbours**: Bluegrass (the fiddle tune across the Atlantic); `orchestral/baroque` (its dance forms).

## Klezmer

The Jewish wedding and dance music of Eastern Europe: tunes for dancing, melodies for ritual and virtuosic pieces for
listening, played with ornaments that imitate sighing and laughing. `folk/klezmer`

| Axis | Traits | From |
|---|---|---|
| `tempo` | no source read | |
| `harmony` | accompaniment from octaves without harmony to a second violin's partial chords to harmonised brass band arrangements | WP Klezmer |
| `melody` | ornaments shared with cantorial and Hasidic singing, sighs and laughs; ornament chosen with taste and restraint | WP Klezmer |
| `rhythm` | dance tunes; the bulgar, a circle dance with a recognisable syncopated rhythm in 2/4 or 4/4 | WP Klezmer |
| `timbre` | a lead violin with a second violin, a cello and a cimbalom; the clarinet from the mid-1800s on; in larger bands cornets, trombones, contrabass and a large drum | WP Klezmer |
| `form` | music for weddings and social functions; elements of Ottoman, Baroque, German and Slavic dance and Jewish religious music | WP Klezmer |
| `mix` | no source read | |

- **In this skill**: the violin, the `vsco` clarinet (0:71) with `bend` for the sighs, `cello_bigcat`, `vsco` brass and
  the bass drum; no cimbalom, the pianos or a harp stand in.
- **Neighbours**: Celtic (dance tunes on the fiddle without klezmer's vocal ornaments).

## Bluegrass

Acoustic string-band music: guitar, mandolin, five-string banjo, fiddle and upright bass taking turns on the melody,
fast breakdowns. `folk/bluegrass`

| Axis | Traits | From |
|---|---|---|
| `tempo` | rapid tempos in breakdowns | WP Bluegrass music |
| `harmony` | sometimes complex chord changes in breakdowns | WP Bluegrass music |
| `melody` | the melody passes from player to player, each improvising on it over the accompaniment of the rest | WP Bluegrass music |
| `rhythm` | the off-beat "driven", played just after the bass note before it, or "swung", farther from it | WP Bluegrass music |
| `timbre` | acoustic instruments only: guitar, mandolin, five-string banjo, fiddle and upright bass, often the resonator guitar, occasionally harmonica | WP Bluegrass music |
| `form` | breakdowns: rapid tempos and instrumental dexterity | WP Bluegrass music |
| `mix` | no source read | |

- **In this skill**: the fiddle, `iowa_guitar` or `guitar_shiny` (microphone 0:25), `bass_sneaky`, the strumstick for
  the banjo's and mandolin's place, the harmonica of `vcsl_winds`; `performance.swing` with a small ratio for the
  swung off-beat. No banjo or mandolin.
- **Neighbours**: Country; Celtic.

## Country

Ballads and dance tunes of the American South: fiddles, banjos, mandolins, harmonicas and guitars, acoustic,
electric, steel and resonator. `folk/country`

| Axis | Traits | From |
|---|---|---|
| `tempo` | measured here on 39 Harmonix Set songs labelled country: a median 89 BPM, the middle 80% between 72 and 119 | Nieto et al. 2019 |
| `harmony` | traditional harmonies | WP Country music |
| `melody` | ballads and dance tunes | WP Country music |
| `rhythm` | no source read | |
| `timbre` | guitars of every kind (acoustic, electric, resonator, steel), fiddles, banjos, mandolins and harmonicas; the steel guitar from Hawaiian music | WP Country music |
| `form` | on the same songs: verses 8 bars long in 59%, choruses 8 in 39%; a bridge in 72%; a median 3.7 minutes | Nieto et al. 2019 |
| `mix` | no source read | |

- **In this skill**: the fiddle, `fsbs_clean` and the acoustic guitars, the harmonica, `bass_darkblack`, `rusty`; a
  steel guitar's slides as `bend` on a clean guitar (this skill's approximation).
- **Neighbours**: Bluegrass; `rock/classic-hard`; `pop/ballad`.

## Vocabulary

`studio.py vocabulary --style <the project's style> --seed <the piece's seed>` lists what this family's sources document so far: for klezmer, the freygish mode, the paths out of it and back, major to the raised fourth and the fanfare before a section (Malin and Shanahan 2025); for bluegrass and country, the guitar's oom-pah, the crooked tune and the fiddle's give-and-take with the line (Mitchell 2024); each with what it does, when it fits, ways to turn it and the paragraphs it rests on. Record a device the piece uses as `vocab:<id>` in a decision. Celtic tune types, modes and drones are not in it yet (its gaps say so). A baseline, not a limit.

## Sources

- Nieto, O., McCallum, M., Davies, M. E. P., Robertson, A., Stark, A. and Egozy, E. (2019). [The Harmonix Set: Beats,
  Downbeats, and Functional Segment Annotations of Western Popular Music](https://archives.ismir.net/ismir2019/paper/000068.pdf).
  *Proceedings of ISMIR 2019*, 565–572: 912 full tracks annotated by professional musicians, chosen for rhythm
  games with a lean toward EDM and danceable pop; the annotations under the MIT licence. The tempos and section
  lengths by the set's genre labels are measured here: the metadata's BPM, and the downbeats from each section's
  start to the next.
- Wikipedia, read 9 November 2026: [Celtic music](https://en.wikipedia.org/wiki/Celtic_music),
  [Klezmer](https://en.wikipedia.org/wiki/Klezmer), [Bluegrass music](https://en.wikipedia.org/wiki/Bluegrass_music),
  [Country music](https://en.wikipedia.org/wiki/Country_music).
