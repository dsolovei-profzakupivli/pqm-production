"""Record coverage in the stock delivered-suite output before scheduling fallback tests."""

import ast
import json
from pathlib import Path
import re
import sys


def main():
    candidate, log, evidence = map(Path, sys.argv[1:])
    modules = ('test_v326_selected_supplier_csv', 'test_sandbox_clarity_csv')
    source = candidate / 'validation/local_release_20260911'
    raw = log.read_text(encoding='utf-8', errors='replace') if log.is_file() else ''
    summaries = {}
    fallback = []
    for module in modules:
        filename = module + '.py'
        tree = ast.parse((source / filename).read_text(encoding='utf-8'))
        required = {f'{item.name}.{method.name}' for item in tree.body if isinstance(item, ast.ClassDef)
                    for method in item.body if isinstance(method, ast.FunctionDef) and method.name.startswith('test_')}
        pattern = re.compile(r'\b(test_\w+) \((?:[\w.]+\.)?' + re.escape(module) + r'\.(\w+)\.\1\)')
        lines = [line for line in raw.splitlines() if pattern.search(line)]
        observed = {f'{match[2]}.{match[1]}' for line in lines if ' ... skipped ' not in line
                    for match in pattern.finditer(line)}
        covered = bool(required) and required <= observed
        if not covered:
            fallback.append(filename)
        summaries[module] = {'required': sorted(required), 'observed': sorted(observed),
                             'fallback': not covered, 'test_log_lines': lines}
        print(f'{module}: {len(required & observed)}/{len(required)} observed in stock regression')
    (evidence / 'stock-csv-coverage.json').write_text(json.dumps(summaries, indent=2) + '\n', encoding='utf-8')
    (evidence / 'python-fallback.txt').write_text(''.join(f'{name}\n' for name in fallback), encoding='utf-8')


if __name__ == '__main__':
    main()
