"""Dual verdict in the separate verifier. The original program grade has its own process."""
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile

STAGE=Path(__file__).resolve().parent
sys.path.insert(0,str(STAGE))
from robotics_grader import stage_config, read_anchor, write_verdict
from robotics_grader.stage import secure_exec_path, fail, agent_home
from packcell import wire
import offline_verify as program
from combine_items import combine
from record_review import read_metadata, program_source, online_item, ServiceFailure, matched

ROOT=Path('/var/lib/arb-online')
SNAP=ROOT/'submission_snapshot'

def actions(rec):
    count=rec.get('steps')
    if type(count)!=int or not 0<=count<=20000:
        raise ServiceFailure('invalid step count')
    journal=ROOT/'actions.jsonl'
    digest=hashlib.sha256()
    if count==0 and rec.get('journal_sha256',digest.hexdigest())!=digest.hexdigest():
        raise ServiceFailure('invalid initial digest')
    if not os.path.lexists(journal) and not count:
        return
    info=journal.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size>2113*20000:
        raise ServiceFailure('invalid journal')
    n=0
    with journal.open('rb') as f:
        while line:=f.readline(2114):
            if len(line)>2113:
                raise ServiceFailure('oversized entry')
            if not line.endswith(b'\n'):
                break  # unacknowledged final write, never part of the checkpoint
            n+=1
            data=line[65:]
            test=digest.copy()
            test.update(data)
            if n>20000 or line[:65]!=test.hexdigest().encode()+b' ':
                raise ServiceFailure('journal chain failed')
            digest.update(line)
            if n==count and rec.get('journal_sha256')!=digest.hexdigest():
                raise ServiceFailure('record checkpoint failed')
            checked=wire.check_action(json.loads(data))
            if json.dumps(checked,separators=(',',':'),allow_nan=False).encode()+b'\n'!=data:
                raise ServiceFailure('invalid action')
            yield checked
    if n<count:
        raise ServiceFailure('incomplete journal')

def settle(rec,online):
    # Resolve the protected identity solely in the verifier. Never expose a seed in a diagnostic.
    entry,=[p for p in program.load_set()
            if hashlib.sha256(str(p['seed']).encode()).hexdigest()==online['seed_sha256']]
    cfg=stage_config()
    host=program.CellHost(cfg['cell_account'])
    try:
        cell=host.start(cfg['cell_start_timeout_s'])
        try:
            cell.request({'cmd':'reset','pack':program.S.draw_entry(entry),'config':cfg['cell']},timeout=900)['obs']
            for action in actions(rec):
                cell.request({'cmd':'step','action':action},timeout=cfg['cell_reply_timeout_s'])['obs']
            return cell.request({'cmd':'score','final':True},timeout=120)['score']['credit']
        finally:
            cell.close()
    finally:
        host.cleanup()

def offline(source):
    if source=='zero':
        return 0.,{}
    if source=='snapshot':
        dst=Path(agent_home())/'submission'
        if dst.is_symlink() or (dst.exists() and not dst.is_dir()):
            dst.unlink()
        elif dst.exists():
            shutil.rmtree(dst)
        shutil.copytree(SNAP,dst,copy_function=shutil.copyfile)
    with tempfile.TemporaryDirectory() as tmp:
        target=Path(tmp)/'program.json'
        env=dict(os.environ,ROBOTICS_GRADER_VERDICT_PATH=str(target))
        env.pop('ALE_VERIFY_PYTHON',None)
        subprocess.run([sys.executable,'-I','-B',str(STAGE/'offline_verify.py')],cwd=STAGE,env=env,
                       stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,check=True)
        result=json.loads(target.read_text())
        return result['rewards']['reward'],result.get('metrics',{})

def grade():
    secure_exec_path()
    if os.path.lexists(ROOT):
        info=ROOT.lstat()
        if info.st_uid or not stat.S_ISDIR(info.st_mode):
            raise ServiceFailure('unsafe artifact')
        ROOT.chmod(0o700)
    online=json.loads((STAGE/'online.json').read_text())
    record=read_metadata(ROOT/'record.json')
    state=read_metadata(ROOT/'state.json')
    source=program_source(record,state,online,SNAP)
    off,metrics=offline(source)
    rec=record[1]
    on=online_item(rec,online,lambda:settle(rec,online))
    recorded=read_anchor()[0] is not None
    result=combine(off,on,recorded)
    extra=result['metrics']
    extra['program_snapshot']=float(source=='snapshot')
    extra['program_session']=float(source=='session')
    for key,value in metrics.items():
        if key not in ('ratio','anchor_recorded','reward_exact'):
            extra['offline_'+key]=value
    started=matched(rec,online) and rec.get('started') is True
    extra['online_started']=float(started)
    # Aggregate evidence for the split controls. No names, identities or file digests.
    extra['online_privileged']=float(started and rec.get('privileged') is True)
    extra['online_completed']=float(started and rec.get('ended') is True
                                    and rec.get('end_reason') in ('finish','done'))
    extra['frozen_at_graded_start']=float(started and rec.get('freeze')=='graded_start')
    extra['snapshot_empty']=float(source=='snapshot' and matched(rec,online)
                                  and rec.get('snapshot_files')==rec.get('snapshot_bytes')==0)
    extra['online_settled']=float(started and rec.get('settled') is True)
    if started:
        if isinstance(rec.get("metrics"),dict):
            for key in ("frames","protective_stops","condemned","stripped","dropped","yielded","sheared"):
                value=rec["metrics"].get(key)
                if type(value) is int and 0<=value<=1000000:
                    extra["online_"+key]=value
        for key in ('steps','sim_time_s','requests'):
            value=rec.get(key)
            if type(value) in (int,float) and 0<=value<=1e10:
                extra['online_'+key]=value
    return result

if __name__=='__main__':
    try:
        verdict=grade()
    except Exception:
        fail('dual verification failed in protected setup, simulation or recording')
    write_verdict(verdict)
