#!/usr/bin/env python3
"""Run one owned check with native start/outcome evidence; never acquire work."""
import json
from pathlib import Path
import subprocess
import time
import uuid
import preparation_common as common
import execution_evidence as ee


def body(c, args):
    v, n = ee.owned(c, args)
    actual, source, config = ee.definition(c.root, args.definition)
    ee.relative(args.evidence_directory)
    prefix = args.operation
    common.require(isinstance(prefix, str) and prefix.strip(), 'stable_check_operation_required')
    for suffix in ['start', 'outcome']:
        common.require(c.native('feature', 'operation', 'show', '--feature', args.feature, '--operation', prefix + '-' + suffix).get('outcome') == 'absent', 'existing_check_operation_no_reexecution')
    if n.get('execution_evidence') is None or n['execution_evidence'].get('capability') is None:
        ee.record(c, args, ee.event(args, prefix + '-capability', 'capability', capability=dict(
            release='execution-evidence1:' + ee.sha(Path(ee.__file__).read_bytes()),
            paths=['owned-check', 'guarded-integration', 'supervised-observation'])))
        v, n = ee.owned(c, args)
    starts = {e['check']['invocation_id'] for e in n['execution_evidence']['events'] if e['kind'] == 'check-start'}
    outcomes = {e['check']['invocation_id'] for e in n['execution_evidence']['events'] if e['kind'] == 'check-outcome'}
    common.require(starts <= outcomes, 'unresolved_prior_invocation_no_reexecution')
    inputs = ee.capture_inputs(c.root, actual['inputs'])
    common.require(bool(inputs['head']), 'tested_head_required')
    sequence = 1 + max([e['check']['sequence'] for e in n['execution_evidence']['events'] if e['kind'] == 'check-start' and e['check']['check_id'] == actual['check_id']] or [0])
    invocation = uuid.uuid4().hex
    tested = dict(head=inputs['head'], tree=inputs['tree'], manifest_sha256=inputs['scope_sha256'], reproducible=True)
    check = dict(check_id=actual['check_id'], invocation_id=invocation, sequence=sequence, definition=source,
                 argv=actual['argv'], cwd=actual['cwd'], configuration_sha256=config, scope_sha256=inputs['scope_sha256'],
                 tested=tested, finish_tested=None, outcome='', exit_code=None, receipt=None, report=None)
    ee.record(c, args, ee.event(args, prefix + '-start', 'check-start', check=check))
    # There is one actual command execution. Lost native start response never reaches here.
    started = time.monotonic()
    output = bytearray();output_hash = __import__('hashlib').sha256();exit_code = None
    try:
        c.external_effect_possible=True
        child = subprocess.Popen(actual['argv'], cwd=ee.contained(c.root, actual['cwd']), stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        for chunk in iter(lambda: child.stdout.read(8192), b''):
            output_hash.update(chunk)
            if len(output) < ee.LIMIT:
                output.extend(chunk[:ee.LIMIT - len(output)])
        exit_code = child.wait()
    except (OSError, KeyboardInterrupt):
        # No process killing or invented stopped state; the indexed start remains
        # open if a capable child cannot be positively accounted for.
        raise ee.EvidenceError('check_execution_interrupted_inspect_indexed_start') from None
    finish = ee.capture_inputs(c.root, actual['inputs'])
    definition_after, source_after, config_after = ee.definition(c.root, args.definition)
    stable = inputs['scope_sha256'] == finish['scope_sha256'] and source == source_after and config == config_after
    matched = all(text.encode() in output for text in actual['required_output'])
    outcome = 'passed' if exit_code == 0 and stable and matched else 'failed' if stable else 'interrupted'
    report = dict(contract_version=1, feature=args.feature, run_id=n['id'], epoch=n['epoch'], check_id=actual['check_id'], invocation_id=invocation,
                  exit_code=exit_code, input_stable=stable, required_output_matched=matched, seconds=time.monotonic() - started,
                  output_sha256=output_hash.hexdigest(), output_truncated=len(output) >= ee.LIMIT,
                  diagnostics='Raw command output is disposable; outcome and input evidence are retained without transcript content.')
    report_ref = ee.retain(c.root, args.evidence_directory + '/' + invocation + '.report.json', report)
    receipt = dict(contract_version=1, feature=args.feature, run_id=n['id'], epoch=n['epoch'], check_id=actual['check_id'], invocation_id=invocation,
                   sequence=sequence, definition=source, argv=actual['argv'], cwd=actual['cwd'], configuration_sha256=config,
                   scope_sha256=inputs['scope_sha256'], tested=dict(tested,manifest=inputs), finish=finish, outcome=outcome, exit_code=exit_code, report=report_ref, evidence=[report_ref])
    receipt_ref = ee.retain(c.root, args.evidence_directory + '/' + invocation + '.receipt.json', receipt)
    check = dict(check, finish_tested=dict(head=finish['head'], tree=finish['tree'], manifest_sha256=finish['scope_sha256'], reproducible=stable),
                 outcome=outcome, exit_code=exit_code, receipt=receipt_ref, report=report_ref)
    # A clean HEAD may advance only outside inputs; native start/finish records keep
    # both observations. Input changes are never reported as a reusable pass.
    c.check_observation=check
    returned = ee.record(c, args, ee.event(args, prefix + '-outcome', 'check-outcome', check=check))
    v, current = ee.owned(c, args)
    index_ref = ee.retain(c.root, args.evidence_directory + '/invocations.json', ee.index_from_native(current))
    return common.envelope(args, v, status='recorded' if outcome == 'passed' else 'check_failed', reason='check_' + outcome,
                           invocation_id=invocation, receipt=receipt_ref, report=report_ref, invocation_index=index_ref,
                           check_id=actual['check_id'], reported_outcome=outcome, known_effects='one_check_execution_and_native_observations',
                           next_action='verify_applicability_and_checkpoint_evidence' if outcome == 'passed' else 'inspect_failed_or_incomplete_check_no_automatic_retry')


def main():
    p = common.parser(__doc__, ['run'])
    p.add_argument('--run', required=True)
    p.add_argument('--definition', required=True)
    p.add_argument('--evidence-directory', required=True)
    args = p.parse_args()
    try:
        return common.execute(args, body)
    except ee.EvidenceError as e:
        print(json.dumps(dict(status='uncertain', reason=str(e), next_action='inspect_original_check_operation_and_input', known_effects='inspect_indexed_invocation_before_any_retry')))
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
