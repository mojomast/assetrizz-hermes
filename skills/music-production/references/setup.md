# Setup and reproduction

The renderer needs Python 3.10 or newer with NumPy, FluidSynth 2.x, FFmpeg 6.0 or newer with the MP3 encoder (libmp3lame), and at least one SoundFont. `scripts/bootstrap.py` sets these up in a folder you choose and writes the configuration file every render takes. Keep that folder, the sound banks and your projects outside the skill folder.

Use a virtual environment for NumPy:

```text
python -m venv <work>/.venv
<work>/.venv/Scripts/python -m pip install -r <skill>/requirements.txt      # Windows
<work>/.venv/bin/python -m pip install -r <skill>/requirements.txt          # Linux, macOS
```

requirements.txt names every file PyPI publishes for the NumPy it pins, by SHA-256, so pip installs NumPy only as published (pip's hash-checking mode); install any other package with a pip command of its own. On a platform with no NumPy wheel, install NumPy as your platform provides it. The bootstrap itself needs only the standard library.

## Windows x64

```text
python <skill>/scripts/bootstrap.py --runtime <work>/.runtime --config ~/.music-skill/local-config.json
```

This downloads the pinned FluidSynth 2.6.3 (2.7 MB) and FFmpeg 9.0.2 essentials (115 MB) builds from their official GitHub releases and the MuseScore MS Basic SF3 (51 MB) from a pinned MuseScore commit. Every size and SHA-256 must match `runtime-lock.json`, or installation stops. Nothing runs an installer or changes the registry or PATH. With the archives already downloaded, add `--archive-cache <folder> --offline`. A setup run again with another FluidSynth (a new pin) changes the cache key of every part, as each names the FluidSynth build: the next render of a piece synthesizes every part again, a Surge part with other oscillator phases, so run it between pieces.

Folder names may hold any characters and spaces: the setup, a render with Surge XT parts and the selfcheck were run in folders whose names held Chinese characters, spaces and 喆, which code page 950 lacks (Python on Traditional Chinese Windows writes piped output in that page), and the scripts print a character their output cannot hold as an escape (喆 as `喆`). Keep the runtime folder's path under 120 characters: Windows limits a path to 260 characters unless long paths are turned on and the program opts in (Microsoft, [Maximum Path Length Limitation](https://learn.microsoft.com/en-us/windows/win32/fileio/maximum-file-path-limitation)), FluidSynth does not opt in (2.6.1 and 2.6.3 alike), and the setup writes files up to 133 characters below the runtime folder (our measurement).

A piece's folder may lie deeper, as a session's temporary workspace does. In our measurement (five pieces of 3 to 27 parts, each through a review, rounds named `r1` and `r2`, a render named `final`, a still, both videos, a MIDI export and an analysis) the tools wrote nothing more than 62 characters below the piece's folder, and 76 with an audition named `aud_lead`; longer names of your own (a round's, a render's or an audition's folder, a part's id, a loop layer's name) add their length, and so does a cache the render cannot lock. Keeping a piece's folder under about 180 characters leaves room for these on any system; Windows counts a path in UTF-16 units, in which a character outside the Basic Multilingual Plane, an emoji for one, is two. Deeper than that, a system with long paths turned on still renders: past 247 characters FluidSynth is given each path in the extended-length form, which Windows opens at any length (the same page), and where an MP4 encoder's statistics would lie past the limit beside the output they go to the system's temporary folder, which must then be short enough itself (under about 220 characters). Two limits remain (our measurements with FluidSynth 2.6.1 and FFmpeg 9.0.2): Windows starts no program in a working folder of 259 characters or more, so `start` refuses a piece's folder that long; and where the system's long paths are off, Python itself opens no path of 260 characters, which the commands' error line then says.

## Linux and macOS

Install the tools from your package manager, then bootstrap with `--system`:

```text
sudo apt install fluidsynth ffmpeg libarchive-tools        # Debian 13, Ubuntu 24.04 or newer
brew install fluid-synth ffmpeg                             # macOS
python3 <skill>/scripts/bootstrap.py --system --runtime <work>/.runtime --config ~/.music-skill/local-config.json
```

`--system` records the `fluidsynth` and `ffmpeg` found on PATH (or given with `--fluidsynth` and `--ffmpeg`) with their hash and version, and downloads MS Basic and its licence notice, checked against the lock, and, unless `--no-surge`, Surge XT, Surge XT Effects, pedalboard and the patches as below. It refuses FFmpeg older than 6.0. `libarchive-tools` provides `bsdtar` for the optional .7z banks. The repository's CI renders with FluidSynth 2.3.4 and FFmpeg 6.1 on Ubuntu 24.04 and with Homebrew's current FluidSynth and FFmpeg on macOS (2.6.2 and 9.0 in its run of 24 November 2026); other binary versions may produce slightly different samples.

Homebrew's `ffmpeg` is built without `libvorbis`, the Vorbis encoder the skill uses, so a game loop rendered with it gets `loop.wav` but no `loop.ogg`, and the render notes the Ogg copy as skipped. For the Ogg copy, install `ffmpeg-full`, which Homebrew keeps off PATH, and give it to the bootstrap: `brew install ffmpeg-full`, then `--ffmpeg "$(brew --prefix ffmpeg-full)/bin/ffmpeg"`. The bootstrap says when an FFmpeg cannot write Ogg, and so does `studio.py doctor`.

## Surge XT

Unless you pass `--no-surge`, the bootstrap also sets up Surge XT for `surge` parts (its 3,008 patches, fifty of them curated: [sound-selection.md](sound-selection.md), [electronic-sounds.md](electronic-sounds.md)):

- Windows and Linux on x86-64, and macOS: the pinned plugin-only Surge XT 1.3.4 release for that system (Windows 49 MB, Linux 97 MB, macOS 187 MB and universal for Intel and Apple silicon; the archive and each plugin's binary checked by hash; only its two VST3 bundles are kept, Surge XT and Surge XT Effects, each in a folder of its own), the pinned pedalboard 0.9.26 wheel for your Python (about 4 MB, fetched from its locked address no larger than its locked size and checked against the hash PyPI publishes as it arrives, installed into the runtime folder only, never into your Python), the fifty curated patches (1.8 MB) from Surge's pinned repository commit, each checked by hash, and every patch of the catalog (3,008, about 217 MB, eight downloads at a time) from the same commit, each checked by size and hash. `--no-surge-catalog` leaves the full set out: parts that name a catalog patch then play their fallback presets.
- A Surge XT you installed yourself: pass `--surge-vst3 <bundle>`. On Linux on ARM, where no build is pinned, install Surge XT 1.3.4 from https://surge-synthesizer.github.io/ first, and the bootstrap finds `Surge XT.vst3` in the usual VST3 folders. Either way it records the plugin's hash, then installs pedalboard and the patches as above.

Without Surge XT the bootstrap says so and carries on, and Surge parts play their fallback presets on the built-in synth. Surge XT and Surge XT Effects (GPL-3.0-or-later) and pedalboard (GPL-3.0) are GPL programs; they run only inside `scripts/surge_host.py` and `scripts/surgefx_host.py` (0.11: a part's `mix.surge_fx` chain), GPL-3.0-or-later programs the renderer starts as their own processes and exchanges files with, so the rest of the skill stays MIT, and what you render with them is yours. Surge XT Effects comes from the same pinned archive as Surge XT, into its own folder, its binary checked by its own hash; without it a part plays without its `mix.surge_fx` chain, and the render says so. Its nineteen effect types and the 75 Airwindows algorithms inside it need nothing more downloaded. An optional piece that fails to install (no wheel for this Python, a changed file) is skipped with its reason and the configuration is still written. Loading the plugin and a patch takes under a second per part; afterwards the render cache keeps the part's take.

## Where later sessions find the configuration

The configuration is a small file, and the one the setup writes may lie apart from the runtime folder it names: every path in it is absolute, so the runtime can sit on a larger drive (a configuration you wrote yourself may hold paths relative to its own folder, and moves with them). Write it into `~/.music-skill/`, as the commands above do: that folder and the environment variable `MUSIC_SKILL_CONFIG` are the two places a session looks when nobody names the configuration, and it searches nowhere else, since a file found elsewhere may be old or someone else's and a configuration names the programs that run. After saving the configuration the setup prints a `NOTE later sessions` line to that effect.

To make a later session find it at once, set `MUSIC_SKILL_CONFIG` to its absolute path (a relative one is refused: each folder a command runs in would find another file), or name the path in your agent's instructions (`CLAUDE.md` for Claude Code, `AGENTS.md` for Codex). `studio.py round`, `render`, `audition`, `instruments`, `video`, `doctor` and `start` take the file `MUSIC_SKILL_CONFIG` names when `--config` is left out, and say so on stderr (`NOTE: --config <path> (from MUSIC_SKILL_CONFIG)`); a `--config` given wins. A configuration that lies in the folder of the project, piece, render or round a command works on (the two renders `compare` takes among them) is named in a `WARNING` line on stderr, as it may have come with that piece. `review`, `analyze` and `compare` use a configuration only when it is named, and the selfcheck runs without one unless `--config` names it. `--config`, `MUSIC_SKILL_CONFIG` and the setup's own paths read a leading `~/` (or `~` alone) as your home folder, in PowerShell too, which passes `~` to a program as it is; a name such as `~notes.json` stays that file.

## Check the setup

```text
python <skill>/scripts/studio.py doctor --config ~/.music-skill/local-config.json
```

`doctor` re-hashes FluidSynth, FFmpeg and every configured bank, refuses a bank FluidSynth is not safe with, runs both programs, and checks that Surge XT and pedalboard are where the configuration says. It is the check a session needs. The selfcheck is for when something looks wrong, or after a change to the scripts:

```text
python <skill>/scripts/selfcheck.py --work <new empty folder>
python <skill>/scripts/selfcheck.py --work <new empty folder> --config ~/.music-skill/local-config.json
```

Without a configuration it runs on its own; with one (`--config`) it also makes real renders. On a fast desktop computer the first took about three minutes and left under 1 GB in its folder, the second about half an hour and about 9 GB with the full set of banks (our measurement); a laptop takes longer. The selfcheck deletes nothing, so its folder stays until it is removed.

## Optional sound banks

```text
python <skill>/scripts/fetch_soundbanks.py --config ~/.music-skill/local-config.json --runtime <work>/.runtime --output ~/.music-skill/local-config.studio.json
```

This adds the banks in [soundbanks.md](soundbanks.md) to a new configuration: three FSBS electric guitars (352, 131 and 149 MB to download) and the same guitar recorded from its pickup (67 MB), two basses (2–3 MB each), all six repacked unchanged from FreePats, and twenty-five banks built here from the samples of pinned commits or of the University of Iowa site:
- the orchestra: VSCO 2 CE strings, brass, woodwinds and colours, the section strings, trombone, tuba, double bass and piccolo; the Iowa horn, bass trombone, clarinets, flutes, solo strings and orchestral percussion; the VCSL harp, mallets, bells, timpani and orchestra kit;
- keyboards: a Steinway grand (VCSL), a pedalled grand (Osiris), a Kawai grand, upright pianos, harpsichords and FM keys (VCSL), a pipe organ (VCSL);
- band and solo: a rock kit (Big Rusty Drums), a five-string bass, a pizzicato double bass, an archtop guitar, a solo cello, a tuba, a baritone and a tenor saxophone, recorders and harmonicas;
- world: an erhu, a steel pan, a folk harp, a dan tranh, kalimbas, a balafon and world percussion; and a sung "ah".

The twenty-five come as this project built them: one xz-compressed SF2 each from the repository's release `soundbanks-1`, 2.9 GB in all, checked by size and SHA-256, then unpacked and checked against the build's locked hash, so each is byte for byte what a build from the sources gives. Where the release cannot be reached or a file does not match, that bank is built from its sources instead; `--from-source` builds them all that way (larger downloads, and the builds take a while), and `--prebuilt-from <folder>` takes the assets from a local copy. The six FreePats banks come from the same release, their files repacked unchanged as tar.xz (0.7 GB) and checked against the hashes of FreePats' own files; only where the release cannot be reached, or with `--from-source`, do they come from FreePats as .7z archives, which need a tar with LZMA or 7-Zip (Windows 10's own tar cannot read them). All thirty-one are about 3.6 GB to download and 8.2 GB installed; each bank's sizes are in [soundbanks.md](soundbanks.md). `--only` takes bank names (`--only vcsl,rusty`) and groups: `orchestra` (1.5 GB to download), `band` (1.6 GB), `world` (0.5 GB) and `examples`, the banks the published examples use (2.5 GB). `--delete-sources` deletes the downloads once every requested bank is verified (the banks stay, and a later install uses a bank in place with its locked hash as it is: only what is missing or changed is downloaded again). Every archive, asset and sample is checked against `soundbank-lock.json`, a dropped download is tried again, and each build must reproduce its locked hash. Large banks are loaded only by the tracks that select them. A project that names a bank not yet configured stops with the command that installs it.

**Tiers.** `--tier full` (the default) installs the banks as above. `--tier lite` installs each bank's lite edition instead: the same presets, zones and loops with every take encoded alone as Ogg Vorbis inside the SoundFont (an SF3, quality 6), played at the full bank's levels. The twenty-five come from the repository's release `soundbanks-2` (0.9 GB in all), each checked by size and SHA-256; the six FreePats banks are fetched as above and made lite here (0.13 GB), the full bank they were made from removed: with the FFmpeg the Windows setup pins they match their locked hashes, while another FFmpeg, as Linux and macOS use, may encode other bytes, and then they stay full (below). All thirty-one are then about 1.6 GB to download and 1.0 GB installed. Where a lite asset cannot be had, the full bank is installed and its lite edition made here with the configured FFmpeg, the full bank this run made then removed (one an earlier install put there stays); a lite edition is used only with its locked SHA-256, and where the conversion gives other bytes (another FFmpeg or libvorbis encodes otherwise) or the FFmpeg has no libvorbis encoder, the full bank is configured and the run says so. A lite bank's takes are read through FFmpeg's libvorbis decoder: where the configured FFmpeg has none, `--tier lite` installs the full banks instead and says so. `--tier minimal` installs no optional bank: the configuration keeps the banks it already names, and a part that names one it lacks stops with the command that installs it. The full banks stay the default: Vorbis is a lossy codec, and no standard measurement of perceived audio quality (ITU-R BS.1387) has been made of the lite banks, so they are offered to save space, not as the same sound.

The downloads stay in the runtime folder unless you add `--delete-sources`, which deletes a download or a sample only while it is still the installer's own (its locked size and hash) and names anything else it finds there: all thirty-one take about 3.6 GB to download and 8.2 GB installed, so keep about 12 GB free. An install replaces only what an earlier install put there; a file of yours at the same place is renamed aside (`<name>.replaced-<time>`), never deleted. A bank that fails (a lost connection after its retries, a missing tool) is listed at the end; the others are still configured. A build from the sources (`--from-source`, or where the release cannot be reached) fetches only the samples the lock pins for it, each path with its git blob hash and size (a source listing that names others is refused before anything is fetched), and reproduces the locked hashes with NumPy 2.1.2, the version `requirements.txt` pins for Python 3.10–3.13; with another NumPy a few samples can round differently and the build stops with that reason. The prebuilt banks do not depend on it.

## Your own tools or banks

```text
python <skill>/scripts/studio.py configure --fluidsynth <path> --ffmpeg <path> --soundfont <bank.sf2> --output <work>/local-config.json
python <skill>/scripts/studio.py add-soundfont --config <work>/local-config.json --name piano --path <bank.sf2> --license "<licence and credit>" --source <official url> --version "<version and hash>" --output <work>/local-config.studio.json
```

A configuration records paths (absolute, or relative to the configuration file) and SHA-256 hashes. A hash proves the file is unchanged, not who published it or that it is safe: read the source and licence yourself. The configuration names the programs every command runs, so use one the setup or these commands wrote on this machine, never one that came with a project, an archive or a download. One setup runs in a runtime folder at a time (a second `bootstrap.py` or `fetch_soundbanks.py` started meanwhile is refused; run it after). Where the runtime's lock cannot be taken (a drive that cannot lock files) the setup says so in a `NOTE` line and goes on. A runtime holding a link directly in it is refused: `--archive-cache` names another place for the downloads, which must be a real folder with no link inside it. A bank whose preset and instrument tables do not hold together is refused, as FluidSynth refuses it. Both commands write a new file, with every path made absolute, and never overwrite one. After a system package update replaces FluidSynth or FFmpeg, the hash no longer matches: run the bootstrap again for a new configuration.

## Small functional example

```text
python <skill>/scripts/studio.py start <work>/example --title Example --section a:4 --part "piano harmony" --part "kit drums" --config ~/.music-skill/local-config.json
python <skill>/scripts/studio.py render <work>/example/song.json --config ~/.music-skill/local-config.json --output <work>/example_render
```

A four-bar skeleton, one note a part, that checks the setup, not a musical demonstration. To revise a passage on its own, `excerpt.py` cuts bars into a new project that plays the passage as the piece does: a note written across its start and still sounding there is re-attacked; one written to end at or before the start that only its gate carries past it is a legato overlap, part of the next note's attack, and is left out (a re-attack would double it), one written before the start that its timing plays after it plays where the piece plays it, and one of the passage's that its timing plays before the start sounds at the start; dynamics, bends, filter sweeps, CC and automation are cut at the values they have there, linear CC ramps included; and the piece's ritardandi that reach into the passage are kept (`clock.rubato.spans`). A loop is left out. For an exact audio excerpt cut the finished WAV instead.

## Installing the skill

Copy the whole `music-production` folder into your agent's skills folder (for Codex, `~/.codex/skills/music-production`), or install the music-skill plugin as its README describes. A newly added skill may need a new session to be discovered. Versions are pinned for reproducibility, not certified secure forever: an update needs new provenance and regression checks.
