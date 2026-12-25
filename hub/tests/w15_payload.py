"""Match exact addon payloads at the two reviewed Core revisions (full history required)."""
import subprocess

LEGACY = 'd099b36866ffeacdfb18697e249cd128f2141578'
CURRENT = 'd9b2ad37b3ae48fc0558bfd7472d3d2fcf7b3896'


def current_payload(core, files, legacy_count, current_count):
    if not __debug__:
        raise RuntimeError('The W15 fixtures require Python assertions')
    if len(files) != len(set(files)):
        raise ValueError('Duplicate registry entry')
    actual = {}
    for name in files:
        path = core / name
        if not path.is_file() or path.resolve() != path or core not in path.parents:
            raise ValueError(f'Unexpected payload path: {name}')
        actual[name] = path.read_bytes()
    for revision, count in [(LEGACY, legacy_count), (CURRENT, current_count)]:
        if len(files) != count:
            continue
        if all(subprocess.check_output(['git', '-C', str(core), 'show', revision + ':' + name])
               == data for name, data in actual.items()):
            return revision == CURRENT
    raise ValueError('Unreviewed addon payload or mixed revisions')


def verify_members(archive, files):
    expected = sorted(files + ['addon.inf'])
    if sorted(archive.getnames()) != expected or not all(m.isfile() for m in archive):
        raise ValueError('Archive members differ from registry')
