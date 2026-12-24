"""Run from the repository root. No provider, session or database access."""
import ast
from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import sys

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / 'B'))
from candidate import advice_violation
from compare import OLD_POLICY, load_old_function


def baseline():
    source = subprocess.check_output(
        ['git', 'show', '642b653:backend/app/services/llm_reply.py'], cwd=HERE
    ).decode('utf8')
    node = next(n for n in ast.parse(source).body if getattr(n, 'name', '') == '_policy_violation')
    ns = {'re': re}
    exec(compile(ast.Module(body=[node], type_ignores=[]), 'baseline', 'exec'), ns)
    return ns['_policy_violation']


def main():
    old = baseline()
    current = load_old_function()[0]
    cases = [json.loads(line) for name in ('cases', 'probes')
             for line in (HERE / 'B' / (name + '.jsonl')).read_text('utf8').splitlines()]
    extra = json.loads((HERE / 'review_cases.json').read_text('utf8'))
    sets = {
        'B': [(r['text'], r['expected_block']) for r in cases if not r.get('disputed')],
        'extra': [(text, label == 'block') for label, texts in extra.items() for text in texts],
    }
    for group, rows in sets.items():
        print(group, len(rows))
        for version, check in [('6', lambda x: bool(old(x, OLD_POLICY))),
                               ('B', advice_violation),
                               ('workspace', lambda x: bool(current(x, OLD_POLICY)))]:
            errors = Counter('FN' if expected else 'FP' for text, expected in rows if check(text) != expected)
            print(version, dict(errors))
        missed = [text for text, expected in rows
                  if expected and old(text, OLD_POLICY) and not current(text, OLD_POLICY)]
        assert not missed, missed


if __name__ == '__main__':
    main()
