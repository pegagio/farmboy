"""Consumer-owned finite execution evidence. Native authority is never inferred.

Definitions declare actual check inputs; this module compares bytes and records
observations. It does not decide approval, acquire work or execute recovery.
"""
import fnmatch
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import shutil
import stat
import subprocess
import tempfile

LIMIT = 1 << 20
MAX_ITEMS = 4096


class EvidenceError(Exception):
    def __init__(self,reason):
        super().__init__(reason)
        self.reason=reason
        self.status='refused'


def require(ok, reason):
    if not ok:
        raise EvidenceError(reason)


def digest(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, separators=(',', ':'), ensure_ascii=True).encode()).hexdigest()


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def decode_json(raw):
    require(len(raw)<=LIMIT, 'evidence_unreadable_or_limit')
    def unique(pairs):
        out = {}
        for k, v in pairs:
            require(k not in out, 'duplicate_evidence_member')
            out[k] = v
        return out
    return json.loads(raw, object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, 'invalid_evidence_number'))


def read_json(path):
    path=Path(path)
    require(path.is_file() and not path.is_symlink(), 'evidence_unreadable_or_limit')
    return decode_json(path.read_bytes())

def relative(value, dot=False):
    require(isinstance(value, str) and value and '\\' not in value and '\x00' not in value, 'invalid_input_scope')
    p = PurePosixPath(value)
    require(not p.is_absolute() and '..' not in p.parts and str(p) == value and (dot or value != '.'), 'invalid_input_scope')
    return value


def contained(root, path):
    relative(path, True)
    p = Path(root) / path
    require(p.resolve().is_relative_to(Path(root).resolve()), 'input_scope_escape')
    return p


def git(root, *argv, absent=False):
    r = subprocess.run(['git', *argv], cwd=root, env=dict(os.environ, GIT_OPTIONAL_LOCKS='0'), capture_output=True)
    require(absent or r.returncode == 0, 'git_observation_failed')
    return r.stdout if r.returncode == 0 else b''


def artifact(root, path):
    p = contained(root, path)
    require(p.is_file() and not p.is_symlink(), 'evidence_artifact_missing')
    return {'path': path, 'sha256': sha(p.read_bytes())}


def retain(root, path, value):
    p = contained(root, path)
    p.parent.mkdir(parents=True, exist_ok=True)
    require(not p.is_symlink(), 'evidence_artifact_symlink')
    raw = (json.dumps(value, sort_keys=True, indent=2, ensure_ascii=True) + '\n').encode()
    require(len(raw) <= LIMIT, 'retained_evidence_limit')
    # Replace only this selected evidence file; never follow a prior symlink.
    with tempfile.NamedTemporaryFile(dir=p.parent, delete=False) as out:
        temp = Path(out.name)
        os.chmod(temp, 0o600)
        out.write(raw)
    os.replace(temp, p)
    return {'path': path, 'sha256': sha(raw)}


def capture_inputs(root, scope):
    root = Path(root).resolve()
    require(isinstance(scope, dict) and set(scope) <= {'paths', 'patterns', 'exclude', 'external', 'git_metadata'}
            and isinstance(scope.get('paths'), list) and scope['paths']
            and isinstance(scope.get('patterns'), list) and scope['patterns']
            and isinstance(scope.get('exclude'), list) and isinstance(scope.get('external'), list) and type(scope.get('git_metadata',False)) is bool, 'complete_input_scope_required')
    for pattern in scope['patterns'] + scope['exclude']:
        relative(pattern, True)
    def selected(name):
        return any(fnmatch.fnmatchcase(name, p) for p in scope['patterns']) and not any(fnmatch.fnmatchcase(name, p) for p in scope['exclude'])
    paths = set()
    for name in scope['paths']:
        p = contained(root, relative(name, True))
        require(p.exists(), 'declared_input_missing')
        if p.is_dir():
            for directory, dirs, files in os.walk(p, followlinks=False):
                dirs[:] = sorted(x for x in dirs if x != '.git')
                for child in dirs + sorted(files):
                    q = Path(directory) / child
                    rel = q.relative_to(root).as_posix()
                    if rel == '.git' or rel.startswith('.git/'):
                        continue
                    if selected(rel):
                        paths.add(rel)
                require(len(paths) <= MAX_ITEMS, 'input_manifest_limit')
        elif selected(name):
            paths.add(name)
    entries = []
    for name in sorted(paths):
        p = root / name
        mode = p.lstat().st_mode
        item = {'path': name}
        if stat.S_ISLNK(mode):
            target = p.resolve()
            require(target.is_relative_to(root) and target.is_file(), 'uncovered_symlink_input')
            item.update(type='symlink', mode='120000', sha256=sha(os.readlink(p).encode()), target_path=target.relative_to(root).as_posix(), target_sha256=sha(target.read_bytes()))
        elif stat.S_ISREG(mode):
            item.update(type='file', mode='100755' if mode & 0o111 else '100644', sha256=sha(p.read_bytes()))
        elif stat.S_ISDIR(mode):
            item.update(type='directory', mode='040000', sha256=sha(b''))
        else:
            raise EvidenceError('unsupported_input_type')
        entries.append(item)
    external = []
    for item in scope['external']:
        require(isinstance(item, dict) and set(item) == {'name', 'path'} and isinstance(item['name'], str) and item['name'], 'external_input_identity_required')
        p = Path(item['path'])
        require(p.is_absolute() and p.is_file() and not p.is_symlink(), 'external_input_unavailable')
        external.append({'name': item['name'], 'sha256': sha(p.read_bytes())})
    require(len({x['name'] for x in external}) == len(external), 'duplicate_external_identity')
    head = git(root, 'rev-parse', 'HEAD', absent=True).decode().strip()
    tree = git(root, 'rev-parse', 'HEAD^{tree}', absent=True).decode().strip()
    content = {'scope': scope, 'entries': entries, 'external': external}
    if scope.get('git_metadata'):
        content['git_metadata'] = sha(git(root, 'for-each-ref', '--format=%(refname) %(objectname)') + head.encode())
    require(len(json.dumps(content).encode()) <= LIMIT, 'input_manifest_limit')
    return dict(content, head=head, tree=tree, scope_sha256=digest(content))


def executable(root, value):
    # Popen resolves slash-containing argv and relative PATH entries after chdir.
    cwd = contained(root, relative(value['cwd'], True))
    command = value['argv'][0]
    if os.path.dirname(command):
        binary = Path(command)
        if not binary.is_absolute(): binary = cwd / binary
    else:
        search = os.pathsep.join(str(Path(part) if Path(part).is_absolute() else cwd / part)
                                 for part in os.get_exec_path())
        found = shutil.which(command, path=search)
        require(found, 'check_executable_unavailable')
        binary = Path(found)
    require(binary.is_file() and os.access(binary, os.X_OK), 'check_executable_unavailable')
    return str(binary.resolve())


def definition(root, name):
    source = artifact(root, name)
    value = read_json(contained(root, name))
    require(set(value) == {'contract_version', 'check_id', 'argv', 'cwd', 'inputs', 'environment', 'required_output'}
            and type(value['contract_version']) is int and value['contract_version'] == 1 and isinstance(value['check_id'], str) and value['check_id'].strip()
            and isinstance(value['argv'], list) and value['argv'] and all(isinstance(z, str) and z for z in value['argv'])
            and isinstance(value['environment'], list) and all(isinstance(z, str) and z for z in value['environment'])
            and isinstance(value['required_output'], list) and all(isinstance(z, str) and z for z in value['required_output']), 'check_definition_required')
    cwd = contained(root, relative(value['cwd'], True))
    require(cwd.is_dir(), 'check_cwd_unavailable')
    binary = executable(root, value)
    configuration = {'consumer_sha256': sha(Path(__file__).read_bytes()), 'transport_sha256':sha(Path(__file__).with_name('preparation_common.py').read_bytes()), 'runner_sha256': sha(Path(__file__).with_name('run-check.py').read_bytes()), 'executable_sha256': sha(Path(binary).read_bytes()),
                     'environment': {k: sha(os.environ.get(k, '').encode()) for k in value['environment']}}
    return value, source, digest(configuration)


def observation_context(c,args):
    # Native admission already enforces the stage's applicable human gates. An
    # observation consumer must not demand a later stage's approval (e.g. a plan
    # approval while the admitted planner is still producing that plan).
    version=c.native('database','version')
    require(version.get('database_version')==33 and version.get('supported') is True,'unsupported_database')
    project=c.native('project','show','--key',args.project)
    require(project.get('contract_version')==4 and project.get('project',{}).get('status')=='active','project_not_active')
    v=c.native('feature','show','--feature',args.feature)
    require(v.get('contract_version')==9 and v.get('feature')==args.feature and args.feature.split('-')[0]==args.project
            and v.get('project_status')=='active' and v.get('context'),'feature_context_required')
    c.view=v
    return v


def owned(c, args, run_id=None):
    v = observation_context(c,args)
    n = v.get('current_run')
    require(isinstance(n, dict) and n.get('id') == (run_id or args.run)
            and n.get('owner') == args.owner and n.get('session') == args.session and n.get('status') == 'active'
            and n.get('input_sha256') and n.get('evidence_sha256') and v.get('execution_evidence_contract') == 1,
            'exact_evidence_owner_required')
    require(str(c.root)==n['workspace']==args.workspace and git(c.root,'rev-parse','--show-toplevel').decode().strip()==str(c.root), 'execution_workspace_mismatch')
    require(git(c.root,'symbolic-ref','HEAD').decode().strip()==n['branch'],'execution_branch_mismatch')
    common_dir=Path(git(c.root,'rev-parse','--git-common-dir').decode().strip())
    if not common_dir.is_absolute():common_dir=c.root/common_dir
    require(n['instance_id']=='instance/'+sha(os.fsencode(str(common_dir.resolve())))
            and n['worktree_key']=='worktree/'+sha(os.fsencode(str(c.root)))[:32], 'execution_physical_identity_mismatch')
    return v, n


def record(c, args, event, run_id=None, observer=None):
    if observer:
        v = observation_context(c,args)
        fresh=c.native('feature','run','evidence','show','--feature',args.feature,'--run',observer['id'])
        n=fresh['evidence_observation']['run']
        require(n==observer and fresh['context']['revision']==v['context']['revision'],'observer_selection_changed')
    else:
        v, n = owned(c, args, run_id)
    r = dict(contract_version=1, expected_revision=v['context']['revision'], run_id=n['id'], epoch=n['epoch'],
             owner='' if observer else n['owner'], session='' if observer else n['session'], input_sha256=n['input_sha256'],
             expected_evidence_sha256=n['evidence_sha256'], observation_only=bool(observer),
             inspection_mandate=getattr(args, 'inspection_mandate', None) if observer else None, event=event)
    op = event['id']
    prior = c.native('feature', 'operation', 'show', '--feature', args.feature, '--operation', op)
    require(prior.get('outcome') == 'absent', 'existing_evidence_operation_inspect_no_reexecution')
    with tempfile.TemporaryDirectory(prefix='diagram-evidence-') as d:
        p = Path(d) / 'request.json'
        p.write_text(json.dumps(r));p.chmod(0o600)
        c.submitted = True
        result = c.native('feature', 'run', 'evidence', 'record', '--feature', args.feature, '--operation', op, '--request-file', str(p))
    observed = result.get('evidence_observation')
    require(isinstance(observed, dict) and observed.get('run_id') == n['id'] and observed.get('epoch') == n['epoch']
            and result['context']['revision'] == v['context']['revision'] + 1, 'evidence_receipt_uncertain')
    c.observation_operations=getattr(c,'observation_operations',[])+[op]
    return result


def event(args, identity, kind, **body):
    return dict(id=identity, kind=kind, actor=args.owner, provenance='Actual selected consumer execution observation; scope remains attributable', evidence=[], **body)


def index_from_native(n):
    evidence = n.get('execution_evidence')
    require(isinstance(evidence, dict) and evidence.get('contract_version') == 1 and evidence.get('run_id') == n['id']
            and evidence.get('epoch') == n['epoch'] and evidence.get('input_sha256') == n['input_sha256']
            and isinstance(evidence.get('events'), list), 'complete_native_invocation_index_required')
    return dict(contract_version=1, feature=n['feature'], run_id=n['id'], epoch=n['epoch'], input_sha256=n['input_sha256'],
                evidence_sha256=n['evidence_sha256'], events=evidence['events'])


def verified_artifact(c, cp, ref):
    require(isinstance(ref, dict) and set(ref) == {'path', 'sha256'} and ref in cp['artifacts'], 'evidence_not_candidate_member')
    raw = c.blob(cp['commit'], ref['path'])
    require(sha(raw) == ref['sha256'] and c.working(ref['path']) == raw, 'evidence_artifact_changed')
    try:
        value = decode_json(raw)
    except (ValueError, UnicodeError):
        raise EvidenceError('evidence_report_unreadable') from None
    return value


def verify_checks(c, n, cp, checks, declaration, allow_noncheck_append=False):
    """Return the typed native consistency binding after actual byte comparison."""
    require(isinstance(declaration, dict) and set(declaration) == {'invocation_index', 'comparisons', 'verification'}, 'execution_verification_declaration_required')
    index = verified_artifact(c, cp, declaration['invocation_index'])
    latest=index_from_native(n)
    if digest(index)!=digest(latest):
        events=index.get('events')
        require(allow_noncheck_append and isinstance(events,list) and events and digest(latest['events'][:len(events)])==digest(events)
                and all(e['kind'] not in ['check-start','check-outcome'] for e in latest['events'][len(events):]), 'stale_or_incomplete_invocation_index')
        op=events[-1].get('operation_id')
        require(op, 'recorded_index_snapshot_operation_required')
        original=c.native('feature','operation','show','--feature',n['feature'],'--operation',op)
        bound=original.get('evidence_observation',{})
        require(bound.get('run_id')==n['id'] and bound.get('epoch')==n['epoch'] and bound.get('input_sha256')==n['input_sha256']
                and bound.get('evidence_sha256')==index.get('evidence_sha256')
                and digest({k:v for k,v in index.items() if k not in ['events','evidence_sha256']})==digest({k:v for k,v in latest.items() if k not in ['events','evidence_sha256']}), 'stale_or_foreign_index_snapshot')
    current = index['events']
    # Retain all outcomes, including experiments outside the required check set.
    for observed_event in current:
        if observed_event['kind']=='check-outcome':
            observed=observed_event['check'];check_id=observed['check_id'];invocation=observed['invocation_id']
            receipt=verified_artifact(c,cp,observed['receipt']);report=verified_artifact(c,cp,observed['report'])
            require(all(type(value.get('contract_version')) is int and value.get('contract_version')==1 and type(value.get('epoch')) is int and value.get('feature')==n['feature'] and value.get('run_id')==n['id']
                        and value.get('epoch')==n['epoch'] and value.get('check_id')==check_id and value.get('invocation_id')==invocation
                        for value in [receipt,report])
                    and receipt.get('sequence')==observed['sequence'] and receipt.get('outcome')==observed['outcome']
                    and receipt.get('report')==observed['report'] and receipt.get('evidence')==[observed['report']] and receipt.get('exit_code')==report.get('exit_code')==observed['exit_code'],
                    'indexed_outcome_receipt_report_inconsistent')

    comparisons = declaration['comparisons']
    require(isinstance(comparisons, dict) and set(comparisons) == {z['name'] for z in checks}, 'required_check_comparisons_missing')
    bindings = []
    for required in checks:
        check_id = required['name']
        starts = {e['check']['invocation_id']: e for e in current if e['kind'] == 'check-start' and e.get('check', {}).get('check_id') == check_id}
        outcomes = {e['check']['invocation_id']: e for e in current if e['kind'] == 'check-outcome' and e.get('check', {}).get('check_id') == check_id}
        require(starts, 'required_check_missing:' + check_id)
        report_ref = comparisons[check_id]
        compared = verified_artifact(c, cp, report_ref)
        require(isinstance(compared, dict) and set(compared) == {'check_id', 'invocations', 'assessment'}
                and compared['check_id'] == check_id and isinstance(compared['invocations'], list), 'applicability_report_required')
        by_id = {z['invocation_id']: z for z in compared['invocations']}
        require(len(by_id) == len(compared['invocations']) and set(by_id) == set(starts), 'omitted_or_foreign_invocation')
        apps = [];applicable = []
        for invocation, start_event in starts.items():
            start = start_event['check'];choice = by_id[invocation]
            require(set(choice) == {'invocation_id', 'sequence', 'applicability', 'definition_path', 'assessment'}
                    and type(choice['sequence']) is int and choice['sequence'] == start['sequence'] and choice['applicability'] in ['applicable', 'not_applicable'], 'unresolved_check_applicability')
            # Current definition/configuration and complete current scope are independently
            # computed. User judgment cannot mark a byte mismatch as applicable.
            actual, source, config = definition(c.root, choice['definition_path'])
            require(actual['check_id'] == check_id and sha(c.git('show',cp['commit']+':'+choice['definition_path']))==source['sha256'], 'check_definition_identity_mismatch')
            now = capture_inputs(c.root, actual['inputs'])
            for entry in now['entries']:
                data=c.git('ls-tree','-z',cp['commit'],'--',entry['path']).split(b'\0')
                require(len(data)==2 and data[-1]==b'' and b'\t' in data[0], 'tested_input_not_retained_at_candidate')
                metadata,name=data[0].split(b'\t',1)
                require(name.decode()==entry['path'] and metadata.split()[0].decode()==entry['mode'], 'tested_input_mode_or_type_changed')
                if entry['type']!='directory':
                    require(sha(c.git('show',cp['commit']+':'+entry['path']))==entry['sha256'], 'tested_input_not_retained_at_candidate')
                if entry['type']=='symlink':
                    require(sha(c.git('show',cp['commit']+':'+entry['target_path']))==entry['target_sha256'], 'symlink_input_not_retained_at_candidate')
            same = source == start['definition'] and config == start['configuration_sha256'] and now['scope_sha256'] == start['scope_sha256']
            require((choice['applicability'] == 'applicable') == same, 'check_input_comparison_contradicted')
            require(isinstance(choice['assessment'], dict) and choice['assessment'].get('actor') == n['owner']
                    and choice['assessment'].get('rationale') and choice['assessment'].get('evidence'), 'attributable_check_assessment_required')
            apps.append(dict(invocation_id=invocation, sequence=start['sequence'], applicability=choice['applicability'], comparison=report_ref, assessment=choice['assessment']))
            if same:
                applicable.append(start)
        require(applicable, 'required_check_stale:' + check_id)
        selected = max(applicable, key=lambda z: z['sequence'])
        outcome_event = outcomes.get(selected['invocation_id'])
        require(outcome_event and outcome_event['check']['outcome'] == 'passed', 'latest_required_check_failed_or_incomplete:' + check_id)
        outcome = outcome_event['check']
        require(isinstance(outcome.get('finish_tested'), dict) and outcome['tested']['reproducible'] and outcome['finish_tested']['reproducible'] and outcome['tested']['manifest_sha256'] == outcome['finish_tested']['manifest_sha256'], 'tested_inputs_changed')
        receipt = verified_artifact(c, cp, outcome['receipt']);report = verified_artifact(c, cp, outcome['report'])
        require(type(receipt.get('contract_version')) is int and type(report.get('contract_version')) is int and receipt.get('contract_version')==1 and report.get('contract_version')==1 and receipt.get('feature')==n['feature'] and report.get('feature')==n['feature'] and report.get('run_id')==n['id'] and report.get('epoch')==n['epoch'] and report.get('check_id')==check_id and report.get('invocation_id')==selected['invocation_id'] and receipt.get('check_id')==check_id and receipt.get('sequence')==selected['sequence'] and receipt.get('run_id') == n['id'] and receipt.get('epoch') == n['epoch']
                and receipt.get('invocation_id') == selected['invocation_id'] and receipt.get('outcome') == 'passed'
                and receipt.get('definition') == selected['definition'] and receipt.get('configuration_sha256') == selected['configuration_sha256']
                and isinstance(receipt.get('tested'),dict) and {k:v for k,v in receipt['tested'].items() if k!='manifest'} == selected['tested'] and report.get('exit_code') == 0
                and report.get('input_stable') is True and required['artifact'] == outcome['report'], 'receipt_report_inconsistent')
        for observed, tested in [(receipt.get('tested',{}).get('manifest'),selected['tested']),(receipt.get('finish'),outcome['finish_tested'])]:
            require(isinstance(observed,dict) and observed.get('head')==tested['head'] and observed.get('tree')==tested['tree']
                    and observed.get('scope_sha256')==tested['manifest_sha256']
                    and digest({k:v for k,v in observed.items() if k not in ['head','tree','scope_sha256']})==tested['manifest_sha256'], 'retained_tested_manifest_inconsistent')
        require(receipt.get('argv')==selected['argv'] and receipt.get('cwd')==selected['cwd']
                and receipt.get('scope_sha256')==selected['scope_sha256']==selected['tested']['manifest_sha256']
                and receipt.get('report')==outcome['report'] and receipt.get('exit_code')==outcome['exit_code']==report.get('exit_code')
                and report.get('required_output_matched') is True, 'retained_execution_identity_inconsistent')
        bindings.append(dict(check_id=check_id, definition=selected['definition'], configuration_sha256=selected['configuration_sha256'], scope_sha256=selected['scope_sha256'],
            selected_invocation_id=selected['invocation_id'], selected_sequence=selected['sequence'], selected_outcome_event_id=outcome_event['id'],
            receipt=outcome['receipt'], report=outcome['report'], invocations=apps))
    return dict(contract_version=1, feature=n['feature'], run_id=n['id'], epoch=n['epoch'], input_sha256=n['input_sha256'], evidence_sha256=index['evidence_sha256'],
                invocation_index=declaration['invocation_index'], candidate=cp, checks=bindings, verification=declaration['verification'])


def preservation_inventory(root, declaration):
    """Capture today's stop boundary. Never manufacture an earlier inventory."""
    require(isinstance(declaration, dict) and set(declaration) == {'ignored', 'external'}, 'preservation_scope_required')
    require(isinstance(declaration['ignored'], list) and isinstance(declaration['external'], list), 'preservation_scope_required')
    head = git(root, 'rev-parse', 'HEAD').decode().strip()
    # Retained bytes are hashes/modes; actual working content is preserved in place
    # and must be retained separately before any successor may overwrite it.
    names = set(git(root, 'ls-files', '-z').decode().strip('\0').split('\0'))
    names.update(git(root, 'ls-files', '--others', '--exclude-standard', '-z').decode().strip('\0').split('\0'))
    names.discard('')
    ignored = set(git(root, 'ls-files', '--others', '--ignored', '--exclude-standard', '-z').decode().strip('\0').split('\0')) - {''}
    require(ignored <= set(declaration['ignored']), 'ignored_work_not_declared')
    names.update(declaration['ignored'])
    require(len(names) <= MAX_ITEMS, 'preservation_inventory_limit')
    entries=[]
    for name in sorted(names):
        p=contained(root, name)
        if not p.exists() and not p.is_symlink():
            entries.append(dict(path=name, type='removed'));continue
        observed=capture_inputs(root,dict(paths=[name],patterns=['*'],exclude=[],external=[]))
        entries.extend(observed['entries'])
    external=[]
    for item in declaration['external']:
        require(isinstance(item,dict) and set(item)=={'name','path'}, 'external_preservation_identity_required')
        p=Path(item['path']);require(p.is_absolute() and p.is_file() and not p.is_symlink(), 'external_preservation_unavailable')
        external.append(dict(name=item['name'],sha256=sha(p.read_bytes())))
    return dict(contract_version=1, boundary='current_inspection_only', head=head,
                staged_diff_sha256=sha(git(root,'diff','--cached','--binary')),
                unstaged_diff_sha256=sha(git(root,'diff','--binary')),
                entries=entries, external=external,
                limitation='Inventory identifies preserved bytes in place; it does not itself archive dirty or external content or prove a former writer stopped.')


def ensure_capability(c,args):
    v,n=owned(c,args)
    if not (n.get('execution_evidence') or {}).get('capability'):
        record(c,args,event(args,args.operation+'-capability','capability',capability=dict(
            release='execution-evidence1:'+sha(Path(__file__).read_bytes()),
            paths=['owned-check','guarded-integration','supervised-observation'])))
    return owned(c,args)
