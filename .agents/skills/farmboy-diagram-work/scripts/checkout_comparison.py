"""Pure observed checkout comparison and the single approved PASS-report rule."""
import hashlib
import json


def compare(v, head, directory, git, blob, working, ancestor):
    h, spec, plan = v['handoff'], v['historical_approval'], v['plan_approval']
    role_pairs = [('approved_spec', spec['checkpoint']), ('accepted_spec', h['accepted_spec']),
                  ('approved_plan', plan['checkpoint']), ('plan_candidate', h['plan_candidate'])]
    comparisons, protected = [], []
    for role, cp in role_pairs:
        diff = git('diff', '--no-ext-diff', '--no-textconv', '--no-color', '--binary', '--no-renames', cp['commit'], head, '--')
        raw = git('diff', '--raw', '-z', '--no-renames', '--no-abbrev', cp['commit'], head, '--').split(b'\0')
        delta = []
        for i in range(0, len(raw) - 1, 2):
            metadata, path = raw[i].decode().split(), raw[i + 1].decode()
            delta.append(dict(path=path, old_mode=metadata[0].lstrip(':'), mode=metadata[1], change=metadata[-1]))
        comparisons.append(dict(role=role, checkpoint=cp['commit'], ancestor=ancestor(cp['commit'], head),
                                delta=delta, diff_sha256=hashlib.sha256(diff).hexdigest()))
        for a in cp['artifacts']:
            historical = hashlib.sha256(blob(cp['commit'], a['path'])).hexdigest()
            current = hashlib.sha256(working(a['path'])).hexdigest()
            protected.append(dict(role=role, path=a['path'], expected=a['sha256'], historical=historical,
                                  observed=current, unchanged=historical == current == a['sha256']))
    review = h.get('review_evidence') or {}
    art = review.get('artifacts', [])
    report_path = directory + '/validation/plan-review.md'
    parent = git('rev-list', '--parents', '-n', '1', head).decode().split()
    plan_delta = comparisons[-1]['delta']
    report_ok = False
    if len(art) == 1 and art[0].get('path') == report_path and review.get('commit') == head:
        report_ok = hashlib.sha256(blob(head, report_path)).hexdigest() == art[0].get('sha256')
    native = (h.get('outcome') == 'plan_review_passed' and h.get('quality_review', {}).get('decision') == 'pass'
              and plan.get('handoff_id') == h.get('id') and plan['checkpoint'] == h['plan_candidate']
              and h.get('approval_id') == spec['id']
              and h.get('original_input', {}).get('spec_approval_id') == spec['id']
              and h.get('original_input', {}).get('quality_admission', {}).get('candidate') == plan['checkpoint'])
    predicates = dict(exact_pass_and_approved_bytes=native and all(z['unchanged'] for z in protected),
                      exact_report_single_parent=(review.get('commit') == head and parent == [head, plan['checkpoint']['commit']]
                                                  and ancestor(h['accepted_spec']['commit'], head)),
                      sole_regular_review_artifact=(report_ok and len(plan_delta) == 1
                          and plan_delta[0]['path'] == report_path and plan_delta[0]['mode'] == '100644'
                          and plan_delta[0]['change'] in ['A', 'M']
                          and plan_delta[0]['old_mode'] == ('000000' if plan_delta[0]['change'] == 'A' else '100644')),
                      unconditional_approvals=(all('conditions' in approval['review'] and approval['review']['conditions'] in [None, []]
                                                  for approval in [spec, plan])))
    result = dict(feature=v['feature'], head=head, approvals=dict(spec=spec['id'], plan=plan['id']),
                  handoff=h['id'], comparisons=comparisons, protected=protected,
                  report=review, predicates=predicates, report_only=all(predicates.values()))
    result['sha256'] = hashlib.sha256(json.dumps(result, sort_keys=True, separators=(',', ':'), ensure_ascii=False).encode()).hexdigest()
    return result
