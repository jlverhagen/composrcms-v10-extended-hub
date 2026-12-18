"""Compare the two ends of a Hub push, ignoring audit and display metadata."""
import json
from pathlib import Path
import re
import sys


def identity(manifest):
    if manifest.get('schema_version') != 1:
        raise ValueError('Unsupported manifest schema')
    pin = manifest['reviewed_core_commit']
    if not re.fullmatch('[0-9a-f]{40}', pin):
        raise ValueError('Expected a full reviewed Core SHA')
    entries = manifest['addons']
    if not isinstance(entries, list) or not entries:
        raise ValueError('Expected a nonempty reviewed selection')
    ids = set()
    for entry in entries:
        addon = entry['id']
        if not re.fullmatch('[a-zA-Z0-9_]+', addon) or addon in ids:
            raise ValueError('Invalid or duplicate addon ID')
        ids.add(addon)
    return pin, ids


def changed(before, after):
    return identity(json.loads(before.read_text(encoding='utf-8'))) != identity(
        json.loads(after.read_text(encoding='utf-8')))


if __name__ == '__main__':
    previous, current = sys.argv[1:]
    print('changed=' + str(changed(Path(previous), Path(current))).lower())
