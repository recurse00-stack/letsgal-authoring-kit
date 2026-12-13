"""Optional Windows Media Foundation MP4 writer. Runs in a bounded child process.

Only local, approved JPEG frames and the accepted PCM track are provided.
Never opens a device. Presentation times are taken from the recording.
"""
import contextlib
import ctypes as c
import json
from pathlib import Path
import struct
import sys
import uuid

P, U, Q = c.c_void_p, c.c_uint32, c.c_uint64
ref = c.byref


def available():
    if sys.platform != 'win32' or c.sizeof(P) != 8:
        return False
    try:
        for dll in ('mfplat', 'mfreadwrite', 'gdiplus'):
            c.WinDLL(dll, winmode=0x800)  # system directory only
        return True
    except OSError:
        return False


def check(hr):
    if hr < 0:
        raise OSError('Media Foundation %08x' % (hr & 0xffffffff))


def call(obj, index, *args):
    table = c.cast(obj, c.POINTER(c.POINTER(P))).contents
    types = [type(x) if isinstance(x,(U,Q)) else P for x in args]
    fn = c.WINFUNCTYPE(c.c_long, P, *types)(table[index])
    result = fn(obj, *args)
    if index != 2:
        check(result)


def guid(value):
    if isinstance(value, int):
        value = '%08x-0000-0010-8000-00aa00389b71' % value
    return c.create_string_buffer(uuid.UUID(value).bytes_le)


def media_type(mf, stack, major, subtype, attrs):
    mt = P()
    check(mf.MFCreateMediaType(ref(mt)))
    stack.callback(call, mt, 2)
    call(mt,24,guid('48eba18ef8c94687bf110a74c9f96a8f'),guid(major))
    call(mt,24,guid('f7e34c9a42e84714b74bcb29d72c35e5'),guid(subtype))
    for key,val in attrs.items():
        if isinstance(val,tuple):
            call(mt,22,guid(key),Q(val[0]<<32 | val[1]))
        else:
            call(mt,21,guid(key),U(val))
    return mt


def write_sample(mf, writer, track, data, start, duration):
    with contextlib.ExitStack() as stack:
        buf,sample,ptr = P(),P(),P()
        check(mf.MFCreateMemoryBuffer(U(len(data)),ref(buf)))
        stack.callback(call,buf,2)
        call(buf,3,ref(ptr),None,None)
        try:
            c.memmove(ptr,data,len(data))
        finally:
            call(buf,4)
        call(buf,6,U(len(data)))
        check(mf.MFCreateSample(ref(sample)))
        stack.callback(call,sample,2)
        call(sample,42,buf)
        call(sample,36,Q(start))
        call(sample,38,Q(duration))
        call(writer,6,track,sample)


class Pixels(c.Structure):
    _fields_=[('width',U),('height',U),('stride',c.c_int),('format',U),('data',P),('reserved',P)]


def bitmap(gdi, path):
    pic,w,h,pixels=P(),U(),U(),Pixels()
    if gdi.GdipCreateBitmapFromFile(str(path),ref(pic)):
        raise ValueError('Bad image')
    try:
        if gdi.GdipGetImageWidth(pic,ref(w)) or gdi.GdipGetImageHeight(pic,ref(h)):
            raise ValueError('Unknown image size')
        w,h=w.value,h.value
        if not 2<=w<=8192 or not 2<=h<=8192 or w*h>17000000:
            raise ValueError('Unsupported image size')
        if gdi.GdipBitmapLockBits(pic,None,1,0x22009,ref(pixels)):
            raise ValueError('Cannot read RGB32')
        try:
            if abs(pixels.stride)<4*w or not pixels.data:
                raise ValueError('Bad stride')
            # Positive RGB32 stride uses a bottom-up DIB.
            pad=b'\0'*4 if w%2 else b''
            rows=[c.string_at(pixels.data+i*pixels.stride,w*4)+pad for i in reversed(range(h))]
            if h%2:
                rows.insert(0,rows[0])
            return w+w%2,h+h%2,b''.join(rows)
        finally:
            gdi.GdipBitmapUnlockBits(pic,ref(pixels))
    finally:
        gdi.GdipDisposeImage(pic)


def audio(path):
    wav=path.read_bytes()
    pos=12
    fmt=data=None
    while pos+8<=len(wav):
        tag,n=struct.unpack_from('<4sI',wav,pos)
        if tag==b'fmt ':fmt=wav[pos+8:pos+8+n]
        if tag==b'data':data=wav[pos+8:pos+8+n]
        pos+=8+n+n%2
    if not fmt or not data:raise ValueError('Missing PCM')
    kind,channels,rate,_,stride,bits=struct.unpack_from('<HHIIHH',fmt)
    if kind==65534:kind=struct.unpack_from('<H',fmt,24)[0]
    if channels not in (1,2) or rate not in (44100,48000) or len(data)%stride:
        raise ValueError('Unsupported channel layout or rate')
    if (kind,bits) in ((3,32),(1,32)):
        import array
        samples=memoryview(data).cast('f' if kind==3 else 'i')
        scale=32768 if kind==3 else 1/65536
        data=array.array('h',(min(32767,max(-32768,round(v*scale))) for v in samples)).tobytes()
    elif (kind,bits)!=(1,16):
        raise ValueError('Unsupported audio format')
    return channels,rate,data


def encode(folder,info):
    if not available():raise OSError('Windows codecs unavailable')
    dest=folder/'preview.mp4'
    if dest.exists():raise FileExistsError()
    frames=info['frames']
    if not 2<=len(frames)<=600 or not 0<info['duration']<=46:
        raise ValueError('Invalid recording')
    mf,rw,gdi,ole=(c.WinDLL(x,winmode=0x800) for x in ('mfplat','mfreadwrite','gdiplus','ole32'))
    with contextlib.ExitStack() as stack:
        check(ole.CoInitializeEx(None,0))
        stack.callback(ole.CoUninitialize)
        check(mf.MFStartup(0x20070,0))
        stack.callback(mf.MFShutdown)
        token=P()
        if gdi.GdiplusStartup(ref(token),(Q*3)(1,0,0),None):raise OSError('GDI+ unavailable')
        stack.callback(gdi.GdiplusShutdown,token)
        writer=P()
        check(rw.MFCreateSinkWriterFromURL(str(dest),None,None,ref(writer)))
        stack.callback(call,writer,2)
        vi,ai=U(),U()
        w,h,rgb=bitmap(gdi,folder/'frame-0000.jpg')
        attrs={'1652c33dd6b24012b83472030849a37d':(w,h),
               'c459a2e83d2c4e44b132fee5156c7bb0':(info['requested_fps'],1),
               'c6376a1e8d0a4027be456d9a0ad39bb6':(1,1),
               'e2724bb8e6764806b4b2a8d6efb44ccd':2}
        video=0x73646976
        out=media_type(mf,stack,video,0x34363248,{**attrs,'20332624fb0d4d9ebd0dcbf6786c102e':6000000})
        call(writer,3,out,ref(vi))
        source=media_type(mf,stack,video,22,attrs)
        call(writer,4,vi,source,None)
        if info['audio']:
            channels,rate,pcm=audio(folder/'mix.wav')
            au={'37e48bf5645e4c5b89deada9e29b696a':channels,'5faeeae702904c319e8ac534f68d9dba':rate,
                'f2deb57f40fa4764aa33ed4f2d1ff669':16}
            avg='1aab75c8cfef451cab95ac034b8e1731'
            out=media_type(mf,stack,0x73647561,0x1610,{**au,avg:20000})
            call(writer,3,out,ref(ai))
            source=media_type(mf,stack,0x73647561,1,{**au,avg:rate*channels*2,
                              '322de2309eeb43bdab7aff412251541d':channels*2})
            call(writer,4,ai,source,None)
        call(writer,5)
        tick=10000000
        pts=[0]+[round(float(row['t'])*tick) for row in frames[1:]]+[round(info['duration']*tick)]
        offset=0
        for i,(start,end) in enumerate(zip(pts,pts[1:])):
            if end<=start:raise ValueError('Non-increasing frame times')
            if i:
                x,y,rgb=bitmap(gdi,folder/('frame-%04d.jpg'%i))
                if (w,h)!=(x,y):raise ValueError('Frame size changed')
            write_sample(mf,writer,vi,rgb,start,end-start)
            if info['audio']:
                stop=min(len(pcm)//(channels*2),round(end*rate/tick))
                while offset<stop:
                    until=min(offset+4096,stop)
                    write_sample(mf,writer,ai,pcm[offset*channels*2:until*channels*2],
                                 offset*tick//rate,until*tick//rate-offset*tick//rate)
                    offset=until
        call(writer,11)


if __name__=='__main__':
    encode(Path.cwd(),json.load(sys.stdin))
