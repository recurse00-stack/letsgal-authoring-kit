"""Protected local entry, independent of the generated files written by legacy kits."""
import re
import workbench_runtime as w

MODULES = ('portable.py', 'workbench_runtime.py', 'workbench_server.py', 'workbench_packages.py',
           'workbench_personal.py', 'workbench_mounts.py', 'workbench_install.py',
           'workbench_library.py', 'workbench_vault.py', 'workbench_tools.py')
IMMUTABLE = {*MODULES, 'MANUAL.base.html', 'document-links.json', 'Open-Workbench.cmd'}
MARKER = 'workbench/current/edition.json'
LAUNCHER = 'Open-Workbench.cmd'


def order(version, revision):
    if not isinstance(version, str) or not re.fullmatch(r'\d{1,5}\.\d{1,5}\.\d{1,5}', version):
        raise ValueError('Invalid kit version')
    if not isinstance(revision, str) or not re.fullmatch(r'[0-9A-Za-z._-]{1,100}', revision):
        raise ValueError('Invalid kit revision')
    preview = re.search(r'(?:^|-)preview\.(\d{1,8})$', revision)
    date = int(revision[:8]) if re.match(r'\d{8}', revision) else 0
    return (*map(int, version.split('.')), int(not preview), date, int(preview[1]) if preview else 0)


def marker(area):
    path = w.relative(area, MARKER)
    if not path.exists():
        return None
    value = w.read_json(path)
    if not isinstance(value, dict) or value.get('schema') != 1 or value.get('owner') != 'letsgal-authoring-kit':
        raise ValueError('Invalid workbench receipt')
    order(value.get('version'), value.get('revision'))
    return value


def incoming(source, area):
    index = w.read_json(w.relative(source, 'bundle.json'))
    if index.get('owner') != 'letsgal-authoring-kit' or index.get('schema') != 2:
        raise ValueError('Invalid kit identity')
    identity = {k:index[k] for k in ('owner','version','revision')}
    proposed = order(index['version'], index['revision'])
    old = marker(area)
    if old:
        installed = order(old['version'], old['revision'])
        if proposed < installed or (proposed == installed and index['revision'] != old['revision']):
            raise ValueError('WorkBench downgrade blocked. 本机工作台更新，已保留原版。请从个人区的 Open-Workbench.cmd 打开。')
    elif w.relative(area, LAUNCHER).exists() or w.relative(area, 'workbench/current').exists():
        raise ValueError('Unrecognized workbench entry. 保留原文件，请检查个人区的工作台入口。')
    return identity


def protect(area, identity, changes, public, source):
    """Old setup scripts only know workbench/*. The stable entry and source copy live separately."""
    safe = {name:changes[w.relative(area, 'workbench/'+name)] for name in IMMUTABLE}
    safe['MANUAL.public.html'] = public
    verify = {name:w.sha(data) for name,data in safe.items()}
    root = w.relative(area, LAUNCHER)
    old = marker(area)
    if old and root.exists() and w.sha(w.read_bytes(root)) != old['files'].get(LAUNCHER):
        raise ValueError('Local workbench launcher changed. 保留已修改的入口。')
    for name,data in safe.items():
        target = w.relative(area, 'workbench/current/'+name)
        if target.exists() and old and w.sha(w.read_bytes(target)) != old['files'].get(name):
            raise ValueError('Protected workbench file changed: '+name)
        changes[target] = data
    changes[root] = safe[LAUNCHER]
    from workbench_tools import PROBE_FILES
    probe = {}
    for name in PROBE_FILES:
        path = w.relative(source, 'channels/stable/skills/letsgal-authoring/scripts/'+name)
        data = w.read_bytes(path)
        target = w.relative(area, 'workbench/current/probe/'+name)
        if target.exists() and old and w.sha(w.read_bytes(target)) != old.get('probe',{}).get(name):
            raise ValueError('Protected helper changed: '+name)
        changes[target] = data
        probe[name] = w.sha(data)
    documents={}
    for file,data in list(changes.items()):
        if file.parent!=area/'workbench/documents':continue
        name=file.name
        if not re.fullmatch(r'[0-9a-f]{24}\.txt',name):raise ValueError('Invalid document name')
        target=w.relative(area,'workbench/current/documents/'+name)
        if target.exists() and old and w.sha(w.read_bytes(target))!=old.get('documents',{}).get(name):
            raise ValueError('Protected reference document changed: '+name)
        changes[target]=data
        documents[name]=w.sha(data)
    changes[w.relative(area, MARKER)] = w.encode(dict(identity, schema=1, files=dict(sorted(verify.items())),
                                                    probe=probe,documents=dict(sorted(documents.items()))))


def canonical(area, name, receipt=None):
    if name not in IMMUTABLE | {'MANUAL.public.html'}:
        raise ValueError('Unknown workbench asset')
    value = receipt or marker(area)
    if not value or set(value.get('files', {})) != IMMUTABLE | {'MANUAL.public.html'}:
        raise ValueError('WorkBench files incomplete. 请用完整新版重新安装。')
    data = w.read_bytes(w.relative(area, 'workbench/current/'+name))
    if w.sha(data) != value['files'][name]:
        raise ValueError('Protected workbench file changed: '+name)
    return data


def compatibility(area):
    receipt = marker(area)
    if not receipt:
        return {}
    changes={w.relative(area,'workbench/'+name):canonical(area, name, receipt) for name in IMMUTABLE}
    docs=receipt.get('documents',{})
    links=w.read_json(w.relative(area,'workbench/current/document-links.json'))
    if set(docs)!={k+'.txt' for k in links.values()}:
        raise ValueError('Protected reference index incomplete')
    for name,digest in docs.items():
        if not re.fullmatch(r'[0-9a-f]{24}\.txt',name):raise ValueError('Invalid document name')
        data=w.read_bytes(w.relative(area,'workbench/current/documents/'+name))
        if w.sha(data)!=digest:raise ValueError('Protected reference document changed: '+name)
        changes[w.relative(area,'workbench/documents/'+name)]=data
    return changes
