#!/usr/bin/env python3
"""Prepare exactly one ordinary delivery admission; native validation owns authority."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import re
import sys
import tempfile

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
try:
    import checkpoint_roles as roles
    import checkout_comparison
    import preparation_common
except ImportError:
    print(json.dumps(dict(phase='preparation', status='preparation_failed',
                          reason='incomplete_client_package', effects='no native calls')))
    raise SystemExit(1) from None

_spec = importlib.util.spec_from_file_location('delivery_transport', Path(__file__).with_name('prepare-plan-review.py'))
_transport = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_transport)
run = _transport.run
Failure = _transport.Failure
require = _transport.require


def strict_json(raw):
    def unique(pairs):
        value = {}
        for key, item in pairs:
            require(key not in value, 'duplicate_json_field')
            value[key] = item
        return value
    return json.loads(raw, object_pairs_hook=unique, parse_constant=lambda _: require(False, 'invalid_json_constant'))


def native(args, command):
    code, out, _ = run([args.diagram, *command, '--file', args.store, '--json'], args.workspace)
    try:
        value = strict_json(out)
    except (ValueError, UnicodeError):
        raise Failure('invalid_native_response') from None
    require(isinstance(value, dict), 'invalid_native_envelope')
    if 'error' in value:
        require(not value.get('current_run'), 'contradictory_native_response')
        error = value['error']
        reason = error.get('code') if isinstance(error, dict) else None
        require(isinstance(reason, str) and re.fullmatch('[a-zA-Z0-9_:-]{1,120}', reason), 'invalid_native_error')
        raise Failure(reason, 'uncertain' if reason == 'outcome_ambiguous' else 'native_refused')
    require(code == 0, 'native_process_failed')
    return value


def git(args, *command):
    code, out, _ = run(['git', *command], args.workspace)
    require(code == 0, 'git_verification_failed')
    return out


def blob(args, commit, name):
    return _transport.read_blob(args, commit, name)


def working(args, name):
    path = Path(args.workspace) / name
    root = Path(args.workspace).resolve()
    require(path.resolve().is_relative_to(root) and path.is_file(), 'artifact_path_escape_or_missing')
    require(all(not p.is_symlink() for p in [path, *path.parents] if p != root.parent), 'artifact_symlink')
    return path.read_bytes()


def text(value):
    return isinstance(value, str) and bool(value.strip())


def strings(value):
    return isinstance(value, list) and bool(value) and all(text(x) for x in value)


def integer(value):
    return type(value) is int and value >= 0


def semantics(args):
    require(text(args.owner) and text(args.session) and text(args.rationale)
            and strings(args.evidence) and strings(args.condition), 'missing_assessment')
    require(args.approval_applicability == 'unchanged', 'affected_approval_review_required')
    # These declarations remain consumer reports. Reject explicit negative/unknown
    # answers, without pretending a keyword classifier can authenticate judgment.
    for value in [args.rationale, *args.evidence, *args.condition]:
        require(value.strip().lower() not in ['unknown', 'denied', 'false', 'not inspected', 'unresolved denial'], 'unresolved_consumer_assessment')


def physical(args, c):
    root = Path(git(args, 'rev-parse', '--show-toplevel').decode().strip()).resolve()
    require(str(root) == args.workspace == c.get('workspace'), 'workspace_mismatch')
    common = Path(git(args, 'rev-parse', '--git-common-dir').decode().strip())
    if not common.is_absolute():
        common = root / common
    digest = hashlib.sha256(os.fsencode(str(common.resolve()))).hexdigest()
    instance = 'instance/' + digest
    require(instance == c.get('instance_id'), 'instance_mismatch')
    worktree = 'worktree/' + hashlib.sha256(os.fsencode(str(root))).hexdigest()[:32]
    require(worktree == c.get('worktree_key') == args.worktree, 'worktree_mismatch')
    declaration = strict_json(working(args, '.diagram/project.json'))
    require(isinstance(declaration, dict), 'invalid_project_declaration')
    require(declaration.get('format_version') == 1 and declaration.get('project_key') == args.project, 'project_declaration_mismatch')
    repository = declaration.get('repository_id', 'repository/' + digest)
    require(repository == c.get('repository_id') == args.repository, 'repository_mismatch')
    pointer = strict_json(working(args, '.specify/feature.json'))
    require(isinstance(pointer, dict), 'invalid_feature_pointer')
    directory = pointer.get('feature_directory')
    require(text(directory) and not Path(directory).is_absolute()
            and str(Path(directory)) == directory and '..' not in Path(directory).parts
            and (root / directory).resolve().is_relative_to(root), 'feature_pointer_mismatch')
    require(os.environ.get('SPECIFY_FEATURE_DIRECTORY', directory) == directory, 'feature_environment_mismatch')
    require(git(args, 'symbolic-ref', 'HEAD').decode().strip() == c.get('branch'), 'branch_mismatch')
    require(not git(args, 'status', '--porcelain'), 'unclean_workspace')
    return git(args, 'rev-parse', 'HEAD').decode().strip(), instance, directory


def checkpoint_shape(checkpoint):
    require(isinstance(checkpoint, dict) and set(checkpoint) == {'commit', 'artifacts'}
            and isinstance(checkpoint['commit'], str)
            and re.fullmatch('(?:[0-9a-f]{40}|[0-9a-f]{64})', checkpoint['commit']), 'invalid_checkpoint')
    try:
        roles.members(checkpoint['artifacts'])
    except roles.RoleError as e:
        raise Failure(str(e)) from None


def verify_pair(args, historical, current, approval_id):
    pair = approval_id + '@' + historical['commit'] + '..' + current['commit']
    inspection = dict(pair=pair if pair in args.inspected_role_pair else None,
                      applicability=args.approval_applicability, evidence=args.role_evidence,
                      conditions=args.role_condition)
    return roles.verify_roles(historical, current, None,
                              lambda c, p: blob(args, c, p), lambda p: working(args, p),
                              inspection, approval_id)


def prepare(args):
    require(all(Path(p).is_absolute() for p in [args.diagram, args.config, args.store, args.workspace]), 'absolute_paths_required')
    require(os.environ.get('DIAGRAM_CONFIG') == args.config, 'selected_configuration_mismatch')
    if args.mode != 'inspect':
        require(text(args.operation) and integer(args.revision) and integer(args.queue_revision), 'invalid_revision')
        prior = native(args, ['feature', 'operation', 'show', '--feature', args.feature, '--operation', args.operation])
        require(type(prior.get('contract_version')) is int and prior['contract_version'] == 9
                and prior.get('operation_id') == args.operation, 'invalid_operation_response')
        if prior.get('outcome') != 'absent':
            require(bool(prior.get('outcome') or prior.get('current_run') or prior.get('context')), 'invalid_operation_response')
            return None
        require(not any(prior.get(k) for k in ['current_run', 'current_claim', 'context']), 'contradictory_operation_response')
    version = native(args, ['database', 'version'])
    require(type(version.get('contract_version')) is int and version['contract_version'] == 2
            and type(version.get('database_version')) is int and version['database_version'] == 33
            and version.get('supported') is True, 'unsupported_database')
    project = native(args, ['project', 'show', '--key', args.project])
    require(type(project.get('contract_version')) is int and project['contract_version'] == 4 and project.get('result') == 'found'
            and isinstance(project.get('project'), dict), 'invalid_project_response')
    project = project['project']
    require(project.get('key') == args.project and project.get('status') == 'active', 'project_not_active')
    v = native(args, ['feature', 'show', '--feature', args.feature])
    require(type(v.get('contract_version')) is int and v['contract_version'] == 9
            and v.get('feature') == args.feature
            and all(type(v.get(k)) is int and v[k] == n for k, n in [('quality_contract', 1), ('workflow_transition_contract', 1), ('review_preparation_contract', 2)]), 'unsupported_feature_response')
    c = v.get('context')
    require(isinstance(c, dict) and 'context' not in c and c.get('feature') == args.feature, 'invalid_context')
    args.native_view = v
    if args.mode == 'inspect':
        defaults = dict(revision=c['revision'], queue_revision=v['queue_revision'],
            dependencies=json.dumps(v['dependencies']), handoff=c['latest_handoff'],
            input=json.dumps(v['handoff']['accepted_spec']), spec_approval=c['applicable_approval'],
            plan_approval=c['plan_approval_id'], repository=c['repository_id'], worktree=c['worktree_key'])
        for key, value in defaults.items():
            if getattr(args, key) is None:
                setattr(args, key, value)
    require(not any(v.get(k) for k in ['current_run', 'current_claim', 'result_review'])
            and not any(c.get(k) for k in ['current_run', 'current_claim', 'result_review_id', 'revision_intent'])
            and v.get('delivery_state') == 'ready_for_delivery' and v.get('plan_state') == 'approved'
            and v.get('project_status') == 'active' and v.get('workspace_linked') is True
            and v.get('queue_active') is True, 'unsupported_ordinary_delivery_route')
    require(integer(c.get('revision')) and c['revision'] == args.revision
            and c.get('latest_handoff') == args.handoff, 'stale_selection')
    queue = native(args, ['feature', 'queue', 'show', '--project', args.project])
    require(type(queue.get('contract_version')) is int and queue['contract_version'] == 9 and isinstance(queue.get('queue'), dict), 'invalid_queue_response')
    q = queue['queue']
    require(q.get('project') == args.project and integer(q.get('revision')) and integer(v.get('queue_revision'))
            and q['revision'] == v['queue_revision'] == args.queue_revision, 'stale_queue_selection')
    dependencies = strict_json(args.dependencies)
    require(isinstance(dependencies, list) and isinstance(v.get('dependencies'), list)
            and dependencies == v['dependencies'], 'stale_dependencies')
    seen_dependencies = set()
    for pin in dependencies:
        require(isinstance(pin, dict) and set(pin) == {'feature', 'revision', 'checkpoint', 'assessment_sha256'}
                and text(pin['feature']) and pin['feature'] not in seen_dependencies
                and integer(pin['revision']) and isinstance(pin['assessment_sha256'], str)
                and re.fullmatch('[0-9a-f]{64}', pin['assessment_sha256']), 'invalid_dependency_pin')
        seen_dependencies.add(pin['feature'])
        cp = pin['checkpoint']
        require(isinstance(cp, dict) and set(cp) == {'commit', 'artifacts'}
                and isinstance(cp['commit'], str) and re.fullmatch('(?:[0-9a-f]{40}|[0-9a-f]{64})', cp['commit']), 'invalid_dependency_checkpoint')
        try:
            roles.members(cp['artifacts'])
        except roles.RoleError as e:
            raise Failure(str(e)) from None
    entries = q.get('entries')
    require(isinstance(entries, list), 'invalid_queue_entries')
    selected = [e for e in entries if isinstance(e, dict) and e.get('feature') == args.feature]
    require(len(selected) == 1 and selected[0].get('dependencies') == dependencies, 'queue_binding_mismatch')
    discovery = native(args, ['feature', 'eligible'])
    require(type(discovery.get('contract_version')) is int and discovery['contract_version'] == 1
            and discovery.get('complete') is True and discovery.get('scope') == 'all_registered_projects'
            and isinstance(discovery.get('items'), list), 'invalid_discovery_response')
    matches = [i for i in discovery['items'] if isinstance(i, dict) and i.get('feature') == args.feature]
    args.inspection_blockers = []
    if args.mode == 'inspect' and not matches:
        args.inspection_blockers = ['ordinary_delivery_not_currently_selected']
        selected = dict(project=args.project, segment='deliver', purpose='delivery', transition='approved-plan-delivery',
                        setup_required=False, context=v)
    else:
        require(len(matches) == 1, 'ordinary_delivery_not_currently_selected')
        selected = matches[0]
    require(selected.get('project') == args.project and selected.get('segment') == 'deliver'
            and selected.get('purpose') == 'delivery' and selected.get('transition') == 'approved-plan-delivery'
            and selected.get('setup_required') is False and not selected.get('recovery_mode'), 'unsupported_ordinary_delivery_route')
    selected_view = selected.get('context')
    require(isinstance(selected_view, dict) and selected_view.get('context') == c
            and selected_view.get('queue_revision') == v['queue_revision']
            and selected_view.get('dependencies') == v['dependencies']
            and selected_view.get('historical_approval') == v.get('historical_approval')
            and selected_view.get('plan_approval') == v.get('plan_approval')
            and selected_view.get('handoff') == v.get('handoff')
            and selected_view.get('revision') == v.get('revision'), 'selection_changed_during_preparation')
    h = v.get('handoff')
    require(isinstance(h, dict) and h.get('id') == args.handoff, 'invalid_handoff')
    accepted, plan = h.get('accepted_spec'), h.get('plan_candidate')
    checkpoint_shape(accepted)
    checkpoint_shape(plan)
    require(accepted == strict_json(args.input), 'execution_input_mismatch')
    approvals = []
    for key, kind, pin, context_key in [('historical_approval', 'spec', args.spec_approval, 'applicable_approval'),
                                         ('plan_approval', 'plan', args.plan_approval, 'plan_approval_id')]:
        a = v.get(key)
        require(isinstance(a, dict) and text(pin) and a.get('id') == pin == c.get(context_key)
                and a.get('decision_kind') == kind and isinstance(a.get('review'), dict)
                and a['review'].get('decision') == 'approve'
                and (a.get('feature', args.feature) == args.feature), 'approval_binding_mismatch')
        checkpoint_shape(a.get('checkpoint'))
        approvals.append(a)
    require(approvals[1].get('checkpoint') == plan, 'approved_plan_mismatch')
    args.native_origin = None
    revision = v.get('revision')
    if revision is not None:
        require(isinstance(revision, dict) and revision.get('state') == 'pending'
                and type(v.get('revision_contract')) is int and v['revision_contract'] == 2, 'unsupported_ordinary_delivery_origin')
        origin = revision.get('intent')
        require(isinstance(origin, dict) and set(origin) == {'contract_version', 'source_kind', 'source_id', 'target_handoff', 'target_checkpoint', 'segment', 'purpose', 'management'}
                and type(origin['contract_version']) is int and origin['contract_version'] == 2
                and origin['source_kind'] == 'plan-approved' and origin['source_id'] == approvals[1]['id']
                and origin['target_handoff'] == args.handoff and origin['target_checkpoint'] == plan
                and origin['segment'] == 'deliver' and origin['purpose'] == 'delivery'
                and origin['management'] == 'pending', 'unsupported_ordinary_delivery_origin')
        # Native ordinary acquire derives this provenance; it is not a manual feedback/recovery route.
        args.native_origin = origin

    args.native_references = dict(accepted_spec=accepted, plan_candidate=plan)
    args.authorization_candidate = plan.get('commit')
    head, instance, directory = physical(args, c)
    require(project.get('instance_id') == instance, 'project_instance_mismatch')
    require(any(a.get('path') == directory + '/spec.md' for a in accepted.get('artifacts', []))
            and any(a.get('path') == directory + '/plan.md' for a in plan.get('artifacts', [])), 'feature_directory_mismatch')
    args.comparison = checkout_comparison.compare(v, head, directory,
        lambda *cmd: git(args, *cmd), lambda c,p: blob(args,c,p), lambda p: working(args,p),
        lambda a,b: run(['git','merge-base','--is-ancestor',a,b],args.workspace)[0] == 0)
    if args.mode == 'inspect':
        return dict(inspected=True, comparison=args.comparison)
    require(all(z['ancestor'] for z in args.comparison['comparisons']), 'workspace_not_descendant')
    if args.comparison['report_only']:
        require(args.approval_applicability in [None, 'unchanged'], 'affected_approval_review_required')
        args.approval_applicability = 'unchanged'
    semantics(args)
    if args.comparison_sha256:
        require(args.comparison_sha256 == args.comparison['sha256'], 'comparison_changed')
    evidence = []
    if args.comparison['report_only']:
        evidence.append('Consumer narrow PASS-report-only rule matched; comparison SHA256 ' + args.comparison['sha256'])
    try:
        evidence += verify_pair(args, approvals[0]['checkpoint'], accepted, approvals[0]['id'])
        evidence += verify_pair(args, approvals[1]['checkpoint'], plan, approvals[1]['id'])
    except roles.RoleError as e:
        raise Failure(str(e)) from None
    for cp in [accepted, plan]:
        if head != cp['commit']:
            require(args.comparison['report_only'] or args.comparison_sha256 == args.comparison['sha256'] or (args.inspected_head == head and strings(args.advancement_evidence)), 'advancement_inspection_required')
            require(run(['git', 'merge-base', '--is-ancestor', cp['commit'], head], args.workspace)[0] == 0, 'workspace_not_descendant')
            diff = git(args, 'diff', '--no-ext-diff', '--no-textconv', '--binary', cp['commit'], head)
            evidence.append('Consumer inspected advancement ' + cp['commit'] + '..' + head + '; diff SHA256 ' + hashlib.sha256(diff).hexdigest())
    if args.inspected_head:
        require(args.inspected_head == head and strings(args.advancement_evidence), 'advancement_inspection_mismatch')
    return dict(contract_version=9, expected_revision=c['revision'], expected_queue_revision=v['queue_revision'],
                dependencies=v['dependencies'], discovery_selected=True, transition='approved-plan-delivery',
                owner=args.owner, session=args.session, segment='deliver', purpose='delivery',
                pinned_handoff=c['latest_handoff'], checkpoint=accepted,
                approval_id=approvals[0]['id'], plan_approval_id=approvals[1]['id'],
                workspace=c['workspace'], branch=c['branch'], expected_head=head, workspace_clean=True,
                repository_id=c['repository_id'], instance_id=instance, worktree_key=c['worktree_key'],
                assessment=dict(actor=args.owner, approval_id=approvals[0]['id'], plan_approval_id=approvals[1]['id'],
                                rationale=args.rationale, evidence=[*args.evidence, *evidence, *args.advancement_evidence],
                                conditions=[*args.condition, *args.role_condition]))


def verify_run(args, value, request):
    require(type(value.get('contract_version')) is int and value['contract_version'] == 9 and value.get('feature') == args.feature, 'invalid_admission_response')
    current = value.get('current_run')
    require(isinstance(current, dict) and text(current.get('id')) and integer(current.get('epoch'))
            and current['epoch'] > 0 and current.get('status') == 'active'
            and current.get('feature') == args.feature
            and current.get('approval_id') == request['approval_id']
            and current.get('dependencies') == request['dependencies'], 'invalid_admission_response')
    for key in ['owner', 'session', 'segment', 'purpose', 'workspace', 'branch', 'repository_id', 'instance_id', 'worktree_key']:
        require(current.get(key) == request[key], 'invalid_admission_response')
    original = current.get('original_input')
    require(isinstance(original, dict) and isinstance(original.get('references'), dict)
            and all(original['references'].get(k) == cp for k, cp in args.native_references.items()), 'invalid_admission_response')
    require(isinstance(original, dict) and current.get('input_handoff') == request['pinned_handoff']
            and current.get('input') == request['checkpoint']
            and original.get('checkpoint') == request['checkpoint']
            and original.get('handoff') == request['pinned_handoff']
            and original.get('spec_approval_id') == request['approval_id']
            and original.get('plan_approval_id') == request['plan_approval_id']
            and original.get('dependencies') == request['dependencies'] and original.get('discovery_selected') is True
            and original.get('revision_origin') == args.native_origin
            and not any(original.get(k) for k in ['finalization_origin', 'integration']), 'invalid_admission_response')
    return current


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    for key in ['diagram', 'config', 'store', 'workspace', 'project', 'feature']:
        parser.add_argument('--' + key, required=True)
    for key in ['operation', 'owner', 'session', 'dependencies', 'handoff', 'input',
                'spec-approval', 'plan-approval', 'repository', 'worktree']:
        parser.add_argument('--' + key)
    for key in ['revision', 'queue-revision']:
        parser.add_argument('--' + key, type=int)
    parser.add_argument('--mode', choices=['inspect','admit'], default='admit')
    parser.add_argument('--comparison-sha256')
    for key in ['evidence', 'condition']:
        parser.add_argument('--' + key, action='append', default=[])
    parser.add_argument('--rationale')
    parser.add_argument('--approval-applicability', choices=['unchanged', 'material', 'unknown'])
    for key in ['inspected-role-pair', 'role-evidence', 'role-condition', 'advancement-evidence']:
        parser.add_argument('--' + key, action='append', default=[])
    parser.add_argument('--inspected-head')
    parser.add_argument('--authorization-file'); parser.add_argument('--authorization-sha256')
    args = parser.parse_args(argv)
    phase = 'preparation'
    admission_returned = False
    try:
        request = prepare(args)
        if request is not None and request.get('inspected'):
            result = dict(status='inspected', reason='checkout_comparison', comparison=request['comparison'], effects='none',
                          blockers=args.inspection_blockers,
                          next_action='resolve_dispatch_blocker' if args.inspection_blockers else
                          'admit' if request['comparison']['report_only'] else 'supply_applicability_assessment');code=0
        elif request is None:
            result = dict(status='historical', reason='inspect_existing_operation_and_current_authority', effects='no acquisition attempted; no body authorized')
            code = 2
        else:
            request['assessment']['evidence'] += _transport.verified_authorization(args, ['native_admission', 'delivery'], 'deliver', 'delivery', args.authorization_candidate)
            with tempfile.TemporaryDirectory(prefix='diagram-delivery-') as tmp:
                path = Path(tmp) / 'request.json'
                with path.open('x', encoding='utf-8') as out:
                    os.chmod(path, 0o600)
                    # Native acquire derives its input from the handoff; checkpoint is a local verification pin only.
                    json.dump({k: v for k, v in request.items() if k != 'checkpoint'}, out, allow_nan=False)
                require(git(args, 'rev-parse', 'HEAD').decode().strip() == request['expected_head']
                        and git(args, 'symbolic-ref', 'HEAD').decode().strip() == request['branch']
                        and not git(args, 'status', '--porcelain'), 'workspace_changed_during_preparation')
                _transport.verified_authorization(args, ['native_admission', 'delivery'], 'deliver', 'delivery', args.authorization_candidate)
                phase = 'admission'
                acquired = native(args, ['feature', 'run', 'acquire', '--feature', args.feature,
                                         '--operation', args.operation, '--request-file', str(path)])
                admission_returned = True
                require(acquired.get('operation_id') == args.operation, 'invalid_admission_response')
                current = verify_run(args, acquired, request)
                recorded = native(args, ['feature', 'operation', 'show', '--feature', args.feature, '--operation', args.operation])
                require(recorded.get('operation_id') == args.operation, 'invalid_admission_response')
                receipt = verify_run(args, recorded, request)
                fresh_view = native(args, ['feature', 'show', '--feature', args.feature])
                fresh = verify_run(args, fresh_view, request)
                args.final_native_view = fresh_view
                require(current == receipt == fresh, 'invalid_admission_response')
                result = dict(status='admitted', reason='verified_current_native_authority', run_id=current['id'], epoch=current['epoch'], effects='one native acquisition; reuse verified run once')
                code = 0
    except Failure as e:
        status = 'preparation_failed' if phase == 'preparation' else ('refused' if e.status == 'native_refused' and not admission_returned else 'uncertain')
        result = dict(status=status, reason=e.reason, effects='no acquisition attempted; work preserved' if phase == 'preparation' else 'stop dependent work; inspect selected operation/current authority; no retry')
        code = 1
    except (OSError, ValueError, KeyError, TypeError, UnicodeError):
        result = dict(status='preparation_failed' if phase == 'preparation' else 'uncertain', reason='preparation_or_transport_failed', effects='no acquisition attempted; work preserved' if phase == 'preparation' else 'possible native effects; inspect operation/current authority; no retry')
        code = 1
    if hasattr(args, 'comparison'):
        result['comparison'] = args.comparison
    if hasattr(args, 'native_view'):
        v = args.native_view
        result['pins'] = dict(revision=v['context']['revision'], queue_revision=v['queue_revision'],
                              dependencies=v['dependencies'], handoff=v['context']['latest_handoff'])
        result['candidate'] = (v.get('handoff') or {}).get('plan_candidate')
    result.setdefault('blockers', [] if result['status'] in ['admitted','inspected'] else [result['reason']])
    result.setdefault('next_action', 'reuse_verified_delivery_run' if result['status']=='admitted' else 'inspect_original_operation_and_current_state' if phase=='admission' else 'resolve_blocker')
    result['authority'] = preparation_common.authority_summary(args, getattr(args, 'final_native_view', getattr(args, 'native_view', None)))
    result['known_effects'] = result['effects']
    print(json.dumps(dict(phase=phase, feature=args.feature, action=args.mode, observation_basis='agent_reported', operation=args.operation, **result)))
    return code


if __name__ == '__main__':
    raise SystemExit(main())
