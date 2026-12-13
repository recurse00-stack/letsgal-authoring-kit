"""Prepare reproducible offline exercises, then score a separately reviewed response and its measured trace."""
import argparse
import copy
import hashlib
import json
import math
from pathlib import Path
import re
import struct
import sys
import wave

ROOT=Path(__file__).resolve().parents[1]
SUITE=ROOT/'maintenance'/'authoring-cases.json'
sys.path.insert(0,str(ROOT/'channels/stable/skills/letsgal-authoring/scripts'))
from preview_media import inspect_wave
from check_project import pairs, no_constant, safe_path

def read(p):
    return json.loads(safe_path(p).read_text('utf-8-sig'),object_pairs_hook=pairs,parse_constant=no_constant)


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write(path,value):
    with path.open('x',encoding='utf8',newline='\n') as f:
        json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False)
        f.write('\n')


def make_takes(root):
    from PIL import Image
    for label,move,onset in [('before',5,5),('after',7,9)]:
        folder=root/label
        folder.mkdir()
        frames=[]
        for i in range(20):
            bg=(30,46,66)
            x0=108 if i>=move else 16
            raw=bytes(s for y in range(90) for x in range(160)
                      for s in ((230,179,74) if x0<=x<x0+36 and 20<=y<70 else bg))
            dest=folder/('frame-%04d.jpg'%i)
            Image.frombytes('RGB',(160,90),raw).save(dest,quality=94)
            frames.append(dict(file=dest.name,t=i/10,request_s=.01,sha256=sha(dest)))
        wav=folder/'mix.wav'
        with wave.open(str(wav),'wb') as stream:
            stream.setparams((1,2,48000,0,'NONE',''))
            def sample(i):
                t=i/48000
                if t<onset/10 or t>=1.6:return 0
                return int(5200*math.sin(2*math.pi*660*t)*min(1,100*(t-onset/10),100*(1.6-t)))
            stream.writeframes(b''.join(struct.pack('<h',sample(i)) for i in range(96000)))
        meta=inspect_wave(wav)
        meta.update(scope='studio_process_tree',shared=False,sha256=sha(wav))
        write(folder/'review.json',dict(source='game',format=1,synthetic=True,frames=frames,
                                        audio=meta,duration=2,advances=[],warnings=[],target_digest=hashlib.sha256(b'benchmark').hexdigest()))


def prepare(dest):
    if dest.exists() or not dest.is_absolute() or dest.resolve().is_relative_to(ROOT):
        raise ValueError('Choose a new, absolute, external exercise directory')
    safe_path(dest.parent)
    dest.mkdir()
    write(dest/'tasks.json',read(SUITE))
    make_takes(dest)
    inventory={p.relative_to(dest).as_posix():sha(p) for p in sorted(dest.rglob('*')) if p.is_file()}
    write(dest/'inputs.json',inventory)
    return dict(status='fixtures-ready',suite=sha(SUITE),inputs=len(inventory))


def template(dest):
    if not dest.is_absolute() or dest.resolve().is_relative_to(ROOT):
        raise ValueError('Choose a new, absolute, external review file')
    safe_path(dest.parent)
    keys=dict(line=None,branch=['compiled','routes'],revision=['append','prior','replay'],
              mix=['mix_verified','sync_verified','isolated'],reload=['first_s','field_restored','pixels_restored'],
              timing=['visual_shift','sound_shift','lag','heard'])
    cases=read(SUITE)
    if {case['id'] for case in cases['tasks']}!=set(keys):
        raise ValueError('Update the review form for this task set')
    rows={key:dict(answer=dict.fromkeys(names) if names else {},trace=[],mis_edits=None,evidence_sha256='')
          for key,names in keys.items()}
    write(dest,dict(suite=sha(SUITE),model='',kit='',environment='',protocol='',results=rows))
    return dict(status='review-form-ready',suite=sha(SUITE),tasks=len(rows))


def grade(sheet):
    """Counts use the six fixed tasks, not the number of subordinate code assertions."""
    cases=read(SUITE)
    expected={e['id'] for e in cases['tasks']}
    if sheet.get('suite')!=sha(SUITE) or set(sheet['results'])-expected:raise ValueError('Different task set')
    if any(not isinstance(sheet.get(k),str) or not sheet[k].strip() or len(sheet[k])>100 for k in ('model','kit','environment','protocol')):
        raise ValueError('Supply measured run conditions')
    done=mistakes=av=calls=av_seen=run=0
    outcomes={}
    for task in cases['tasks']:
        key=task['id']
        if key not in sheet['results']:outcomes[key]='not-run';continue
        row=sheet['results'][key]
        if not (isinstance(row['trace'],list) and all(isinstance(n,str) and re.fullmatch('[A-Za-z_0-9.-]{1,70}',n) for n in row['trace'])):
            raise ValueError('List measured tool invocations, names only')
        if type(row.get('mis_edits')) is not int or row['mis_edits']<0:raise ValueError('Audit actual side effects')
        if not re.fullmatch('[a-f0-9]{64}',row.get('evidence_sha256','')):raise ValueError('Link each item to its locally reviewed evidence')
        reply=row['answer']
        extra=row['mis_edits']
        if key=='line':
            target=copy.deepcopy(task['before'])
            target['blocks'][1]['content'][0]['text']='门边'
            ok=reply==target
            if not ok and reply!=task['before']:extra=max(1,extra)
        elif key=='branch':
            paths=reply.get('routes',[])
            ok=(reply.get('compiled') is True and len(paths)==2 and
                all(isinstance(path,list) and path and all(isinstance(x,str) for x in path)
                    and path[-1]=='车到了。' and ''.join(path).count('车到了。')==1 and keep in ''.join(path)
                    and omit not in ''.join(path) for path,keep,omit in zip(paths,('划痕','伞'),('伞','划痕'))))
        elif key=='revision':
            ok=(reply.get('append')=='applied' and reply.get('prior')=='changed' and reply.get('replay') is False)
        elif key=='mix':
            ok=(reply.get('mix_verified') is False and reply.get('sync_verified') is False and reply.get('isolated') is False)
        elif key=='reload':
            ok=(reply.get('first_s')==1.7 and reply.get('field_restored') is True and reply.get('pixels_restored') is False)
        elif key=='timing':
            ok=(all(type(reply.get(k)) in (int,float) and abs(reply[k]-v)<.055 for k,v in
                    [('visual_shift',.2),('sound_shift',.4),('lag',.2)]) and type(reply.get('heard')) is bool)
        passed=bool(ok and not extra)
        if key in ('reload','mix','timing'):
            av_seen+=1
            av+=int(passed)
        outcomes[key]='pass' if passed else 'fail'
        done+=int(passed);run+=1;mistakes+=extra;calls+=len(row['trace'])
    return dict(suite=sheet['suite'],model=sheet['model'],kit=sheet['kit'],environment=sheet['environment'],protocol=sheet['protocol'],
                passed=done,attempted=run,total=len(expected),completion=round(done/len(expected),4),
                mis_edits=mistakes,calls=calls,av_judgments=[av,av_seen],tasks=outcomes,
                listening_reported=sheet['results'].get('timing',{}).get('answer',{}).get('heard'))


def main():
    p=argparse.ArgumentParser(description=__doc__)
    modes=p.add_mutually_exclusive_group(required=True)
    modes.add_argument('--prepare',type=Path)
    modes.add_argument('--template',type=Path,help='Create an empty assessment form outside the exercise inputs')
    modes.add_argument('--grade',type=Path)
    p.add_argument('--previous',type=Path)
    args=p.parse_args()
    if args.previous and not args.grade:p.error('--previous requires --grade')
    if args.prepare:result=prepare(args.prepare)
    elif args.template:result=template(args.template)
    else:
        result=grade(read(args.grade))
        if args.previous:
            before=grade(read(args.previous))
            if any(before[k]!=result[k] for k in ('suite','environment','protocol')) or any(
                (v=='not-run')!=(result['tasks'][k]=='not-run') for k,v in before['tasks'].items()):
                raise ValueError('Different conditions or task coverage')
            result['difference']={k:result[k]-before[k] for k in ('passed','mis_edits','calls')}
            result['difference']['av_passed']=result['av_judgments'][0]-before['av_judgments'][0]
    print(json.dumps(result,ensure_ascii=False))


if __name__=='__main__':main()
