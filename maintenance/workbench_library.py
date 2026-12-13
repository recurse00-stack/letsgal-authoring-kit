"""Fault boundaries for the reader. Validation, AI lookup and requested writes stay strict."""
from contextlib import contextmanager
import copy
import json
import re
import workbench_runtime as w

INVALID = (ValueError, OSError, KeyError, TypeError, AttributeError, OverflowError, RecursionError)


def diagnostic(issues, key, error, version=None):
    if issues is None:
        raise error
    # Never echo document contents, arbitrary exception strings or absolute paths.
    message = str(error)[:180]
    reason = 'format'
    if isinstance(error, OSError) or any(x in message for x in ('Missing or oversized', 'directory is missing', 'Expected a Markdown')):
        reason = 'unreadable'
    elif isinstance(error, UnicodeError):
        reason = 'encoding'
    elif any(x in message for x in ('changed:', 'checksum', 'hash')):
        reason = 'integrity'
    elif any(x in message for x in ('Duplicate','conflicting','disagree')):
        reason = 'identity'
    elif any(x in message for x in ('Linked','escaped','stay inside')):
        reason = 'location'
    elif 'limit' in message or 'Too many' in message:
        reason = 'limit'
    label = re.sub(r'[\x00-\x1f<>:"|?*\\]','_',str(key))[:265]
    row = dict(key=label, version=str(version)[:80] if version else '', reason=reason)
    if row not in issues and len(issues)<300:
        issues.append(row)


@contextmanager
def boundary(issues, key, version=None):
    try:
        yield
    except INVALID as error:
        diagnostic(issues, key, error, version)


def records(area, overrides, issues, reserved):
    """Reserve invalid identities, too. Never expose a paused/broken package via a legacy fallback."""
    import workbench_packages as p
    import workbench_personal as personal
    area=w.ordinary(area)
    roots=[('addon','addons'), *((kind,'workbench/packages/'+kind) for kind in p.KINDS)]
    rows={}
    candidates={}
    for kind,name in roots:
        with boundary(issues,name):
            root=w.relative(area,name)
            if not root.exists(): continue
            for folder in sorted(root.iterdir()):
                key=kind+'/'+folder.name
                with boundary(issues,key):
                    try:path=w.ordinary(folder/'state.json')
                    except INVALID:
                        reserved.add((kind,folder.name))
                        raise
                    if not path.is_file() and not path.exists(): continue
                    reserved.add((kind,folder.name))
                    candidates[key]=None
    for key in overrides or {}:
        if key!=personal.KEY:
            candidates[key]=None
    for key in candidates:
        with boundary(None if key in (overrides or {}) else issues,key):
            current=p.target_record(area,key)
            kind,name=p.split_key(key)
            reserved.add((kind,name))
            if key not in (overrides or {}):
                if not current: raise ValueError('Missing or oversized registration')
                # Refuse invalid Unicode before it can break a whole JSON response.
                w.encode(current[1])
                rows[key]=current
                continue
            value=overrides[key]
            adapted=value.get('kind')=='letsgal-package-state'
            if current and current[2]!=adapted: raise ValueError('Duplicate package registration')
            if adapted:
                if p.validate_adapter(area,value)!=key: raise ValueError('Conflicting identity')
                path=p.adapter_path(area,key)
            else:
                if kind!='addon': raise ValueError('Invalid package kind')
                p.check_settings(value,kind)
                path=w.relative(area,'addons/'+name+'/state.json')
            rows[key]=(path,value,adapted)
    return rows


def edition(path, state, adapted, key, version, record, staged):
    visible=state['enabled'] or state.get('show_when_paused',False)
    meta=dict(record,id=state['id'],version=version)
    if visible:
        wiki=path.parent/version/'wiki-library.json'
        raw=staged[wiki] if staged and wiki in staged else w.read_bytes(wiki)
        digest=record['wiki_sha256'] if adapted else record['files']['wiki-library.json']
        if w.sha(raw)!=digest:
            raise ValueError('Registered Wiki changed: '+key)
        item=copy.deepcopy(w.validate_library(json.loads(raw.decode('utf-8-sig'), object_pairs_hook=w.unique),meta))
        # State is authoritative. A document may not grant itself management/edit rights.
        item={k:item[k] for k in ('id','version','revision','title','summary','section','uid','documents','navigation') if k in item}
        item['documents']=[{k:doc[k] for k in ('id','title','html','audience') if k in doc} for doc in item['documents']]
    else:
        item={k:meta[k] for k in ('id','version','revision','title','summary','section')}
        item.update(uid='ext-'+w.sha(json.dumps([meta[k] for k in ('section','id','version','revision')],ensure_ascii=False).encode())[:16],documents=[])
    item.update(package_key=key, enabled=state['enabled'], wiki_visible=visible,
        selection_mode=state.get('selection_mode','fixed'),selected_version=state.get('selected_version'),
        status='available' if state['enabled'] else 'paused',
        selected=state['enabled'] and state.get('selection_mode','fixed')=='fixed' and version==state.get('selected_version'))
    w.encode(item)
    return item


def limit(library, base, issues, strict=()):
    """Enforce the actual escaped page limit, without dropping unrelated small guides."""
    if len(w.inject(base.decode('utf-8-sig'),library).encode('utf-8'))<=w.MAX_BYTES:
        return
    empty={**library,'items':[]}
    room=w.MAX_BYTES-len(w.inject(base.decode('utf-8-sig'),empty).encode('utf-8'))
    keep=[]
    for row in library['items']:
        key=row.get('package_key',row['uid'])
        cost=len(json.dumps(row,ensure_ascii=False).replace('&','\\u0026').replace('<','\\u003c').replace('>','\\u003e').encode('utf-8'))+2
        if cost<=room:
            keep.append(row)
            room-=cost
        else:
            diagnostic(None if key in strict else issues, key, ValueError('Wiki page limit'), row['version'])
    library['items']=keep
