"""Read-only capability report. A tool listing and loaded libraries do not prove playback or model perception."""
import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parent))
import preview_media as media
import win_video

RELEVANT=('story_read','story_edit_blocks','story_write_script','project_validate','stage_edit',
          'preview_get_state','preview_control','preview_capture','history_checkpoint',
          'studio_file_edit_begin','studio_flush_saves','build_read','build_start','studio_open_project')
READ={'read','readOnly','read-only','readonly'}
WRITE={'full','write','edit','readWrite','read-write','readwrite'}


def assess(status, names, target=None, channel=None):
    version=(status.get('studio') or {}).get('version','')
    access=(status.get('connection') or {}).get('access')
    groups=(status.get('toolGroups') or {}).get('enabled',[])
    project=status.get('project') or {}
    if not isinstance(version,str) or not re.fullmatch(r'[0-9a-zA-Z._+ -]{1,80}',version):
        version='unknown'
    route='unknown'
    if re.fullmatch(r'3\.(?:5|0)\.(?:0|[1-9]\d*)(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?',version):route='stable'
    if re.fullmatch(r'2\.(?:9|8)\.(?:0|[1-9]\d*)-beta(?:\.(?:0|[1-9]\d*|[a-zA-Z][a-zA-Z0-9-]*))*(?:\+[0-9A-Za-z-]+(?:\.[0-9A-Za-z-]+)*)?',version):route='beta'
    flags=[]
    if access not in READ|WRITE:flags.append('approval-or-unknown')
    elif access in READ:flags.append('read-only')
    if not project.get('id'):flags.append('no-confirmed-project')
    if target and project.get('id') and target!=project.get('id'):flags.append('target-changed')
    if route=='unknown':flags.append('check-exact-version')
    elif channel and route!=channel:flags.append('channel-mismatch')
    editing=project.get('userEditing')
    if isinstance(editing,dict):editing=any(editing.values())
    if editing or project.get('loading') or project.get('pendingSaves') or project.get('lastSaveFailed'):
        flags.append('busy-or-unsaved')
    if 'preview' not in groups:flags.append('preview-disabled')
    return dict(studio='reached',version=version,route=route,access='read' if access in READ else 'write' if access in WRITE else 'pending-or-unknown',
                groups=sorted({k for k in groups if k in ('core','story','stage','assets','l10n','preview','ui','data','advanced','dev')}),
                tools=[k for k in RELEVANT if k in names],checks=flags)


def check_studio(endpoint=None,target=None,channel=None):
    from capture_preview import Studio
    api=Studio(endpoint)
    try:
        api.start()
        status=api.tool('studio_get_status')
        names=set()
        params={}
        for _ in range(5):
            listing=api.rpc('tools/list',params)
            names.update(item['name'] for item in listing['tools'])
            if not listing.get('nextCursor'):break
            params={'cursor':listing['nextCursor']}
        return assess(status,names,target,channel)
    finally:
        api.close()


def report(args):
    facts=dict(python=sys.version.split()[0],audio='unavailable',video='unavailable',studio='unchecked',
               inputs={k:'reported-in-session' if k in args.observed else 'unknown' for k in ('image','video','audio')})
    try:
        media.audio_driver()
        facts['audio']='loaded'
    except (media.Stop,OSError,ImportError,AttributeError,ValueError):
        pass
    try:
        tool=media.encoder()
        if tool=='@windows' and win_video.available():facts['video']='windows'
        elif tool and tool!='@windows':facts['video']='ffmpeg-present'
    except (media.Stop,OSError,KeyError,TypeError,ValueError,AttributeError):
        facts['video']='check-config'
    if args.studio:
        try:
            facts.update(check_studio(args.endpoint,args.project,args.channel))
        except media.Stop as error:
            code=str(error)
            facts.update(studio='unconfirmed',reason=code if re.fullmatch('[A-Z_0-9]{1,60}',code) else 'CHECK_STATUS')
        except (FileNotFoundError,KeyError,ModuleNotFoundError):
            facts.update(studio='unconfirmed',reason='CHECK_CLIENT_CONFIG')
        except Exception:
            facts.update(studio='unconfirmed',reason='CHECK_CONNECTION')
    return facts


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--studio',action='store_true',help='Contact only the configured local Studio status and tool list')
    p.add_argument('--endpoint')
    p.add_argument('--channel',choices=('stable','beta'))
    p.add_argument('--project',help='Expected id. Never printed.')
    p.add_argument('--observed',action='append',choices=('image','video','audio'),default=[],
                   help='Only after the current model actually received and interpreted a sample')
    args=p.parse_args()
    print(json.dumps(report(args),ensure_ascii=False))


if __name__=='__main__':main()
