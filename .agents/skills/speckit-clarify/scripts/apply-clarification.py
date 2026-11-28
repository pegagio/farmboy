#!/usr/bin/env python3
"""Apply a validated Farmboy clarification, or recover an interrupted application."""

import argparse
import base64
from contextlib import contextmanager
import difflib
import fcntl
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import subprocess
import tempfile

LIMIT = 64 * 1024
OPERATIONS = 32
ARTIFACTS = ('spec.md', 'request.md', 'checklists/requirements.md')
CHECKBOX = re.compile(r'^([ \t]*[-*+] \[)([ xX])(\][ \t]+)([^\r\n]*)(\r?\n)?$')
FENCE = re.compile(r'^[ \t]*(`{3,}|~{3,})([^\r\n]*)')


class Invalid(ValueError):
    """A rejected request or unsafe local state."""


class PublicationUncertain(OSError):
    """Artifacts were published, but durable transaction completion is uncertain."""


def require(condition, reason):
    if not condition:
        raise Invalid(reason)


def exact(value, fields, label):
    require(isinstance(value, dict) and set(value) == set(fields.split()), f'invalid fields: {label}')


def string(value, label):
    require(isinstance(value, str) and value.strip(), f'expected nonempty text: {label}')
    value.encode('utf-8')
    require('\0' not in value, f'NUL in {label}')
    return value


def unique_properties(pairs):
    result = {}
    for key, value in pairs:
        require(key not in result, f'duplicate JSON field: {key}')
        result[key] = value
    return result


def git(*args):
    result = subprocess.run(['git', *args], capture_output=True, text=True, check=False)
    require(result.returncode == 0, 'cannot resolve Git worktree and revision')
    return result.stdout.strip()


def context(feature_dir):
    root = Path(git('rev-parse', '--show-toplevel')).resolve()
    rel = Path(feature_dir)
    require(feature_dir == rel.as_posix() and len(rel.parts) == 2 and
            rel.parts[0] == 'specs' and rel.parts[1] != '..',
            'feature directory must be a repository-relative specs/<feature> path')
    feature = root / rel
    require(feature.resolve() == feature and feature.is_dir(), 'missing or unsafe feature directory')
    pointer = root / '.specify' / 'feature.json'
    if pointer.exists():
        value = json.loads(pointer.read_bytes())
        require(isinstance(value, dict), 'invalid active feature pointer')
        selected = value.get('feature_directory')
        require(selected == rel.as_posix(), 'feature directory differs from the active feature pointer')
    selected = os.environ.get('SPECIFY_FEATURE_DIRECTORY')
    if selected:
        require((root / selected).resolve() == feature, 'feature directory differs from the environment selection')
    metadata = Path(git('rev-parse', '--absolute-git-dir')).resolve()
    return feature, metadata


def paths_for(feature):
    paths = [feature / name for name in ARTIFACTS]
    for path in paths:
        require(path.resolve() == path, f'unsafe artifact: {path.name}')
        require(not path.exists() or path.is_file(), f'invalid artifact: {path.name}')
    return dict(zip(ARTIFACTS, paths))


def snapshot(path):
    # Resolve again at the point of use, including during recovery.
    require(path.resolve() == path, f'unsafe artifact: {path.name}')
    try:
        with path.open('rb') as source:
            mode = os.fstat(source.fileno()).st_mode
            require(stat.S_ISREG(mode), f'not a regular file: {path.name}')
            return source.read(), stat.S_IMODE(mode)
    except FileNotFoundError:
        return None


def sha(data):
    return hashlib.sha256(data).hexdigest()


def request_from(path):
    with path.open('rb') as source:
        data = source.read(LIMIT + 1)
    require(len(data) <= LIMIT, f'input exceeds {LIMIT} bytes')
    request = json.loads(data.decode('utf-8'), object_pairs_hook=unique_properties)
    exact(request, 'version expected_head artifacts spec_edits records checklist_edits', 'request')
    require(type(request['version']) is int and request['version'] == 1, 'unsupported request version')
    require(isinstance(request['expected_head'], str) and
            re.fullmatch(r'(?:[0-9a-f]{40}|[0-9a-f]{64})', request['expected_head']),
            'expected_head must be a full Git commit ID')
    exact(request['artifacts'], ' '.join(ARTIFACTS), 'artifacts')
    operations = [request[key] for key in ('spec_edits', 'records', 'checklist_edits')]
    require(all(isinstance(items, list) for items in operations), 'edit groups must be arrays')
    require(0 < sum(map(len, operations)) <= OPERATIONS, f'request must contain 1 to {OPERATIONS} edits')
    return request


def single_offset(text, target, label):
    start = text.find(target)
    require(start >= 0 and text.find(target, start + 1) == -1, f'missing or ambiguous target: {label}')
    return start


def edit_spec(text, edits):
    ranges = []
    for index, edit in enumerate(edits, 1):
        label = f'spec edit #{index}'
        exact(edit, 'kind expected text', label)
        target = string(edit['expected'], label)
        new = edit['text']
        require(isinstance(new, str) and '\0' not in new, f'invalid replacement: {label}')
        new.encode('utf-8')
        require(edit['kind'] in ('replace', 'insert_after'), f'invalid operation: {label}')
        offset = single_offset(text, target, label)
        end = offset + len(target)
        if edit['kind'] == 'insert_after':
            require(bool(new), f'no-op insertion: {label}')
            new = target + new
        require(new != target, f'no-op replacement: {label}')
        ranges.append((offset, end, new))
    ranges.sort()
    for prior, current in zip(ranges, ranges[1:]):
        require(prior[1] <= current[0], 'duplicate or overlapping spec targets')
    for start, end, new in reversed(ranges):
        text = text[:start] + new + text[end:]
    return text


def edit_history(text, records):
    # The existing request is an append-only history. Indent continuation lines
    # so literal multiline answers stay inside their list item.
    newline = '\r\n' if '\r\n' in text and '\n' not in text.replace('\r\n', '') else '\n'

    def continuation(value):
        return re.sub(r'\r?\n', lambda m: m[0] + '  ', value)

    sections = []
    seen = set()
    for record in records:
        exact(record, 'question answer provenance', 'clarification record')
        question, answer, provenance = (string(record[key], key) for key in ('question', 'answer', 'provenance'))
        question = '- Q: ' + continuation(question) + ' → A: '
        entry = question + continuation(answer)
        require(not re.search(r'(?m)^' + re.escape(entry) + r'(?=\r?$)', text) and question not in seen,
                'duplicate or already-recorded clarification')
        seen.add(question)
        sections.append(entry + newline + '  Provenance: ' + continuation(provenance) + newline)
    if not sections:
        return text
    gap = '' if not text or text.endswith(newline * 2) else newline if text.endswith(newline) else newline * 2
    return text + gap + '## Clarification application' + newline * 2 + ''.join(sections)


def physical_lines(text):
    parts = text.split('\n')
    return [part + '\n' for part in parts[:-1]] + ([parts[-1]] if parts[-1] else [])


def edit_checklist(text, edits):
    if not edits:
        return text
    require(text is not None, 'checklist is absent')
    lines = physical_lines(text)
    matches = {}
    fence = None
    for index, line in enumerate(lines):
        marker = FENCE.match(line)
        if marker:
            delim, trailing = marker.groups()
            if not fence:
                fence = delim
                continue
            if delim[0] == fence[0] and len(delim) >= len(fence) and not trailing.strip():
                fence = None
                continue
        if not fence and (entry := CHECKBOX.match(line)):
            matches.setdefault(entry[4], []).append((index, entry))
    seen = set()
    for edit in edits:
        exact(edit, 'item expected checked', 'checklist edit')
        item = string(edit['item'], 'checklist item')
        require(type(edit['expected']) is bool and type(edit['checked']) is bool, 'checklist states must be booleans')
        require(edit['expected'] != edit['checked'], 'no-op checklist edit')
        require(item not in seen and len(matches.get(item, [])) == 1, 'duplicate, missing or ambiguous checklist item')
        seen.add(item)
        index, entry = matches[item][0]
        require((entry[2] != ' ') == edit['expected'], 'stale checklist state')
        lines[index] = entry[1] + ('x' if edit['checked'] else ' ') + lines[index][entry.end(2):]
    return ''.join(lines)


def prepare(request, originals):
    require(git('rev-parse', 'HEAD') == request['expected_head'], 'stale expected Git revision')
    for name, state in originals.items():
        require(request['artifacts'][name] == (None if state is None else sha(state[0])), f'stale artifact: {name}')
        require(state is not None or name == ARTIFACTS[2], f'missing required artifact: {name}')
    spec, history, checklist = (None if state is None else state[0].decode('utf-8') for state in originals.values())
    updated = (
        edit_spec(spec, request['spec_edits']),
        edit_history(history, request['records']),
        edit_checklist(checklist, request['checklist_edits']),
    )
    candidates = {
        name: None if text is None else (text.encode('utf-8'), originals[name][1])
        for name, text in zip(ARTIFACTS, updated)
    }
    require(candidates != originals, 'change set has no net effect')
    return candidates


def sync_directory(path):
    fd = os.open(path, os.O_RDONLY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


def replace_file(path, data, mode, staged=None, before_replace=None):
    require(path.resolve() == path, f'unsafe replacement path: {path.name}')
    if staged is None:
        fd, temp = tempfile.mkstemp(prefix='.farmboy-clarify-', dir=path.parent)
    else:
        temp = staged
        fd = os.open(temp, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    try:
        with os.fdopen(fd, 'wb') as output:
            os.fchmod(output.fileno(), mode)
            output.write(data)
            output.flush()
            os.fsync(output.fileno())
        if before_replace is not None:
            before_replace()
        os.replace(temp, path)
        sync_directory(path.parent)
    finally:
        Path(temp).unlink(missing_ok=True)


@contextmanager
def lock(path):
    fd = os.open(path, os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError as error:
            raise Invalid('another clarification transaction owns this worktree') from error
        yield
    finally:
        os.close(fd)


def encode(states):
    return {
        name: None if state is None else [base64.b64encode(state[0]).decode('ascii'), state[1]]
        for name, state in states.items()
    }


def decode(states):
    exact(states, ' '.join(ARTIFACTS), 'journal artifacts')
    return {
        name: None if state is None else (base64.b64decode(state[0], validate=True), state[1])
        for name, state in states.items()
    }


def inspect(paths):
    return {name: snapshot(path) for name, path in paths.items()}


def expected_state(paths, states):
    require(inspect(paths) == states, 'artifact state changed during application')


def verify_publication(paths, states, head):
    require(git('rev-parse', 'HEAD') == head, 'Git revision changed during publication')
    expected_state(paths, states)


def staging_path(path, nonce):
    return path.with_name(f'.farmboy-clarify-{nonce}-{path.name}')


def finish(journal):
    journal.unlink()
    try:
        sync_directory(journal.parent)
    except (OSError, KeyboardInterrupt) as error:
        raise PublicationUncertain('could not confirm durable transaction completion; inspect artifacts before retrying') from error


def apply(paths, journal, feature_dir, request):
    require(not os.path.lexists(journal), 'unfinished clarification transaction; recover it before applying')
    originals = inspect(paths)
    candidates = prepare(request, originals)
    changed = [name for name in ARTIFACTS if originals[name] != candidates[name]]
    diff = []
    for name in changed:
        diff.extend(difflib.unified_diff(
            physical_lines(originals[name][0].decode()),
            physical_lines(candidates[name][0].decode()),
            fromfile=f'a/{feature_dir}/{name}', tofile=f'b/{feature_dir}/{name}',
        ))
    expected_state(paths, originals)
    require(git('rev-parse', 'HEAD') == request['expected_head'], 'Git revision changed before publication')
    transaction = dict(version=1, feature_dir=feature_dir, head=request['expected_head'], nonce=secrets.token_hex(16),
                       original=encode(originals), candidate=encode(candidates))
    replace_file(journal, json.dumps(transaction).encode(), 0o600)
    published = dict(originals)
    for name in changed:
        replace_file(paths[name], *candidates[name], staging_path(paths[name], transaction['nonce']),
                     lambda: verify_publication(paths, published, transaction['head']))
        published[name] = candidates[name]
    verify_publication(paths, candidates, transaction['head'])
    finish(journal)
    return dict(status='applied', changed=changed, diff=''.join(
        line if line.endswith('\n') else line + '\n\\ No newline at end of file\n'
        for line in diff
    ))


def recover(paths, journal, feature_dir):
    if not os.path.lexists(journal):
        return dict(status='no_transaction')
    require(journal.is_file() and not journal.is_symlink(), 'unsafe transaction journal')
    transaction = json.loads(journal.read_bytes(), object_pairs_hook=unique_properties)
    exact(transaction, 'version feature_dir head nonce original candidate', 'journal')
    require(transaction['version'] == 1 and transaction['feature_dir'] == feature_dir,
            'journal belongs to a different feature')
    require(git('rev-parse', 'HEAD') == transaction['head'], 'Git revision changed since publication began')
    nonce = transaction['nonce']
    require(isinstance(nonce, str) and re.fullmatch(r'[0-9a-f]{32}', nonce), 'invalid journal staging identifier')
    original = decode(transaction['original'])
    candidate = decode(transaction['candidate'])
    staged = {name: staging_path(paths[name], nonce) for name in ARTIFACTS if original[name] != candidate[name]}
    observed = inspect(paths)
    for name, state in observed.items():
        require(state in (original[name], candidate[name]), f'intervening change blocks recovery: {name}')
    for name, path in staged.items():
        if os.path.lexists(path):
            require(stat.S_ISREG(path.lstat().st_mode), f'unexpected staging path: {name}')
    for path in staged.values():
        if path.exists():
            path.unlink()
            sync_directory(path.parent)
    restored = []
    for name in ARTIFACTS:
        if observed[name] != original[name]:
            replace_file(paths[name], *original[name], staged[name],
                         lambda: verify_publication(paths, observed, transaction['head']))
            observed[name] = original[name]
            restored.append(name)
    verify_publication(paths, original, transaction['head'])
    finish(journal)
    return dict(status='rolled_back', restored=restored)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    for mode in ('apply', 'recover'):
        options = modes.add_parser(mode)
        options.add_argument('--feature-dir', required=True)
        if mode == 'apply':
            options.add_argument('--input', required=True, type=Path)
    args = parser.parse_args()
    journal = None
    try:
        feature, metadata = context(args.feature_dir)
        journal = metadata / 'farmboy-clarification.json'
        with lock(metadata / 'farmboy-clarification.lock'):
            paths = paths_for(feature)
            output = (apply(paths, journal, args.feature_dir, request_from(args.input))
                      if args.mode == 'apply' else recover(paths, journal, args.feature_dir))
    except (OSError, ValueError, TypeError, KeyError, IndexError, RecursionError, KeyboardInterrupt) as error:
        uncertain = isinstance(error, PublicationUncertain) or (journal and os.path.lexists(journal))
        status = 'recovery_required' if uncertain else 'rejected'
        print(json.dumps(dict(status=status, error=str(error) or 'interrupted')))
        return 2 if status == 'recovery_required' else 1
    print(json.dumps(output))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
