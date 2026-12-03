#!/usr/bin/env python3
"""Matched compiled admission preparation; optional manual client, never prelude code.

Inspect reserves nothing. Admit submits the canonical request once and inspects its
receipt. A manual helper's claim_lost is coordination data, NEVER launcher no-work
proof: Python has already run. No fallback, re-selection, retry or semantic judge.
"""
import argparse
import json
import os
from pathlib import Path
import selectors
import subprocess
import sys
import tempfile

sys.dont_write_bytecode = True
LIMIT = 1 << 20


def capture(argv, source=None, data=None):
    with subprocess.Popen(argv, stdin=subprocess.PIPE if data is not None else source if source else subprocess.DEVNULL,
                          stdout=subprocess.PIPE, stderr=subprocess.PIPE) as proc:
        output, overflow = [bytearray(), bytearray()], False
        with selectors.DefaultSelector() as selector:
            selector.register(proc.stdout, selectors.EVENT_READ, 0)
            selector.register(proc.stderr, selectors.EVENT_READ, 1)
            offset = 0
            if data is not None:
                selector.register(proc.stdin, selectors.EVENT_WRITE, 2)
            while selector.get_map():
                for key, _ in selector.select():
                    if key.data == 2:
                        try:
                            offset += os.write(key.fd, data[offset:offset+16384])
                        except BrokenPipeError:
                            offset = len(data)
                        if offset == len(data):
                            selector.unregister(key.fileobj)
                            key.fileobj.close()
                        continue
                    block = os.read(key.fd, 65536)
                    if not block:
                        selector.unregister(key.fileobj)
                    else:
                        target = output[key.data]
                        remaining = LIMIT - len(target)
                        target.extend(block[:remaining])
                        overflow |= len(block) > remaining
        # Keep consuming and await even on overflow. Never kill a native writer.
        code = proc.wait()
    return code, bytes(output[0]), bytes(output[1]), overflow


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--launcher', required=True)
    parser.add_argument('--input-file', required=True)
    parser.add_argument('--mode', choices=['inspect', 'admit'], default='inspect')
    args = parser.parse_args()
    launcher, source = Path(args.launcher), Path(args.input_file)
    if not launcher.is_absolute() or not source.is_absolute() or source.is_symlink() or not source.is_file():
        return 1
    with source.open('rb') as f:
        data = f.read(LIMIT + 1)
        if len(data) > LIMIT:
            return 1
    code, out, err, overflow = capture([str(launcher), '--inspect-consumer-admission'], data=data)
    if code or overflow or args.mode == 'inspect':
        sys.stdout.buffer.write(out)
        sys.stderr.buffer.write(err)
        return 1 if overflow else code
    prepared = json.loads(out)
    if prepared.get('contract_version') != 1 or prepared.get('status') != 'inspected' or prepared.get('effects') != 'none':
        return 1
    # This is exactly the compiled preparer's request, not a reduced reconstruction.
    request = prepared['request']
    selection = json.loads(data)['selection']
    action = ['feature', 'claim'] if selection['candidate']['setup_required'] else ['feature', 'run', 'acquire']
    suffix = '-claim' if selection['candidate']['setup_required'] else '-acquire'
    operation = selection['operation_prefix'] + suffix
    native = selection['diagram']
    store = selection['store']
    feature = request['claim_loss']['selected']['feature']
    parent = Path(prepared['transport_parent'])
    workspace = Path(selection['directory']).resolve()
    if not parent.is_absolute() or parent.resolve() != parent or parent.is_relative_to(workspace):
        return 1
    with tempfile.TemporaryDirectory(prefix='diagram-compiled-admission-', dir=parent) as directory:
        path = Path(directory) / 'request.json'
        with path.open('x') as f:
            os.chmod(path, 0o600)
            json.dump(request, f, allow_nan=False)
        code, out, err, overflow = capture([native, *action, '--feature', feature,
            '--operation', operation, '--request-file', str(path), '--file', store, '--json'])
    # No second mutation, even after an uncertain or missing response.
    if code or overflow:
        sys.stdout.buffer.write(out)
        sys.stderr.buffer.write(err)
        return 1
    receipt_code, receipt, receipt_err, receipt_overflow = capture([native, 'feature', 'operation', 'show',
        '--feature', feature, '--operation', operation, '--file', store, '--json'])
    if receipt_code or receipt_overflow or json.loads(receipt) != json.loads(out):
        print(json.dumps({'status': 'uncertain', 'operation': operation,
                          'next_action': 'inspect_original_operation_no_retry'}))
        return 1
    sys.stdout.buffer.write(out)
    return 0

if __name__ == '__main__':
    try:
        raise SystemExit(main())
    except (OSError, ValueError, KeyError, TypeError):
        print(json.dumps({'status': 'uncertain', 'next_action': 'inspect_original_operation_no_retry'}))
        raise SystemExit(1)
