"""Bounded consumer observations for ordinary preparation; no workflow engine or Git writes."""
import argparse
import copy
import hashlib
import importlib.util
import json
import os
from pathlib import Path, PurePosixPath
import re
import tempfile
import sys

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
import checkpoint_roles as roles
from execution_evidence import EvidenceError
_spec = importlib.util.spec_from_file_location('ordinary_transport', Path(__file__).with_name('prepare-plan-review.py'))
transport = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(transport)
Failure, require = transport.Failure, transport.require


def decode(raw):
    require(isinstance(raw, (bytes, str)) and len(raw) <= 1 << 20, 'input_limit')
    def unique(pairs):
        out = {}
        for k, v in pairs:
            require(k not in out, 'duplicate_json_field')
            out[k] = v
        return out
    try:
        value = json.loads(raw, object_pairs_hook=unique,
                           parse_constant=lambda _: require(False, 'invalid_json_constant'))
    except (ValueError, UnicodeError):
        raise Failure('invalid_json') from None
    require(isinstance(value, dict), 'object_required')
    return value


def read(path):
    p = Path(path)
    require(p.is_file() and not p.is_symlink(), 'input_file_required')
    with p.open('rb') as f:
        return decode(f.read((1 << 20) + 1))


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                    separators=(',', ':'), allow_nan=False).encode()).hexdigest()


def text(s):
    return isinstance(s, str) and bool(s.strip())


def strings(xs, required=True):
    return isinstance(xs, list) and (not required or bool(xs)) and all(text(x) for x in xs)


def assessment(a):
    require(isinstance(a, dict) and text(a.get('actor')) and text(a.get('rationale'))
            and strings(a.get('evidence')), 'assessment_required')
    return a


def observation(v):
    c = v.get('context')
    require(v.get('contract_version') == 9 and isinstance(c, dict)
            and type(c.get('revision')) is int and type(v.get('queue_revision')) is int
            and isinstance(v.get('dependencies'), list), 'invalid_feature_response')
    return {k: copy.deepcopy(c.get(k)) for k in ['feature', 'revision', 'latest_handoff',
            'applicable_approval', 'plan_approval_id', 'result_review_id']} | {
                'queue_revision': v['queue_revision'], 'dependencies': copy.deepcopy(v['dependencies'])}


def unowned(v):
    require(not v.get('current_run') and not v.get('current_claim'), 'ownership_conflict')


def admission(v, feature, r):
    n = v.get('current_run')
    require(v.get('contract_version') == 9 and v.get('feature') == feature
            and isinstance(n, dict) and text(n.get('id')) and type(n.get('epoch')) is int
            and n['epoch'] > 0 and n.get('status') == 'active' and n.get('feature') == feature, 'invalid_admission_response')
    for key in ['owner', 'session', 'segment', 'purpose', 'workspace', 'branch',
                'repository_id', 'instance_id', 'worktree_key']:
        if key in r:
            require(n.get(key) == r[key], 'admission_binding_mismatch')
    require(n.get('input_handoff') == r['pinned_handoff'], 'admission_input_mismatch')
    original = n.get('original_input', {})
    for key, native in [('approval_id', 'spec_approval_id'), ('plan_approval_id', 'plan_approval_id'),
                        ('result_review_id', 'result_review_id')]:
        if key in r:
            require(original.get(native) == r[key], 'admission_approval_mismatch')
            if key == 'approval_id':
                require(n.get('approval_id') == r[key], 'admission_approval_mismatch')
    if 'integration' in r:
        require(original.get('integration') == r['integration'], 'admission_input_mismatch')
    return n


class Consumer:
    def __init__(self, workspace, args=None):
        self.root = Path(workspace).resolve()
        self.args = args
        self.submitted = False

    def git(self, *cmd):
        require(cmd and cmd[0] in {'rev-parse', 'symbolic-ref', 'status', 'ls-tree', 'show',
                'diff', 'merge-base', 'rev-list', 'cat-file'}, 'git_write_forbidden')
        code, out, _ = transport.run(['git', *cmd], str(self.root))
        require(code == 0, 'git_verification_failed')
        return out

    def working(self, path):
        require(isinstance(path, str) and not PurePosixPath(path).is_absolute()
                and str(PurePosixPath(path)) == path and '..' not in PurePosixPath(path).parts
                and '\\' not in path and '\x00' not in path, 'invalid_artifact_path')
        p = self.root / path
        require(p.resolve().is_relative_to(self.root) and p.is_file()
                and all(not q.is_symlink() for q in [p, *p.parents] if q != self.root.parent),
                'artifact_path_escape_or_missing')
        return p.read_bytes()

    def blob(self, commit, path):
        require(isinstance(commit, str) and re.fullmatch('[0-9a-f]{40}|[0-9a-f]{64}', commit),
                'invalid_checkpoint')
        entry = self.git('ls-tree', '-z', commit, '--', path).split(b'\0')
        require(len(entry) == 2 and entry[-1] == b'' and b'\t' in entry[0], 'invalid_artifact_type')
        metadata, name = entry[0].split(b'\t', 1)
        require(metadata.split()[0] in [b'100644', b'100755'] and name.decode() == path,
                'invalid_artifact_type')
        return self.git('show', commit + ':' + path)

    def verify(self, cp, working=False):
        try:
            return roles.verify_checkpoint(cp, self.blob, self.working if working else None)
        except roles.RoleError as e:
            raise Failure(str(e)) from None

    def checkpoint(self, paths, commit=None):
        commit = commit or self.git('rev-parse', 'HEAD').decode().strip()
        cp = dict(commit=commit, artifacts=[dict(path=p, sha256=hashlib.sha256(self.blob(commit, p)).hexdigest())
                                          for p in paths])
        self.verify(cp)
        return cp

    def physical(self, expected=None, transient=False):
        root = Path(self.git('rev-parse', '--show-toplevel').decode().strip()).resolve()
        require(root == self.root, 'workspace_mismatch')
        common = Path(self.git('rev-parse', '--path-format=absolute', '--git-common-dir').decode().strip()).resolve()
        h = hashlib.sha256(os.fsencode(str(common))).hexdigest()
        branch = self.git('symbolic-ref', 'HEAD').decode().strip()
        require(branch.startswith('refs/heads/') and not self.git('status', '--porcelain'),
                'branch_or_cleanliness_mismatch')
        if transient:
            for marker in ['MERGE_HEAD', 'CHERRY_PICK_HEAD', 'REVERT_HEAD', 'rebase-merge', 'rebase-apply', 'sequencer']:
                p = Path(self.git('rev-parse', '--path-format=absolute', '--git-path', marker).decode().strip())
                require(not p.exists(), 'transient_target')
        result = dict(workspace=str(root), branch=branch, expected_head=self.git('rev-parse', 'HEAD').decode().strip(),
                      repository_id='repository/' + h, instance_id='instance/' + h,
                      worktree_key='worktree/' + hashlib.sha256(os.fsencode(str(root))).hexdigest()[:32],
                      workspace_clean=True)
        # Adopted repository ID is consumer-owned, while instance is always physical.
        if expected and expected.get('repository_id'):
            declaration = self.root / '.diagram/project.json'
            declared = decode(self.working('.diagram/project.json')) if declaration.exists() else {}
            result['repository_id'] = declared.get('repository_id', result['repository_id'])
        if expected:
            for k in ['workspace', 'branch', 'expected_head', 'repository_id', 'instance_id', 'worktree_key']:
                if expected.get(k) is not None:
                    require(expected[k] == result[k], k + '_mismatch')
        return result

    def native(self, *command):
        code, out, _ = transport.run([self.args.diagram, *command, '--file', self.args.store, '--json'], str(self.root))
        value = decode(out)
        if 'error' in value:
            require(not value.get('current_run') and not value.get('handoff'), 'contradictory_native_response')
            e = value['error']
            reason = e.get('code') if isinstance(e, dict) else None
            require(text(reason), 'invalid_native_error')
            raise Failure(reason, 'uncertain' if reason == 'outcome_ambiguous' else 'native_refused')
        require(code == 0, 'native_process_failed')
        return value

    def context(self):
        a = self.args
        require(all(Path(p).is_absolute() for p in [a.diagram, a.store, a.config, a.workspace]),
                'absolute_paths_required')
        require(os.environ.get('DIAGRAM_CONFIG') == a.config, 'selected_configuration_mismatch')
        ver = self.native('database', 'version')
        require(ver.get('contract_version') == 2 and ver.get('database_version') == 33
                and ver.get('supported') is True, 'unsupported_database')
        project = self.native('project', 'show', '--key', a.project)
        require(project.get('contract_version') == 4 and project.get('result') == 'found'
                and project.get('project', {}).get('status') == 'active', 'project_not_active')
        v = self.native('feature', 'show', '--feature', a.feature)
        require(v.get('feature') == a.feature and v.get('project_status') == 'active', 'feature_mismatch')
        observation(v)
        self.view = v
        q = self.native('feature', 'queue', 'show', '--project', a.project).get('queue')
        require(isinstance(q, dict) and q.get('project') == a.project and q.get('revision') == v['queue_revision'],
                'queue_binding_mismatch')
        matches = [e for e in q.get('entries', []) if e.get('feature') == a.feature]
        require(len(matches) == 1 and matches[0].get('dependencies') == v['dependencies'], 'queue_binding_mismatch')
        declaration = decode(self.working('.diagram/project.json'))
        require(declaration.get('format_version') == 1 and declaration.get('project_key') == a.project,
                'project_declaration_mismatch')
        pointer = decode(self.working('.specify/feature.json')).get('feature_directory')
        require(text(pointer) and not Path(pointer).is_absolute() and '..' not in Path(pointer).parts
                and os.environ.get('SPECIFY_FEATURE_DIRECTORY', pointer) == pointer, 'feature_pointer_mismatch')
        require(any(z['path'] == pointer + '/spec.md' for z in v['historical_approval']['checkpoint']['artifacts']),
                'feature_pointer_mismatch')
        self.directory = pointer
        for key in ['historical_approval', 'plan_approval']:
            approval = v.get(key)
            require(isinstance(approval, dict) and isinstance(approval.get('review'), dict)
                    and approval['review'].get('decision') == 'approve',
                    'approval_required')
            self.verify(approval['checkpoint'])
        require(project['project'].get('instance_id') == v['context']['instance_id'], 'project_instance_mismatch')
        self.view = v
        return v

    def operation(self):
        require(text(self.args.operation), 'operation_required')
        v = self.native('feature', 'operation', 'show', '--feature', self.args.feature, '--operation', self.args.operation)
        require(v.get('contract_version') == 9 and v.get('operation_id') == self.args.operation,
                'invalid_operation_response')
        require(v.get('outcome') == 'absent' or v.get('feature') == self.args.feature, 'operation_feature_mismatch')
        return v

    def submit(self, command, request, before):
        # Serialize completely before the final fresh-state read or any submission.
        with tempfile.TemporaryDirectory(prefix='diagram-ordinary-') as d:
            p = Path(d) / 'request.json'
            with p.open('x') as f:
                os.chmod(p, 0o600)
                json.dump(request, f, allow_nan=False)
            fresh = self.native('feature', 'show', '--feature', self.args.feature)
            require(observation(fresh) == observation(before)
                    and fresh.get('current_run') == before.get('current_run')
                    and fresh.get('current_claim') == before.get('current_claim'), 'native_state_changed')
            if command == ['feature', 'run', 'acquire']:
                effects, protected = ['native_admission', 'integration'], before['result_review']['checkpoint']['commit']
            elif command == ['feature', 'review', 'record']:
                effects, protected = ['record_review'], before['handoff']['delivery_result']['checkpoint']['commit']
            else:
                effects = ['native_handoff']
                protected = before['current_run']['original_input']['references']['delivery_result']['checkpoint']['commit']
            # Existing integrate/integration carrier can scope record_review alone;
            # neither that effect nor this check supplies execution or human consent.
            request['assessment']['evidence'] += transport.verified_authorization(
                self.args, effects, 'integrate', 'integration', protected)
            # Re-serialize the exact verified-source evidence before the call.
            p.write_text(json.dumps(request, allow_nan=False))
            inspection = request.get('review', {}).get('result_inspection', {})
            selected = Consumer(inspection.get('workspace', str(self.root)))
            selected.physical({k:request[k] for k in ['expected_head', 'repository_id', 'instance_id', 'worktree_key']})
            integration = request.get('integration')
            result = request.get('integration_result')
            if integration or result:
                i = integration or result['input']
                target_head = i['inspected_target'] if integration else result['result']['commit']
                Consumer(i['target_workspace']).physical(dict(branch=i['target_ref'], instance_id=i['target_instance_id'],
                                                              expected_head=target_head), transient=True)
            self.submitted = True
            result = self.native(*command, '--feature', self.args.feature, '--operation', self.args.operation,
                                 '--request-file', str(p))
        receipt = self.operation()
        require(result == receipt, 'operation_receipt_mismatch')
        fresh = self.native('feature', 'show', '--feature', self.args.feature)
        return result, fresh


def verify_integration_policy(c, p, target_ref, commit):
    require(isinstance(p, dict) and set(p) == {'destination', 'target_ref', 'strategy', 'required_checks', 'directions', 'assessment'},
            'integration_policy_required')
    require(p['target_ref'] == target_ref and target_ref.startswith('refs/heads/')
            and p['destination']['commit'] == commit and p['strategy'] in ['fast-forward', 'merge', 'squash'],
            'integration_policy_required')
    require(strings(p['required_checks']) and len(set(p['required_checks'])) == len(p['required_checks']),
            'invalid_check_ids')
    require(isinstance(p['directions'], list), 'invalid_policy_directions')
    for d in p['directions']:
        require(isinstance(d, dict) and set(d) == {'actor', 'provenance', 'text'}
                and all(text(z) for z in d.values()), 'invalid_policy_directions')
    assessment(p['assessment'])
    c.verify(p['destination'], True)
    return p



def parser(description, modes):
    p = argparse.ArgumentParser(description=description)
    for name in ['diagram', 'config', 'store', 'workspace', 'project', 'feature']:
        p.add_argument('--' + name, required=True)
    p.add_argument('--mode', choices=modes, default='inspect')
    for name in ['operation', 'owner', 'session', 'rationale', 'authorization-file', 'authorization-sha256']:
        p.add_argument('--' + name)
    for name in ['evidence', 'condition']:
        p.add_argument('--' + name, action='append', default=[])
    p.add_argument('--output-file')
    return p


def base_request(v, physical):
    c = v['context']
    return dict(contract_version=9, expected_revision=c['revision'], expected_queue_revision=v['queue_revision'],
                dependencies=v['dependencies'], pinned_handoff=c['latest_handoff'],
                **{k: physical[k] for k in ['expected_head', 'workspace_clean', 'repository_id', 'instance_id', 'worktree_key']})


def actual_assessment(args, v):
    require(text(args.owner) and text(args.rationale) and strings(args.evidence) and strings(args.condition),
            'assessment_required')
    c = v['context']
    return dict(actor=args.owner, rationale=args.rationale, evidence=args.evidence,
                conditions=args.condition, **{k: c[n] for k, n in [('approval_id', 'applicable_approval'),
                ('plan_approval_id', 'plan_approval_id'), ('result_review_id', 'result_review_id')] if c.get(n)})


def authority_summary(args, v=None):
    observed = isinstance(v, dict) and isinstance(v.get('context'), dict)
    v = v or {}
    run, claim, review = v.get('current_run'), v.get('current_claim'), v.get('result_review')
    def identity(value, keys):
        return {k:value.get(k) for k in keys} if isinstance(value, dict) else None if observed else 'unknown'
    permission = review.get('review', {}).get('integration_permission', 'absent') if isinstance(review, dict) else 'not_recorded' if observed else 'unknown'
    return dict(recorded=dict(observation_basis='recorded', observation='last_verified_native_snapshot',
        coordination_revision=(v.get('context') or {}).get('revision'),
        current_run=identity(run, ['id','epoch','owner','session','segment','purpose','status']),
        current_claim=identity(claim, ['claim_id','epoch','owner','session']),
        result_review=identity(review, ['id','handoff_id']), integration_permission=permission,
        result_decision=review.get('review', {}).get('decision') if isinstance(review, dict) else None,
        original_execution_assessment=(run.get('original_input') or {}).get('assessment') if isinstance(run, dict) else None),
        reported_execution_scope=getattr(args, 'execution_scope_observation',
            dict(state='unverified' if getattr(args,'execution_scope_file',None) else 'not_supplied', observation_basis='agent_reported')))


def envelope(args, v=None, **result):
    out = dict(feature=args.feature, action=args.mode, observation_basis='agent_reported',
               known_effects='none')
    out.update(result)
    if v:
        out['pins'] = observation(v)
        out['pins_observation_basis'] = 'recorded'
        if 'candidate' not in out:
            h = v.get('handoff') or {}
            review = v.get('result_review') or {}
            if isinstance(h, dict) and isinstance(review, dict):
                delivered = h.get('delivery_result') or {}
                out['candidate'] = (review.get('checkpoint') or delivered.get('checkpoint')
                                    or h.get('plan_candidate') or h.get('accepted_spec'))
    out['authority'] = authority_summary(args, v)
    out.setdefault('blockers', [] if out.get('status') in ['inspected', 'admitted', 'recorded'] else [out.get('reason')])
    return out


def execute(args, body):
    c = Consumer(args.workspace, args)
    verified_error_output=False
    try:
        require(all(Path(p).is_absolute() for p in [args.diagram,args.store,args.config,args.workspace]), 'absolute_paths_required')
        require(os.environ.get('DIAGRAM_CONFIG') == args.config, 'selected_configuration_mismatch')
        if args.output_file:
            output_path = Path(args.output_file)
            require(not output_path.exists() and not output_path.is_symlink() and not output_path.resolve().is_relative_to(c.root), 'output_must_be_new_external_transport')
            verified_error_output=True
        result = body(c, args)
        code = 0 if result['status'] in ['inspected', 'admitted', 'recorded'] else 2
        if args.output_file:
            with Path(args.output_file).open('x') as f:
                os.chmod(args.output_file, 0o600)
                json.dump(result, f, allow_nan=False)
    except (Failure,EvidenceError) as e:
        external = getattr(c, 'external_effect_possible', False)
        status = 'uncertain' if external or (c.submitted and e.status != 'native_refused') else ('refused' if c.submitted else 'preparation_failed')
        result = envelope(args, getattr(c, 'view', None), status=status, reason=e.reason,
                          blockers=[e.reason], next_action='inspect_original_operation_and_current_state' if c.submitted else 'resolve_blocker',
                          known_effects=('external_effect_requires_inspection' if external else 'possible_native_effects') if status == 'uncertain' else ('prior_native_observations_recorded_inspect_original_operations' if getattr(c,'observation_operations',[]) else 'no_accepted_mutation_observed'))
        code = 1
    except (OSError, ValueError, KeyError, TypeError, UnicodeError, AttributeError, IndexError):
        possible = c.submitted or getattr(c, 'external_effect_possible', False)
        result = envelope(args, getattr(c, 'view', None), status='uncertain' if possible else 'preparation_failed', reason='preparation_or_transport_failed',
                          known_effects='possible_external_or_native_effects' if possible else 'none', next_action='inspect_original_operation_and_current_state' if possible else 'resolve_blocker')
        code = 1
    # Observed external facts survive a refused/lost native publication. They
    # remain agent reports, never an accepted native receipt or permission to retry.
    details={key:getattr(c,key) for key in ['target_observation','check_observation','observation_operations'] if hasattr(c,key)}
    if code!=0 and details:
        result.update(details)
        if args.output_file and verified_error_output:
            try:
                with Path(args.output_file).open('x') as f:
                    os.chmod(args.output_file,0o600);json.dump(result,f,allow_nan=False)
            except OSError:
                result['observation_transport']='external_save_failed; preserve this returned observation and inspect original operations'
    print(json.dumps(result, allow_nan=False))
    return code
