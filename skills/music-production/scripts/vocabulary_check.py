"""Check references/vocabulary.json (or the file named) against the vocabulary's rules (vocabulary.check): every entry's
id, kind, function, styles and wording, a documented entry's source with its pages, a chosen entry's reason, and each gap.
Prints what is wrong and exits 2, or says how many entries and gaps each family has.

    python vocabulary_check.py [path]"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import vocabulary  # noqa: E402
from musiclib import files  # noqa: E402


def main(argv):
    files.escape_unprintable()   # a path or a word its console cannot encode is printed as an escape
    path = Path(argv[0]) if argv else vocabulary.FILE
    if not path.is_file():   # (an absent file read as an empty vocabulary and was called valid: Astra's review b012c)
        print(f'ERROR: {path.name}: no such file', file=sys.stderr)
        return 2
    data = vocabulary.load(path)
    bad = vocabulary.check(data)
    if bad:
        print('\n'.join(f'ERROR: {m}' for m in bad), file=sys.stderr)
        return 2
    fams = data['families']
    print(f'{path.name}: valid; ' + ('; '.join(f'{f} {len(b.get("entries", []))} entries, {len(b.get("gaps", []))} gaps'
                                              for f, b in fams.items()) or 'no family has entries yet') + '.')
    return 0


if __name__ == '__main__':
    sys.exit(main(sys.argv[1:]))
