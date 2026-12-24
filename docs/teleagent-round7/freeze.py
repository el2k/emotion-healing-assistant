"""Freeze two isolated copies with identical shared files, differing only in chat services."""
import sys, shutil, subprocess, hashlib, json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BASE = '642b653'
SERVICES = ('dialog_policy.py','dialogue_engine.py','llm_reply.py','role_card.py','response_focus.json',
            'response_focus.py','semantic_understanding/rules.py')

def manifest(path):
    return {p.relative_to(path).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in sorted(path.rglob('*')) if p.is_file() and '__pycache__' not in p.parts
            and p.relative_to(path).parts[0] in ('app','prompts','seed')}

def freeze(run):
    assert run.isalnum()
    scratch=ROOT/'.temp'/('trial-'+run)
    scratch.mkdir(exist_ok=False,parents=True)
    src=ROOT/'backend'
    new=scratch/'r7'
    for directory in ['app','prompts','seed']:
        shutil.copytree(src/directory,new/directory,
                        ignore=shutil.ignore_patterns('__pycache__','*.pyc','history','.env','*.log','*.db'))
    old=scratch/'r6'
    shutil.copytree(new,old)
    for f in SERVICES:
        path='app/services/'+f
        (old/path).write_bytes(subprocess.check_output(['git','show',BASE+':backend/'+path],cwd=ROOT))
    versions={v:manifest(scratch/v) for v in ['r6','r7']}
    changed = {k for k in versions['r6'] if versions['r6'][k]!=versions['r7'][k]}
    assert changed and changed <= {'app/services/'+f for f in SERVICES}
    print('Changed services', sorted(changed))
    (scratch/'manifest.json').write_text(json.dumps(versions,indent=2),encoding='utf8')
    print('Frozen',len(versions['r6']), 'files per version')

if __name__=='__main__':
    freeze(sys.argv[1])
