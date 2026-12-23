"""The banks' lite editions (0.13, C3): the lock's `prebuilt.lite`, read once per process.

A lite edition holds its full bank's presets, zones and loops, every take encoded alone as Ogg Vorbis and played at the
full bank's levels (sf3.normalized), so a table that picks behaviour by a bank's SHA-256 (amp.BANK_FILES, kits.GM_KITS
and kits.ROLE_OVERRIDES) reads a lite edition's hash as its full bank's (`full_of`).  A hash the lock does not give a
lite edition stays its own.  Outside the synthesis closure: amp.py and kits.py read it."""
import json
from pathlib import Path

LOCK = Path(__file__).resolve().parents[2] / 'references' / 'soundbank-lock.json'
_cache = {}


def lite_hashes():
    """{the full bank's SHA-256: its lite edition's SHA-256} for every bank the lock gives one (a bank it gives none
    has no entry)."""
    if 'map' not in _cache:
        try:
            lite = json.loads(LOCK.read_text(encoding='utf-8')).get('prebuilt', {}).get('lite', {})
        except (OSError, ValueError):
            lite = {}
        _cache['map'] = {e['from_sha256']: e['sha256'] for group in ('builds', 'archives')
                         for e in (lite.get(group) or {}).values() if isinstance(e, dict) and e.get('from_sha256') and e.get('sha256')}
    return _cache['map']


def full_of(sha):
    """The SHA-256 of the full bank a lite edition was made from; any other hash as it is."""
    return next((full for full, lite in lite_hashes().items() if lite == sha), sha)
