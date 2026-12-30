"""User Mappr actual PHP/helpers/templates with captured services; no live map or SQL."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import tarfile
import tempfile


def probe(path, root, *args):
    run = subprocess.run(['php', '-d', 'display_errors=stderr', str(path), str(root), *map(str, args)], text=True, capture_output=True, timeout=45)
    assert not run.stderr, (run.stdout, run.stderr)
    return run, json.loads(run.stdout)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core, output = args.core.resolve(), args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    script = core / 'docs/extended/probes/user-mappr-isolated.php'
    modern = (core / 'docs/extended/probes/user-mappr-231.php').is_file()
    if modern:
        script = core / 'docs/extended/probes/user-mappr-231.php'
    template_probe = core / 'docs/extended/probes/user-mappr-tempcode.php'
    files = re.findall(r"'([^']+)'", (core / 'sources_custom/hooks/systems/addon_registry/user_mappr.php').read_text().split('function get_file_list()')[1])
    assert len(files) == len(set(files)) == 10
    pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    epoch = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    historical = 'c251b7a05e5b02982c0af19de67c546caf384b67'
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (epoch, epoch))
    run, result = probe(script, core)
    (output / 'native.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not result['failures'], result
    if modern:
        rows = result.pop('render_cases')
        assert len(rows) == 2 and result['assertions'] >= 75
        markers, statements = [], []
    else:
        rows, markers, statements = [result.pop(k) for k in ['render_cases', 'marker_cases', 'sql_fixtures']]
        assert len(rows) == 12 and len(markers) == 13 and len(statements) == 2
    row_path = output / 'block-parameters.json'
    row_path.write_text(json.dumps(rows, indent=2)+'\n')
    (output / 'markers.json').write_text(json.dumps(markers, indent=2)+'\n')
    with sqlite3.connect(':memory:') as db:
        db.executescript("CREATE TABLE fixture_f_member_custom_fields(mf_member_id INTEGER,field_11 REAL,field_12 REAL);CREATE TABLE fixture_f_members(id INTEGER,m_username TEXT,m_primary_group INTEGER);INSERT INTO fixture_f_member_custom_fields VALUES(2,44.2,-88.4);INSERT INTO fixture_f_members VALUES(2,'Fixture',3);")
        for statement in statements:
            assert len(db.execute(statement['sql']).fetchall()) == statement['expected_count'], statement
    result['sqlite_statement_cases'] = len(statements)
    run, native = probe(template_probe, core, row_path, output / 'rendered-scripts.json')
    (output / 'tempcode.stdout').write_text(run.stdout)
    assert run.returncode == 0 and not native['failures'] and native['cases'] == (8 if modern else 18), native
    result['native_tempcode'] = native
    run, shared = probe(core / 'docs/extended/probes/data-mappr-isolated.php', core)
    (output / 'shared-float.stdout').write_text(run.stdout)
    assert run.returncode == 0 and shared['diagnostics'] == [], shared
    result['shared_data_mappr_recheck'] = shared
    with tempfile.TemporaryDirectory(prefix='user-mappr-baseline-') as temp:
        baseline = Path(temp)
        for path in files + ['sources/global3.php', 'sources/xml.php', 'sources/cpf_install.php']:
            dest = baseline / path
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + path]))
        run, old = probe(core / 'docs/extended/probes/user-mappr-isolated.php', baseline)
        (output / 'baseline.stdout').write_text(run.stdout)
        assert run.returncode != 0 and len(old['failures']) >= 8, old
        assert any('TypeError:' in f['error'] for f in old['failures']), old
    changed = [p for p in files if (core / p).read_bytes() != subprocess.check_output(['git', '-C', str(core), 'show', historical + ':' + p])]
    expected = {'sources_custom/blocks/main_google_map_users.php'}
    if modern:
        expected.update({'data_custom/get_member_tooltip.php', 'data_custom/set_coordinates.php',
                         'sources_custom/hooks/systems/addon_registry/user_mappr.php',
                         'themes/default/templates_custom/BLOCK_MAIN_GOOGLE_MAP_USERS.tpl',
                         'lang_custom/EN/google_map_users.ini'})
    assert set(changed) == expected, changed
    php_files = [core / p for p in files if p.endswith('.php')] + [script, template_probe]
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (path, run.stdout, run.stderr)
    dest = output / 'package'
    dest.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(dest), 'user_mappr'], text=True, capture_output=True)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar = dest / 'user_mappr-10.x.tar'
    found = []
    with tarfile.open(tar) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files and member.name not in found
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                found.append(member.name)
    assert set(found) == set(files)
    result.update(core_commit=pin, syntax_checks=len(php_files), package_payloads=10, changed_payloads=changed, baseline_failures=old['failures'], package_sha256=hashlib.sha256(tar.read_bytes()).hexdigest(), published=False)
    catalogue = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue.is_file():
        entry = next(e for e in json.loads(catalogue.read_text())['addons'] if e['id'] == 'user_mappr')
        assert entry['sha256'] == result['package_sha256']
        result['full_candidate_identity_matches'] = True
    (output / 'summary.json').write_text(json.dumps(result, indent=2)+'\n')
    print('USER_MAPPR_SUMMARY '+json.dumps(result))


if __name__ == '__main__':
    main()
