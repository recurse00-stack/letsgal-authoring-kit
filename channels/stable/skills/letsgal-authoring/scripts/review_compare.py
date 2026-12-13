"""Point to review moments in two authorized game takes. No playback, inference of intent, or extra audio."""
import argparse
from contextlib import contextmanager
import ctypes as ct
import hashlib
import json
import math
from pathlib import Path
import re
import sys

sys.path.insert(0,str(Path(__file__).resolve().parent))
from check_project import pairs, safe_path, no_constant
from preview_media import inspect_wave, Stop

def number(v,low,high):
    if type(v) not in (int,float) or not math.isfinite(v) or not low<=v<=high:raise Stop('INVALID_TIMING')
    return v


def checked(path,expected,limit):
    p=safe_path(path)
    if not p.is_file() or p.stat().st_size>limit:raise Stop('SAMPLE_LIMIT')
    if expected is not None and hashlib.sha256(p.read_bytes()).hexdigest()!=expected:raise Stop('SAMPLE_CHANGED')
    return p


@contextmanager
def reader():
    if sys.platform=='win32' and ct.sizeof(ct.c_void_p)==8:
        from win_video import bitmap
        lib=ct.WinDLL('gdiplus',winmode=0x800)
        token=ct.c_void_p()
        if lib.GdiplusStartup(ct.byref(token),(ct.c_uint64*3)(1,0,0),None):raise Stop('IMAGE_DECODER_UNAVAILABLE')
        try:yield lambda p:bitmap(lib,p)
        finally:lib.GdiplusShutdown(token)
    else:
        try:from PIL import Image
        except ImportError:yield None;return
        def decode(p):
            with Image.open(p) as image:
                if image.width*image.height>17_000_000 or min(image.size)<2:raise Stop('IMAGE_LIMIT')
                return (*image.size,image.convert('RGB').tobytes('raw','BGRX',0,-1))
        yield decode


def pixels(data,roi):
    width,height,raw=data
    def sample(u,v):
        x=min(width-1,int(width*(roi[0]+u*(roi[2]-roi[0]))))
        y=min(height-1,int(height*(roi[1]+v*(roi[3]-roi[1]))))
        idx=4*((height-1-y)*width+x)
        return raw[idx:idx+3]
    return [sample((x+.5)/40,(y+.5)/24) for y in range(24) for x in range(40)]


def distance(a,b):
    if a is None or b is None:return None
    return round(sum(abs(s-t) for u,v in zip(a,b) for s,t in zip(u,v))/len(a)/3,2)


def color_range(px):
    """Variation around each channel mean. A decrease may indicate a cover or an intended fade."""
    if px is None:return None
    channels=list(zip(*px))
    return round(sum(math.sqrt(max(0,sum(x*x for x in c)/len(c)-(sum(c)/len(c))**2)) for c in channels)/3,2)


def changes(left,right):
    a,b=color_range(left),color_range(right)
    chroma=[None if px is None else round(sum(max(rgb)-min(rgb) for rgb in px)/len(px),2) for px in (left,right)]
    return dict(mean_rgb_delta=distance(left,right),mean_chroma=chroma,channel_spread=[a,b],
                gray_to_color_candidate=bool(chroma[0] is not None and chroma[0]<5 and chroma[1]>12),
                detail_loss_candidate=bool(a is not None and a>=12 and b<=a*.2))


def stills(a,b,roi=(0,0,1,1)):
    """Compare the same game viewport in two user-approved stills. No timestamps or automatic match."""
    if not (0<=roi[0]<roi[2]<=1 and 0<=roi[1]<roi[3]<=1):raise Stop('INVALID_REGION')
    with reader() as decode:
        if not decode:raise Stop('IMAGE_DECODER_UNAVAILABLE')
        images=[]
        for path in (a,b):
            path=checked(path,None,12_000_000)
            if path.suffix.lower() not in ('.jpg','.jpeg','.png'):raise Stop('EXPECTED_GAME_STILL')
            images.append(decode(path))
        if images[0][:2]!=images[1][:2]:raise Stop('FRAME_SIZE_CHANGED')
        return dict(status='review-required',region=roi,flags=['VERIFY_SAME_PROJECT_AND_VIEW','STILLS_ONLY'],
                    **changes(*(pixels(img,roi) for img in images)))


def sound(folder,doc):
    meta=doc.get('audio')
    if not meta:return dict(status='not-recorded')
    if meta.get('shared') is not False or meta.get('scope')!='studio_process_tree':
        return dict(status='shared-or-unknown-not-evaluated')
    if meta.get('file')!='mix.wav':raise Stop('UNEXPECTED_TRACK')
    wave=inspect_wave(checked(folder/'mix.wav',meta.get('sha256'),64_000_000))
    if not all(math.isfinite(x) for x in [wave['peak'],*wave['rms_100ms']]):raise Stop('INVALID_PCM')
    if any(meta.get(k)!=wave[k] for k in ('signal','rate','channels','duration','peak','rms_100ms')):
        raise Stop('MIX_DOES_NOT_MATCH_RECORD')
    if not wave['signal']:return dict(status='silent-or-undetected')
    levels=wave['rms_100ms']
    typical=sorted(levels)[int(.90*len(levels))]
    threshold=max(0.0001,typical*.02)
    jumps=[]
    quiet=[]
    first=None
    start=None
    for i,level in enumerate(levels):
        if level>threshold:
            if first is None:first=i
            if start is not None and i-start>=3:quiet.append([start/10,i/10])
            start=None
        elif start is None:start=i
        if i and max(levels[i-1],level)>max(0.003,threshold*5):
            change=round(20*math.log10(max(level,1e-6)/max(levels[i-1],1e-6)),1)
            if abs(change)>=10:jumps.append([i/10,change])
    if start is not None and len(levels)-start>=3:quiet.append([start/10,wave['duration']])
    skew=round(wave['duration']-doc['duration'],4)
    return dict(status='clock-mismatch' if abs(skew)>.12 else 'process-signal-review-required',
        duration_s=wave['duration'],duration_delta_s=skew,first_signal_s=None if first is None else first/10,
        rms_threshold=round(threshold,7),peak=wave['peak'],near_full_scale=wave['peak']>=.999,
        quiet_s=quiet[:30],jumps_s_db=sorted(jumps,key=lambda r:-abs(r[1]))[:12],
        hash_checked=bool(meta.get('sha256')))


def header(folder):
    raw=checked(folder/'review.json',None,2_000_000)
    doc=json.loads(raw.read_text('utf8'),object_pairs_hook=pairs,parse_constant=no_constant)
    if doc.get('format')!=1 or doc.get('source')!='game':raise Stop('REQUIRE_GAME_REVIEW')
    target=doc.get('target_digest')
    if target is not None and (not isinstance(target,str) or not re.fullmatch('[a-f0-9]{64}',target)):raise Stop('BAD_TARGET_RECORD')
    return doc


def take(folder,decode,roi,doc):
    duration=number(doc['duration'],0.001,46)
    if not 2<=len(doc['frames'])<=600:raise Stop('FRAME_COUNT')
    samples=[]
    cues=[]
    prev=None
    size=None
    times=[]
    hashed=True
    for i,frame in enumerate(doc['frames']):
        t=number(frame['t'],0,duration)
        if times and times[-1]>=t:raise Stop('OUT_OF_ORDER')
        times.append(t)
        if frame['file']!='frame-%04d.jpg'%i:raise Stop('FRAME_SEQUENCE')
        if not frame.get('sha256'):hashed=False
        p=checked(folder/frame['file'],frame.get('sha256'),12_000_000)
        px=None
        if decode:
            image=decode(p)
            if size and size!=image[:2]:raise Stop('FRAME_SIZE_CHANGED')
            size=image[:2]
            px=pixels(image,roi)
            if prev:
                delta=distance(prev,px)
                if delta>=12:cues.append(dict(t=t,delta=delta,frame=i))
            prev=px
        samples.append((t,i,px))
    gap=max(b-a for a,b in zip([0]+times,times+[duration]))
    warnings=[x for x in doc.get('warnings',[]) if isinstance(x,str) and re.fullmatch('[A-Z0-9_]{1,70}',x)]
    if gap>.25 and 'SPARSE_FRAMES' not in warnings:warnings.append('CHECK_FRAME_GAPS')
    if not hashed:warnings.append('LEGACY_NO_FRAME_HASH')
    audio=sound(folder,doc)
    advances=[number(v,0,duration) for v in doc.get('advances',[])]
    if len(advances)>20 or sorted(set(advances))!=advances:raise Stop('INVALID_ADVANCE')
    summary=dict(duration_s=duration,frames=len(times),max_gap_s=round(gap,4),advances_s=advances,
                 visual_cues=sorted(cues,key=lambda c:-c['delta'])[:12],audio=audio,warnings=warnings)
    if size:summary['size']=size
    return summary,samples,doc.get('target_digest'),doc.get('studio_version')


def compare(a,b,anchors=(),roi=(0,0,1,1)):
    if not (0<=roi[0]<roi[2]<=1 and 0<=roi[1]<roi[3]<=1):raise Stop('INVALID_REGION')
    doc1,doc2=header(a),header(b)
    left,right=doc1.get('target_digest'),doc2.get('target_digest')
    if left and right and left!=right:raise Stop('DIFFERENT_PROJECTS')
    with reader() as decode:
        first,source,_,ver1=take(a,decode,roi,doc1)
        second,target,_,ver2=take(b,decode,roi,doc2)
    flags=[]
    if not left or not right:flags.append('CHECK_TARGET_MANUALLY')
    if ver1!=ver2:flags.append('DIFFERENT_STUDIO_VERSION')
    if not decode:flags.append('NO_PIXEL_DECODER')
    if first.get('size')!=second.get('size'):flags.append('VERIFY_VIEWPORT_CHANGED')
    events1,events2=first['advances_s'],second['advances_s']
    if len(events1)!=len(events2):flags.append('ADVANCE_COUNT_DIFFERS')
    audio_a,audio_b=first['audio'],second['audio']
    onset=None
    if all(s['status']=='process-signal-review-required' and s.get('first_signal_s') is not None for s in (audio_a,audio_b)):
        onset=round(audio_b['first_signal_s']-audio_a['first_signal_s'],3)
    else:flags.append('NO_COMPARABLE_AUDIO_ONSET')
    if anchors:pairs_to_test=anchors
    elif events1 and len(events1)==len(events2):pairs_to_test=zip(events1,events2)
    else:
        flags.append('VERIFY_ROUTE_AND_ALIGNMENT')
        pairs_to_test=[(v,v) for v in (min(first['duration_s'],second['duration_s'])*x/10 for x in range(1,10))]
    points=[]
    for t1,t2 in pairs_to_test:
        number(t1,0,first['duration_s']);number(t2,0,second['duration_s'])
        x=min(source,key=lambda s:abs(s[0]-t1))
        y=min(target,key=lambda s:abs(s[0]-t2))
        gap=round(max(abs(x[0]-t1),abs(y[0]-t2)),4)
        points.append(dict(anchors_s=[t1,t2],sample_s=[x[0],y[0]],frames=[x[1],y[1]],offset_s=round(t2-t1,4),
                           max_distance_s=gap,uncertain=gap>.2,**changes(x[2],y[2])))
    return dict(status='review-required',before=first,after=second,region=roi,
                onset_shift_s=onset,points=points,flags=flags)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('before',type=Path);p.add_argument('after',type=Path)
    p.add_argument('--at',nargs=2,type=float,action='append',metavar=('BEFORE_S','AFTER_S'))
    p.add_argument('--region',nargs=4,type=float,default=(0,0,1,1),metavar=('LEFT','TOP','RIGHT','BOTTOM'))
    p.add_argument('--stills',action='store_true',help='Two authorized game screenshots instead of recorded folders')
    args=p.parse_args()
    if args.stills and args.at:p.error('Stills have no measured timeline')
    try:result=stills(args.before,args.after,args.region) if args.stills else compare(args.before,args.after,args.at,args.region)
    except Stop as e:result={'status':'blocked','reason':str(e)}
    except (OSError,KeyError,TypeError,AttributeError,IndexError,ValueError,OverflowError,RecursionError,ImportError):
        result={'status':'blocked','reason':'CHECK_MEASURED_TAKES'}
    print(json.dumps(result,ensure_ascii=False,allow_nan=False))
    return int(result['status']=='blocked')


if __name__=='__main__':raise SystemExit(main())
