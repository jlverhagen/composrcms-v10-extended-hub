"""Offline newsletter-no-members fixture/package verification; no site bootstrap or effects."""
import argparse
from w15_payload import current_payload, verify_members
import hashlib
import json
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import shutil
import subprocess
import tarfile


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--core', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    core = args.core.resolve()
    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=True)
    repo = Path(__file__).resolve().parents[2]
    probe = core / 'docs/extended/probes/newsletter-no-members-isolated.php'
    registry = core / 'sources_custom/hooks/systems/addon_registry/newsletter_no_members.php'
    files = re.findall(r"'([^']+)'", registry.read_text().split('function get_file_list()')[1])
    current = current_payload(core, files, 2, 4)
    source_pin = subprocess.check_output(['git', '-C', str(core), 'rev-parse', 'HEAD'], text=True).strip()
    snapshot_mtime = int(subprocess.check_output(['git', '-C', str(core), 'show', '-s', '--format=%ct', 'HEAD'], text=True))
    for path in files:
        assert (core / path).is_file() and not (core / path).is_symlink()
        os.utime(core / path, (snapshot_mtime, snapshot_mtime))
    if current:
        probe = core / 'tools/extended/test_newsletter_no_members.php'
        run = subprocess.run(['php', str(probe)], text=True, capture_output=True)
        (output / 'native.stdout').write_text(run.stdout)
        (output / 'native.stderr').write_text(run.stderr)
        assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
        assert run.stdout.strip().endswith(' newsletter report passed')
        result = {'php': run.stdout.split()[0], 'read_only_report': True,
                  'limits': 'Synthetic cron and report fixtures without live subscriptions'}
    else:
        run = subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(core)], text=True, capture_output=True)
        (output / 'native.stdout').write_text(run.stdout)
        (output / 'native.stderr').write_text(run.stderr)
        assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
        result = json.loads(run.stdout)
        assert not result['failures'], result['failures']
        sql_cases = 0
        for record in result.pop('sql_records'):
            db = sqlite3.connect(':memory:')
            db.executescript('CREATE TABLE forum_f_members(m_email_address TEXT,m_validated_email_confirm_code TEXT,m_validated INTEGER,m_join_time INTEGER); CREATE TABLE site_newsletter_subscribe(newsletter_id INTEGER,email TEXT); CREATE TABLE site_newsletter_subscribers(email TEXT);')
            # Independent synthetic members exercise pending email, validation and old joins.
            members = [('new@example.invalid','',1,record['after']), ('old@example.invalid','',1,record['before']-172800), ('unvalidated@example.invalid','',0,record['after']), ('pending@example.invalid','confirm',1,record['after'])]
            db.executemany('INSERT INTO forum_f_members VALUES(?,?,?,?)', members)
            actual = {r[0] for r in db.execute(record['queries'][0]['sql'])}
            expected = {'new@example.invalid'}
            if record['backlog'] == 1:
                expected.add('old@example.invalid')
            if not record['validation']:
                expected.add('unvalidated@example.invalid')
            assert actual == expected, (record, actual)
            emails = set(record['emails']) | {'untouched@example.invalid'}
            for email in emails:
                db.execute('INSERT INTO site_newsletter_subscribers VALUES(?)', (email,))
                for nid in [1, 2]:
                    db.execute('INSERT INTO site_newsletter_subscribe VALUES(?,?)', (nid,email))
            if record['emails']:
                db.execute(record['queries'][1]['sql'])
            remaining = {r[0] for r in db.execute('SELECT email FROM site_newsletter_subscribe')}
            assert remaining == {'untouched@example.invalid'} if record['emails'] else remaining == emails
            assert db.execute('SELECT COUNT(*) FROM site_newsletter_subscribers').fetchone()[0] == len(emails)
            db.close()
            sql_cases += 1
        result['sqlite_fixture_cases'] = sql_cases
        with tempfile.TemporaryDirectory(prefix='newsletter-baseline-') as temp:
            stage = Path(temp)
            for path in files + ['sources/database.php','sources/database/shared/mysql.php']:
                dest=stage/path; dest.parent.mkdir(parents=True,exist_ok=True); shutil.copyfile(core/path,dest)
            for path in files:
                (stage/path).write_bytes(subprocess.check_output(['git','-C',str(core),'show','0d7f1fbb560b56295ddf021d5b0c7bcf40a62a30:'+path]))
            old=subprocess.run(['php','-d','display_errors=stderr',str(probe),str(stage)],text=True,capture_output=True)
            assert old.returncode != 0 and not old.stderr, (old.stdout,old.stderr)
            baseline=json.loads(old.stdout)
            assert len(baseline['failures']) == 4, baseline['failures']
            result['baseline_failures']=baseline['failures']
    php_files = [core / p for p in files if p.endswith('.php')] + [probe, core / 'sources/database.php', core / 'sources/database/shared/mysql.php']
    for path in php_files:
        run = subprocess.run(['php', '-l', str(path)], text=True, capture_output=True)
        assert run.returncode == 0 and not run.stderr, (str(path), run.stdout, run.stderr)
    tars = output / 'package'
    tars.mkdir()
    run = subprocess.run(['php', str(repo / 'hub/publisher/build_addon_tars.php'), str(core), str(tars), 'newsletter_no_members'], text=True, capture_output=True)
    (output / 'package.stdout').write_text(run.stdout)
    (output / 'package.stderr').write_text(run.stderr)
    assert run.returncode == 0 and not run.stderr, (run.stdout, run.stderr)
    tar_path = tars / 'newsletter_no_members-10.x.tar'
    count = 0
    with tarfile.open(tar_path) as archive:
        verify_members(archive, files)
        for member in archive.getmembers():
            if member.isfile() and member.name != 'addon.inf':
                assert member.name in files
                assert archive.extractfile(member).read() == (core / member.name).read_bytes()
                count += 1
    assert count == len(files)
    result.update(core_commit=source_pin, snapshot_mtime_epoch=snapshot_mtime,
                  syntax_checks=len(php_files), package_payloads=count,
                  package_sha256=hashlib.sha256(tar_path.read_bytes()).hexdigest(), published=False)
    catalogue_path = output.parent / 'reviewed-candidate/catalogue.json'
    if catalogue_path.is_file():
        entry=next(e for e in json.loads(catalogue_path.read_text())['addons'] if e['id']=='newsletter_no_members')
        assert entry['sha256']==result['package_sha256']
        result['full_candidate_identity_matches']=True
    result['payload_profile'] = 'current' if current else 'legacy'
    (output / 'summary.json').write_text(json.dumps(result, indent=2) + '\n')
    print('NEWSLETTER_NO_MEMBERS_SUMMARY ' + json.dumps(result))


if __name__ == '__main__':
    main()
