#!/usr/bin/env python3
"""Inspect one exact ordinary delivery, or record one actual human result decision."""
import copy
import hashlib
from pathlib import Path
try:
    import preparation_common as common
    from preparation_common import require, Failure
except (ImportError, OSError):
    import json, sys
    print(json.dumps(dict(status='preparation_failed', reason='incomplete_client_package', known_effects='none')))
    raise SystemExit(1) from None


def delivery_packet(c, args, v):
    common.unowned(v)
    require(v.get('delivery_state') == 'awaiting_result_review', 'ordinary_result_review_required')
    h = v.get('handoff')
    require(isinstance(h, dict) and h.get('outcome') == 'awaiting_result_review'
            and h.get('delivery_result') and not h.get('integration_review'), 'ordinary_delivery_required')
    result = h['delivery_result']
    cp = result['checkpoint']
    original = {k: h[k] for k in ['workspace', 'branch', 'worktree_key']}
    selected = common.Consumer(args.inspection_workspace, args) if args.inspection_workspace else c
    physical = selected.physical(dict(repository_id=v['context']['repository_id'],
        instance_id=v['context']['instance_id'], expected_head=cp['commit'], **({} if args.inspection_workspace else original)))
    selected.verify(cp, True)
    for role in ['accepted_spec', 'plan_candidate']:
        require(isinstance(h.get(role), dict), 'missing_historical_role')
        c.verify(h[role])
    checks = result.get('required_checks')
    require(isinstance(checks, list) and bool(checks), 'required_checks_missing')
    seen = set()
    for check in checks:
        require(set(check) == {'name', 'reported_outcome', 'artifact'} and common.text(check['name'])
                and check['name'] not in seen and check['reported_outcome'] == 'passed'
                and check['artifact'] in cp['artifacts'], 'invalid_required_check')
        seen.add(check['name'])
    require(result.get('convergence') in cp['artifacts'] and result.get('closeout') in cp['artifacts'],
            'missing_delivery_member')
    evidence = []
    for a in [z['artifact'] for z in checks] + [result['convergence'], result['closeout']]:
        b = selected.working(a['path'])
        evidence.append(dict(artifact=a, excerpt=b[:2000].decode('utf-8', errors='replace'), truncated=len(b) > 2000))
    original_observation = None
    if args.observe_original:
        old = common.Consumer(original['workspace'], args)
        observed = old.physical(dict(workspace=original['workspace'], repository_id=physical['repository_id'],
                                    instance_id=physical['instance_id']))
        require(observed['expected_head'] != cp['commit'] and common.transport.run(
            ['git', 'merge-base', '--is-ancestor', cp['commit'], observed['expected_head']], str(old.root))[0] == 0,
            'original_checkout_not_descendant')
        diff = old.git('diff', '--no-ext-diff', '--no-textconv', '--binary', cp['commit'], observed['expected_head'])
        original_observation = dict(workspace=original['workspace'], branch=observed['branch'],
            expected_head=observed['expected_head'], ancestry='verified-descendant',
            verification=dict(actor=args.owner or 'consumer-inspection', rationale='Actual original checkout identity and descendant changes inspected',
                evidence=['Full intervening binary diff SHA256 ' + hashlib.sha256(diff).hexdigest()]))
    changes = selected.git('diff', '--name-status', '--no-renames', h['plan_candidate']['commit'], cp['commit']).decode().splitlines()
    packet = dict(feature=args.feature, pins=common.observation(v), checkpoint=cp,
        handoff=h['id'], original_association=original, inspection=physical, alternate=bool(args.inspection_workspace),
        accepted_spec=h['accepted_spec'], plan_candidate=h['plan_candidate'], required_checks=checks,
        convergence=result['convergence'], closeout=result['closeout'], evidence=evidence, changes=changes,
        delivery_assessment=h['assessment'], conditions=dict(spec=v['historical_approval']['review']['conditions'],
        plan=v['plan_approval']['review']['conditions']), original_checkout=original_observation)
    delta_file = getattr(args, 'instruction_change_file', None)
    delta_target = getattr(args, 'instruction_target_workspace', None)
    require(bool(delta_file) == bool(delta_target), 'instruction_packet_inputs_required')
    if delta_file:
        delta = common.read(delta_file)
        require(set(delta) == {'baseline', 'proposed', 'candidate'} and delta['candidate'] == cp,
                'instruction_candidate_mismatch')
        baseline, proposed = delta['baseline'], delta['proposed']
        target = common.Consumer(delta_target, args)
        target_physical = target.physical(dict(instance_id=physical['instance_id'], branch=baseline['target_ref'],
                                                expected_head=baseline['destination']['commit']), transient=True)
        common.verify_integration_policy(target, baseline, baseline['target_ref'], target_physical['expected_head'])
        common.verify_integration_policy(selected, proposed, baseline['target_ref'], cp['commit'])
        packet['instruction_change'] = delta
        packet['instruction_target'] = target_physical
    packet['sha256'] = common.digest(packet)
    return packet


def decision(value):
    allowed = {'actor', 'provenance', 'decision', 'outcome', 'approach', 'conditions', 'requests', 'integration_permission', 'instruction_change'}
    require(set(value) <= allowed and all(common.text(value.get(k)) for k in ['actor', 'provenance', 'outcome', 'approach']),
            'actual_human_decision_required')
    require(common.strings(value.get('conditions'), False), 'invalid_decision_conditions')
    require(value.get('decision') in ['accept', 'repair-required'], 'invalid_result_decision')
    permission = value.get('integration_permission', 'absent')
    require(permission in ['absent', 'withheld', 'authorized'], 'invalid_integration_permission')
    if value['decision'] == 'repair-required':
        require(common.strings(value.get('requests')) and permission != 'authorized', 'repair_requests_required')
    else:
        require(not value.get('requests'), 'accept_cannot_request_repair')
    if 'instruction_change' in value:
        require(value['decision'] == 'accept' and permission == 'authorized'
                and isinstance(value['instruction_change'], dict), 'explicit_instruction_acceptance_required')
    return copy.deepcopy(value) | dict(integration_permission=permission)


def inspect_terminal(v, r, packet):
    common.unowned(v)
    review = v.get('result_review')
    require(isinstance(review, dict) and review.get('handoff_id') == packet['handoff']
            and review.get('checkpoint') == packet['checkpoint'] and review.get('review') == r['review'],
            'result_decision_readback_mismatch')
    state = ('repair_requested' if r['review']['decision'] == 'repair-required' else
             'authorized_for_integration' if r['review']['integration_permission'] == 'authorized' else
             'accepted_without_integration_permission')
    require(v.get('delivery_state') == state, 'result_state_readback_mismatch')
    return review


def body(c, args):
    if args.mode == 'record':
        prior = c.operation()
        if prior.get('outcome') != 'absent':
            return common.envelope(args, status='historical', reason='inspect_existing_decision', operation=args.operation,
                                   receipt=prior, next_action='inspect_current_state')
    v = c.context()
    packet = delivery_packet(c, args, v)
    if args.mode == 'inspect':
        return common.envelope(args, v, status='inspected', reason='exact_result_packet', packet=packet,
                               candidate=packet['checkpoint'], next_action='human_result_decision', blockers=[])
    old = common.read(args.packet_file)
    # Output files may contain the complete inspection envelope or just the packet.
    old = old.get('packet', old)
    require(old.get('sha256') == args.packet_sha256 and common.digest({k:z for k,z in old.items() if k != 'sha256'}) == args.packet_sha256,
            'invalid_packet_digest')
    require(packet == old, 'stale_result_packet')
    human = decision(common.read(args.decision_file))
    require(human.get('instruction_change') == packet.get('instruction_change'), 'instruction_packet_decision_mismatch')
    require(not packet['alternate'] or human['decision'] == 'accept', 'alternate_inspection_accept_only')
    a = common.actual_assessment(args, v)
    r = common.base_request(v, packet['inspection']) | dict(decision_kind='result', assessment=a, review=human)
    if packet['alternate']:
        verification = {k: a[k] for k in ['actor', 'rationale', 'evidence']}
        inspection = dict(handoff=packet['handoff'], delivery_checkpoint=packet['checkpoint'],
                          original_association=packet['original_association'], **packet['inspection'],
                          artifacts_verified=True, context_applicable=True, verification=verification)
        if packet['original_checkout']:
            inspection['original_checkout'] = packet['original_checkout']
        r['review']['result_inspection'] = inspection
    # Reverify working bytes and complete state immediately before the one native call.
    require(delivery_packet(c, args, c.context()) == packet, 'result_changed_before_submission')
    result, fresh = c.submit(['feature', 'review', 'record'], r, v)
    recorded = inspect_terminal(result, r, packet)
    require(inspect_terminal(fresh, r, packet) == recorded, 'result_decision_readback_mismatch')
    require(delivery_packet(c, args, v) == packet, 'result_checkout_changed_after_recording')
    return common.envelope(args, fresh, status='recorded', reason='exact_result_decision_recorded',
                           operation=args.operation, decision=recorded, candidate=packet['checkpoint'],
                           known_effects='native_decision_only', next_action=fresh.get('delivery_state'))


def main(argv=None):
    p = common.parser(__doc__, ['inspect', 'record'])
    for key in ['inspection-workspace', 'packet-file', 'packet-sha256', 'decision-file', 'instruction-change-file', 'instruction-target-workspace']:
        p.add_argument('--' + key)
    p.add_argument('--observe-original', action='store_true')
    return common.execute(p.parse_args(argv), body)


if __name__ == '__main__':
    raise SystemExit(main())
