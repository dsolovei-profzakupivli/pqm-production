"""Attest exact Git objects, including the parents of shallow HEADs."""
from pathlib import Path
import re
import subprocess
import sys

CANDIDATE = '49946a7405d3bd7ca5e922c5d553094176a37c97'
PARENT = 'e60d5a441a0ae6c8b868a861f760cc66b9ee3011'
TREE = '0d7ae5e7c35ab6891957b262c0f66e265359a2e9'
SHA = re.compile(r'[0-9a-f]{40}')


def record(repo, expected_commit, expected_parent, expected_tree=None):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(repo), *args], encoding='utf-8')

    commit = git('rev-parse', 'HEAD').strip()
    assert SHA.fullmatch(commit) and commit == expected_commit, (repo, commit, expected_commit)
    headers = git('cat-file', 'commit', commit).split('\n\n', 1)[0].splitlines()
    parents = [line[7:] for line in headers if line.startswith('parent ')]
    trees = [line[5:] for line in headers if line.startswith('tree ')]
    assert parents == [expected_parent], (repo, parents, expected_parent)
    assert len(trees) == 1 and SHA.fullmatch(trees[0]), (repo, trees)
    tree = trees[0]
    assert tree == git('rev-parse', 'HEAD^{tree}').strip(), (repo, tree)
    assert expected_tree is None or tree == expected_tree, (repo, tree, expected_tree)
    assert not git('status', '--porcelain', '--untracked-files=no').strip(), repo
    return f'{commit} {parents[0]} {tree}\n'


if __name__ == '__main__':
    evidence, candidate, harness, expected_helper = sys.argv[1:]
    candidate_record = record(candidate, CANDIDATE, PARENT, TREE)
    helper_record = record(harness, expected_helper, CANDIDATE)
    for name, line in [('candidate', candidate_record), ('helper', helper_record)]:
        (Path(evidence) / f'{name}.txt').write_bytes(line.encode('ascii'))
