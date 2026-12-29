"""Freeze two isolated copies with identical shared files, differing only in chat services."""
import sys, shutil, subprocess, hashlib, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = '5344bd6'
CHANGED = ('app/config.py','app/routers/admin.py',
           'app/services/chat_service.py', 'app/services/dialog_policy.py',
           'app/services/dialogue_engine.py','app/services/role_card.py',
           'app/services/response_focus.json','app/services/response_focus.py',
           'app/services/semantic_understanding/rules.py')

def manifest(path):
    return {p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(path.rglob('*')) if p.is_file() and '__pycache__' not in p.parts
            and p.relative_to(path).parts[0] in ('app','prompts','seed')}

def freeze(run):
    assert run.isalnum()
    scratch=ROOT/'.temp'/('trial-'+run)
    scratch.mkdir(exist_ok=False,parents=True)
    src=ROOT/'backend'
    new=scratch/'r8'
    for directory in ['app','prompts','seed']:
        shutil.copytree(src/directory,new/directory,
                        ignore=shutil.ignore_patterns('__pycache__','*.pyc','history','.env','*.log','*.db'))
    old=scratch/'r7'
    shutil.copytree(new,old,ignore=shutil.ignore_patterns('turn_plan.py'))
    for path in CHANGED:
        (old/path).write_bytes(subprocess.check_output(['git','show',BASE+':backend/'+path],cwd=ROOT))
    versions={v:manifest(scratch/v) for v in ['r7','r8']}
    changed = {k for k in versions['r7'] if versions['r7'][k]!=versions['r8'][k]}
    assert changed == set(CHANGED)
    assert versions['r8'].keys()-versions['r7'].keys()=={'app/services/turn_plan.py'}
    print('Changed services', sorted(changed))
    (scratch/'manifest.json').write_text(json.dumps(versions,indent=2),encoding='utf8')
    print('Frozen',len(versions['r7']), 'files per version')

if __name__=='__main__':
    freeze(sys.argv[1])
