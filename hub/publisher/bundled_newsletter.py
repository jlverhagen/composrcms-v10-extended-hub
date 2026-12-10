"""Rebuild the bundled Newsletter archive from a trusted reviewed source tree.

This only creates package bytes. It never installs files or reads site data.
The registry is executable PHP, as with the existing addon exporter.
"""
import io
import json
from pathlib import PurePosixPath
import subprocess
import tarfile

ARCHIVE_PATH = 'imports/addons/newsletter.tar'
REGISTRY_PATH = 'sources/hooks/systems/addon_registry/newsletter.php'


def registry_info(source):
    return json.loads(subprocess.check_output(['php', '-r', '''
        require $argv[1] . '/sources/version.php';
        require $argv[1] . '/sources/hooks/systems/addon_registry/newsletter.php';
        $hook = new Hook_addon_registry_newsletter();
        echo json_encode([
            'files' => $hook->get_file_list(),
            'description' => $hook->get_description(),
            'version' => (string)$hook->get_version(),
            'dependencies' => $hook->get_dependencies(),
        ], JSON_THROW_ON_ERROR);
    ''', '--', str(source)]))


def newsletter_payloads(source):
    info = registry_info(source)
    names = info['files']
    if not names or len(names) != len(set(names)):
        raise ValueError('Expected unique nonempty Newsletter registry paths')
    payloads = {}
    for name in names:
        path = PurePosixPath(name)
        if (not path.parts or path.is_absolute() or '..' in path.parts
                or str(path) != name or '\\' in name or ':' in name
                or any(ord(c) < 32 or ord(c) == 127 for c in name)
                or name in {'addon.inf', 'addon_install_code.php'}):
            raise ValueError(f'Invalid Newsletter payload path: {name}')
        target = source / name
        if target.resolve() != target or not target.is_file():
            raise ValueError(f'Missing or linked Newsletter payload: {name}')
        payloads[name] = target.read_bytes()
    settings = {
        'name': 'newsletter', 'author': 'Core Team', 'organisation': 'ocProducts',
        'version': info['version'], 'category': 'Uncategorised/Alpha',
        'copyright_attribution': '', 'licence': '(Unstated)',
        'description': info['description'],
        'incompatibilities': ','.join(info['dependencies'].get('conflicts_with', [])),
        'dependencies': ','.join(info['dependencies'].get('requires', [])),
    }
    payloads['addon.inf'] = ''.join(
        name + '="' + value.replace('"', "'").replace('\n', '\\n') + '"\n'
        for name, value in settings.items()).encode()
    return payloads


def build_newsletter(source):
    payloads = newsletter_payloads(source)
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w', format=tarfile.USTAR_FORMAT) as archive:
        for name, content in sorted(payloads.items()):
            member = tarfile.TarInfo(name)
            member.mode = 0o644
            member.size = len(content)
            archive.addfile(member, io.BytesIO(content))
    return stream.getvalue()
