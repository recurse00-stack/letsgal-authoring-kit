"""User-owned Wiki manifests and persistent reading libraries."""
import hashlib
import html
import json
from pathlib import Path, PurePosixPath
import re
import stat
from urllib.parse import unquote, urlsplit
import workbench_runtime as w

MAX_BYTES=1000000

def ordinary(path):
    path=Path(path).absolute()
    for part in (path,*path.parents):
        if part.exists() or part.is_symlink():
            info=part.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info,'st_file_attributes',0)&0x400:
                raise ValueError('Linked input/output paths are not supported')
    return path.resolve()

def unique_object(pairs):
    result={}
    for key,value in pairs:
        if key in result: raise ValueError('Duplicate JSON key: '+key)
        result[key]=value
    return result

def string(value, field, max_length=200):
    if not isinstance(value,str) or not value.strip() or len(value)>max_length: raise ValueError('Invalid '+field)
    return value

def read_json(path):
    ordinary(path)
    if path.stat().st_size>MAX_BYTES: raise ValueError('Manifest too large')
    return json.loads(path.read_text('utf-8-sig'),object_pairs_hook=unique_object)

def document_path(base, relative):
    if not isinstance(relative,str) or '\\' in relative or ':' in relative: raise ValueError('Invalid document path')
    parts=PurePosixPath(relative).parts
    if not parts or relative.startswith('/') or '..' in parts or '/'.join(parts)!=relative: raise ValueError('Document path must stay within its package')
    path=ordinary(base.joinpath(*parts))
    if not path.is_relative_to(base.resolve()) or not path.is_file() or path.suffix.lower()!='.md': raise ValueError('Expected a Markdown file inside the package')
    if path.stat().st_size>MAX_BYTES: raise ValueError('Document too large')
    return path

def read_item(path, kind, expected_id=None, expected_version=None, document_base=None, render_html=False):
    value=read_json(path)
    if not isinstance(value,dict) or value.get('schema')!=1 or value.get('kind')!=kind: raise ValueError('Manifest schema/kind does not match its location')
    for name,limit in [('id',200),('version',80),('revision',100),('title',200)]: string(value.get(name),name,limit)
    if not isinstance(value.get('summary',''),str) or len(value.get('summary',''))>1000: raise ValueError('Invalid summary')
    if expected_id is not None and value['id']!=expected_id: raise ValueError('Package ID differs from its directory')
    if expected_version is not None and value['version']!=expected_version: raise ValueError('Package version differs from its directory')
    if value.get('status') not in ('available','paused'): raise ValueError('Explicit available/paused status is required')
    section={'plugin':'skills','reference':'references','personal':'personal'}[kind]
    identity=[section,value['id'],value['version'],value['revision']]
    uid='ext-'+hashlib.sha256(json.dumps(identity,ensure_ascii=False).encode('utf-8')).hexdigest()[:16]
    item={key:value[key] for key in ('id','version','revision','title','status')}
    item.update(uid=uid,section=section,summary=value.get('summary',''),documents=[])
    # Paused packages are metadata-only: do not open, validate or hash their documents.
    if value['status']=='paused': return item
    base=ordinary(document_base or path.parent)
    docs=value.get('documents')
    if not isinstance(docs,list) or not 1<=len(docs)<=50: raise ValueError('Available entries need 1-50 documents')
    paths={}; seen=set()
    for doc in docs:
        if not isinstance(doc,dict) or not isinstance(doc.get('id'),str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,60}',doc['id']): raise ValueError('Invalid document id')
        if doc['id'] in seen: raise ValueError('Duplicate document id')
        seen.add(doc['id']); string(doc.get('title'),'document title')
        file=document_path(base,doc.get('path'))
        if file in paths: raise ValueError('Duplicate document path')
        paths[file]=doc['id']
    for doc in docs:
        file=document_path(base,doc['path'])
        audience=w.audience_fields(doc)
        source=file.read_text('utf-8-sig')
        if file.name=='SKILL.md' and source.startswith('---\n'):
            parts=source.split('\n---\n',1)
            if len(parts)==2 and re.search(r'^name:\s',parts[0],re.M): source=parts[1].lstrip('\n')
        if not render_html:
            item['documents'].append({'id':doc['id'],'title':doc['title'],'path':doc['path'],'markdown':source,**audience})
            continue
        import markdown
        from build_manual import slugify
        body=markdown.markdown(source,extensions=['tables','fenced_code','toc'],extension_configs={'toc':{'slugify':slugify}})
        def rewrite(match):
            href=html.unescape(match[1]); u=urlsplit(href)
            if u.scheme or u.netloc or not u.path: return match[0]
            target=(file.parent/unquote(u.path)).resolve()
            if target in paths:
                return 'href="#'+uid+'-'+paths[target]+('--'+html.escape(unquote(u.fragment),quote=True) if u.fragment else '')+'"'
            return ''  # A standalone library includes only its declared documents.
        body=re.sub(r'href="([^"]*)"',rewrite,body)
        if not audience and file.name.lower() in ('skill.md','ai-guide.md'):
            audience={'audience':'ai'}
        item['documents'].append({'id':doc['id'],'title':doc['title'],'html':body,**audience})
    if 'navigation' in value:
        from workbench_runtime import validate_navigation
        validate_navigation(value['navigation'],item['documents'])
        item['navigation']=value['navigation']
    return item

def legacy_items(user_area, registered, render_html, issues=None):
    from workbench_library import boundary
    area=ordinary(user_area)
    if not area.is_dir(): raise ValueError('User area does not exist')
    items=[]
    for prefix,kind in [('plugins','plugin-guide'),('addons','addon')]:
        with boundary(issues,prefix):
            root=ordinary(area/prefix)
            if not root.exists(): continue
            for folder in sorted(root.iterdir()):
                key=kind+'/'+folder.name
                if (kind,folder.name) in registered: continue
                with boundary(issues,key):
                    ordinary(folder)
                    if not folder.is_dir():continue
                    if kind=='plugin-guide':
                        for version in sorted(folder.iterdir()):
                            with boundary(issues,key,version.name):
                                if not ordinary(version).is_dir():continue
                                manifest=ordinary(version/'wiki.json')
                                if manifest.exists():items.append(read_item(manifest,'plugin',folder.name,version.name,render_html=render_html))
                    else:
                        if (folder/'state.json').exists(): continue
                        catalog=ordinary(folder/'wiki')
                        if not catalog.exists():continue
                        if not catalog.is_dir():raise ValueError('Expected an addon Wiki directory')
                        for manifest in sorted(catalog.glob('*.json')):
                            with boundary(issues,key,manifest.stem):
                                version=w.token(manifest.stem,True)
                                items.append(read_item(manifest,'reference',folder.name,version,folder/version,render_html))
    with boundary(issues,'preferences/wiki.json'):
        personal=ordinary(area/'preferences/wiki.json')
        if personal.exists():items.append(read_item(personal,'personal',render_html=render_html))
    return items


def portable_items(value):
    """A saved reading library never supplies the state of an installed package."""
    if (not isinstance(value, dict) or value.get('schema') not in (1, 2)
            or value.get('kind') != 'letsgal-wiki-library' or not isinstance(value.get('items'), list)
            or len(value['items']) > 200):
        raise ValueError('Expected a Wiki library with at most 200 editions')
    items = []
    seen = set()
    for row in value['items']:
        if not isinstance(row, dict):
            raise ValueError('Invalid Wiki item')
        if row.get('package_key') == 'personal/letsgal-personal':
            continue  # The editable personal space always belongs to this user area.
        item = {k:row[k] for k in ('uid','id','version','revision','section','title','summary','status')}
        for key,limit in [('id',200),('version',80),('revision',100),('title',200)]:
            string(item[key], key, limit)
        expected_uid = 'ext-' + w.sha(json.dumps([item[k] for k in ('section','id','version','revision')],ensure_ascii=False).encode())[:16]
        if (item['uid'] != expected_uid or item['uid'] in seen or item['section'] not in ('skills','references','personal')
                or item['status'] not in ('available','paused') or not isinstance(item['summary'],str) or len(item['summary'])>1000):
            raise ValueError('Invalid or duplicate Wiki identity')
        seen.add(item['uid'])
        visible = item['status']=='available' if value['schema']==1 else row.get('wiki_visible')
        if type(visible) is not bool:
            raise ValueError('Missing Wiki visibility')
        docs=row.get('documents')
        if not isinstance(docs,list) or len(docs)>50 or (visible and not docs):
            raise ValueError('Invalid Wiki document list')
        item.update(enabled=False,wiki_visible=visible,documents=[])
        ids=set()
        for doc in docs if visible else []:
            if not isinstance(doc,dict) or not isinstance(doc.get('id'),str) or not re.fullmatch(r'[a-z0-9][a-z0-9-]{0,60}',doc['id']) or doc['id'] in ids:
                raise ValueError('Invalid or duplicate document ID')
            ids.add(doc['id'])
            string(doc.get('title'),'document title',200)
            keys=[k for k in ('html','markdown') if k in doc]
            if len(keys)!=1 or not isinstance(doc[keys[0]],str) or len(doc[keys[0]])>1000000:
                raise ValueError('Invalid document body')
            clean={k:doc[k] for k in ('id','title',keys[0])}
            clean.update(w.audience_fields(doc))
            if 'path' in doc:
                path=doc['path']
                if not isinstance(path,str) or len(path)>1000 or not path.strip() or '\\' in path or ':' in path or PurePosixPath(path).is_absolute() or '..' in PurePosixPath(path).parts:
                    raise ValueError('Invalid document reference')
                clean['path']=path
            item['documents'].append(clean)
        if visible and 'navigation' in row:
            if row['navigation'] is None:raise ValueError('Invalid Wiki navigation')
            w.validate_navigation(row['navigation'],item['documents'])
            item['navigation']=row['navigation']
        items.append(item)
    return items


def complete(area, items, staged=None, render_html=False, issues=None, reserved=None, include_hidden=False):
    from workbench_library import boundary
    registered={tuple(row['package_key'].split('/',1)) for row in items} | (reserved or set())
    registered.add(('personal','letsgal-personal'))
    authoritative={('skills' if kind=='plugin-guide' else 'references' if kind=='addon' else 'personal',key) for kind,key in registered}
    authoritative.update((row['section'],row['id']) for row in items)
    legacy=legacy_items(area,registered,render_html,issues)
    for row in legacy:
        row.update(enabled=row['status']=='available',wiki_visible=row['status']=='available')
    result={}
    for row in [*items,*legacy]:
        with boundary(issues,row.get('package_key',row['id']),row['version']):
            if row['uid'] in result:raise ValueError('Duplicate Wiki identity in package manifests')
            if len(result)>=200:raise ValueError('Too many Wiki editions')
            w.encode(row)
            result[row['uid']]=row
    identities=set(result)
    staged=staged or {}
    with boundary(issues,'workbench/libraries'):
        directory=w.relative(area,'workbench/libraries')
        paths=set(directory.glob('*.json'))
        paths.update(p for p in staged if p.parent==directory and p.suffix=='.json')
        for path in sorted(paths):
            if path in staged and staged[path] is None: continue
            with boundary(None if path in staged else issues,'libraries/'+path.name):
                value=json.loads(staged[path].decode('utf-8-sig'),object_pairs_hook=w.unique) if path in staged else w.read_json(path)
                incoming={}
                for row in portable_items(value):
                    uid=row['uid']
                    if (row['section'],row['id']) in authoritative or uid in identities:continue
                    if uid in result and result[uid]!=row:raise ValueError('Reading libraries disagree on edition '+uid)
                    w.encode(row)
                    incoming[uid]=row
                if len(result.keys()|incoming.keys())>200:raise ValueError('Too many Wiki editions')
                result.update(incoming)
    if not include_hidden:
        with boundary(issues,'workbench/shelf.json'):
            hidden=shelf(area,staged)['hidden']
            result={k:v for k,v in result.items() if k not in hidden or v.get('editable')}
    return {'schema':2,'kind':'letsgal-wiki-library','items':list(result.values())}


def validate_shelf(value):
    if not isinstance(value,dict) or set(value)!={'hidden'} or not isinstance(value['hidden'],list) or len(value['hidden'])>600:
        raise ValueError('Invalid shelf')
    if any(not isinstance(x,str) or not re.fullmatch(r'ext-[0-9a-f]{16}',x) for x in value['hidden']):
        raise ValueError('Invalid shelf entry')
    return value


def shelf(area,staged=None):
    path=w.relative(area,'workbench/shelf.json')
    if path in (staged or {}):return validate_shelf(json.loads(staged[path],object_pairs_hook=w.unique))
    return validate_shelf(w.read_json(path)) if path.exists() else {'hidden':[]}


def mount(area, value):
    rows=portable_items(value)
    with w.lock(area):
        staged={}
        from workbench_packages import library,records
        current={r['uid']:r for r in library(area,issues=[],include_hidden=True)['items']}
        registered={(r['section'],r['id']) for r in current.values() if r.get('package_key')}
        reserved=set()
        records(area,issues=[],reserved=reserved)
        registered.update(('skills' if kind=='plugin-guide' else 'references',key) for kind,key in reserved)
        registered.add(('personal','letsgal-personal'))
        for row in rows:
            uid=row['uid']
            if (row['section'],row['id']) in registered:
                continue
            path=w.relative(area,'workbench/libraries/'+uid+'.json')
            wrapped={'schema':2,'kind':'letsgal-wiki-library','items':[row]}
            if uid in current:
                old=portable_items({'schema':2,'kind':'letsgal-wiki-library','items':[current[uid]]})[0]
                if old!=row:
                    raise ValueError('A different copy of this edition is already mounted: '+uid)
                continue
            if path.exists():raise ValueError('A reading library already occupies this slot. Review it first.')
            staged[path]=w.encode(wrapped)
        changes,report=w.refresh_changes(area,staged=staged)
        changes.update(staged)
        report['write']=w.commit_files(area,changes,'wiki-mount')
        report['added']=len(staged)
        return report

