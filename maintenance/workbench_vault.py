"""Typed local backups. A migration file cannot choose a destination path or carry code, grants, or edit leases."""
import json
import re
import workbench_runtime as w
import workbench_packages as packages
import workbench_mounts as mounts
import workbench_personal as personal
import workbench_tools as tools
from workbench_library import INVALID

LABELS={'reader':'字号、收藏及阅读位置','drafts':'已保存的需求草稿','appearance':'景色与动效',
        'shelf':'Wiki 挂载选择','personal':'个人包启停与可见性',
        **{k:v[0] for k,v in personal.DOCUMENTS.items()}}
SETTINGS=('enabled','show_when_paused','selection_mode','selected_version')
LIMIT=18_000_000


def fingerprint(value):
    return w.sha(json.dumps(value,sort_keys=True,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode())


def path_for(area,key):
    if key in personal.DOCUMENTS:return personal.document_path(area,key)
    if key=='personal':return w.relative(area,personal.STATE)
    if key in LABELS:return w.relative(area,'workbench/'+key+'.json')
    if re.fullmatch('wiki/ext-[0-9a-f]{16}',key):return w.relative(area,'workbench/libraries/'+key[5:]+'.json')
    if key.startswith('state/'):
        row=packages.target_record(area,key[6:])
        if row:return row[0]
    raise ValueError('请先单独安装同一版本的资料包，再核对设置。')


def normalized(key,value):
    if key in personal.DOCUMENTS:
        if not tools.clean_text(value,10**6) or len(value.encode())>personal.MAX_DOCUMENT_BYTES:
            raise ValueError('个人正文超过限制或格式无效。')
    elif key=='personal':
        if (not isinstance(value,dict) or set(value)!={'enabled','show_when_paused'}
            or any(type(v) is not bool for v in value.values())):raise ValueError('个人包状态不可用。')
    elif key in tools.DEFAULTS:
        tools.validate(key,value)
        if len(w.encode(value))>1200000:raise ValueError('已超出本地记录限制。')
    elif key=='appearance':
        from workbench_server import valid_appearance
        if not valid_appearance(value):raise ValueError('景色配置无效。')
    elif key=='shelf':
        mounts.validate_shelf(value)
    elif key.startswith('wiki/'):
        items=mounts.portable_items({'schema':2,'kind':'letsgal-wiki-library','items':[value]})
        if len(items)!=1 or key!='wiki/'+items[0]['uid'] or items[0]['id']=='letsgal-personal':
            raise ValueError('资料包身份不匹配。')
        value=items[0]
    elif key.startswith('state/'):
        kind,_=packages.split_key(key[6:])
        if not isinstance(value,dict) or set(value)!={'settings','versions'} or not isinstance(value['settings'],dict) or set(value['settings'])-set(SETTINGS):
            raise ValueError('配置字段无效。')
        if not isinstance(value['versions'],str) or not re.fullmatch('[a-f0-9]{64}',value['versions']):
            raise ValueError('缺少版本信息。')
    else:raise ValueError('未知恢复项目。')
    return value


def read_part(key,data):
    if key in personal.DOCUMENTS:return normalized(key,data.decode('utf-8-sig'))
    value=json.loads(data.decode('utf-8-sig'),object_pairs_hook=w.unique)
    if key=='personal':value={k:value[k] for k in ('enabled','show_when_paused')}
    if key.startswith('state/'):value=dict(settings={k:value[k] for k in SETTINGS if k in value},versions=fingerprint(value['versions']))
    if key.startswith('wiki/'):
        items=mounts.portable_items(value)
        if len(items)!=1:raise ValueError('需要单独的资料版本。')
        value=items[0]
    return normalized(key,value)


def envelope(records):
    parts={k:dict(data=v,sha256=fingerprint(v)) for k,v in records.items()}
    value=dict(schema=1,kind='letsgal-local-transfer',parts=parts)
    if len(w.encode(value))>LIMIT:raise ValueError('请分次导出，单份最多 18 MB。')
    return value


def unpack(value):
    if (not isinstance(value,dict) or set(value)!={'schema','kind','parts'} or value.get('schema')!=1
        or value.get('kind')!='letsgal-local-transfer' or not isinstance(value.get('parts'),dict)
        or not 1<=len(value['parts'])<=450):
        raise ValueError('请选择工作台导出的迁移文件。')
    records={}
    for k,v in value['parts'].items():
        if (not isinstance(v,dict) or set(v)!={'data','sha256'} or v['sha256']!=fingerprint(v['data'])):
            raise ValueError('迁移文件校验失败，保留原内容。')
        records[k]=normalized(k,v['data'])
    return records


def current(area):
    records={}
    for key in LABELS:
        try:
            p=path_for(area,key)
            if p.is_file():records[key]=read_part(key,w.read_bytes(p))
        except INVALID:continue
    for key,(p,state,_) in packages.records(area,issues=[]).items():
        records['state/'+key]=read_part('state/'+key,w.read_bytes(p))
    for row in packages.library(area,issues=[],include_hidden=True)['items']:
        if row.get('editable') or not row['wiki_visible']:continue
        key='wiki/'+row['uid']
        try:records[key]=normalized(key,row)
        except INVALID:continue
    return records


def read_backup(area,entry):
    if not isinstance(entry,str) or not re.fullmatch(r'\d{8}-\d{6}-[0-9a-f]{8}-[A-Za-z0-9_-]{1,60}',entry):
        raise ValueError('无效备份编号。')
    path=w.relative(area,'backups/'+entry)
    receipt=w.read_json(w.relative(path,'recovery.json'))['previous']
    if not isinstance(receipt,dict):raise ValueError('备份记录无效。')
    # Read only the manifest's known entries. No need to walk the live profile for each old receipt.
    known={'workbench/'+k+'.json':k for k in ('appearance','reader','shelf','drafts')}
    known.update({info[1]:k for k,info in personal.DOCUMENTS.items()})
    known.update({personal.STATE:'personal','user.md':'requirements'})
    result={}
    for rel,h in receipt.items():
        if not h:continue
        rel=rel.replace('\\','/')
        key=known.get(rel)
        if re.fullmatch(r'workbench/libraries/ext-[a-f0-9]{16}\.json',rel):
            key='wiki/'+rel.split('/')[-1][:-5]
        if re.fullmatch(r'workbench/packages/(plugin-guide|addon)/[a-z0-9_.-]+/state\.json',rel):
            key='state/'+'/'.join(rel.split('/')[2:4])
        if re.fullmatch(r'addons/[a-z0-9_.-]+/state\.json',rel):
            key='state/addon/'+rel.split('/')[1]
        if not key:continue
        raw=w.read_bytes(w.relative(path,rel))
        if w.sha(raw)!=h:raise ValueError('本地备份校验失败。')
        result[key]=read_part(key,raw)
    return result


def describe(records):
    result=[]
    for key,val in records.items():
        if key in LABELS:title=LABELS[key]
        elif key.startswith('wiki/'):title='阅读副本 · '+val['title']+' '+val['version']+' / '+val['revision']
        else:title='包设置 · '+key[6:]
        result.append(dict(key=key,title=title,size=len(w.encode(val)),sensitive=key in (*personal.DOCUMENTS,'personal','drafts') or key.startswith(('state/','wiki/'))))
    return result


def center(area):
    history=[]
    root=w.relative(area,'backups')
    invalid=other=0
    if root.is_dir():
        for p in sorted(root.iterdir(),reverse=True):
            if not re.match(r'^\d{8}-\d{6}-[0-9a-f]{8}-',p.name):continue
            try:
                if not w.ordinary(p/'recovery.json').is_file() and w.ordinary(p/'payload').is_dir():
                    # Independently managed plugin backup. Do not open its payload.
                    other+=1
                    continue
                rows=read_backup(area,p.name)
                if rows:history.append(dict(id=p.name,items=describe(rows)))
            except INVALID:invalid+=1
            if len(history)>=60:break
    return dict(items=describe(current(area)),backups=history,invalid=invalid,other=other)


def diff_documents(previous,incoming):
    before={i['id']:i for i in previous.get('documents',[])}
    after={i['id']:i for i in incoming.get('documents',[])}
    result=[]
    for k in sorted(set(before)|set(after)):
        a,b=before.get(k),after.get(k)
        kind='added' if not a else 'removed' if not b else 'same' if a==b else 'changed'
        item=dict(title=(b or a)['title'],change=kind)
        if kind=='changed':
            old=a.get('markdown',a.get('html',''))
            new=b.get('markdown',b.get('html',''))
            # Text fragments only, displayed through textContent. Bound work for very long single-line HTML.
            pos=next((i for i,(x,y) in enumerate(zip(old,new)) if x!=y),min(len(old),len(new)))
            item.update(before=old[max(pos-35,0):pos+130],after=new[max(pos-35,0):pos+130])
        result.append(item)
    return result


def inventory(area):
    issues=[]
    rows=packages.library(area,issues=issues,include_hidden=True)['items']
    hidden=mounts.shelf(area)['hidden']
    result=[]
    for row in rows:
        if row.get('editable'):continue
        key='wiki/'+row['uid']
        iscopy=not row.get('package_key') and path_for(area,key).is_file()
        result.append({**{k:row[k] for k in ('uid','id','version','revision','section','title')},
                       'count':len(row['documents']),'hidden':row['uid'] in hidden,
                       'managed':bool(row.get('package_key')),'copy':iscopy})
    return dict(entries=result,issues=issues,fingerprint=fingerprint([rows,hidden]))


def select(records,keys):
    if not isinstance(keys,list) or not keys or not all(isinstance(k,str) and k in records for k in keys) or len(set(keys))!=len(keys):
        raise ValueError('请选择有效的项目。')
    return {k:records[k] for k in keys}


def plan(area,records):
    writes={}
    overrides={}
    preview=[]
    inputs={}
    rows=packages.library(area,issues=[],include_hidden=True)['items']
    registered={(r['section'],r['id']) for r in rows if r.get('package_key')}
    reserved=set()
    packages.records(area,issues=[],reserved=reserved)
    for group,ident in reserved:
        registered.add(('skills' if group=='plugin-guide' else 'references',ident))
    for key,value in records.items():
        p=path_for(area,key)
        before=w.read_bytes(p) if p.exists() else None
        inputs[key]=w.sha(before) if before is not None else 'new'
        data=w.encode(value)
        item=dict(key=key,title=describe({key:value})[0]['title'])
        if key in personal.DOCUMENTS:
            data=value.encode('utf8')
            item.update(excerpt=value[:400],previous=before.decode('utf-8-sig','replace')[:400] if before else '')
        elif key=='personal':
            state={'schema':1,'kind':'letsgal-personal-state',**value}
            overrides[personal.KEY]=state
            data=w.encode(state)
            item['enabled']=value['enabled']
        elif key.startswith('state/'):
            name=key[6:]
            _,state,adapted=packages.target_record(area,name)
            if fingerprint(state['versions'])!=value['versions']:
                raise ValueError('请先核对同一资料包的版本与内容。')
            state={**state,**value['settings']}
            packages.check_settings(state,name.split('/')[0])
            if adapted:packages.validate_adapter(area,state)
            overrides[name]=state
            data=w.encode(state)
            item['enabled']=state['enabled']
        elif key.startswith('wiki/'):
            if (value['section'],value['id']) in registered:
                item['status']='protected'
                preview.append(item)
                continue
            other=next((r for r in rows if r['uid']==value['uid']),None)
            if other and not before:
                item['status']='protected'
                preview.append(item)
                continue
            old=read_part(key,before) if before else {}
            item['diff']=diff_documents(old,value)
            data=w.encode(dict(schema=2,kind='letsgal-wiki-library',items=[value]))
        # Same logical value must not normalize pre-existing formatting, BOM or key order.
        if before is not None and before!=data:
            try:
                if read_part(key,before)==read_part(key,data):data=before
            except INVALID:
                pass  # A verified, explicitly previewed replacement can repair an unreadable preference.
        if len(data)>w.MAX_BYTES:raise ValueError('资料超过大小限制。')
        item['status']='same' if before==data else 'new' if before is None else 'replace'
        preview.append(item)
        if before!=data:writes[p]=data
    stamp=fingerprint([inputs,records,preview])
    return writes,overrides,preview,stamp


def action(area,request):
    name=request.get('action')
    with w.lock(area):
        if name=='export':
            return envelope(select(current(area),request.get('keys')))
        if name=='inspect':return dict(items=describe(unpack(request.get('transfer'))))
        if name in ('compare','toggle'):
            state=inventory(area)
            if request.get('expected')!=state['fingerprint']:raise packages.Conflict('请刷新资料版本后再操作。')
            uids={e['uid'] for e in state['entries']}
            uid=request.get('uid')
            if uid not in uids:raise ValueError('未知资料版本。')
            if name=='compare':
                other=request.get('other')
                if other not in uids or uid==other:raise ValueError('请选择另一版。')
                by_id={r['uid']:r for r in packages.library(area,issues=[],include_hidden=True)['items']}
                a,b=by_id[uid],by_id[other]
                if a['id']!=b['id'] or a['section']!=b['section']:raise ValueError('请选择同一资料包的版本。')
                return dict(diff=diff_documents(a,b))
            hidden=set(mounts.shelf(area)['hidden'])
            hidden.symmetric_difference_update([uid])
            records={'shelf':normalized('shelf',{'hidden':sorted(hidden)})}
        elif name in ('preview','restore'):
            if 'backup' in request:records=read_backup(area,request['backup'])
            elif 'library' in request:
                records={'wiki/'+r['uid']:normalized('wiki/'+r['uid'],r) for r in mounts.portable_items(request['library'])}
                if not records:raise ValueError('没有可更新的阅读副本。')
            else:records=unpack(request.get('transfer'))
            if 'library' not in request:records=select(records,request.get('keys'))
        else:raise ValueError('未知操作。')
        writes,overrides,preview,stamp=plan(area,records)
        if name=='preview':return dict(items=preview,expected=stamp)
        if name!='toggle' and request.get('expected')!=stamp:
            raise packages.Conflict('资料或目标已变更，请看过最新差异再恢复。')
        if writes:
            pages,report=w.refresh_changes(area,overrides=overrides,staged=writes)
            if any(i['reason']=='limit' or i['key'] in ('workbench/libraries','workbench/shelf.json') for i in report['issues']):
                raise ValueError('请先处理容量或挂载问题。已保留原资料。')
            writes.update(pages)
        result=w.commit_files(area,writes,'selective-restore' if name=='restore' else 'shelf')
        return dict(status=result['status'],changed=result['changed'],backup=bool(result['backup']))
