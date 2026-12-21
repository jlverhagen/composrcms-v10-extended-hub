"""Pack the eight reviewed non-bundled Core files with the Extended installer contract."""
import hashlib
import io
import tarfile

NAME = 'member_xlsx_export'
TARGET = '2026.12.1-alpha.43'
DIGEST = '0fcc72792b3d51766c15b748cfb67694224a0319e0d6a7ab927da9ab6320a87f'
FILES = {
    f'adminzone/pages/modules_custom/admin_{NAME}.php',
    *(f'sources_custom/{NAME}_{part}.php' for part in ('adapter', 'workbook', 'scratch', 'recovery')),
    *(f'sources_custom/hooks/systems/{hook}/{NAME}.php' for hook in ('addon_registry', 'tasks', 'cron')),
}
INFO = dict(name=NAME, version='10.01', author='Extended', organisation='Extended',
            category='Uncategorised/Alpha', copyright_attribution='',
            licence='Licensed on the same terms as Composr',
            description='Export member IDs and usernames to XLSX',
            min_cms_version=TARGET, max_extended_version=TARGET,
            extended_distribution='composrcms-v10-extended', extended_install_api='1',
            member_csv_stream_api='1', extended_scope='export', extended_schema='2',
            dependencies='', incompatibilities='excel_support,sheet72_pack',
            requires_absent='excel_support,sheet72_pack', finalise_registration='1')


def build_export(core, output):
    # Stable USTAR headers keep the policy digest independent of the CI run.
    payload = {'addon.inf': ''.join(f'{key}="{value}"\n' for key, value in INFO.items()).encode()}
    for path in sorted(FILES):
        source = core / path
        if source.resolve() != core.resolve() / path or not source.is_file():
            raise ValueError('Missing or redirected export source: ' + path)
        payload[path] = source.read_bytes()
    stream = io.BytesIO()
    with tarfile.open(fileobj=stream, mode='w', format=tarfile.USTAR_FORMAT) as archive:
        for name, data in payload.items():
            member = tarfile.TarInfo(name)
            member.size = len(data)
            archive.addfile(member, io.BytesIO(data))
    data = stream.getvalue()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise ValueError('Export package differs from reviewed Core policy')
    (output / (NAME + '-10.x.tar')).write_bytes(data)


COMPATIBILITY = dict(distribution=INFO['extended_distribution'], minimum=TARGET,
                     maximum=TARGET, install_api=1, csv_stream_api=1, schema=2, scope='export',
                     dependencies=[], conflicts=INFO['requires_absent'].split(','))
