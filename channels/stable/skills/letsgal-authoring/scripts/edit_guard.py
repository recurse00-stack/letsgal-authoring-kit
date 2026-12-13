"""Cooperative edit claims for multiple local agents. No MCP, project or network writes.

Numbers and strings in the readback must match exactly. The host revision remains
authoritative. An expired claim is still a conflict until its result is checked.
"""
import argparse
from contextlib import contextmanager
from decimal import Decimal
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import time

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
from check_edit import load
from check_project import pairs

TASK=re.compile('[0-9a-f]{24}')
HASH=re.compile('[0-9a-f]{64}')


class Stop(Exception):
    pass


def digest(text):
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def canonical(value):
    if isinstance(value,dict):
        return '{'+','.join(json.dumps(k)+':'+canonical(value[k]) for k in sorted(value))+'}'
    if isinstance(value,list):return '['+','.join(map(canonical,value))+']'
    if isinstance(value,Decimal):return str(value)
    return json.dumps(value,ensure_ascii=False,allow_nan=False)


def snapshot(file):
    if not file:raise Stop('NEED_COMPLETE_READBACK')
    return digest(canonical(load(file)))


def ordinary(path):
    if not path:raise Stop('NEED_PATH')
    path=Path(os.path.abspath(path))
    for item in (path,*path.parents):
        try:info=item.lstat()
        except FileNotFoundError:continue
        if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&0x400:
            raise Stop('LINK_UNSUPPORTED')
    return path


def read(path):
    path=ordinary(path)
    if not path.is_file() or path.stat().st_size>24000:raise Stop('INVALID_EDIT_RECORD')
    return json.loads(path.read_text('utf-8'),object_pairs_hook=pairs)


def save(path,value,replace=False):
    path=ordinary(path)
    raw=json.dumps(value,ensure_ascii=False,indent=2).encode('utf-8')
    if len(raw)>24000:raise Stop('RECORD_LIMIT')
    if not replace:
        with path.open('xb') as out:out.write(raw)
    else:
        temp=path.with_name('.'+secrets.token_hex(8)+'.tmp')
        try:
            with temp.open('xb') as out:
                out.write(raw);out.flush();os.fsync(out.fileno())
            os.replace(temp,path)
        finally:
            if temp.exists():temp.unlink()
    if path.read_bytes()!=raw:raise Stop('READBACK_FAILED')


@contextmanager
def exclusive(folder):
    """Kernel lock, released even on crash. The zero-data gate never indicates ownership."""
    folder.mkdir(parents=True,exist_ok=True)
    with ordinary(folder/'.gate').open('a+b') as gate:
        if os.name=='nt':
            import msvcrt
            gate.seek(0)
            msvcrt.locking(gate.fileno(),msvcrt.LK_LOCK,1)
        else:
            import fcntl
            fcntl.flock(gate,fcntl.LOCK_EX)
        try:yield
        finally:
            if os.name=='nt':
                gate.seek(0);msvcrt.locking(gate.fileno(),msvcrt.LK_UNLCK,1)
            else:fcntl.flock(gate,fcntl.LOCK_UN)


def coordinates(project,scope):
    if not re.fullmatch(r'[A-Za-z0-9_.-]{1,150}',project) or project in ('.','..'):raise Stop('CHECK_PROJECT_ID')
    if scope=='*':return digest(project.casefold()),[]
    parts=scope.casefold().split('/')
    if not 1<=len(parts)<=10 or any(not re.fullmatch(r'[\w.-]{1,160}',v) or v in ('.','..') for v in parts):
        raise Stop('CHECK_STABLE_SCOPE')
    return digest(project.casefold()),[digest(k) for k in parts]


def overlaps(a,b):
    return a[:min(len(a),len(b))]==b[:min(len(a),len(b))]


def records(folder,project):
    jobs={}
    for file in folder.glob('*.json'):
        item=read(file)
        if (not TASK.fullmatch(file.stem) or item.get('kind')!='letsgal-edit-v1'
                or item.get('id')!=file.stem or item.get('project')!=project
                or item.get('phase') not in ('claimed','prepared','held','verified','closed')
                or not isinstance(item.get('parts'),list) or any(not HASH.fullmatch(k) for k in item['parts'])
                or not all(HASH.fullmatch(item[k]) for k in ('base','revision','owner'))
                or type(item['until']) is not int):
            raise Stop('INVALID_EDIT_RECORD')
        jobs[item['id']]=item
    return jobs


def compare(job,now,rev):
    if job.get('goal')==now:return 'already-applied'
    if job['base']==now:return 'unchanged' if job['revision']==rev else 'revision-changed'
    return 'different-or-partial'


def fields(args):
    result={}
    for key,limit in [('note',380),('label',100)]:
        s=getattr(args,key)
        if s is None:continue
        if len(s)>limit or re.search(r'[\x00-\x1f]|[a-zA-Z]:[\\/]|[/\\]{2}|\b(?:token|password|authorization)\s*[:=]',s,re.I):
            raise Stop('USE_SHORT_NONPRIVATE_NOTE')
        result[key]=s
    return result


def output(job,clock):
    return dict(task=job['id'],phase=job['phase'],expired=clock>=job['until'],updated=job['updated'],
                outcome=job.get('outcome','unknown'))


def locate(args):
    """Match a task against a freshly read local index, without recovering or returning the original IDs."""
    project,_=coordinates(args.project,'*')
    if not args.task or not TASK.fullmatch(args.task):raise Stop('CHECK_TASK_AND_SCOPE')
    folder=ordinary(args.area/'activity'/'edits'/project)
    if not folder.is_dir():raise Stop('CHECK_TASK_AND_SCOPE')
    job=records(folder,project).get(args.task)
    if not job:raise Stop('CHECK_TASK_AND_SCOPE')
    if not job['parts']:return dict(status='located',scope='whole-project')
    if not args.index:raise Stop('NEED_CURRENT_INDEX')
    data=load(args.index)
    if data.get('projectId') not in (None,args.project):raise Stop('INDEX_PROJECT_MISMATCH')
    candidates=[]
    if 'chapters' in data:
        for i,chapter in enumerate(data['chapters']):
            if not isinstance(chapter.get('id'),str):raise Stop('CHECK_STABLE_SCOPE')
            for j,fragment in enumerate(chapter.get('fragments',[])):
                if not isinstance(fragment.get('id'),str):raise Stop('CHECK_STABLE_SCOPE')
                candidates.append(('story/'+chapter['id']+'/'+fragment['id'],dict(chapter_index=i,fragment_index=j)))
    if 'scopes' in data:
        if not isinstance(data['scopes'],list):raise Stop('NEED_CURRENT_INDEX')
        candidates.extend((scope,dict(scope_index=i)) for i,scope in enumerate(data['scopes']))
    hits=[at for scope,at in candidates if coordinates(args.project,scope)[1]==job['parts']]
    if len(hits)!=1:raise Stop('NO_UNIQUE_SCOPE_MATCH')
    return dict(status='located',**hits[0])


def operate(args,clock=None):
    if args.action=='locate':return locate(args)
    if not args.scope:raise Stop('CHECK_STABLE_SCOPE')
    project,parts=coordinates(args.project,args.scope)
    folder=ordinary(args.area/'activity'/'edits'/project)
    mode=args.action
    if mode=='status' and not folder.exists():return dict(status='free',tasks=[])
    if not 30<=args.ttl<=1800:raise Stop('TTL_30_TO_1800')
    metadata=fields(args)
    if mode in ('claim','prepare','verify','resume','inspect','settle'):
        current=snapshot(args.now)
        if not args.revision or len(args.revision)>1024:raise Stop('NEED_CURRENT_HOST_REVISION')
        revision=digest(args.revision)
    if mode=='prepare':goal=snapshot(args.plan)
    with exclusive(folder):
        clock=int(time.time()) if clock is None else clock
        jobs=records(folder,project)
        matches={k:v for k,v in jobs.items() if overlaps(parts,v['parts'])}
        unresolved={k:v for k,v in matches.items() if v['phase'] not in ('closed','verified')}
        if mode=='status':
            return dict(status='occupied' if unresolved else 'free',tasks=[output(v,clock) for v in matches.values()])
        if mode=='claim':
            if unresolved:return dict(status='conflict',tasks=[output(v,clock) for v in unresolved.values()])
            job=dict(kind='letsgal-edit-v1',project=project,parts=parts,id=secrets.token_hex(12),phase='claimed',
                     base=current,revision=revision,created=clock,note='',label='')
        elif mode in ('inspect','resume','settle'):
            job=matches.get(args.task)
            if not job or job['parts']!=parts:raise Stop('CHECK_TASK_AND_SCOPE')
            result=compare(job,current,revision)
            if mode=='inspect':
                return dict(status='checked',**output(job,clock),comparison=result)
            if job['phase'] in ('closed','verified'):raise Stop('ALREADY_FINISHED')
            if job['phase']!='held' and clock<job['until']:raise Stop('STILL_OCCUPIED')
            if mode=='settle':
                if result=='already-applied':
                    job.update(phase='verified',outcome=result)
                elif args.reviewed:
                    job.update(phase='closed',outcome='reviewed-no-replay')
                else:raise Stop('REVIEW_HISTORY_FIRST')
            else:
                if result!='unchanged' or job.get('goal') or not args.reviewed:raise Stop('CHECK_HISTORY_NO_REPLAY')
                job.update(phase='claimed')
        else:
            proof=read(args.lease)
            job=matches.get(proof['task'])
            if not job or not secrets.compare_digest(job['owner'],digest(proof['key'])) or job['parts']!=parts:
                raise Stop('LEASE_OR_SCOPE_MISMATCH')
            if job['phase'] not in ('claimed','prepared') or clock>=job['until']:raise Stop('RECHECK_INACTIVE_LEASE')
            if mode=='prepare':
                if job['phase']!='claimed':raise Stop('UNCERTAIN_DO_NOT_REPEAT')
                if current!=job['base'] or revision!=job['revision']:raise Stop('BASE_CHANGED')
                if current==goal:raise Stop('NO_CHANGE_NEEDED')
                job.update(phase='prepared',goal=goal)
            elif mode=='verify':
                if job['phase']!='prepared':raise Stop('NEED_PLAN_FIRST')
                result=compare(job,current,revision)
                if result!='already-applied':return dict(status='conflict',comparison=result,**output(job,clock))
                job.update(phase='verified',outcome=result)
            elif mode=='hold':
                job.update(phase='held')
            elif mode!='renew':raise Stop('UNKNOWN_ACTION')
        if mode in ('claim','resume'):
            lease=ordinary(args.lease)
            if lease.is_relative_to(folder) or lease.exists():raise Stop('NEED_FRESH_PRIVATE_LEASE_FILE')
            secret=secrets.token_hex(32)
            save(lease,dict(task=job['id'],key=secret))
            job['owner']=digest(secret)
        job.update(metadata,updated=clock,until=clock+args.ttl if job['phase'] in ('claimed','prepared') else clock)
        save(folder/(job['id']+'.json'),job,mode!='claim')
        return dict(status='ok',**output(job,clock))


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['status','claim','renew','prepare','verify','hold','inspect','resume','settle','locate'])
    p.add_argument('--area',type=Path,default=Path.home()/'.letsgal-authoring')
    p.add_argument('--project',required=True,help='Exact host project ID')
    p.add_argument('--scope',help='Stable hierarchy of IDs, or * for the entire project. Required except for locate.')
    p.add_argument('--index',type=Path,help='Current story outline or explicit scope list. For locate only.')
    p.add_argument('--now',type=Path,help='Current complete JSON scope outside the project')
    p.add_argument('--revision',help='Opaque revision returned by the current read')
    p.add_argument('--plan',type=Path,help='Complete expected scope after this one operation')
    p.add_argument('--lease',type=Path,help='Exclusive private file in a task scratch directory')
    p.add_argument('--task')
    p.add_argument('--ttl',type=int,default=600)
    p.add_argument('--label');p.add_argument('--note')
    p.add_argument('--reviewed',action='store_true',help='After verifying operation history and current result')
    try:result=operate(p.parse_args(argv))
    except Stop as e:result=dict(status='blocked',reason=str(e))
    except (ValueError,KeyError,TypeError,OSError,AttributeError,RecursionError,OverflowError):
        result=dict(status='blocked',reason='CHECK_CLAIM_FILES_OR_INPUT')
    print(json.dumps(result,ensure_ascii=False))
    return int(result['status'] in ('blocked','conflict','occupied'))


if __name__=='__main__':raise SystemExit(main())
