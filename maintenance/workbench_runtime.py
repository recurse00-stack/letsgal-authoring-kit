"""Local optional-package registry and offline Wiki. Python 3.10+, standard library."""
import argparse
from contextlib import contextmanager, nullcontext
import copy
import hashlib
import html
import json
import os
from pathlib import Path, PurePosixPath
import re
import stat
import time
import uuid
from urllib.parse import urlsplit, unquote

SCHEMA = 1
MAX_BYTES = 20000000
ID = re.compile(r'[a-z0-9][a-z0-9._-]{0,199}')
VERSION = re.compile(r'[A-Za-z0-9][A-Za-z0-9._-]{0,79}')

def ordinary(path):
    path = Path(os.path.abspath(path))
    for part in (path, *path.parents):
        # lstat also identifies a dangling link. Never follow it to test existence.
        try:
            s = part.lstat()
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(s.st_mode) or getattr(s, 'st_file_attributes', 0) & 0x400:
            raise ValueError('Linked paths are not supported: ' + str(part))
    return path

def token(value, version=False):
    if not isinstance(value, str) or not (VERSION if version else ID).fullmatch(value) or value.endswith('.'):
        raise ValueError('Invalid package ID or version')
    if value.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(10)],*[f'LPT{i}' for i in range(10)]}:
        raise ValueError('Reserved path name')
    return value

def relative(root, name):
    if not isinstance(name, str) or ':' in name or '\\' in name:
        raise ValueError('Invalid relative path')
    parts = PurePosixPath(name).parts
    if not parts or name.startswith('/') or '..' in parts or '/'.join(parts) != name:
        raise ValueError('Path must stay inside its package')
    for part in parts:
        if part.endswith(('.', ' ')) or part.split('.')[0].upper() in {'CON','PRN','AUX','NUL',*[f'COM{i}' for i in range(10)],*[f'LPT{i}' for i in range(10)]}:
            raise ValueError('Invalid Windows path component')
    # The full path check includes the root and every parent, even for a new file.
    root = Path(os.path.abspath(root))
    result = ordinary(root.joinpath(*parts))
    if not result.is_relative_to(root): raise ValueError('Path escaped package')
    return result

def sha(data): return hashlib.sha256(data).hexdigest()

def read_bytes(path):
    path = ordinary(path)
    try:
        info = path.lstat()
    except FileNotFoundError:
        raise ValueError('Missing or oversized file: '+str(path)) from None
    if not stat.S_ISREG(info.st_mode) or getattr(info,'st_file_attributes',0) & 0x400 or info.st_size > MAX_BYTES:
        raise ValueError('Missing or oversized file: '+str(path))
    return path.read_bytes()

def unique(pairs):
    value = {}
    for key, item in pairs:
        if key in value: raise ValueError('Duplicate JSON key: '+key)
        value[key] = item
    return value

def read_json(path): return json.loads(read_bytes(path).decode('utf-8-sig'), object_pairs_hook=unique)
def encode(value): return (json.dumps(value, ensure_ascii=False, indent=2)+'\n').encode('utf-8')

def file_map(root):
    root = ordinary(root)
    if not root.is_dir(): raise ValueError('Missing payload directory')
    result = {}
    for path in sorted(root.rglob('*')):
        ordinary(path)
        if path.is_file(): result[path.relative_to(root).as_posix()] = sha(read_bytes(path))
    return result

def checked_files(root, files):
    if not isinstance(files, dict) or not files: raise ValueError('Missing file manifest')
    folded = set()
    for name, digest in files.items():
        relative(root, name)
        if name.casefold() in folded or not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}',digest):
            raise ValueError('Invalid or duplicate file manifest')
        folded.add(name.casefold())
    return files

def validate_meta(value, sections=('references','skills')):
    if not isinstance(value,dict):raise ValueError('Invalid package metadata')
    token(value.get('id')); token(value.get('version'), True)
    for key, limit in [('revision',100),('title',200),('summary',1000)]:
        if not isinstance(value.get(key),str) or not value[key].strip() or len(value[key]) > limit:
            raise ValueError('Invalid '+key)
    if value.get('section') not in sections: raise ValueError('Invalid Wiki section')

def validate_navigation(value, documents):
    """Optional reading navigation; it never changes AI package selection."""
    if value is None:return
    if not isinstance(value,dict) or set(value)-{'intro','start','groups'}:raise ValueError('Invalid Wiki navigation')
    ids={d['id'] for d in documents}
    for key,limit in [('intro',1000),('start',61)]:
        if key in value and (not isinstance(value[key],str) or not value[key].strip() or len(value[key])>limit):raise ValueError('Invalid navigation '+key)
    if 'start' in value and value['start'] not in ids:raise ValueError('Navigation start document is missing')
    groups=value.get('groups',[])
    if not isinstance(groups,list) or len(groups)>20:raise ValueError('Invalid navigation groups')
    seen=set()
    for group in groups:
        if not isinstance(group,dict) or set(group)-{'title','summary','documents'}:raise ValueError('Invalid navigation group')
        if not isinstance(group.get('title'),str) or not 0<len(group['title'].strip())<=120:raise ValueError('Invalid group title')
        if 'summary' in group and (not isinstance(group['summary'],str) or len(group['summary'])>400):raise ValueError('Invalid group summary')
        members=group.get('documents')
        if not isinstance(members,list) or not 1<=len(members)<=50:raise ValueError('Missing group documents')
        for entry in members:
            if not isinstance(entry,str) or entry not in ids or entry in seen:raise ValueError('Missing or repeated navigation document')
            seen.add(entry)

def audience_fields(doc):
    """Audience affects reading only. Preserve the original shape for legacy documents."""
    if 'audience' not in doc:
        return {}
    if doc['audience'] not in ('creator', 'shared', 'ai'):
        raise ValueError('Invalid Wiki audience')
    return {'audience': doc['audience']}


def validate_library(value, meta):
    if not isinstance(value,dict) or value.get('schema')!=1 or value.get('kind')!='letsgal-wiki-library' or not isinstance(value.get('items'),list) or len(value['items'])!=1:
        raise ValueError('A package must provide exactly one Wiki item')
    item=value['items'][0]
    if not isinstance(item,dict):raise ValueError('Invalid Wiki item')
    for key in ('id','version','revision','title','summary','section'):
        if item.get(key)!=meta[key]: raise ValueError('Wiki identity differs: '+key)
    uid='ext-'+sha(json.dumps([item[k] for k in ('section','id','version','revision')],ensure_ascii=False).encode())[:16]
    if item.get('uid')!=uid or item.get('status')!='available': raise ValueError('Invalid Wiki identity/status')
    docs=item.get('documents')
    if not isinstance(docs,list) or not 1<=len(docs)<=50: raise ValueError('Missing Wiki documents')
    seen=set()
    for doc in docs:
        if not isinstance(doc,dict) or not isinstance(doc.get('id'),str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,60}',doc['id']) or doc['id'] in seen:
            raise ValueError('Invalid/duplicate document ID')
        seen.add(doc['id'])
        audience_fields(doc)
        if not isinstance(doc.get('title'),str) or not doc['title'].strip() or len(doc['title'])>200 or not isinstance(doc.get('html'),str) or len(doc['html'])>1000000:
            raise ValueError('Invalid Wiki document')
    if 'navigation' in item:
        if item['navigation'] is None:raise ValueError('Invalid Wiki navigation')
        validate_navigation(item['navigation'],docs)
    return item

def load_state(area, package_id):
    path=relative(area,'addons/'+token(package_id)+'/state.json')
    value=read_json(path)
    if not isinstance(value,dict):raise ValueError('Invalid addon state')
    if value.get('schema')!=1 or value.get('id')!=package_id or type(value.get('enabled')) is not bool or not isinstance(value.get('versions'),dict) or not value['versions']:
        raise ValueError('Invalid addon state')
    if value.get('selected_version') not in value['versions']: raise ValueError('Selected version is not installed')
    for version, record in value['versions'].items():
        token(version,True)
        validate_meta(dict(record,id=package_id,version=version))
        if record.get('entry')!='SKILL.md': raise ValueError('Unsupported addon entry')
        files=checked_files(path.parent/version,record.get('files'))
        if not {'SKILL.md','wiki-library.json'}<=files.keys(): raise ValueError('Missing addon payload entries')
    return path,value

def collect_legacy(area, overrides=None):
    items=[]
    addons=ordinary(area/'addons')
    if addons.exists():
        for directory in sorted(addons.iterdir()):
            ordinary(directory)
            if not directory.is_dir(): continue
            if overrides and directory.name in overrides:state=overrides[directory.name]
            elif (directory/'state.json').exists():_,state=load_state(area,directory.name)
            else:continue
            for version,record in state['versions'].items():
                meta=dict(record,id=state['id'],version=version)
                if state['enabled']:
                    raw=read_bytes(directory/version/'wiki-library.json')
                    if sha(raw)!=record['files']['wiki-library.json']: raise ValueError('Installed Wiki changed: '+state['id'])
                    item=copy.deepcopy(validate_library(json.loads(raw.decode('utf-8-sig'),object_pairs_hook=unique),meta))
                else:
                    item={k:meta[k] for k in ('id','version','revision','title','summary','section')}
                    item.update(uid='ext-'+sha(json.dumps([meta[k] for k in ('section','id','version','revision')],ensure_ascii=False).encode())[:16],status='paused',documents=[])
                item['selected']=state['enabled'] and version==state['selected_version']
                items.append(item)
    if len(items)>200: raise ValueError('Too many registered Wiki versions')
    return {'schema':1,'kind':'letsgal-wiki-library','items':items}

def collect(area, overrides=None, staged=None, progress=None, issues=None):
    # Older standalone installers can still carry this single-file runtime.
    try:
        from workbench_packages import library
    except ModuleNotFoundError as error:
        if error.name != 'workbench_packages': raise
        # Prefer the installed main registry when an optional installer runs alone.
        installed=relative(area,'workbench/workbench_packages.py')
        if relative(area,'workbench/current/edition.json').is_file():
            installed=relative(area,'workbench/current/workbench_packages.py')
            if not installed.is_file():raise ValueError('Protected workbench helper missing')
        if not installed.exists():return collect_legacy(area, overrides)
        import sys
        sys.path.insert(0,str(installed.parent))
        from workbench_packages import library
    normalized={('addon/'+k if '/' not in k else k):v for k,v in (overrides or {}).items()}
    if progress or issues is not None:
        # A separately shipped single-file runtime may find older installed helpers.
        import inspect
        parameters=inspect.signature(library).parameters
        optional={k:v for k,v in (('progress',progress),('issues',issues)) if k in parameters}
        if 'issues' not in parameters and relative(area,'workbench/current/edition.json').exists():
            raise ValueError('Protected workbench helper mismatch')
        return library(area, normalized, staged, **optional)
    return library(area, normalized, staged)

def inject(base, library):
    pattern=r'(<script id="wiki-data" type="application/json">)(.*?)(</script>)'
    match=re.search(pattern,base,re.S)
    if not match: raise ValueError('Main Wiki data slot not found')
    value=json.loads(match[2]); value['library']=library; value['local']=True
    payload=json.dumps(value,ensure_ascii=False).replace('&','\\u0026').replace('<','\\u003c').replace('>','\\u003e')
    return base[:match.start(2)]+payload+base[match.end(2):]

@contextmanager
def lock(area):
    area=ordinary(area)
    if area.parent==area:raise ValueError('User area cannot be a drive root')
    area.mkdir(parents=True,exist_ok=True)
    path=ordinary(area/'.addon-operation.lock')
    try: stream=path.open('xb')
    except FileExistsError: raise ValueError('Another addon/Wiki operation is active; inspect the existing lock')
    try:
        stream.write(str(os.getpid()).encode());stream.close();yield
    finally:
        stream.close();path.unlink()

def verify_output(path, data):
    if read_bytes(path) != data:
        raise ValueError('Output readback failed')


def write_outputs(area, changed, before, done, parallel):
    # All writes retain the original order. Only readbacks from a large setup can
    # overlap. Drain them before publishing the receipt and before any rollback.
    pool = nullcontext(None)
    if parallel:
        from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
        pool = ThreadPoolExecutor(max_workers=4, thread_name_prefix='WikiReadback')
    with pool as reader:
        pending = set()
        for path,data in changed.items():
            if path == area/'workbench/current/edition.json':
                for job in pending:
                    job.result()
                pending.clear()
            if len(pending) >= 4:
                ready,pending = wait(pending,return_when=FIRST_COMPLETED)
                for job in ready:
                    job.result()
            if (read_bytes(path) if path.exists() else None)!=before[path]:raise ValueError('File changed during operation')
            path.parent.mkdir(parents=True,exist_ok=True)
            temp=path.with_name('.'+path.name+'.'+uuid.uuid4().hex+'.tmp')
            try:
                with temp.open('xb') as out:out.write(data)
                os.replace(temp,path)
                done.append(path)
            finally:
                if temp.exists():temp.unlink()
            if reader:
                pending.add(reader.submit(verify_output,path,data))
            else:
                verify_output(path,data)
        for job in pending:
            job.result()


def commit_files(area, changes, label):
    """Back up exact prior bytes, replace files atomically, restore all on failure."""
    area=ordinary(area)
    changes={ordinary(p):data for p,data in changes.items()}
    for path in changes:
        if not path.is_relative_to(area): raise ValueError('Managed output escaped user area')
    changed={p:data for p,data in changes.items() if not p.exists() or read_bytes(p)!=data}
    if not changed:return {'status':'verified-unchanged','backup':None,'changed':0}
    before={p:read_bytes(p) if p.exists() else None for p in changed}
    backup=None
    # Repeated background scroll samples share a daily snapshot. Explicit edits
    # and the first sample of the day always retain an independent recovery set.
    sampled=(label=='reader-progress' and set(before)=={area/'workbench/reader.json'}
             and any(relative(area,'backups').glob(time.strftime('%Y%m%d')+'-*-reader-progress/recovery.json')))
    if not sampled:
        backup=relative(area,'backups/'+time.strftime('%Y%m%d-%H%M%S')+'-'+uuid.uuid4().hex[:8]+'-'+label)
        backup.mkdir(parents=True)
        for path,data in before.items():
            if data is not None:
                dest=backup/path.relative_to(area);dest.parent.mkdir(parents=True,exist_ok=True);dest.write_bytes(data)
        (backup/'recovery.json').write_bytes(encode({'previous':{str(p.relative_to(area)):None if d is None else sha(d) for p,d in before.items()}}))
    done=[]
    try:
        write_outputs(area,changed,before,done,label=='workbench-setup' and len(changed)>=12)
    except Exception:
        for path in reversed(done):
            if before[path] is None:path.unlink()
            else:
                temp=path.with_name('.'+path.name+'.restore-'+uuid.uuid4().hex)
                temp.write_bytes(before[path]);os.replace(temp,path)
        raise
    return {'status':'changed','backup':str(backup) if backup else None,'changed':len(changed)}

def runtime_files(source):
    """Use the reviewed binary set only in the Windows portable edition."""
    root = relative(source, 'Runtime')
    if not root.exists():
        return {}
    pinned = read_json(relative(source, 'maintenance/runtime-files.json'))
    if pinned['schema'] != 1 or 'python.exe' not in pinned['files']:
        raise ValueError('Runtime inventory missing')
    data = {}
    for name,digest in pinned['files'].items():
        payload = read_bytes(relative(root, name))
        if sha(payload) != digest:
            raise ValueError('Runtime checksum mismatch')
        data[name] = payload
    if set(file_map(root)) != set(data):
        raise ValueError('Unexpected files in the runtime')
    return data


def prepared_cache(area, base, library):
    """Re-read the registered sources. Never trust a timestamp to detect user edits."""
    path = relative(area,'workbench/MANUAL.html')
    receipt = relative(area,'workbench/page-cache.json')
    key = sha(b'v1\0' + base + b'\0' + encode(library))
    if path.is_file() and receipt.is_file():
        previous = read_bytes(path)
        if read_bytes(receipt) == encode({'input':key,'output':sha(previous)}):
            return {path:previous},True
    page = inject(base.decode('utf-8-sig'),library).encode('utf-8')
    if len(page)>MAX_BYTES:
        raise ValueError('Combined Wiki exceeds the 20 MB reading limit')
    return {path:page,receipt:encode({'input':key,'output':sha(page)})},False


def refresh_changes(area, base=None, overrides=None, staged=None, progress=None):
    base_path=relative(area,'workbench/MANUAL.base.html')
    if base is None:
        if not base_path.exists():return {},{'status':'pending','reason':'Main workbench is not installed'}
        base=read_bytes(base_path)
    if progress: progress('registry')
    issues=[]
    library=collect(area,overrides,staged,progress=progress,issues=issues)
    if len(encode(library))*6+len(base)>MAX_BYTES:
        try:from workbench_library import limit
        except ModuleNotFoundError as error:
            if error.name!='workbench_library' or relative(area,'workbench/current/edition.json').exists():raise
        else:limit(library,base,issues,overrides or {})
    if staged and any(i['key']=='workbench/libraries' or i['reason']=='limit' for i in issues):
        if any(p.parent.name=='libraries' for p in staged):
            raise ValueError('Cannot verify library update. Preserved the existing files.')
    if progress: progress('index')
    changes,cached=prepared_cache(area,base,library)
    return changes,{'status':'ready','issues':issues,'cached':cached,'items':len(library['items']),'documents':sum(len(i['documents']) for i in library['items']),'path':str(area/'workbench/MANUAL.html')}

def refresh(area, progress=None):
    with lock(area):
        changes={}
        if relative(area,'workbench/current/edition.json').exists():
            import sys
            sys.path.insert(0,str(relative(area,'workbench/current')))
            try:from workbench_install import compatibility
            finally:sys.path.pop(0)
            changes=compatibility(ordinary(area))
        pages,report=refresh_changes(area,base=changes.get(ordinary(area)/'workbench/MANUAL.base.html'),progress=progress)
        changes.update(pages)
        if progress: progress('finish')
        report['write']=commit_files(area,changes,'wiki') if changes else None
        return report

def rewrite_document_links(page, replace):
    """Rewrite generated document anchors without changing embedded data or JavaScript."""
    def rewrite(match):
        if match.group('script') is not None:
            return match.group()
        return re.sub(r'\bhref="([^"]*)"',replace,match.group(),flags=re.I)
    return re.sub(r'(?P<script><script\b[^>]*>.*?</script\s*>)|<a\b[^>]*>',rewrite,page,flags=re.I|re.S)


def setup(source,area,install_runtime=False,progress=None):
    source=ordinary(source)
    area=ordinary(area)
    if area==source or area.is_relative_to(source) or source.is_relative_to(area):raise ValueError('User area and public source must not overlap')
    public=base=read_bytes(source/'MANUAL.html')
    linked={};document_changes={}
    def link(match):
        href=html.unescape(match[1]);u=urlsplit(href)
        if u.scheme or u.netloc or not u.path:return match[0]
        file=relative(source,unquote(u.path));destination=file.as_uri()
        if file.is_file():
            key=sha(unquote(u.path).encode())[:24]
            destination='documents/'+key+'.txt'
            linked[destination]=key
            document_changes[relative(area,'workbench/'+destination)]=read_bytes(file)
        return 'href="'+html.escape(destination+('?' + u.query if u.query else '')+('#'+u.fragment if u.fragment else ''),quote=True)+'"'
    base=rewrite_document_links(base.decode('utf-8-sig'),link).encode('utf-8')
    runtime=read_bytes(source/'maintenance/workbench_runtime.py')
    # setup receives the full main bundle, even when invoked through an add-on's
    # copied runtime. Resolve its helpers from that bundle before collecting data.
    import sys
    sys.path.insert(0,str(ordinary(source/'maintenance')))
    with lock(area):
        from workbench_install import incoming, protect, MODULES
        from workbench_library import boundary
        from workbench_personal import seed_changes
        stamp=incoming(source,area)
        seeded={}
        warnings=[]
        with boundary(warnings,'personal/letsgal-personal'):
            pending=seed_changes(area)
            if pending:
                from workbench_personal import library_item
                library_item(area,None,pending)
            seeded=pending
        changes,report=refresh_changes(area,base,staged=seeded,progress=progress)
        report['issues'].extend(x for x in warnings if x not in report['issues'])
        changes.update(seeded)
        changes.update({relative(area,'workbench/MANUAL.base.html'):base,relative(area,'workbench/workbench_runtime.py'):runtime})
        changes.update(document_changes)
        changes[relative(area,'workbench/document-links.json')]=encode(linked)
        for name in MODULES:
            file=source/'maintenance'/name
            if file.exists():changes[relative(area,'workbench/'+name)]=read_bytes(file)
        portable=source/'maintenance/portable.py'
        if portable.is_file():
            changes[relative(area,'workbench/portable.py')]=read_bytes(portable)
        if install_runtime and relative(source,'Runtime').is_dir():
            # Immutable release-specific directory, separate from user documents.
            name='workbench/Runtime-31411-a1'
            target=relative(area,name)
            approved=runtime_files(source)
            if target.exists():
                if file_map(target)!={k:sha(v) for k,v in approved.items()}:
                    raise ValueError('Existing private runtime differs. Preserving it for review.')
            else:
                changes.update({relative(area,name+'/'+k):v for k,v in approved.items()})
        launcher=source/'Open-Workbench.cmd'
        if launcher.exists():changes[relative(area,'workbench/Open-Workbench.cmd')]=read_bytes(launcher)
        protect(area,stamp,changes,public,source)
        if progress: progress('finish')
        report['write']=commit_files(area,changes,'workbench-setup')
        return report

def change_state(area,package_id,version=None,enabled=None,show_when_paused=None,package_type='addon',expected=None):
    try:
        from workbench_packages import change
    except ModuleNotFoundError as error:
        if error.name != 'workbench_packages': raise
    else:
        patch={}
        if version is not None:patch.update(selected_version=version,selection_mode='fixed')
        if enabled is not None:patch['enabled']=enabled
        if show_when_paused is not None:patch['show_when_paused']=show_when_paused
        if patch:return change(area,package_type+'/'+package_id,patch,expected)
        if package_type=='personal':
            from workbench_personal import catalog
            return catalog(area)
        _,value=load_state(area,package_id)
        return {'state':{'status':'verified-unchanged','backup':None,'changed':0},'selected_version':value['selected_version'],'enabled':value['enabled']}
    with lock(area):
        path,value=load_state(area,package_id)
        if version is not None:
            if version not in value['versions']:raise ValueError('Requested version is not installed')
            value['selected_version']=version
        if enabled is not None:value['enabled']=enabled
        changes,report=refresh_changes(area,overrides={package_id:value})
        changes[path]=encode(value)
        result=commit_files(area,changes,'addon-state')
        return {'state':result,'wiki':report,'selected_version':value['selected_version'],'enabled':value['enabled']}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    commands=parser.add_subparsers(dest='command',required=True)
    for name in ('refresh','setup','state'):
        p=commands.add_parser(name);p.add_argument('--user-area',type=Path,required=True)
        if name=='setup':
            p.add_argument('--source',type=Path,required=True)
            p.add_argument('--install-runtime',action='store_true')
        if name=='state':
            p.add_argument('--id',required=True);p.add_argument('--version');p.add_argument('--enabled',choices=['yes','no'])
            p.add_argument('--show-when-paused',choices=['yes','no']);p.add_argument('--package-type',choices=['addon','plugin-guide','personal'],default='addon')
    args=parser.parse_args()
    try:
        area=ordinary(args.user_area)
        if args.command=='setup':result=setup(args.source,area,args.install_runtime)
        elif args.command=='refresh':result=refresh(area)
        else:result=change_state(area,args.id,args.version,None if args.enabled is None else args.enabled=='yes',None if args.show_when_paused is None else args.show_when_paused=='yes',args.package_type)
        print(json.dumps(result,ensure_ascii=False));return 0
    except (ValueError,OSError,KeyError,TypeError) as error:
        print(json.dumps({'status':'error','message':str(error)},ensure_ascii=False));return 1

if __name__=='__main__':raise SystemExit(main())
