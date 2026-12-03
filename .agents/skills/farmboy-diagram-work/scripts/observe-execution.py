#!/usr/bin/env python3
"""Observe one manual execution boundary; never acquire, recover or retry work."""
import importlib.util
import json
import os
from pathlib import Path
import socket
import subprocess
import time
import preparation_common as common
import execution_evidence as ee


def body(c,args):
    v,n=ee.owned(c,args)
    proof=ee.read_json(args.observation_file)
    if args.mode=='preserve':
        common.require(set(proof)=={'scope','checkpoint','reference','coverage','inventory_path','evidence'},'preservation_declaration_required')
        c.verify(proof['checkpoint'])
        common.require(c.git('rev-parse',proof['reference']).decode().strip()==proof['checkpoint']['commit'],'preserved_reference_mismatch')
        common.require(not ee.contained(c.root,proof['inventory_path']).exists(),'new_preservation_inventory_path_required')
        inventory=ee.preservation_inventory(c.root,proof['scope'])
        common.require(inventory['head']==proof['checkpoint']['commit'],'preservation_checkpoint_mismatch')
        ref=ee.retain(c.root,proof['inventory_path'],inventory)
        event=ee.event(args,args.operation,'preservation',preservation=dict(checkpoint=proof['checkpoint'],reference=proof['reference'],inventory=ref,coverage=proof['coverage']))
        event['evidence']=[ref]+proof['evidence']
        returned=ee.record(c,args,event)
        return common.envelope(args,returned,status='recorded',reason='current_preservation_inventory_recorded',inventory=ref,next_action='retain_actual_dirty_and_external_bytes_before_successor')
    common.require(args.mode in ['target','writer'],'unsupported_observation_mode')
    if args.mode=='target':
        prior=c.native('feature','operation','show','--feature',args.feature,'--operation',args.operation+'-boundary')
        if prior.get('outcome')!='absent':
            c.external_effect_possible=True
            raise common.Failure('original_target_boundary_exists_inspect_no_git_retry')
        # Reuse the ordinary consumer's full pre-effect checks. This wrapper only
        # surrounds the already authorized exact guard; it creates no permission.
        spec=importlib.util.spec_from_file_location('integration',Path(__file__).with_name('prepare-integration.py'))
        integration=importlib.util.module_from_spec(spec);spec.loader.exec_module(integration)
        oldmode=args.mode;args.mode='pre-effect';args.effect_file=args.observation_file
        checked=integration.body(c,args);args.mode=oldmode
        common.require(checked['status']=='inspected','pre_effect_not_verified')
        common.require(common.text(proof.get('completion_operation')) and common.strings(proof.get('write_paths')) and proof.get('evidence'),'planned_effect_observation_required')
        for ref in proof['evidence']:
            c.verify(dict(commit=proof['candidate']['commit'],artifacts=[ref]),True)
        prior=c.native('feature','operation','show','--feature',args.feature,'--operation',proof['completion_operation'])
        common.require(prior.get('outcome')=='absent','completion_already_recorded_no_git_repeat')
        target=dict(exit_code=None,input=checked['integration'],candidate=proof['candidate'],completion_operation=proof['completion_operation'],write_paths=proof['write_paths'],phase='pre-write',guard=proof['guard_invocation'],result=None)
        ee.ensure_capability(c,args)
        boundary=ee.event(args,args.operation+'-boundary','target-boundary',target=target);boundary['evidence']=proof['evidence']
        ee.record(c,args,boundary)
        # Exact operation readback above and durable boundary must succeed first.
        c.external_effect_possible=True
        code=subprocess.run(proof['guard_invocation'],cwd=c.root).returncode
        observed=dict(target,exit_code=code,phase='unknown')
        destination=common.Consumer(target['input']['target_workspace'],args)
        result_head=destination.git('rev-parse','HEAD').decode().strip()
        if code==0 and result_head!=target['input']['inspected_target']:
            cp=dict(commit=result_head,artifacts=proof['candidate']['artifacts'])
            destination.physical(dict(branch=target['input']['target_ref'],instance_id=target['input']['target_instance_id'],expected_head=result_head),transient=True)
            destination.verify(cp,True)
            common.require(destination.git('rev-parse',result_head+'^{tree}')==c.git('rev-parse',proof['candidate']['commit']+'^{tree}'),'observed_target_tree_mismatch')
            observed.update(phase='applied',result=cp)
        c.target_observation=observed
        event=ee.event(args,args.operation+'-result','target-result',target=observed);event['evidence']=proof['evidence']
        returned=ee.record(c,args,event)
        return common.envelope(args,returned,status='recorded' if observed['phase']=='applied' else 'uncertain',reason='observed_target_'+observed['phase'],target_observation=observed,known_effects='actual_guard_executed_once',next_action='verify_original_effect_and_complete' if observed['phase']=='applied' else 'inspect_original_effect_no_git_retry')
    common.require(set(proof)=={'argv','evidence','coverage'} and common.strings(proof['argv']) and proof['evidence'],'writer_observation_declaration_required')
    # Supervise only the requested foreground child. An ordinary wait does not
    # establish disposition of detached tool servers or independently capable jobs.
    for ref in proof['evidence']:
        common.require(ee.artifact(c.root,ref['path'])==ref,'writer_evidence_changed')
    prior=c.native('feature','operation','show','--feature',args.feature,'--operation',args.operation)
    common.require(prior.get('outcome')=='absent','writer_operation_already_exists_no_reexecution')
    child=subprocess.Popen(proof['argv'],cwd=c.root)
    identity=str(child.pid)+':'+str(time.time_ns())
    child.wait()
    # The child may have ended its native run. Read its exact historical row.
    latest=c.native('feature','run','evidence','show','--feature',args.feature,'--run',n['id'])
    selected=latest['evidence_observation']['run']
    args.inspection_mandate=dict(actor=args.owner,rationale='Actual foreground child wait; observation only, no recovery mandate',evidence=['Observed exact PID/start identity and exit; independent capable jobs remain unexcluded.'])
    event=ee.event(args,args.operation,'writer-disposition',writer=dict(role='guard-child',host=socket.gethostname(),boot='unresolved',process=str(child.pid),start_identity=identity,exit_observed=True,capable_jobs=['unexcluded independent or detached tool jobs'],coverage=proof['coverage'],disposition='unresolved'))
    event['evidence']=proof['evidence']
    returned=ee.record(c,args,event,observer=selected)
    return common.envelope(args,returned,status='recorded',reason='foreground_exit_observed_writer_coverage_unresolved',next_action='independent_capable_job_and_preservation_inspection_required')


def main():
    p=common.parser(__doc__,['target','writer','preserve'])
    p.add_argument('--run',required=True);p.add_argument('--observation-file',required=True)
    args=p.parse_args()
    try:return common.execute(args,body)
    except ee.EvidenceError as e:
        print(json.dumps(dict(status='uncertain',reason=str(e),next_action='inspect_original_operation_and_any_external_effect_no_retry')));return 1
if __name__=='__main__':raise SystemExit(main())
