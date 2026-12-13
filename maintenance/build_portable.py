"""Build a Chinese Windows x64 portable kit and two independent Skill ZIPs, offline."""
import argparse
from hashlib import sha256
import json
from pathlib import Path
import zipfile
from release_manifest import release_files
from stage_publication import ordinary, overlaps
from review_release import audit, inspect_text
from sync_shared_skill import check_shared
from workbench_runtime import runtime_files, file_map, relative


def digest(data):
    return sha256(data).hexdigest()


def batch(command):
    return ('@echo off\nsetlocal DisableDelayedExpansion\n'+command+'\n').replace('\n','\r\n').encode('ascii')


def archive(path, rows):
    seen=set()
    with zipfile.ZipFile(path,'x',zipfile.ZIP_DEFLATED,compresslevel=7) as out:
        for name,data in sorted(rows.items()):
            assert name.casefold() not in seen and '\\' not in name and ':' not in name
            assert not any(k in ('','.','..') for k in name.split('/'))
            seen.add(name.casefold())
            info=zipfile.ZipInfo(name,date_time=(2026,1,1,0,0,0))
            info.compress_type=zipfile.ZIP_DEFLATED
            out.writestr(info,data)
    with zipfile.ZipFile(path) as z:
        assert z.testzip() is None and set(z.namelist())==set(rows)
        for name,data in rows.items():
            assert z.read(name)==data
    return {'name':path.name,'files':len(rows),'bytes':path.stat().st_size,'sha256':digest(path.read_bytes())}


def codex_prompt(files):
    # Use the same block the reader copies. Keep the plain text outside the installed Skill.
    guide=files['docs/wiki/01-start.md'].decode('utf-8')
    section=guide.split('## 交给 Codex 安装和试用\n',1)[1].split('\n## ',1)[0]
    paragraphs=section.split('\n\n')
    blocks=[part for part in paragraphs if part.startswith('> ')]
    assert len(blocks)==1
    lines=blocks[0].splitlines()
    assert all(line=='>' or line.startswith('> ') for line in lines)
    message='\r\n'.join(line[2:] for line in lines)
    assert message and not inspect_text(message)
    return {'给 Codex 的提示词.txt':message.encode('utf-8-sig')}


def build(root, deps, output):
    assert __debug__, 'Run without -O'
    for path in (root,deps,output):
        ordinary(path)
    if output.exists() or any(overlaps(output,p) for p in (root,deps)):
        raise ValueError('Use a new output directory outside source and runtime files')
    assert check_shared(root)['status']=='identical'
    assert audit(root)['status']=='passed'
    files={p.relative_to(root).as_posix():p.read_bytes() for p in release_files(root)}
    product=json.loads(files['bundle.json'])
    revision=product['revision']
    expected={line[66:]:line[:64] for line in files['SHA256SUMS.txt'].decode().splitlines()}
    assert expected=={k:digest(v) for k,v in files.items() if k!='SHA256SUMS.txt'}
    rt=relative(deps,'Runtime')
    pin=json.loads(files['maintenance/runtime-files.json'])
    assert file_map(rt)==pin['files']
    binaries={name:relative(rt,name).read_bytes() for name in pin['files']}
    assert {n:digest(d) for n,d in binaries.items()}==pin['files']
    assert {'python.exe','pythonw.exe','LICENSE.txt','process_audio_capture/LICENSE','python314.zip'}<=set(binaries)
    entry={
        '打开工作台.cmd':batch('"%~dp0Application\\Open-Workbench.cmd"'),
        '安装或更新 Skill.cmd':batch('"%~dp0Application\\Install.cmd"'),
        '检查运行环境.cmd':batch('"%~dp0Application\\Runtime\\python.exe" -B -X utf8 "%~dp0Application\\maintenance\\portable.py" --check\nset "result=%ERRORLEVEL%"\npause\nexit /b %result%'),
        '离线阅读.html': ('<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
            '<meta http-equiv="refresh" content="0; url=Application/MANUAL.html"><title>LetsGal 离线阅读</title>'
            '<a href="Application/MANUAL.html">打开离线指南</a></html>').encode(),
        '使用说明.txt':b'\xef\xbb\xbf'+files['PORTABLE.md'].replace(b'\n',b'\r\n')}
    prompt=codex_prompt(files)
    entry.update(prompt)

    assert all(not inspect_text(v.decode('utf-8-sig')) for v in entry.values())
    rows={**entry,**{'Application/'+n:v for n,v in files.items()},
          **{'Application/Runtime/'+n:v for n,v in binaries.items()}}
    rows['SHA256SUMS.txt']=''.join(digest(v)+'  '+n+'\n' for n,v in sorted(rows.items())).encode()
    output.mkdir(parents=True)
    stem='letsgal-authoring-kit-'+product['version']+('-'+revision if 'preview.' in revision else '')
    artifacts=[archive(output/(stem+'-windows-x64.zip'),{'LetsGal Authoring Kit/'+n:v for n,v in rows.items()})]
    for row in product['channels']:
        manifest=json.loads(files[row['bundle']])
        assert row['revision']==manifest['revision'] and row['version']==manifest['version']
        skill='channels/'+row['id']+'/skills/letsgal-authoring/'
        payload={n[len(skill):]:v for n,v in files.items() if n.startswith(skill)}
        assert {n:digest(v) for n,v in payload.items()}=={f['path']:f['sha256'] for f in manifest['files']}
        assert {'SKILL.md','LICENSE','scripts/win_video.py','scripts/capture_preview.py'}<=set(payload)
        name='letsgal-authoring-skill-'+row['id']+'-'+row['version']+('-'+row['revision'] if 'preview.' in row['revision'] else '')+'.zip'
        skill_files={'letsgal-authoring/'+n:v for n,v in payload.items()}
        artifacts.append(archive(output/name,{**prompt,**skill_files}))
    (output/'SHA256SUMS.txt').write_bytes(''.join(x['sha256']+'  '+x['name']+'\n' for x in artifacts).encode())
    report={'revision':revision,'platform':'Windows x64','source_files':len(files),
        'runtime_files':len(binaries),'archives':artifacts,'all_members_verified':True}
    (output/'manifest.json').write_bytes((json.dumps(report,indent=2)+'\n').encode())
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--deps',type=Path,required=True,help='Directory containing the pinned Runtime folder')
    parser.add_argument('--output',type=Path,required=True)
    opt=parser.parse_args()
    print(json.dumps(build(Path(__file__).resolve().parents[1],opt.deps,opt.output)))
