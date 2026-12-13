"""Verify user-owned bytes survive installs, real upgrades and failures in NEW isolated homes."""
from bundle_layout import payload, manifest_path, with_channel
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess

p=argparse.ArgumentParser(description=__doc__)
p.add_argument('--scratch',type=Path,required=True)
p.add_argument('--previous-bundle',type=Path,required=True)
args=p.parse_args()
if not args.scratch.is_absolute() or args.scratch.exists():
    p.error('Use a NEW absolute scratch directory')
previous=args.previous_bundle.resolve()
previous_manifest=json.loads((previous/'bundle.json').read_text('utf-8'))
previous_version=json.loads(manifest_path(previous).read_text('utf-8'))['version']
if previous_manifest.get('owner')!='letsgal-authoring-kit':
    p.error('Provide an unmodified previous release of this kit')
bundle=Path(__file__).resolve().parents[1]
version=json.loads(manifest_path(bundle).read_text('utf-8'))['version']
revision=json.loads(manifest_path(bundle).read_bytes()).get('revision')
previous_revision=json.loads(manifest_path(previous).read_bytes()).get('revision')
if (version,revision)==(previous_version,previous_revision): p.error('Provide a different version or revision')
args.scratch.mkdir()
checks=[]

def snapshot(root):
    return {f.relative_to(root).as_posix():hashlib.sha256(f.read_bytes()).hexdigest()
            for f in root.rglob('*') if f.is_file()}

def user_snapshot(root):
    # Keep the contract narrow. Ignore only installer output, verified generated files and new recovery trees.
    generated={'MANUAL.base.html','MANUAL.html','document-links.json','Open-Workbench.cmd','page-cache.json','portable.py',
               'workbench_runtime.py','workbench_packages.py','workbench_server.py','workbench_personal.py','workbench_mounts.py'}
    from workbench_install import IMMUTABLE
    generated.update(IMMUTABLE)
    protected={'workbench/current/'+n for n in IMMUTABLE | {'MANUAL.public.html','edition.json'}}
    from workbench_tools import PROBE_FILES
    protected.update('workbench/current/probe/'+name for name in PROBE_FILES)
    receipt=root/'workbench/current/edition.json'
    if receipt.exists():
        for filename,digest in json.loads(receipt.read_bytes()).get('documents',{}).items():
            target=receipt.parent/'documents'/filename
            assert len(target.stem)==24 and target.suffix=='.txt' and target.parent==receipt.parent/'documents'
            assert hashlib.sha256(target.read_bytes()).hexdigest()==digest
            protected.add('workbench/current/documents/'+filename)
    def derived(name):
        if name=='Open-Workbench.cmd' or name in protected:return True
        return name=='installer-state.json' or name in {'workbench/'+f for f in generated} or (
            name.startswith('workbench/documents/') and len(Path(name).stem)==24 and Path(name).suffix=='.txt')
    return {name:sha for name,sha in snapshot(root).items() if not derived(name) and not name.startswith('backups/')}

def verify_rebuild(area, old):
    import workbench_runtime as runtime
    current=snapshot(area)
    output,report=runtime.refresh_changes(area)
    assert report['status']=='ready' and all(p.read_bytes()==content for p,content in output.items())
    # Every replaced byte of an existing derived file has to be in a recovery package.
    for rel, sha in old.items():
        if rel=='installer-state.json' or current.get(rel)==sha:
            continue
        assert rel.startswith('workbench/') and not rel.startswith(('workbench/packages/','workbench/libraries/'))
        assert any(name.startswith('backups/') and name.endswith('/'+rel) and value==sha
                   for name,value in current.items()),rel
    return True

def record(name,ok):
    checks.append({'name':name,'passed':bool(ok)})
    if not ok: raise AssertionError(name)

def fixtures(area):
    for version_name in ['1.0.0','2.0.0-beta.1']:
        folder=area/'plugins/example.plugin'/version_name
        folder.mkdir(parents=True)
        (folder/'SKILL.md').write_bytes(('User-owned plugin Skill '+version_name+'\r\n').encode())
        (folder/'private-notes.bin').write_bytes(bytes(range(256)))
    (area/'plugins/INDEX.md').write_bytes(b'User plugin index; keep custom paragraphs.\r\n')

for shell in filter(None,[shutil.which('powershell.exe'),shutil.which('pwsh.exe')]):
    label=Path(shell).stem
    root=args.scratch/label
    root.mkdir()
    def run(home,action='Install',source=bundle):
        result=subprocess.run(with_channel([shell,'-NoProfile','-ExecutionPolicy','Bypass','-File',str(source/'Install.ps1'),
                               '-Harness','Codex','-Scope','User','-UserHome',str(home),'-Action',action,'-NonInteractive']),capture_output=True)
        rows=result.stdout.decode('utf-8','replace').splitlines()
        parsed=[json.loads(s) for s in rows if s.startswith('{')]
        return result.returncode,parsed[-1] if parsed else {}
    home=root/"new user's home 测试"; home.mkdir()
    area=home/'.letsgal-authoring'; target=home/'.agents/skills/letsgal-authoring'
    code,result=run(home,'Check')
    record(label+' first check is read-only',code==2 and not area.exists() and not (home/'.agents').exists())
    code,result=run(home)
    profile=area/'preferences/user.md'
    record(label+' fresh install separates preference and plugin areas',code==0 and profile.is_file() and (area/'plugins').is_dir() and not (area/'user.md').exists() and Path(result['profile'])==profile and Path(result['plugins'])==area/'plugins')
    profile.write_bytes('个人偏好原文，保留编码与换行。\r\n'.encode('utf-8'))
    fixtures(area)
    (area/'user-notes.txt').write_bytes(b'Unmanaged user file.\n')
    outside=root/'plugin-code'; outside.mkdir(); (outside/'source.ts').write_bytes(b'// User plugin source, do not modify.\n')
    before=user_snapshot(area); source_before=snapshot(outside); original=snapshot(area)
    code,result=run(home)
    record(label+' repeat install preserves every user-owned byte',code==0 and result['action']=='already_current' and user_snapshot(area)==before and snapshot(outside)==source_before)
    record(label+' profile refreshed and old Wiki recoverable',verify_rebuild(area,original))
    complete=snapshot(area)
    code,result=run(home,'Check')
    record(label+' check never rewrites user files',code==0 and snapshot(area)==complete)
    code,result=run(home,'Uninstall')
    record(label+' uninstall preserves preferences all plugin versions and source',code==0 and not target.exists() and Path(result['backup']).is_dir() and user_snapshot(area)==before and snapshot(outside)==source_before)
    code,result=run(home)
    record(label+' reinstall preserves existing user area',code==0 and user_snapshot(area)==before)

    old_home=root/'upgrading old home'; old_home.mkdir()
    old_area=old_home/'.letsgal-authoring'; old_area.mkdir()
    legacy=old_area/'user.md'; legacy.write_bytes(b'Legacy personal choices remain active.\r\n')
    fixtures(old_area)
    code,result=run(old_home,source=previous)
    old_target=old_home/'.agents/skills/letsgal-authoring'
    old_skill=snapshot(old_target); old_user=user_snapshot(old_area); original=snapshot(old_area)
    record(label+' real '+previous_version+' baseline installed',code==0 and json.loads((old_target/'.install-receipt.json').read_text('utf-8'))['version']==previous_version)
    code,result=run(old_home)
    record(label+' real version upgrade succeeds with complete old backup',code==0 and json.loads((old_target/'.install-receipt.json').read_text('utf-8'))['version']==version and json.loads((old_target/'.install-receipt.json').read_bytes())['revision']==revision and snapshot(Path(result['backup']))==old_skill)
    record(label+' upgrade preserves previous generated pages and updates current view',verify_rebuild(old_area,original))
    # An upgrade from a source-only install adds the pinned portable runtime.
    # Require the complete set by digest, preserving all pre-existing bytes.
    expected_user=old_user.copy()
    from workbench_runtime import runtime_files
    for name,content in runtime_files(bundle).items():
        expected_user.setdefault('workbench/Runtime-31411-a1/'+name,hashlib.sha256(content).hexdigest())
    record(label+' upgrade preserves legacy preferences and all plugin files',user_snapshot(old_area)==expected_user and Path(result['profile'])==legacy)
    record(label+' upgrade cannot shadow legacy preferences with blank defaults',not (old_area/'preferences/user.md').exists() and (old_area/'preferences').is_dir())

    canonical=old_area/'preferences/user.md'; canonical.write_bytes(b'New preferences with a deliberate conflict.\n')
    both=user_snapshot(old_area); original=snapshot(old_area)
    code,result=run(old_home)
    record(label+' coexisting preferences stay intact and new path is reported',code==0 and Path(result['profile'])==canonical and user_snapshot(old_area)==both and verify_rebuild(old_area,original))

    # Corrupted source must stop before changing either public Skill or user area.
    bad_bundle=root/'corrupt bundle'; shutil.copytree(bundle,bad_bundle)
    (payload(bad_bundle)/'SKILL.md').write_bytes(b'CORRUPTED MANIFEST CONTENT')
    intact_skill=snapshot(old_target); intact_user=snapshot(old_area)
    code,result=run(old_home,source=bad_bundle)
    record(label+' failed update preserves existing skill preferences and plugins',code!=0 and snapshot(old_target)==intact_skill and snapshot(old_area)==intact_user)
    (old_target/'user-extra.txt').write_bytes(b'User edit inside public Skill.\n')
    edited=snapshot(old_target)
    code,result=run(old_home)
    record(label+' modified public skill stops without backup consent or user changes',code!=0 and result.get('requires_backup') and snapshot(old_target)==edited and snapshot(old_area)==intact_user)

    for case in ['preferences-file','profile-directory','plugins-file']:
        h=root/case; a=h/'.letsgal-authoring'; a.mkdir(parents=True)
        if case=='profile-directory': (a/'preferences/user.md').mkdir(parents=True)
        else: (a/('preferences' if case=='preferences-file' else 'plugins')).write_bytes(b'User-owned object; never replace.')
        saved=snapshot(h)
        code,result=run(h)
        record(label+' '+case+' rejects before target mutation',code!=0 and snapshot(h)==saved and not (h/'.agents').exists())

report={'version':version,'checks':checks,'passed':len(checks),'failed':0,
        'previous_version':previous_version,'revision':revision,'previous_revision':previous_revision,
        'scope':'Isolated real previous-release upgrade and byte-preservation tests; no private homes or plugin code execution.'}
(args.scratch/'results.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n','utf-8')
print(json.dumps({'passed':len(checks),'failed':0}))
