"""Fetch, verify and configure the optional sound banks in references/soundbank-lock.json.

Archives come only from the locked official hosts and must match size and SHA-256; members are
listed before extraction and only the locked bank and notice files are written, then hashed.
The VSCO bank is rebuilt from individually verified sample files (git blob hashes of the pinned
commit) and must reproduce the locked output hash.  A split build (the University of Iowa recordings,
one chromatic run per file) fetches each locked file, checks its size and SHA-256 (recorded at
retrieval; the publisher lists none), cuts each note where the locked manifest records it, checks
every note's hash and must reproduce the locked output hash too.  A new configuration is written; nothing is
overwritten.

The banks built here are first sought as this project built them: an xz-compressed SF2 attached to the repository's
release (the lock's "prebuilt" section), checked by size and SHA-256 before it is opened and then by the build's
locked hash once unpacked, so it is byte for byte the bank a build from the sources gives.  If the release cannot be
reached or anything fails to match, the bank is built from its sources as above.  --from-source skips the prebuilt
banks; --prebuilt-from takes them from a local folder (a mirror or a copy) instead of the release.

Usage:
  python fetch_soundbanks.py --config local-config.json --runtime <dir> --output local-config.studio.json
         [--archive-cache <dir>] [--vsco-source <checkout or cache>] [--offline] [--only vcsl,rusty|orchestra,...]
         [--from-source] [--prebuilt-from <dir>] [--delete-sources]
--tier lite installs each bank's lite edition instead (0.13: the same presets with every take encoded alone as Ogg
Vorbis, about an eighth of the size; the lock's "prebuilt.lite"), from its own release asset, or made here from the
verified full bank where that cannot be had; where neither gives the locked lite bank, the lock keeps a bank at full, or
the configured FFmpeg has no libvorbis decoder to read a lite bank, the full bank is configured and the run says so.
--tier minimal installs no optional bank (the configuration keeps the banks it already names; the default bank comes
with the bootstrap); --tier full, the default, is the banks as above.
--only takes bank names and the groups in the lock (orchestra, band, world, examples).  With --delete-sources, once
every requested bank is verified, what was downloaded to make them (archives, prebuilt assets, samples, recordings
and cut notes) is deleted; the banks stay, and a later install uses a bank in place with its locked hash as it is
(only what is missing or changed is downloaded again).
"""
import argparse
import contextlib
import fnmatch
import hashlib
import http.client
import json
import lzma
import os
from pathlib import Path, PurePosixPath
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.error
import urllib.parse
import urllib.request
from musiclib import files
from musiclib.model import file_hash, save_json

HOSTS = {'github.com', 'objects.githubusercontent.com', 'release-assets.githubusercontent.com', 'raw.githubusercontent.com',
         'api.github.com', 'theremin.music.uiowa.edu'}
SKILL = Path(__file__).resolve().parents[1]
NUMPY_BUILD = '2.1.2'  # the NumPy the locked builds were made with

class Allowed(urllib.request.HTTPRedirectHandler):
    """Follows a redirect only to an allowed host over HTTPS, checked before the request is made."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        parts = urllib.parse.urlsplit(newurl)
        if parts.scheme != 'https' or parts.hostname not in HOSTS:
            fp.close()  # urllib closes the redirect's response only when it follows it
            raise ValueError('Redirect to a host that is not allowed: ' + newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)

OPENER = urllib.request.build_opener(Allowed)

class Damaged(OSError):
    """A download that ended short or does not match what the lock expects: tried again like a dropped connection."""

def fetch(url, dest, size=None, max_bytes=2_000_000_000, tries=4, check=None):
    """Download `url` to `dest` through a .partial file, which becomes `dest` only when it is complete (its locked
    `size`, or the server's Content-Length) and passes `check` (a function of the file, e.g. its hash).  A dropped
    connection, a short or damaged file, a timeout or a server error is tried again after a pause (3, 6, 12 s); a
    refused host, a missing file or a size over the lock is not."""
    parts = urllib.parse.urlsplit(url)
    if parts.scheme != 'https' or parts.hostname not in HOSTS:
        raise ValueError('Host not allowed: ' + url)
    for attempt in range(tries):
        try:
            return _fetch_once(url, dest, size, max_bytes, check)
        except (OSError, http.client.HTTPException) as e:
            # A name another run or the user took meanwhile is not tried again (FileExistsError: the download is
            # published only where nothing holds its name; GPT Pro's fourth review of 0.4.0).
            final = isinstance(e, FileExistsError) or isinstance(e, urllib.error.HTTPError) and e.code < 500 and e.code != 429
            if final or attempt == tries - 1:
                raise
            print(f'retrying {url} after {type(e).__name__}', flush=True)
            time.sleep(3 * 2 ** attempt)

def _fetch_once(url, dest, size, max_bytes, check):
    """One download into a new file of its own beside `dest` (musiclib.files.staged_path), which takes `dest`'s place
    only when complete and checked, and is removed otherwise: two runs never share it."""
    req = urllib.request.Request(url, headers={'User-Agent': 'MusicProductionSkill/2.0'})
    with OPENER.open(req, timeout=120) as r:
        if urllib.parse.urlsplit(r.url).hostname not in HOSTS:
            raise ValueError('Unexpected redirect to ' + r.url)
        # A connection the server closes early ends the reads without an error: the length tells.
        announced = r.headers.get('Content-Length')
        expected = size if size is not None else int(announced) if announced and announced.isdigit() else None
        count = 0
        with files.staged_path(dest, new=True) as temp:
            with temp.open('wb') as out:
                while chunk := r.read(1 << 20):
                    count += len(chunk)
                    if count > (size or max_bytes):
                        raise ValueError('Download exceeds locked size')
                    out.write(chunk)
            if expected is not None and count != expected:
                raise Damaged(f'{url}: {count} of {expected} bytes arrived')
            if check and not check(temp):
                raise Damaged(f'{url}: the download does not match the lock')

def cached(url, dest, offline, size=None, check=None, max_bytes=2_000_000_000):
    """`dest` from an earlier run if it still passes `check`; otherwise (a file left damaged, or none) downloaded.  A
    file at `dest` that does not match is set aside, never removed (musiclib.files.aside): it may not be the
    installer's."""
    if files.occupied(dest):
        if files.regular_file(dest) and (size is None or dest.stat().st_size == size) and (check is None or check(dest)):
            return
        if offline:
            raise ValueError(f'Offline, and the cached {dest} does not match the lock')
        print(f'{dest.name}: the cached copy does not match the lock; set aside as {files.aside(dest).name}, downloading it again', flush=True)
    elif offline:
        raise ValueError('Offline cache missing ' + str(dest))
    dest.parent.mkdir(parents=True, exist_ok=True)
    fetch(url, dest, size, max_bytes, check=check)

def json_is(path, expected):
    """Whether `path` holds `expected` as JSON, read within the record limit and never through a link; False for
    anything else (too large, a link, not JSON)."""
    try:
        return files.read_json(path) == expected
    except (OSError, ValueError):
        return False

def sha256_is(expected):
    return lambda path: file_hash(path) == expected

def safe_member(name):
    p = PurePosixPath(name)
    return not (p.is_absolute() or '..' in p.parts or ':' in name or '\\' in name or '\0' in name)

def sample_digest(entries):
    """The SHA-256 the lock pins a source build's samples by: each file's path, git blob hash and size, one a line,
    sorted (`samples_sha256`)."""
    return hashlib.sha256(''.join(f'{p}\t{s}\t{n}\n' for p, s, n in sorted(entries)).encode('utf-8')).hexdigest()

def pinned_samples(item, tree):
    """The samples a build takes from its source listing, [(path, blob hash, size)], only when they are exactly the
    files the lock pins: the listing comes from the host, and a path in it decides where a download is written, so a
    listing that names other files, other paths (a folder's name followed by `..`), other hashes or sizes is refused
    before anything is fetched."""
    if not isinstance(tree.get('tree'), list) or tree.get('truncated'):
        raise ValueError(f'{item["name"]}: the source listing is incomplete')
    entries = [(e['path'], e.get('sha'), e.get('size')) for e in tree['tree']
               if isinstance(e, dict) and e.get('type') == 'blob' and isinstance(e.get('path'), str) and locked(e['path'], item['paths'])]
    if len(entries) != item['samples'] or sample_digest(entries) != item['samples_sha256']:
        raise ValueError(f'{item["name"]}: the source listing does not name the samples the lock pins; nothing was fetched')
    if not all(safe_member(p) for p, _, _ in entries):
        raise ValueError(f'{item["name"]}: the source listing names a path outside its folder')
    return entries

def archive_tool():
    """A reader for the .7z banks (LZMA-compressed): a libarchive tar built with liblzma (Windows 11's own tar.exe,
    macOS's tar, or bsdtar: on Linux, libarchive-tools), or else 7-Zip's 7z.  GNU tar cannot read 7z, and the
    tar.exe of Windows 10 lacks LZMA.  Returns (kind, path)."""
    # The system's own folders only where the environment names them absolutely: a folder left unset made a path relative
    # to the working folder, where a 7-Zip\7z.exe put there was taken (GPT Pro's check of the security fixes, SEC2)
    system = lambda var: os.name == 'nt' and os.path.isabs(os.environ.get(var, ''))
    candidates = ([str(Path(os.environ['SystemRoot']) / 'System32' / 'tar.exe')] if system('SystemRoot') else []) + \
                 [t for t in (on_path('bsdtar'), on_path('tar')) if t]
    for tool in candidates:
        try:
            version = subprocess.run([tool, '--version'], capture_output=True, text=True, timeout=30,
                                     creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0)).stdout
        except OSError:
            continue
        if 'bsdtar' in version and 'liblzma' in version:
            return 'tar', tool
    sevenzip = on_path('7z') or on_path('7za') or next(
        (str(p) for p in [Path(os.environ[v]) / '7-Zip' / '7z.exe' for v in ('ProgramFiles', 'ProgramFiles(x86)') if system(v)] if p.is_file()), None)
    if sevenzip:
        return '7z', sevenzip
    raise ValueError('The .7z banks need a tar with LZMA (bsdtar/libarchive with liblzma; on Debian/Ubuntu '
                     '`sudo apt install libarchive-tools`) or 7-Zip (Windows 10\'s own tar.exe cannot read them)')


def on_path(name):
    """A program on PATH as shutil.which finds it, but not one in the working folder unless PATH names that folder: on
    Windows, before Python 3.12, which looks there first, so a file put there would run in the program's place (the
    security check of 0.10.0; bootstrap.on_path is the same)."""
    found = shutil.which(name)
    here = os.path.normcase(os.path.abspath(os.curdir))
    # PATH as which reads it: unset, the system's default; an empty entry is the working folder (POSIX), which PATH then
    # names (GPT Pro's check of the security fixes, SEC4: such entries were dropped)
    raw = os.environ.get('PATH')
    if raw is None:
        try:
            raw = os.confstr('CS_PATH') or os.defpath
        except (AttributeError, ValueError):
            raw = os.defpath
    folders = raw.split(os.pathsep)
    if not found or os.path.normcase(os.path.dirname(os.path.abspath(found))) != here or here in {os.path.normcase(os.path.abspath(p or os.curdir)) for p in folders}:
        return found
    endings = [''] + ([e for e in os.environ.get('PATHEXT', '.COM;.EXE;.BAT;.CMD').split(';') if e] if os.name == 'nt' else [])
    for folder in folders:
        if not folder or os.path.normcase(os.path.abspath(folder)) == here:
            continue
        for ending in endings:
            candidate = os.path.join(folder, name + ending)
            if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
                return candidate
    return None

def _run(argv):
    done = subprocess.run(argv, capture_output=True, text=True, timeout=1800, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    if done.returncode:
        raise ValueError(f'{Path(argv[0]).name} failed ({done.returncode}): ' + (done.stderr or done.stdout).strip()[-600:])
    return done.stdout

def list_members(archive, fmt):
    if fmt == 'tar.xz':
        with tarfile.open(archive, 'r:xz') as t:
            return [m.name for m in t.getmembers()], [m.name for m in t.getmembers() if m.issym() or m.islnk()]
    kind, tool = archive_tool()
    if kind == '7z':
        out = _run([tool, 'l', '-ba', '-slt', str(archive)])
        return [line[7:].replace('\\', '/') for line in out.splitlines() if line.startswith('Path = ')], []
    out = _run([tool, '-tf', str(archive)])
    return [line for line in out.splitlines() if line.strip()], []

def inside(target, name):
    """Where member `name` goes in `target`, refused when the way there runs through a link already in the folder (a
    subfolder or the file itself linked elsewhere would carry the write out of it, as tarfile's data filter refuses)."""
    root = Path(os.path.realpath(target))
    dest = root.joinpath(*PurePosixPath(name).parts)
    if os.path.normcase(os.path.realpath(dest)) != os.path.normcase(str(dest)):
        raise ValueError('A link in the destination folder: ' + name)
    return dest

def extract(archive, fmt, members, target):
    """The wanted members, written into a new private folder first (by tarfile, or by bsdtar or 7-Zip), then put in
    `target` (musiclib.files.install_tree): a file the installer did not put there is set aside, never written through.
    Returns the files set aside."""
    target.mkdir(parents=True, exist_ok=True)
    for name in members:
        inside(target, name)
    staging = files.staging_folder(target)
    try:
        if fmt == 'tar.xz':
            # Each wanted member must be a plain file with a safe name; it is copied through extractfile, which every
            # Python 3.10 has (extract's `filter` came only in 3.10.12 and 3.11.4).
            with tarfile.open(archive, 'r:xz') as t:
                for name in members:
                    m = t.getmember(name)
                    if not m.isfile() or not safe_member(name):
                        raise ValueError('Unsafe archive member: ' + name)
                    out = staging.joinpath(*PurePosixPath(name).parts)
                    out.parent.mkdir(parents=True, exist_ok=True)
                    with t.extractfile(m) as src, out.open('xb') as dst:
                        shutil.copyfileobj(src, dst, 1 << 20)
        else:
            kind, tool = archive_tool()
            if kind == '7z':
                _run([tool, 'x', '-y', f'-o{staging}', str(archive), *members])
            else:
                _run([tool, '-xf', str(archive), '-C', str(staging), *members])
            odd = files.foreign(staging)
            if odd:
                raise ValueError(f'The archive tool wrote links ({odd[0].name}); the archive is not used')
    except BaseException:
        shutil.rmtree(staging, ignore_errors=True)
        raise
    return files.install_tree(staging, target)

def git_blob_sha1s(path):
    """Blob hashes a file may match: as stored, and for text files also with CRLF -> LF (a Windows
    checkout converts line endings; the repository hashes the LF form)."""
    data = Path(path).read_bytes()
    forms = [data] + ([data.replace(b'\r\n', b'\n')] if b'\0' not in data and b'\r\n' in data else [])
    return {hashlib.sha1(b'blob %d\0' % len(d) + d).hexdigest() for d in forms}

def install_archive(item, runtime, cache, offline, mirror=None, local=None):
    """A bank published as an archive: from `mirror` first (the same files repacked unchanged as a tar.xz on this
    project's release, or found in `local`), then from its publisher's own archive; the bank must have its locked hash
    either way."""
    if mirror:
        try:
            source = Path(local) / mirror['file'] if local else None
            return _install_archive({**item, 'format': 'tar.xz', 'url': mirror['url'], 'bytes': mirror['bytes'], 'sha256': mirror['sha256']},
                                    runtime, cache, offline, source)
        except (OSError, ValueError, EOFError, lzma.LZMAError, tarfile.TarError, http.client.HTTPException) as e:
            print(f'{item["name"]}: no repacked archive ({files.one_line(str(e))}); downloading it from its publisher', flush=True)
    return _install_archive(item, runtime, cache, offline)

def _install_archive(item, runtime, cache, offline, local=None):
    archive = local if local else cache / Path(urllib.parse.urlsplit(item['url']).path).name
    if local and not archive.is_file():
        raise ValueError('Missing repacked archive ' + str(archive))
    if not local:
        cached(item['url'], archive, offline, item['bytes'], sha256_is(item['sha256']))
    if archive.stat().st_size != item['bytes'] or file_hash(archive) != item['sha256']:
        raise ValueError('Archive integrity failed: ' + item['name'])
    names, links = list_members(archive, item['format'])
    if links or not all(safe_member(n) for n in names) or len(names) > 50:
        raise ValueError('Unsafe archive layout: ' + item['name'])
    wanted = [item['member'], *item.get('notices', [])]
    missing = [w for w in wanted if w not in names]
    if missing:
        raise ValueError(f'Archive lacks {missing}')
    target = runtime / item['name']
    for moved in extract(archive, item['format'], wanted, target):
        print('SET ASIDE', moved, '| the installer did not put it there; it is kept under this name', flush=True)
    bank = target / item['member']
    if file_hash(bank) != item['member_sha256']:
        raise ValueError('Extracted bank hash mismatch: ' + item['name'])
    return {'path': str(bank), 'sha256': item['member_sha256'], 'license': item['license'], 'source': item['url'],
            'version': f"{item['version']} (archive sha256 {item['sha256']})"}

def locked(path, patterns):
    """A build's `paths` name files, folders (ending in "/") or globs ("Samples/*_looped_[pf].wav"), so only the
    samples its spec uses are fetched."""
    return any(path == q or (q.endswith('/') and path.startswith(q)) or (any(c in q for c in '*?[') and fnmatch.fnmatchcase(path, q))
               for q in patterns)

def built(item, runtime):
    """The bank already built in this runtime, if it still has its locked hash (its sources may have been deleted)."""
    output = runtime / 'build' / f'{item["name"]}-{item["version"].split()[-1]}.sf2'
    return output if output.exists() and file_hash(output) == item['output_sha256'] else None

def install_prebuilt(item, asset, runtime, cache, release, offline, local=None):
    """The bank as this project built it, from its release asset (or `local`, a folder holding the assets): the asset
    must match its locked size and SHA-256 before it is opened; it is unpacked through a .partial file that may not
    grow past the locked SF2 size, and must give the build's locked hash before it takes the built bank's place."""
    target = runtime / 'build' / f'{item["name"]}-{item["version"].split()[-1]}.sf2'
    packed = Path(local) / asset['file'] if local else cache / asset['file']
    if local:
        if not packed.exists():
            raise ValueError('Missing prebuilt asset ' + str(packed))
    else:
        cached(release + urllib.parse.quote(asset['file']), packed, offline, asset['bytes'], sha256_is(asset['sha256']))
    if packed.stat().st_size != asset['bytes'] or file_hash(packed) != asset['sha256']:
        raise ValueError('Prebuilt asset does not match the lock: ' + asset['file'])
    target.parent.mkdir(parents=True, exist_ok=True)
    digest, count = hashlib.sha256(), 0
    partial = files.stage_name(target, '.sf2')
    try:
        with lzma.open(packed, 'rb') as src, partial.open('wb') as out:
            while chunk := src.read(1 << 22):
                count += len(chunk)
                if count > asset['sf2_bytes']:
                    raise ValueError('Prebuilt asset unpacks past the locked bank size: ' + asset['file'])
                digest.update(chunk)
                out.write(chunk)
        if count != asset['sf2_bytes'] or digest.hexdigest() != item['output_sha256']:
            raise ValueError('Prebuilt bank does not have the locked hash: ' + item['name'])
        publish(partial, target)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(partial)  # gone once published; left only by a failure
    return target

def lite_path(item, runtime, archive=False):
    """Where a bank's lite edition goes: beside the build (build/<name>-<version>-lite.sf3), or for an archive bank beside
    its member, with its notices."""
    if archive:
        return runtime / item['name'] / (PurePosixPath(item['member']).stem + '-lite.sf3')
    return runtime / 'build' / f'{item["name"]}-{item["version"].split()[-1]}-lite.sf3'

def have_lite(path, lite):
    """The lite edition already in place with its locked hash, if it is."""
    return path if files.regular_file(path) and file_hash(path) == lite['sha256'] else None

def lite_font(item, path, lite, quality, source):
    """The configuration's entry for a bank's lite edition."""
    return {'path': str(path), 'sha256': lite['sha256'], 'license': item['license'], 'source': source,
            'version': f"{item['version']} lite (Ogg Vorbis quality {quality}, from the SF2 {lite['from_sha256'][:16]})", 'tier': 'lite'}

def install_lite_asset(item, lite, release, runtime, cache, offline, local=None):
    """A build's lite edition from its release asset (or `local`, a folder holding the assets): the asset is the SF3
    itself, checked by its locked size and SHA-256 before it takes its place."""
    target = lite_path(item, runtime)
    packed = Path(local) / lite['file'] if local else cache / lite['file']
    if local:
        if not packed.exists():
            raise ValueError('Missing lite asset ' + str(packed))
    else:
        cached(release + urllib.parse.quote(lite['file']), packed, offline, lite['bytes'], sha256_is(lite['sha256']))
    if packed.stat().st_size != lite['bytes'] or file_hash(packed) != lite['sha256']:
        raise ValueError('Lite asset does not match the lock: ' + lite['file'])
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = files.stage_name(target, '.sf3')
    try:
        if local:
            shutil.copyfile(packed, partial)   # a folder of the user's: copied, never moved
        else:
            try:
                os.replace(packed, partial)   # the download is the bank: moved, so it is not on disk twice
            except OSError:
                shutil.copyfile(packed, partial)   # (a cache on another drive)
        if file_hash(partial) != lite['sha256']:
            raise ValueError('Lite bank changed while it was copied: ' + item['name'])
        publish(partial, target)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(partial)  # gone once published; left only by a failure
    return target

def convert_lite(full, target, lite, quality, ffmpeg):
    """A bank's lite edition made here from its verified full bank (soundbank.py lite, with the configuration's
    FFmpeg): it takes its place only with the locked lite hash, which another FFmpeg or libvorbis may not give."""
    from musiclib import sf3
    if not sf3.has_encoder(ffmpeg):
        raise ValueError('the configured FFmpeg has no libvorbis encoder (setup.md)')
    target.parent.mkdir(parents=True, exist_ok=True)
    partial = files.stage_name(target, '.sf3')
    os.unlink(partial)   # a name of its own, which the conversion writes whole (new) and the hash check then publishes
    try:
        sf3.convert(full, partial, ffmpeg, quality)
        if file_hash(partial) != lite['sha256']:
            raise ValueError('the conversion here does not give the locked lite bank (another FFmpeg or libvorbis encodes other bytes)')
        publish(partial, target)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(partial)
    return target

def publish(new, target):
    """A checked new file takes `target`'s place in the build folder, recorded there as the installer's
    (musiclib.files.place): what is at `target` and is not the installer's own unchanged file (a bank or receipt of the
    user's, one edited since) is renamed aside and named, never written over."""
    for moved in (files.place(new, target, target.parent), files.register(target.parent, [target])):
        if moved is not None:
            print('SET ASIDE', moved, '| the installer did not put it there; it is kept under this name', flush=True)

def requested(lock, only):
    """The bank names that --only asks for: names and groups, comma-separated (None for every bank)."""
    if not only:
        return None
    groups, names = lock.get('groups', {}), set()
    for word in only.split(','):
        names |= set(groups.get(word, [word]))
    unknown = names - {i['name'] for i in lock['archives'] + lock['builds']}
    if unknown:
        raise ValueError(f'--only: unknown {", ".join(sorted(unknown))}; the groups are {", ".join(groups)}')
    return names

def install_build(item, runtime, source, offline, ffmpeg=None):
    commit, repo = item['commit'], item['repository']
    ready = built(item, runtime)
    if ready:
        return {'path': str(ready), 'sha256': item['output_sha256'], 'license': item['license'],
                'source': f'https://github.com/{repo} at {commit} with references/{item["spec"]}', 'version': item['version'],
                'verified_samples': None}
    tree_file = runtime / 'sources' / f'{repo.replace("/", "_")}_{commit}_tree.json'
    tree_file.parent.mkdir(parents=True, exist_ok=True)
    def listing(path):
        try:
            t = files.read_json(path, 20_000_000)  # bounded, as the download is (found by GPT Pro's fourth review)
        except (OSError, ValueError):
            return False
        return isinstance(t, dict) and (t.get('sha') == commit or str(t.get('url', '')).endswith(commit))
    cached(f'https://api.github.com/repos/{repo}/git/trees/{commit}?recursive=1', tree_file, offline, check=listing, max_bytes=20_000_000)
    tree = files.read_json(tree_file, 20_000_000)
    if not isinstance(tree, dict) or (tree.get('sha') != commit and not str(tree.get('url', '')).endswith(commit)):
        raise ValueError('Tree listing does not belong to the pinned commit')
    wanted = pinned_samples(item, tree)
    root = runtime / 'sources' / f'{repo.split("/")[1]}-{commit[:12]}'
    root.mkdir(parents=True, exist_ok=True)
    for path, sha, size in wanted:
        dest = inside(root, path)
        matches = lambda f, sha=sha: sha in git_blob_sha1s(f)
        local = Path(source) / path if source else None
        if not files.occupied(dest) and local and local.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            files.replace(files.stage_copy(local, dest), dest)
        # At most the locked size: a download is the blob as stored.
        cached(f'https://raw.githubusercontent.com/{repo}/{commit}/{urllib.parse.quote(path)}', dest, offline, check=matches, max_bytes=size)
    output = runtime / 'build' / f'{item["name"]}-{item["version"].split()[-1]}.sf2'
    build_bank(item, json.loads((SKILL / 'references' / item['spec']).read_text(encoding='utf-8')), root, output, ffmpeg)
    return {'path': str(output), 'sha256': item['output_sha256'], 'license': item['license'],
            'source': f'https://github.com/{repo} at {commit} with references/{item["spec"]}', 'version': item['version'],
            'verified_samples': len(wanted)}

def build_bank(item, spec, root, output, ffmpeg):
    """Build into a new file of its own that becomes the bank only with the locked hash, so a failed build is never
    kept; the bank and its receipt then take their places as publish() places a file."""
    from soundbank import StoredPatchMismatch, build
    if files.regular_file(output) and file_hash(output) == item['output_sha256']:
        return
    output.parent.mkdir(parents=True, exist_ok=True)
    partial = files.stage_name(output, '.sf2')
    def not_reproduced(detail=''):
        import numpy
        return (f'Rebuilt bank does not reproduce the locked hash: {item["name"]}{detail}.  The lock was built with '
                f'NumPy {NUMPY_BUILD} (this is NumPy {numpy.__version__}); a different NumPy can round a few '
                'samples differently.  Install the prebuilt bank instead (leave out --from-source).')
    try:
        try:
            receipt = build(spec, root, partial, ffmpeg)
        except StoredPatchMismatch as e:   # met before the bank's own hash: the same advice, and which take
            raise ValueError(not_reproduced(f' ({e})')) from None
        if file_hash(partial) != item['output_sha256']:
            raise ValueError(not_reproduced())
        publish(partial, output)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(partial)
    receipt['output']['path'] = str(output)  # it was built under a temporary name
    sidecar = output.with_suffix('.receipt.json')
    written = files.stage_name(sidecar, '.json')
    try:
        save_json(written, receipt)
        publish(written, sidecar)
    finally:
        with contextlib.suppress(OSError):
            os.unlink(written)

def install_split(item, runtime, offline, ffmpeg=None):
    from soundbank import cut_sources, save_manifest
    ready = built(item, runtime)
    if ready:
        return {'path': str(ready), 'sha256': item['output_sha256'], 'license': item['license'],
                'source': f'{item["page"]} ({len(item["files"])} recordings) with references/{item["spec"]}',
                'version': item['version'], 'verified_samples': None}
    source = runtime / 'sources' / item['source_folder']
    for f in item['files']:
        dest = source / f['path']
        cached(item['base'] + urllib.parse.quote(f['path']), dest, offline, f['bytes'], sha256_is(f['sha256']))
    spec = json.loads((SKILL / 'references' / item['spec']).read_text(encoding='utf-8'))
    version = item['version'].split()[-1]
    notes = runtime / 'sources' / f'{item["name"]}-{version}-notes'
    if not files.regular_file(notes / 'split.json'):
        # The notes are cut where the locked manifest says (soundbank.py split recorded each cut and its hash), into a
        # new private folder that becomes the notes folder only when every cut is verified.
        manifest = json.loads((SKILL / 'references' / item['notes']).read_text(encoding='utf-8'))
        files.fresh(notes, 'a notes folder without its split.json is not this installer\'s; move it away and run again')
        partial = files.staging_folder(notes)
        try:
            cut_sources(manifest, source, partial)
            save_manifest(partial / 'split.json', manifest)
            files.replace(partial, notes)
        except BaseException:
            shutil.rmtree(partial, ignore_errors=True)
            raise
    output = runtime / 'build' / f'{item["name"]}-{version}.sf2'
    build_bank(item, spec, notes, output, ffmpeg)
    return {'path': str(output), 'sha256': item['output_sha256'], 'license': item['license'],
            'source': f'{item["page"]} ({len(item["files"])} recordings) with references/{item["spec"]}',
            'version': item['version'], 'verified_samples': len(item['files'])}

# As bootstrap.py prints it (0.10); kept out of musiclib.files, part of what a cached synthesis depends on.
LATER_SESSIONS = ('NOTE later sessions | studio.py takes this configuration from MUSIC_SKILL_CONFIG when --config is left out: set that to its absolute path, or name the file in your agent instructions (CLAUDE.md, AGENTS.md), so a later session finds it without searching the disk')


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--config', type=Path, required=True)
    ap.add_argument('--runtime', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    ap.add_argument('--archive-cache', type=Path)
    ap.add_argument('--vsco-source', type=Path)
    ap.add_argument('--offline', action='store_true')
    ap.add_argument('--only', help='bank names and groups, comma-separated (groups: orchestra, band, world, examples)')
    ap.add_argument('--from-source', action='store_true',
                    help="build every bank from its publishers' samples instead of downloading this project's build")
    ap.add_argument('--prebuilt-from', type=Path, help='take the prebuilt banks from this folder instead of the release')
    ap.add_argument('--tier', choices=('full', 'lite', 'minimal'), default='full',
                    help="full: the banks as built (about 8 GB installed); lite: each bank's lite edition, Ogg Vorbis inside "
                         "the SoundFont (about 1 GB); minimal: no optional bank installed")
    ap.add_argument('--delete-sources', action='store_true',
                    help='after every requested bank is verified, delete the downloads they were made from')
    args = ap.parse_args()
    from musiclib.homepath import at_home
    for name in ('config', 'runtime', 'output', 'archive_cache', 'vsco_source', 'prebuilt_from'):  # ~/ as the user's home (0.10)
        setattr(args, name, at_home(getattr(args, name)))
    files.check_config_path(args.output, '--output')
    # The downloads' folder given as a link is refused before it is resolved, as a render's cache is (N1).
    if args.archive_cache and files.linked(args.archive_cache):
        raise ValueError(f'--archive-cache {args.archive_cache} is a link; give the folder itself')
    lock = json.loads((SKILL / 'references' / 'soundbank-lock.json').read_text(encoding='utf-8'))
    only = requested(lock, args.only)
    prebuilt = {} if args.from_source else lock.get('prebuilt', {}).get('assets', {})
    # The configuration is read before anything is made, so one refused leaves no folder behind.
    from musiclib.audio import absolute_paths, config_shape, verify_tool
    config = config_shape(files.read_json(args.config), args.config, needs=('ffmpeg',))
    config = absolute_paths(config, args.config.resolve().parent, args.config)
    # The FFmpeg the builds run is the file the configuration's hash names, as a render holds it (audio.load_config):
    # it was run as found, whatever the hash beside it said (GPT's security audit of 0.5, S01).
    verify_tool(config, 'ffmpeg')
    runtime = args.runtime.resolve()
    runtime.mkdir(parents=True, exist_ok=True)
    # One setup at a time in a runtime, and none through a link in it (musiclib.files; GPT's security audit of 0.5,
    # S05 and S03).
    with files.installing(runtime) as held:
        if not held:  # the setup goes on without the lock, as a render does on a drive that cannot lock, and says so (N2)
            print('NOTE runtime | its lock cannot be taken (the drive cannot lock files, or work.lock there is no lock file): make sure no other setup is installing into it', flush=True)
        files.real_runtime(runtime)
        _install(args, lock, only, prebuilt, config, runtime)


def _install(args, lock, only, prebuilt, config, runtime):
    cache = args.archive_cache.resolve() if args.archive_cache else runtime / 'archives'
    cache.mkdir(parents=True, exist_ok=True)
    fonts = config.setdefault('soundfonts', {})
    failed = {}
    if args.tier == 'minimal':
        files.save_config(args.output, config, '--output')
        print('Saved', args.output.resolve(), '| --tier minimal: no optional bank installed (the banks the configuration '
              'already names stay in it); a part that names a bank it lacks stops with the command that installs it', flush=True)
        print(LATER_SESSIONS, flush=True)
        return
    lite_lock = lock.get('prebuilt', {}).get('lite', {}) if args.tier == 'lite' else {}
    if lite_lock:
        from musiclib import sf2
        # A lite bank's takes are read through FFmpeg's libvorbis decoder (sf2.load_sample) wherever a part is rendered
        # take by take; without it the full banks are installed, so every part the configuration names renders (b013d:
        # lite banks were configured for an FFmpeg that could not read them, and the render stopped).
        if not sf2.has_libvorbis(config['ffmpeg']['path']):
            print('NOTE --tier lite | the configured FFmpeg has no libvorbis decoder, which reading a lite bank needs '
                  '(setup.md): the full banks are installed instead', flush=True)
            lite_lock = {}

    def made_lite(item, archive=False, fresh=False):
        """With --tier lite, the bank's lite edition in place of the full one just verified: made here from it (an
        archive bank always; a build whose lite asset could not be had), or the full bank kept and the reason said.  The
        full bank this run unpacked or built (`fresh`) is removed once its lite edition is in place: the downloads do not
        shrink, the installed banks do (a full bank an earlier install put there stays; b013d: kept, the builds made here
        from source held 7 GB beside their lite editions)."""
        lite = lite_lock.get('archives' if archive else 'builds', {}).get(item['name'])
        if not lite:
            if lite_lock:
                print(f'NOTE {item["name"]} | the lock keeps this bank at full (no lite edition): the full bank is configured', flush=True)
            return
        try:
            target = have_lite(lite_path(item, runtime, archive), lite) or convert_lite(
                fonts[item['name']]['path'], lite_path(item, runtime, archive), lite, lite_lock['quality'], config['ffmpeg']['path'])
            full = fonts[item['name']]['path']
            fonts[item['name']] = lite_font(item, target, lite, lite_lock['quality'], f'made here from {full}')
            print('CONVERTED', item['name'], 'lite', flush=True)
            if fresh:
                with contextlib.suppress(OSError):
                    os.unlink(full)
                    print(f'NOTE {item["name"]} | the full bank this run {"unpacked" if archive else "made"} is removed; '
                          f'--tier full {"unpacks" if archive else "installs"} it again', flush=True)
        except (OSError, ValueError) as e:
            print(f'NOTE {item["name"]} | its lite edition could not be made here ({files.one_line(str(e))}): the full bank is configured', flush=True)

    mirrors = {} if args.from_source else lock.get('prebuilt', {}).get('archives', {})
    for item in lock['archives']:
        if only is None or item['name'] in only:
            try:
                lite = lite_lock.get('archives', {}).get(item['name'])
                ready = have_lite(lite_path(item, runtime, True), lite) if lite else None
                if ready:   # the lite edition in place: the archive is not fetched again
                    fonts[item['name']] = lite_font(item, ready, lite, lite_lock['quality'], 'already installed')
                    print('VERIFIED', item['name'], '(lite, already installed)', flush=True)
                    continue
                member = runtime / item['name'] / item['member']
                if (files.regular_file(member) and all(files.regular_file(runtime / item['name'] / n) for n in item.get('notices', []))
                        and file_hash(member) == item['member_sha256']):
                    # The bank unpacked by an earlier install with its locked hash, its archive perhaps deleted since
                    # (--delete-sources): used as it is (b013d: an offline switch to lite asked for the deleted archive).
                    # Its source is what that install recorded where the configuration still holds it, else said to be
                    # the bank in place: no archive is named that this run did not open (b013e: a repeat install wrote
                    # the publisher's archive and hash for a bank unpacked from the release's repack)
                    before = fonts.get(item['name']) or {}
                    if (before.get('sha256') == item['member_sha256'] and before.get('source') and before.get('path')
                            and Path(before['path']).resolve() == member.resolve()):
                        source, version = before['source'], before.get('version', item['version'])
                    else:
                        source = f'already installed at {member}'
                        version = f"{item['version']} (member sha256 {item['member_sha256']}, already installed)"
                    fonts[item['name']] = {'path': str(member), 'sha256': item['member_sha256'], 'license': item['license'],
                                           'source': source, 'version': version}
                    print('VERIFIED', item['name'], '(already installed)', flush=True)
                    if lite_lock:
                        made_lite(item, archive=True, fresh=False)
                    continue
                fresh = not files.occupied(member)
                mirror = mirrors.get(item['name'])
                mirror = {**mirror, 'url': lock['prebuilt']['release'] + urllib.parse.quote(mirror['file'])} if mirror else None
                fonts[item['name']] = install_archive(item, runtime, cache, args.offline, mirror, args.prebuilt_from)
                if mirror and fonts[item['name']]['source'] == mirror['url']:
                    print('PREBUILT', item['name'], flush=True)
                print('VERIFIED', item['name'], flush=True)
                if lite_lock:
                    made_lite(item, archive=True, fresh=fresh)
            except (OSError, ValueError, http.client.HTTPException) as e:
                failed[item['name']] = str(e)
                print('FAILED', item['name'], '|', files.one_line(str(e)), flush=True)
    for item in lock['builds']:
        if only is None or item['name'] in only:
            try:
                lite = lite_lock.get('builds', {}).get(item['name'])
                if lite:
                    # The lite edition: already in place, else its own release asset (or --prebuilt-from's copy); only
                    # where neither is had is the full bank installed, to make it here from (made_lite below).
                    ready = have_lite(lite_path(item, runtime), lite)
                    if ready:
                        fonts[item['name']] = lite_font(item, ready, lite, lite_lock['quality'], 'already installed')
                        print('VERIFIED', item['name'], '(lite, already installed)', flush=True)
                        continue
                    if not args.from_source:
                        try:
                            target = install_lite_asset(item, lite, lite_lock['release'], runtime, cache, args.offline, args.prebuilt_from)
                            used = str(args.prebuilt_from.resolve() / lite['file']) if args.prebuilt_from else lite_lock['release'] + lite['file']
                            fonts[item['name']] = {**lite_font(item, target, lite, lite_lock['quality'], used), 'prebuilt': used}
                            print('PREBUILT', item['name'], 'lite', flush=True)
                            print('VERIFIED', item['name'], '(the lite bank matches its lock)', flush=True)
                            continue
                        except (OSError, ValueError, http.client.HTTPException) as e:
                            print(f'{item["name"]}: no lite asset ({files.one_line(str(e))}); making it here from the full bank', flush=True)
                fresh = not files.occupied(runtime / 'build' / f'{item["name"]}-{item["version"].split()[-1]}.sf2')
                used = None
                if item['name'] in prebuilt and not built(item, runtime):
                    try:
                        install_prebuilt(item, prebuilt[item['name']], runtime, cache, lock['prebuilt']['release'], args.offline,
                                         args.prebuilt_from)
                        name = prebuilt[item['name']]['file']
                        used = str(args.prebuilt_from.resolve() / name) if args.prebuilt_from else lock['prebuilt']['release'] + name
                        print('PREBUILT', item['name'], flush=True)
                    except (OSError, ValueError, EOFError, lzma.LZMAError, http.client.HTTPException) as e:
                        print(f'{item["name"]}: no prebuilt bank ({files.one_line(str(e))}); building it from its sources', flush=True)
                if item.get('kind') == 'split':
                    fonts[item['name']] = install_split(item, runtime, args.offline, config['ffmpeg']['path'])
                else:
                    vsco = args.vsco_source if item['repository'].endswith('/VSCO-2-CE') else None
                    fonts[item['name']] = install_build(item, runtime, vsco, args.offline, config['ffmpeg']['path'])
                if used:
                    fonts[item['name']]['prebuilt'] = used
                count = fonts[item['name']]['verified_samples']
                print('VERIFIED', item['name'], f'{count} samples' if count is not None else '(the built bank matches its lock)', flush=True)
                if lite_lock:
                    made_lite(item, fresh=fresh)
            except (OSError, ValueError, EOFError, lzma.LZMAError, http.client.HTTPException) as e:
                failed[item['name']] = str(e)
                print('FAILED', item['name'], '|', files.one_line(str(e)), flush=True)
    # The banks that did install are written to the configuration either way; a failure is listed and ends in exit 2.
    files.save_config(args.output, config, '--output')  # never over a bank or record this run put at that path
    print('Saved', args.output.resolve())
    print(LATER_SESSIONS, flush=True)
    if failed:
        raise ValueError(f'{len(failed)} bank(s) failed: ' + '; '.join(f'{k}: {v}' for k, v in failed.items()) +
                         '.  The others are configured; run again with --only ' + ','.join(failed) + ' (and a new --output) to retry.')
    if args.delete_sources:
        delete_sources(lock, only, runtime, cache, args.prebuilt_from)


def source_files(lock, only, runtime, cache):
    """What the installer downloaded or cut for the requested banks, each with how to tell it is still the installer's
    own file: [(archive, check)] for the archives and prebuilt assets in the cache (their locked size and SHA-256), and
    [(folder, {relative path: check})] for the sample trees, recordings and cut notes in runtime/sources (each file's
    git blob hash, locked SHA-256 or recorded SHA-256).  A sample tree whose listing is gone has no checks: nothing in it
    can be shown to be the installer's."""
    def sha(expected, size=None):
        return lambda p: (size is None or p.stat().st_size == size) and file_hash(p) == expected
    archives, folders = [], []
    for item in lock['archives']:
        if only is None or item['name'] in only:
            archives.append((cache / Path(urllib.parse.urlsplit(item['url']).path).name, sha(item['sha256'], item['bytes'])))
            mirror = lock.get('prebuilt', {}).get('archives', {}).get(item['name'])
            if mirror:
                archives.append((cache / mirror['file'], sha(mirror['sha256'], mirror['bytes'])))
    for item in lock['builds']:
        if only is not None and item['name'] not in only:
            continue
        asset = lock.get('prebuilt', {}).get('assets', {}).get(item['name'])
        if asset:
            archives.append((cache / asset['file'], sha(asset['sha256'], asset['bytes'])))
        lite = (lock.get('prebuilt', {}).get('lite', {}).get('builds') or {}).get(item['name'])
        if lite:   # a lite asset downloaded (the lite bank itself stays in build/)
            archives.append((cache / lite['file'], sha(lite['sha256'], lite['bytes'])))
        sources = runtime / 'sources'
        if item.get('kind') == 'split':
            folders.append((sources / item['source_folder'], {f['path']: sha(f['sha256'], f['bytes']) for f in item['files']}))
            manifest = json.loads((SKILL / 'references' / item['notes']).read_text(encoding='utf-8'))
            notes = {n['file']: sha(n['sha256']) for n in manifest['notes']}
            notes['split.json'] = lambda p, m=manifest: json_is(p, m)
            folders.append((sources / f'{item["name"]}-{item["version"].split()[-1]}-notes', notes))
        else:
            repo, commit = item['repository'], item['commit']
            listing = sources / f'{repo.replace("/", "_")}_{commit}_tree.json'
            try:
                tree = files.read_json(listing, 20_000_000) if files.regular_file(listing) else {}
            except (OSError, ValueError):
                tree = {}
            tree = tree if isinstance(tree, dict) else {}
            # Only a listing that names exactly the pinned samples says which files are the installer's.
            try:
                pinned = pinned_samples(item, tree) if tree.get('sha') == commit or tree.get('url', '').endswith(commit) else []
            except (ValueError, KeyError, TypeError):
                pinned = []
            folders.append((sources / f'{repo.split("/")[1]}-{commit[:12]}',
                            {p: (lambda f, s=s: s in git_blob_sha1s(f)) for p, s, _ in pinned}))
    return archives, folders


def delete_sources(lock, only, runtime, cache, given=None):
    """Delete what the installer downloaded or cut for the requested banks, and only that: a file goes when it is
    still the installer's (source_files: its locked or recorded hash), then the folders left empty.  Anything else in
    those folders (a file put there, a changed one) stays and is named; nothing is reached through a link.  A file in
    `given` (--prebuilt-from: the user's own copies, read or copied from there and never downloaded) stays whatever its
    hash, the cache folder itself included (b013d: an asset staged in runtime/archives and given so was deleted)."""
    files.no_links(runtime / 'sources', below=runtime.parent)
    archives, folders = source_files(lock, only, runtime, cache)
    given = Path(given).resolve() if given else None
    freed, kept = 0, []
    for path, check in archives:
        if not files.occupied(path):
            continue
        if given is not None and Path(path).resolve().parent == given:
            print('Kept', path, '| given with --prebuilt-from: your copy', flush=True)
            continue
        if files.regular_file(path) and check(path):
            freed += path.stat().st_size
            path.unlink()
            print('Deleted', path)
        else:
            kept.append(path)
    for folder, checks in folders:
        if not files.occupied(folder):
            continue
        if not files.real_folder(folder):
            kept.append(folder)
            continue
        gone = 0
        for p in files.tree(folder):
            check = checks.get(p.relative_to(folder).as_posix())
            if check is not None and check(p):
                freed += p.stat().st_size
                p.unlink()
                gone += 1
            else:
                kept.append(p)
        files.prune(folder)
        print('Deleted', gone, 'files from', folder)
    print(f'Freed {freed / 1e6:.0f} MB of downloaded sources')
    for p in kept[:20]:
        print('Kept', p, "| not the installer's file (or changed since): delete it yourself if you want", flush=True)
    if len(kept) > 20:
        print(f'Kept {len(kept) - 20} more files of that kind', flush=True)

if __name__ == '__main__':
    files.escape_unprintable()
    try:
        main()
    except (ValueError, OSError) as e:
        print('ERROR:', files.one_line(str(e)), file=sys.stderr)  # one line, whatever text it carries (0.8 step 1.6)
        sys.exit(2)
