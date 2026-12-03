#!/usr/bin/env python3
"""Prepare first integration or verify its recording; never execute Git writes."""
import sys
sys.dont_write_bytecode = True
import copy
import execution_evidence as ee
import hashlib
import json
from pathlib import Path
try:
    import preparation_common as common
    from preparation_common import require, Failure
except (ImportError, OSError):
    import json, sys
    print(json.dumps(dict(status='preparation_failed', reason='incomplete_client_package', known_effects='none')))
    raise SystemExit(1) from None



class EvidenceReader:
    def __init__(self,c): self.c=c;self.root=c.root
    def blob(self,head,path): return self.c.git('show',head+':'+path)
    def working(self,path): return self.c.working(path)
    def git(self,*args): return self.c.git(*args)
    def native(self,*args): return self.c.native(*args)



def integration_check_verification(c,n,cp,checks,declaration,allow_noncheck_append=False):
    # Reuse can retain an exact accepted delivery producer without a recursive
    # report commit after human instruction approval. Complete current scope is
    # still recomputed. Any check started by this integration run takes priority.
    index=ee.verified_artifact(EvidenceReader(c),cp,declaration['invocation_index'])
    producer=n
    if index.get('run_id')!=n['id']:
        recorded=n['original_input']['references']['delivery_result'].get('execution_verification')
        require(isinstance(recorded,dict) and index.get('run_id')==recorded.get('run_id')
                and not any(e['kind']=='check-start' for e in (n.get('execution_evidence') or {}).get('events',[])), 'exact_accepted_delivery_check_producer_required')
        observed=c.native('feature','run','evidence','show','--feature',n['feature'],'--run',recorded['run_id'])
        producer=observed['evidence_observation']['run']
        require(producer['feature']==n['feature'] and producer['segment']=='deliver' and producer['status']=='completed'
                and producer['input_sha256']==recorded['input_sha256'] and producer['epoch']==recorded['epoch'], 'accepted_check_producer_changed')
    return ee.verify_checks(EvidenceReader(c),producer,cp,checks,declaration,allow_noncheck_append=True)


def verify_target_observation(n, effect):
    result=effect['integration_result'];guard=effect['guard']
    events=(n.get('execution_evidence') or {}).get('events',[])
    boundaries=[e['target'] for e in events if e['kind']=='target-boundary' and e['target']['completion_operation']==effect['completion_operation']]
    outcomes=[e['target'] for e in events if e['kind']=='target-result' and e['target']['completion_operation']==effect['completion_operation']]
    require(len(boundaries)==1 and len(outcomes)==1,'original_target_boundary_and_result_required')
    before,after=boundaries[0],outcomes[0]
    require(before['phase']=='pre-write' and after['phase']=='applied' and after['exit_code']==0
            and before['input']==after['input']==result['input']
            and before['candidate']==after['candidate']==result['candidate']
            and before['guard']==after['guard']==guard['invocation']
            and before['write_paths']==after['write_paths'] and after['result']==result['result'], 'original_target_observation_mismatch')


policy = common.verify_integration_policy

def scope(args, candidate, integration):
    require(common.text(args.execution_scope_file), 'actual_execution_scope_required')
    s = common.read(args.execution_scope_file)
    require(set(s) == {'feature', 'candidate', 'target_ref', 'inspected_target', 'actor', 'provenance', 'outcome', 'approach', 'conditions'}
            and s['feature'] == args.feature and s['candidate'] == candidate['commit']
            and s['target_ref'] == integration['target_ref'] and s['inspected_target'] == integration['inspected_target']
            and all(common.text(s[k]) for k in ['actor', 'provenance', 'outcome', 'approach'])
            and common.strings(s['conditions']), 'actual_execution_scope_required')
    return s


def policy_meaning(p):
    return dict(target_ref=p['target_ref'], strategy=p['strategy'], required_checks=sorted(p['required_checks']),
                directions=p['directions'], artifacts=sorted(p['destination']['artifacts'], key=lambda a:a['path']))


def current_roles(c, v, references, physical):
    """Keep historical proofs separate from the exact accepted delivery's role bytes."""
    review = v.get('result_review')
    require(isinstance(review, dict) and review.get('review', {}).get('decision') == 'accept'
            and review['review'].get('integration_permission') == 'authorized', 'integration_permission_required')
    accepted = review.get('checkpoint')
    delivered = (references.get('delivery_result') or {}).get('checkpoint')
    require(isinstance(accepted, dict) and accepted == delivered, 'accepted_delivery_role_basis_required')
    c.verify(accepted)
    result = {}
    for role, decision in [('accepted_spec', 'historical_approval'), ('plan_candidate', 'plan_approval')]:
        historical = references.get(role)
        approval = (v.get(decision) or {}).get('checkpoint')
        require(isinstance(historical, dict) and isinstance(approval, dict), 'missing_historical_role')
        c.verify(historical)
        c.verify(approval)
        # Derive from the immutable human-accepted commit, never from arbitrary
        # current working bytes or a refreshed native revision.
        paths = sorted({a['path'] for cp in [historical, approval] for a in cp['artifacts']})
        baseline = c.checkpoint(paths, accepted['commit'])
        current = dict(commit=physical['expected_head'], artifacts=baseline['artifacts'])
        c.verify(current, True)
        result[role] = current
    return result


def integration_input(c, args, v):
    common.unowned(v)
    require(v.get('delivery_state') == 'authorized_for_integration' and not v.get('integration_state') in ['integrated', 'review_required'],
            'accepted_result_permission_required')
    history = v.get('cancellation_readiness', {}).get('integration_history', {})
    attempts = history.get('attempts')
    require(history.get('state') == 'recorded' and isinstance(attempts, list) and not attempts, 'first_integration_only')
    review = v.get('result_review')
    require(isinstance(review, dict) and review.get('review', {}).get('decision') == 'accept'
            and review['review'].get('integration_permission') == 'authorized', 'integration_permission_required')
    candidate = review['checkpoint']
    physical = c.physical(dict(v['context'], expected_head=candidate['commit']))
    c.verify(candidate, True)
    current_roles(c, v, v['handoff'], physical)
    completion_readiness(c, args, v)
    require(common.text(args.policy_file), 'complete_policy_input_required')
    data = common.read(args.policy_file)
    require(set(data) == {'integration', 'check_invocations', 'proposed_policy'}, 'complete_policy_input_required')
    i = data['integration']
    require(isinstance(i, dict) and set(i) == {'target_instance_id', 'target_ref', 'target_workspace', 'inspected_target', 'policy'},
            'integration_input_required')
    require(i['target_ref'] != physical['branch'], 'distinct_candidate_target_refs_required')
    target = common.Consumer(i['target_workspace'], args)
    target.physical(dict(instance_id=physical['instance_id'], branch=i['target_ref'], expected_head=i['inspected_target']), transient=True)
    require(i['target_instance_id'] == physical['instance_id'] and target.root != c.root, 'target_identity_mismatch')
    policy(target, i['policy'], i['target_ref'], i['inspected_target'])
    proposed = policy(c, data['proposed_policy'], i['target_ref'], candidate['commit'])
    invocations = data['check_invocations']
    require(isinstance(invocations, list) and len(invocations) == len(proposed['required_checks'])
            and all(isinstance(z, dict) and set(z) == {'name', 'invocation'} and common.strings(z['invocation']) for z in invocations)
            and sorted(z['name'] for z in invocations) == sorted(proposed['required_checks']), 'check_invocations_required')
    # Compare content/source/directions/check/strategy meaning, excluding checkpoint commit and assessment.
    if policy_meaning(proposed) != policy_meaning(i['policy']):
        delta = review['review'].get('instruction_change')
        require(delta == dict(baseline=i['policy'], proposed=proposed, candidate=candidate), 'instruction_review_required')
    actual_scope = scope(args, candidate, i)
    args.execution_scope_observation = dict(state='reported', observation_basis='agent_reported',
                                             sha256=common.digest(actual_scope), scope=actual_scope)
    return physical, candidate, i, data, actual_scope


def completion_readiness(c, args, v):
    issue = c.native('issue', 'show', '--id', args.feature)
    require(issue.get('contract_version') == 6 and isinstance(issue.get('issue'), dict), 'issue_query6_required')
    detail = issue['issue']
    require(detail.get('id') == args.feature and detail.get('state') not in ['done', 'cancelled']
            and isinstance(detail.get('source'), dict) and v['context'].get('source_binding', 0) > 0,
            'current_feature_binding_required')
    children = detail.get('children', [])
    require(isinstance(children, list) and all(isinstance(x, dict) and x.get('state') in ['done', 'cancelled'] for x in children),
            'unfinished_direct_children')
    c.verify(v['context']['enrollment'])


def owned(c, args, v, executing=True):
    n = v.get('current_run')
    require(isinstance(n, dict) and n.get('segment') == 'integrate' and n.get('purpose') == 'integration'
            and n.get('status') == 'active' and n.get('feature') == args.feature
            and type(n.get('epoch')) is int and n['epoch'] > 0
            and (not executing or (n.get('owner') == args.owner and n.get('session') == args.session)),
            'active_integration_owner_required')
    require(not v.get('current_claim'), 'ownership_conflict')
    completion_readiness(c, args, v)
    a = common.actual_assessment(args, v)
    original = n['original_input']
    for field, native in [('applicable_approval', 'spec_approval_id'), ('plan_approval_id', 'plan_approval_id'), ('result_review_id', 'result_review_id')]:
        require(v['context'].get(field) == original.get(native), 'current_approval_changed')
    for role in ['accepted_spec', 'plan_candidate']:
        c.verify(original['references'][role])
    physical = c.physical({k:n[k] for k in ['workspace', 'branch', 'repository_id', 'instance_id', 'worktree_key']})
    require(original.get('integration', {}).get('target_ref') != physical['branch'], 'distinct_candidate_target_refs_required')
    roles = current_roles(c, v, original['references'], physical)
    a['evidence'] += ['Consumer current role baseline derived from exact accepted delivery '
                      + v['result_review']['checkpoint']['commit'] + '; current roles SHA256 ' + common.digest(roles)
                      + '; historical approval/input references remain unchanged.']
    return n, original, physical, a


def check_evidence(c, candidate, checks, required, analysis, convergence):
    c.verify(candidate, True)
    require(isinstance(checks, list) and checks and sorted(z.get('name', '') for z in checks) == sorted(required),
            'required_check_set_mismatch')
    for z in checks:
        require(set(z) == {'name', 'reported_outcome', 'artifact'} and z['reported_outcome'] == 'passed'
                and z['artifact'] in candidate['artifacts'], 'required_check_not_passed')
    require(analysis in candidate['artifacts'] and convergence in candidate['artifacts'], 'missing_candidate_member')


def instruction_applicability(c, v, integration, candidate):
    delta = (v.get('result_review') or {}).get('review', {}).get('instruction_change')
    if delta:
        require(delta.get('baseline') == integration['policy'] and delta.get('candidate') == candidate,
                'instruction_review_required')
        policy(c, delta['proposed'], integration['target_ref'], candidate['commit'])
        return delta['proposed']
    else:
        try:
            c.verify(integration['policy']['destination'], True)
        except Failure:
            raise Failure('instruction_review_required') from None
        return integration['policy']


def effect(c, args, v, executing=True):
    n, original, physical, a = owned(c, args, v, executing)
    e = common.read(args.effect_file)
    require(set(e) == {'run_id', 'epoch', 'owner', 'session', 'input_handoff', 'completion_operation',
                       'planned_before_effect', 'integration_result', 'guard', 'assessment', 'execution_verification'}, 'complete_effect_evidence_required')
    require(e['run_id'] == n['id'] and type(e['epoch']) is int and e['epoch'] == n['epoch'] and e['owner'] == n['owner']
            and e['session'] == n['session'] and e['input_handoff'] == n['input_handoff']
            and e['completion_operation'] == args.operation and e['planned_before_effect'] is True, 'effect_run_binding_mismatch')
    result = e['integration_result']
    require(isinstance(result, dict) and set(result) == {'input', 'candidate', 'result', 'policy', 'required_checks', 'analysis', 'convergence', 'strategy_assessment'}
            and result['input'] == original.get('integration'), 'integration_result_input_mismatch')
    i, cp = result['input'], result['candidate']
    require(cp['commit'] == physical['expected_head'] and common.text(result['strategy_assessment']), 'candidate_mismatch')
    effective = instruction_applicability(c, v, i, cp)
    require(policy_meaning(result['policy']) == policy_meaning(effective), 'result_policy_not_approved')
    if (v.get('result_review') or {}).get('review', {}).get('instruction_change'):
        require(result['policy']['destination']['commit'] == effective['destination']['commit'], 'instruction_review_required')
    else:
        require(result['policy']['destination']['commit'] in [i['policy']['destination']['commit'], cp['commit'], result['result']['commit']],
                'result_policy_checkpoint_mismatch')
    check_evidence(c, cp, result['required_checks'], effective['required_checks'], result['analysis'], result['convergence'])
    integration_check_verification(c,n,cp,result['required_checks'],e['execution_verification'],allow_noncheck_append=True)
    verify_target_observation(n, e)
    verification = e['assessment']
    common.assessment(verification)
    require(all(verification.get(k) is True for k in ['checks_complete', 'closeout_clear', 'resources_assessed']), 'incomplete_effect_assessment')
    guard = e['guard']
    require(isinstance(guard, dict) and set(guard) == {'actor', 'run_id', 'expected_target', 'result', 'invocation', 'reported_outcome', 'evidence'}
            and guard['actor'] == n['owner'] and guard['run_id'] == n['id']
            and guard['expected_target'] == i['inspected_target'] and guard['result'] == result['result']['commit']
            and guard['reported_outcome'] == 'passed' and common.strings(guard['invocation'])
            and common.strings(guard['evidence']), 'guard_attribution_required')
    target = common.Consumer(i['target_workspace'], args)
    target.physical(dict(instance_id=i['target_instance_id'], branch=i['target_ref'], expected_head=result['result']['commit']), transient=True)
    target.verify(result['result'], True)
    require(common.transport.run(['git', 'merge-base', '--is-ancestor', i['inspected_target'], result['result']['commit']], str(c.root))[0] == 0,
            'prior_target_not_ancestor')
    require(c.git('rev-parse', cp['commit'] + '^{tree}') == target.git('rev-parse', result['result']['commit'] + '^{tree}'), 'candidate_result_tree_mismatch')
    policy(c, result['policy'], i['target_ref'], result['policy']['destination']['commit'])
    # Native will separately validate exact instruction approval. Do not substitute target tip for actual effect.
    post = copy.deepcopy(result['policy']); post['destination']['commit'] = result['result']['commit']
    policy(target, post, i['target_ref'], result['result']['commit'])
    a.update({k: True for k in ['checks_complete', 'closeout_clear', 'resources_assessed']})
    a['evidence'] += verification['evidence'] + guard['evidence'] + ['Consumer guard/effect observation SHA256 ' + common.digest(e)]
    return n, original, physical, a, e


def terminal(v, request, n):
    common.unowned(v)
    h = v.get('handoff')
    require(v.get('issue_state') == 'done' and isinstance(h, dict) and h.get('run_id') == n['id']
            and h.get('epoch') == n['epoch'] and h.get('outcome') == 'integrated'
            and h.get('integration_result') == request['integration_result']
            and h.get('accepted_spec') == request['checkpoint'] and h.get('plan_candidate') == request['plan_candidate']
            and v['context'].get('latest_handoff') == h.get('id'), 'integration_terminal_mismatch')
    return h


def body(c, args):
    # Inspection failure cannot establish that an outside executor had no Git effect.
    c.external_effect_possible = args.mode in ['complete', 'reconcile']
    if args.mode in ['admit', 'complete', 'reconcile']:
        prior = c.operation()
        if prior.get('outcome') != 'absent':
            fresh = c.native('feature', 'show', '--feature', args.feature)
            if args.mode in ['complete', 'reconcile'] and prior.get('handoff', {}).get('outcome') == 'integrated':
                h = prior['handoff']
                require(fresh.get('handoff') == h and fresh.get('issue_state') == 'done', 'recording_current_state_mismatch')
                common.unowned(fresh)
                result = h['integration_result'];i = result['input']
                target = common.Consumer(i['target_workspace'], args)
                target.physical(dict(branch=i['target_ref'], instance_id=i['target_instance_id'], expected_head=result['result']['commit']), transient=True)
                target.verify(result['result'], True)
                return common.envelope(args, fresh, status='recorded', reason='original_completion_verified', operation=args.operation,
                    candidate=result['candidate'], receipt=prior, known_effects='integration_and_native_completion', next_action='done')
            return common.envelope(args, status='historical', reason='inspect_existing_operation', receipt=prior,
                                   operation=args.operation, next_action='inspect_current_state')
    v = c.context()
    if args.mode in ['inspect', 'admit']:
        physical, candidate, i, data, authority = integration_input(c, args, v)
        a = common.actual_assessment(args, v)
        a['evidence'] += ['Consumer current role baseline derived from exact accepted delivery ' + candidate['commit']
                          + '; historical approval/input references remain unchanged.']
        a['evidence'] += ['Consumer-reported execution scope SHA256 ' + common.digest(authority)
                          + '; actual provenance and conditions: ' + json.dumps(authority, sort_keys=True)]
        r = common.base_request(v, physical) | dict(workspace=physical['workspace'], branch=physical['branch'],
            owner=args.owner, session=args.session, approval_id=v['context']['applicable_approval'],
            plan_approval_id=v['context']['plan_approval_id'], result_review_id=v['context']['result_review_id'], assessment=a, integration=i)
        require(common.text(args.session), 'selected_session_required')
        # Offer validates inputs but reserves nothing. Distinct native command-specific payload.
        offer = copy.deepcopy(r)
        import tempfile, os
        with tempfile.TemporaryDirectory(prefix='diagram-integration-offer-') as d:
            path = Path(d) / 'offer.json'
            with path.open('x') as f:
                os.chmod(path, 0o600);json.dump(offer, f, allow_nan=False)
            observed = c.native('feature', 'integration', 'show', '--feature', args.feature, '--request-file', str(path))
        require(observed.get('integration_offer') is True, 'integration_offer_refused')
        view = common.digest(dict(pins=common.observation(v), candidate=candidate, physical=physical, policy=data, scope=authority))
        if args.mode == 'inspect':
            return common.envelope(args, v, status='inspected', reason='first_integration_offer', candidate=candidate,
                integration=i, effective_policy=data['proposed_policy'], current_roles=current_roles(c, v, v['handoff'], physical), comparison_sha256=view, next_action='admit_first_integration', blockers=[])
        # Fresh physical and native observations must reproduce the inspected exact selection.
        latest = c.context()
        ph2, cp2, i2, data2, scope2 = integration_input(c, args, latest)
        require(view == common.digest(dict(pins=common.observation(latest), candidate=cp2, physical=ph2, policy=data2, scope=scope2)), 'integration_selection_changed')
        r.update(segment='integrate', purpose='integration')
        if args.discovery_selected:
            r.update(discovery_selected=True, transition='accepted-result-integration')
        returned, fresh = c.submit(['feature', 'run', 'acquire'], r, v)
        n = common.admission(returned, args.feature, r)
        require(common.admission(fresh, args.feature, r) == n, 'admission_readback_mismatch')
        c.physical(physical)
        c.verify(candidate, True)
        common.Consumer(i['target_workspace'], args).physical(dict(instance_id=i['target_instance_id'],
            branch=i['target_ref'], expected_head=i['inspected_target']), transient=True)
        return common.envelope(args, fresh, status='admitted', reason='verified_current_native_authority', operation=args.operation,
            run_id=n['id'], epoch=n['epoch'], candidate=candidate, integration=i,
            effective_policy=data['proposed_policy'], current_roles=current_roles(c, v, v['handoff'], physical),
            known_effects='one_native_acquisition', next_action='external_reconcile_validate_and_guarded_update')
    if args.mode == 'pre-effect':
        n, original, physical, a = owned(c, args, v)
        i = original['integration']
        target = common.Consumer(i['target_workspace'], args)
        target.physical(dict(instance_id=i['target_instance_id'], branch=i['target_ref'], expected_head=i['inspected_target']), transient=True)
        policy(target, i['policy'], i['target_ref'], i['inspected_target'])
        proof = common.read(args.effect_file)
        require(set(proof) == {'run_id', 'epoch', 'candidate', 'required_checks', 'analysis', 'convergence', 'assessment', 'guard_invocation', 'execution_verification', 'completion_operation', 'write_paths', 'evidence'}
                and proof['run_id'] == n['id'] and proof['epoch'] == n['epoch']
                and proof['candidate']['commit'] == physical['expected_head'] and common.strings(proof['guard_invocation']), 'pre_effect_verification_required')
        effective = instruction_applicability(c, v, i, proof['candidate'])
        check_evidence(c, proof['candidate'], proof['required_checks'], effective['required_checks'], proof['analysis'], proof['convergence'])
        integration_check_verification(c,n,proof['candidate'],proof['required_checks'],proof['execution_verification'])
        require(common.text(proof['completion_operation']) and common.strings(proof['write_paths']) and proof['evidence'], 'planned_effect_observation_required')
        required_paths={i['target_ref'],target.git('rev-parse','--path-format=absolute','--git-path','index').decode().strip(),str(target.root)+'/**'}
        normalized_paths={str(Path(p[:-3]).resolve())+'/**' if p.endswith('/**') else str(Path(p).resolve()) if Path(p).is_absolute() else p for p in proof['write_paths']}
        require(required_paths<=normalized_paths,'complete_target_write_path_coverage_required')
        for ref in proof['evidence']:
            require(ref in proof['candidate']['artifacts'],'target_evidence_not_candidate_member')
            c.verify(dict(commit=proof['candidate']['commit'],artifacts=[ref]),True)
        common.assessment(proof['assessment'])
        require(all(proof['assessment'].get(k) is True for k in ['checks_complete','closeout_clear','resources_assessed']), 'pre_effect_verification_required')
        return common.envelope(args, v, status='inspected', reason='owned_pre_effect_observations_verified', candidate=proof['candidate'],
            integration=i, effective_policy=effective, current_roles=current_roles(c, v, original['references'], physical),
            next_action='external_executor_revalidate_permissions_instructions_and_execute_actual_guard')
    if args.mode == 'reconcile':
        # No mutation or writer impersonation. Without exact original authority,
        # target equality and an unbound statement cannot establish effect attribution.
        e = common.read(args.effect_file)
        require(isinstance(v.get('current_run'), dict) and v['current_run'].get('id') == e.get('run_id'),
                'original_effect_authority_unavailable_manual_reconciliation')
        n, original, physical, a, verified = effect(c, args, v, executing=False)
        result = verified['integration_result']
        # A different already-recorded integration cannot be treated as absent just because this OP is absent.
        require(not v.get('handoff', {}).get('integration_result'), 'other_integration_record_requires_inspection')
        return common.envelope(args, v, status='merged_completion_unrecorded', reason='merged_completion_not_recorded',
            candidate=result['candidate'], operation=args.operation, known_effects='observed_git_result_native_operation_absent',
            next_action='explicit_normal_complete_with_all_current_guards', blockers=[])
    n, original, physical, a, e = effect(c, args, v)
    roles = current_roles(c, v, original['references'], physical)
    r = common.base_request(v, physical) | dict(run_id=n['id'], epoch=n['epoch'], owner=n['owner'],
        pinned_handoff=n['input_handoff'], checkpoint=roles['accepted_spec'],
        plan_candidate=roles['plan_candidate'], approval_id=original['spec_approval_id'],
        plan_approval_id=original['plan_approval_id'], result_review_id=original['result_review_id'],
        classification='routine', outcome='integrated', questions=[], assessment=a, integration_result=e['integration_result'])
    require(effect(c, args, c.context())[-1] == e, 'effect_changed_before_recording')
    result, fresh = c.submit(['feature', 'handoff', 'apply'], r, v)
    require(terminal(result, r, n) == terminal(fresh, r, n), 'integration_terminal_mismatch')
    require(common.read(args.effect_file) == e, 'effect_changed_after_recording')
    c.physical(physical)
    c.verify(e['integration_result']['candidate'], True)
    i = e['integration_result']['input']
    target = common.Consumer(i['target_workspace'], args)
    target.physical(dict(instance_id=i['target_instance_id'], branch=i['target_ref'],
                         expected_head=e['integration_result']['result']['commit']), transient=True)
    target.verify(e['integration_result']['result'], True)
    return common.envelope(args, fresh, status='recorded', reason='integration_done_and_released_verified', operation=args.operation,
        handoff=fresh['handoff']['id'], candidate=e['integration_result']['candidate'], known_effects='native_completion_verified', next_action='done')


def main(argv=None):
    p = common.parser(__doc__, ['inspect', 'admit', 'pre-effect', 'complete', 'reconcile'])
    for key in ['policy-file', 'execution-scope-file', 'effect-file']:
        p.add_argument('--' + key)
    p.add_argument('--discovery-selected', action='store_true')
    return common.execute(p.parse_args(argv), body)


if __name__ == '__main__':
    raise SystemExit(main())
