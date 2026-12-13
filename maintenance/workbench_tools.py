"""Local-only tools. No installed plug-in code, credentials or project documents are executed here."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time
import workbench_runtime as w
import workbench_packages as packages
from workbench_library import INVALID, boundary

DEFAULTS={'reader':dict(favorites=[],recent=[],font=16,remember=True),'drafts':dict(items=[])}
PROBE_FILES=('kit_probe.py','capture_preview.py','preview_media.py','win_video.py')


def clean_text(value,limit):
    return isinstance(value,str) and len(value)<=limit and '\0' not in value


def validate(key, value):
    if key not in DEFAULTS or not isinstance(value,dict) or set(value)!=set(DEFAULTS[key]):
        raise ValueError('Invalid workspace data')
    if key=='reader':
        if type(value['font']) is not int or not 14<=value['font']<=22 or type(value['remember']) is not bool:
            raise ValueError('Invalid reader settings')
        for name,cap in [('favorites',120),('recent',20)]:
            if not isinstance(value[name],list) or len(value[name])>cap:raise ValueError('Reading list is full')
            anchors=set()
            for row in value[name]:
                if (not isinstance(row,dict) or set(row)!={'anchor','ratio'} or not clean_text(row['anchor'],350)
                    or not re.fullmatch(r'[\w.-]+',row['anchor']) or type(row['ratio']) is not int or not 0<=row['ratio']<=10000
                    or row['anchor'] in anchors):
                    raise ValueError('Invalid reading position')
                anchors.add(row['anchor'])
    else:
        if not isinstance(value['items'],list) or len(value['items'])>40:raise ValueError('Draft list is full')
        for item in value['items']:
            if (not isinstance(item,dict) or set(item)!={'task','text','time'} or type(item['task']) is not int
                or not 0<=item['task']<6 or not clean_text(item['text'],6000) or not item['text'].strip()
                or type(item['time']) is not int or not 0<=item['time']<10**13):
                raise ValueError('Invalid draft')
    return value


def profile(area,key):
    if key not in DEFAULTS:raise ValueError('Unknown record')
    path=w.relative(area,'workbench/'+key+'.json')
    if not path.exists():return dict(value=DEFAULTS[key],fingerprint='new')
    raw=w.read_bytes(path)
    if len(raw)>1200000:raise ValueError('Workspace record exceeds limit')
    value=validate(key,json.loads(raw.decode('utf-8-sig'),object_pairs_hook=w.unique))
    return dict(value=value,fingerprint=w.sha(raw))


def store(area,key,request):
    if set(request)!={'value','expected'}:raise ValueError('Required record and fingerprint')
    data=w.encode(validate(key,request['value']))
    if len(data)>1200000:raise ValueError('Workspace record exceeds limit')
    with w.lock(area):
        current=profile(area,key)
        if current['fingerprint']!=request['expected']:return 409,current
        if request['value']!=current['value']:
            label=key
            if (key=='reader' and request['value']['recent'] and current['fingerprint']!='new'
                and all(request['value'][k]==current['value'][k] for k in ('favorites','font','remember'))):
                label='reader-progress'
            w.commit_files(area,{w.relative(area,'workbench/'+key+'.json'):data},label)
        return 200,profile(area,key)


def activity(area):
    """Read a deliberately redacted handoff. Never return leases, undo ids, paths, or project text."""
    tasks=[]
    root=w.relative(area,'activity/edits')
    for folder in root.iterdir() if root.is_dir() else []:
        if not re.fullmatch(r'[a-f0-9]{64}',folder.name):continue
        try:
            for f in w.ordinary(folder).glob('*.json'):
                if not re.fullmatch(r'[a-f0-9]{24}',f.stem) or w.ordinary(f).stat().st_size>24000:continue
                try:row=w.read_json(f)
                except INVALID:continue
                if not isinstance(row,dict):continue
                if (row.get('kind')!='letsgal-edit-v1' or row.get('id')!=f.stem or row.get('project')!=folder.name
                    or row.get('phase') not in ('claimed','prepared','verified','held','closed')
                    or type(row.get('updated')) is not int or not 0<=row['updated']<10**10
                    or not clean_text(row.get('label'),100) or not clean_text(row.get('note'),380)):continue
                expired=(row['phase'] in ('claimed','prepared') and
                         (type(row.get('until')) is not int or row['until']<=time.time()))
                tasks.append(dict(id=row['id'],project=folder.name[:12],phase=row['phase'],updated=row['updated'],expired=expired,
                                  label=row['label'],note=row['note']))
        except INVALID:
            continue
    return dict(tasks=sorted(tasks,key=lambda i:-i['updated'])[:30])


def diagnostics(area):
    from workbench_install import marker
    issues=[]
    with boundary(issues,'workbench/appearance.json'):
        from workbench_server import appearance
        appearance(area)
    for key in DEFAULTS:
        with boundary(issues,'workbench/'+key+'.json'):profile(area,key)
    library=packages.library(area,issues=issues)
    receipt=marker(area) or {}
    result=dict(kit=receipt.get('version'),revision=receipt.get('revision'),python=sys.version.split()[0],
                runtime='portable' if sys.flags.isolated else 'system',issues=issues,
                mounts=len(library['items']),documents=sum(len(r['documents']) for r in library['items']),
                skill='unknown',studio='unchecked',review='unknown')
    with boundary(issues,'workbench/current'):
        for name in PROBE_FILES:
            if w.sha(w.read_bytes(w.relative(area,'workbench/current/probe/'+name)))!=receipt.get('probe',{}).get(name):
                raise ValueError('Probe checksum')
        result['review']='verified'
    with boundary(issues,'installer-state.json'):
        skill,_=installed(area)
        if skill:
            meta=w.read_json(w.relative(skill,'.install-receipt.json'))
            if (meta['skill']!='letsgal-authoring' or meta['owner']!='letsgal-authoring-kit'
                or meta['channel'] not in ('stable','beta')):raise ValueError('Invalid installation')
            payload={i['path']:i['sha256'] for i in meta['files']}
            w.checked_files(skill,payload)
            current=all(w.sha(w.read_bytes(w.relative(skill,name)))==digest for name,digest in payload.items())
            result.update(skill='verified' if current else 'changed',channel=meta['channel'],
                          version=w.token(meta['version'],True),skill_revision=w.token(meta['revision'],True))
    return result


def installed(area):
    state=w.relative(area,'installer-state.json')
    settings=w.read_json(state) if state.exists() else {}
    candidates=[]
    if settings.get('Harness')=='Manual' and settings.get('SkillsDirectory'):
        location=Path(settings['SkillsDirectory'])
        if location.is_absolute() and not location.drive.startswith('\\'):candidates.append(location)
    if area==Path.home()/'.letsgal-authoring':
        if os.environ.get('CODEX_HOME'):candidates.append(Path(os.environ['CODEX_HOME'])/'skills')
        candidates.extend(Path.home()/x/'skills' for x in ('.codex','.agents','.claude','.cursor','.github','.copilot','.dsh'))
    for folder in candidates:
        if not folder.is_absolute() or folder.drive.startswith('\\'):continue
        location=w.relative(folder,'letsgal-authoring')
        if w.relative(location,'.install-receipt.json').is_file():
            return location,folder.parent if folder.name=='skills' else None
    return None,None


def probe(area, studio=False):
    """Explicit test only. Run the packaged helper, never an uploaded or installed script."""
    status=diagnostics(area)
    if status['review']!='verified':raise ValueError('请先从完整包修复诊断助手。')
    _,home=installed(area)
    folder=w.relative(area,'workbench/current/probe')
    env=os.environ.copy()
    if home and not env.get('CODEX_HOME') and (home/'config.toml').is_file():
        env['CODEX_HOME']=str(home)
    cmd=[sys.executable,'-I','-B','-X','utf8',str(folder/'kit_probe.py')]
    if studio:cmd.append('--studio')
    try:
        run=subprocess.run(cmd,cwd=folder,env=env,stdin=subprocess.DEVNULL,capture_output=True,timeout=18,
            creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        if run.returncode or len(run.stdout)>12000:raise ValueError('请核对运行库和本机连接。')
        return json.loads(run.stdout.decode('utf-8'),object_pairs_hook=w.unique)
    except subprocess.TimeoutExpired:
        raise ValueError('连接超时，请在 Studio 检查本机 MCP。') from None
