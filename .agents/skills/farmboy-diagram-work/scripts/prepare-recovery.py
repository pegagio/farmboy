#!/usr/bin/env python3
"""Read current native routes and physical evidence; never execute recovery."""
import json
import preparation_common as common
import execution_evidence as ee


def claims(c,n,physical):
    evidence=n.get('execution_evidence')
    events=(evidence or {}).get('events',[])
    out=[]
    for claim in ['target_effect','writer_stopped','work_preserved']:
        status='unresolved';basis='No sufficient retained observation for this original run/input.'
        applied=False
        for event in events:
            kind=event['kind']
            if claim=='target_effect' and kind in ['target-boundary','target-result']:
                applied=applied or (kind=='target-result' and event['target']['phase']=='applied')
                status='unresolved';basis='A pre-write boundary or unknown result cannot prove no target effect.'
            elif claim=='writer_stopped' and kind=='writer-disposition':
                status='verified' if event['writer']['disposition']=='stopped' and physical.get(claim,False) else 'unresolved'
                basis='Latest recorded writer disposition and independently supplied physical verification: '+status+'.'
            elif claim=='work_preserved' and kind=='preservation':
                status='verified' if physical.get(claim,False) else 'unresolved'
                basis='Latest recorded stop inventory and actual preserved bytes/reference verification: '+status+'.'
            elif kind=='later-inspection' and event['inspection']['claim']==claim:
                status=event['inspection']['disposition'] if physical.get(claim,False) else 'unresolved'
                basis=event['inspection']['basis']
        if applied:
            status='contradicted';basis='An applied target result is recorded; no-effect recovery cannot repeat Git.'
        out.append(dict(claim=claim,status=status,basis=basis))
    return out


def context(c,args):
    version=c.native('database','version');common.require(version.get('database_version')==33 and version.get('supported') is True,'unsupported_database')
    project=c.native('project','show','--key',args.project);common.require(project.get('contract_version')==4 and project.get('project',{}).get('status')=='active','project_not_active')
    v=c.native('feature','show','--feature',args.feature);common.require(v.get('feature')==args.feature and args.feature.split('-')[0]==args.project and v.get('contract_version')==9,'feature_mismatch')
    common.observation(v)
    return v


def body(c,args):
    v=context(c,args)
    history=c.native('feature','integration','history','--feature',args.feature)
    common.require(history.get('contract_version')==1 and history.get('complete') is True
                   and history.get('revision')==v['context']['revision'],'complete_current_history_required')
    selected=c.native('feature','run','evidence','show','--feature',args.feature,*(['--run',args.run] if args.run else ['--claim',args.claim]))
    common.require(selected['context']['revision']==v['context']['revision'],'selection_changed')
    observed_selection=selected['evidence_observation']
    if args.claim:
        claim=observed_selection['preparation'];route=v.get('route') or {}
        fresh=context(c,args);common.require(ee.digest(fresh)==ee.digest(v),'selection_changed')
        return common.envelope(args,v,status='inspected',reason='read_only_setup_claim_assessment',original_claim=claim,
            claim_status=observed_selection['preparation_status'],native_route=route,claims=[dict(claim=x,status='unresolved',basis='Setup claim has no run execution evidence; actual stopped-writer, complete preservation and effect inspection required.') for x in ['target_effect','writer_stopped','work_preserved']],
            blockers=[route.get('reason','actual_current_setup_recovery_authority_and_physical_inspection_required')],next_action='inspect_existing_setup_owner_or_exact_released_setup_route_no_dispatch')
    n=observed_selection['run']
    physical={};observed=None
    if args.inspection_file:
        # Explicit observation-only input; no executor role or permission inferred.
        supplied=ee.read_json(args.inspection_file)
        common.require(set(supplied)=={'run_id','epoch','input_sha256','claims','assessment'}
                       and supplied['run_id']==n['id'] and supplied['epoch']==n['epoch']
                       and supplied['input_sha256']==n['input_sha256'],'inspection_original_input_required')
        common.assessment(supplied['assessment']);observed=supplied['assessment']
        common.require(isinstance(supplied['claims'],dict),'inspection_claims_required')
        for claim,refs in supplied['claims'].items():
            common.require(claim in ['target_effect','writer_stopped','work_preserved'] and isinstance(refs,list) and refs,'inspection_retained_refs_required')
            for ref in refs: common.require(ee.artifact(c.root,ref['path'])==ref,'inspection_evidence_changed')
            physical[claim]=True
    assessed=claims(c,n,physical)
    blockers=[x['claim']+':'+x['status'] for x in assessed if x['status']!='verified']
    routes=[]
    for item in v.get('continuations',[]):
        routes.append(dict(kind='finalization' if item.get('mode')=='finalization' else 'released_incomplete',
                           segment=item['segment'],purpose=item['purpose'],remaining=item['remaining'],
                           state=item.get('state'),blocker=item['reason'],consumed_by=item['consumed_by']))
    current=v.get('current_run')
    if n['status']=='active':
        action='inspect_existing_owner_resume_or_explicit_replace'
        common.require(current and current['id']==n['id'],'active_selection_conflict')
        blockers+=['actual_executor_continuity_or_explicit_successor_authority_required']
    elif n['status']=='completed':
        action='inspect_original_terminal_receipt'
        matches=[a for a in history['attempts'] if a['run_id']==n['id']]
        if matches and matches[0]['handoff'] and matches[0]['handoff']['outcome']=='integrated':
            action='verify_recorded_done_no_git_retry'
        elif n['segment']=='integrate':blockers+=['released_incomplete_integration_unsupported']
    elif n['status']=='released':
        matching=[r for r in routes if r['segment']==n['segment'] and r['purpose']==n['purpose']]
        native_route=v.get('route') or {}
        if native_route.get('mode')=='blocked':blockers += [native_route.get('reason','native_route_blocked')]
        ready=[r for r in matching if r['remaining']==1 and native_route.get('mode') in ['released-continuation','released-delivery','finalization'] and native_route.get('purpose')==r['purpose']]
        action='separately_select_existing_guarded_route' if ready and not blockers else 'resolve_exact_blockers_manual_inspection'
        blockers += [r['blocker'] for r in matching if r not in ready]
        if not matching:blockers+=['no_current_native_released_route']
    else:
        action='inspect_superseding_owner_no_takeover';blockers+=['selected_run_superseded']
    fresh=context(c,args)
    common.require(ee.digest(fresh)==ee.digest(v),'selection_changed')
    return common.envelope(args,v,status='inspected',reason='read_only_execution_evidence_assessment',
             original_run=n,history=history,claims=assessed,external_assessment=observed,native_routes=routes,native_route=v.get('route'),
             blockers=blockers,next_action=action,limitations=['Evidence is attributable consumer observation, never native filesystem/process verification or a new authority grant.'])


def main():
    p=common.parser(__doc__,['inspect']);selection=p.add_mutually_exclusive_group(required=True);selection.add_argument('--run');selection.add_argument('--claim');p.add_argument('--inspection-file')
    args=p.parse_args()
    try:return common.execute(args,body)
    except ee.EvidenceError as e:
        print(json.dumps(dict(status='preparation_failed',reason=str(e),known_effects='none')));return 1
if __name__=='__main__':raise SystemExit(main())
