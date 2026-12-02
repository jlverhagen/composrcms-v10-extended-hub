"""Offline password-censor source, native fixture crypto and package verification."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import tarfile
import tempfile

SUPPORT = ['sources/encryption.php', 'sources/global.php', 'sources/notifications.php']
CHANGED = ['sources_custom/password_censor.php', 'sources_custom/hooks/systems/cron/password_censor.php', 'sources_custom/hooks/systems/symbols/DECRYPT.php']
BASELINE = '23b1455f51a07cb365d981fe50381466b67993dc'


def run_probe(probe, source, mode):
    with tempfile.TemporaryDirectory(prefix='censor-owned-fixture-') as owned:
        return subprocess.run(['php', '-d', 'display_errors=stderr', str(probe), str(source), owned, mode], text=True, capture_output=True, timeout=60)


def main():
    p=argparse.ArgumentParser()
    p.add_argument('--core',type=Path,required=True)
    p.add_argument('--output',type=Path,required=True)
    args=p.parse_args()
    core=args.core.resolve(); output=args.output.resolve(); output.mkdir(parents=True,exist_ok=True)
    repo=Path(__file__).resolve().parents[2]
    probe=core/'docs/extended/probes/password-censor-isolated.php'
    registry=core/'sources_custom/hooks/systems/addon_registry/password_censor.php'
    files=json.loads(subprocess.check_output(['php','-r','require $argv[1]; echo json_encode((new Hook_addon_registry_password_censor())->get_file_list(), JSON_THROW_ON_ERROR);',str(registry)],text=True))
    assert len(files)==len(set(files))==11
    pin=subprocess.check_output(['git','-C',str(core),'rev-parse','HEAD'],text=True).strip()
    epoch=int(subprocess.check_output(['git','-C',str(core),'show','-s','--format=%ct','HEAD'],text=True))
    for path in files:
        assert (core/path).is_file() and not (core/path).is_symlink()
        os.utime(core/path,(epoch,epoch))
    with tempfile.TemporaryDirectory(prefix='censor-baseline-') as temp:
        base=Path(temp)
        for path in files+SUPPORT:
            dest=base/path;dest.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(core/path,dest)
        for path in CHANGED:
            (base/path).write_bytes(subprocess.check_output(['git','-C',str(core),'show',BASELINE+':'+path]))
        old=run_probe(probe,base,'enabled')
        (output/'baseline.stdout').write_text(old.stdout);(output/'baseline.stderr').write_text(old.stderr)
        assert old.returncode!=0 and not old.stderr,(old.stdout,old.stderr)
        baseline=json.loads(old.stdout)
        assert any('Undefined array key 0' in x['error'] for x in baseline['failures']),baseline['failures']
    modes=[]
    for mode in ['enabled','disabled']:
        run=run_probe(probe,core,mode)
        (output/(mode+'.stdout')).write_text(run.stdout);(output/(mode+'.stderr')).write_text(run.stderr)
        assert run.returncode==0 and not run.stderr,(run.stdout,run.stderr)
        result=json.loads(run.stdout);assert not result['failures'],result
        modes.append(result)
    denied=run_probe(probe,core,'denied')
    assert denied.returncode==0 and not denied.stderr and denied.stdout=='Permission denied',(denied.stdout,denied.stderr)
    php_files=[core/path for path in files if path.endswith('.php')]+[probe]+[core/path for path in SUPPORT]
    for path in php_files:
        run=subprocess.run(['php','-l',str(path)],text=True,capture_output=True)
        assert run.returncode==0 and not run.stderr,(str(path),run.stdout,run.stderr)
    tars=output/'package';tars.mkdir()
    run=subprocess.run(['php',str(repo/'hub/publisher/build_addon_tars.php'),str(core),str(tars),'password_censor'],text=True,capture_output=True)
    (output/'package.stdout').write_text(run.stdout);(output/'package.stderr').write_text(run.stderr)
    assert run.returncode==0 and not run.stderr,(run.stdout,run.stderr)
    tar_path=tars/'password_censor-10.x.tar';count=0
    with tarfile.open(tar_path) as archive:
        for member in archive.getmembers():
            if member.isfile() and member.name!='addon.inf':
                assert member.name in files
                assert archive.extractfile(member).read()==(core/member.name).read_bytes()
                count+=1
    assert count==11
    summary={'php':modes[0]['php'],'checks':sum(m['checks'] for m in modes),'cases':sum(m['cases'] for m in modes),'failures':[], 'modes':modes,'baseline_failures':baseline['failures'],'permission_denied_process':'pass','core_commit':pin,'snapshot_mtime_epoch':epoch,'syntax_checks':len(php_files),'package_payloads':count,'package_sha256':hashlib.sha256(tar_path.read_bytes()).hexdigest(),'published':False,'limits':modes[0]['limits']}
    catalogue=output.parent/'reviewed-candidate/catalogue.json'
    if catalogue.is_file():
        entry=next(e for e in json.loads(catalogue.read_text())['addons'] if e['id']=='password_censor')
        assert entry['sha256']==summary['package_sha256']
        summary['full_candidate_identity_matches']=True
    (output/'summary.json').write_text(json.dumps(summary,indent=2)+'\n')
    print('PASSWORD_CENSOR_SUMMARY '+json.dumps(summary))


if __name__=='__main__':
    main()
