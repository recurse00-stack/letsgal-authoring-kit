"""On-demand, loopback-only Wiki management. Python standard library; no package execution."""
import argparse
import html
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import hmac
import json
from pathlib import Path
import re
import secrets
import threading
import time
from urllib.parse import urlsplit
import webbrowser
import workbench_runtime as w
import workbench_packages as packages
import workbench_personal as personal
import workbench_tools as tools
import workbench_vault as vault
from workbench_library import INVALID, diagnostic
from workbench_install import canonical, marker

def snapshot(area):
    issues=[]
    return dict(catalog=packages.catalog(area,issues=issues),library=packages.library(area,issues=issues),issues=issues)


def public_page(area):
    # Read only the checked distribution page. Never strip private data from an already populated page.
    page=canonical(area,'MANUAL.public.html').decode('utf-8-sig')
    m=re.search(r'(<script id="wiki-data" type="application/json">)(.*?)(</script>)',page,re.S)
    data=json.loads(m[2])
    if data.get('library',{}).get('items') or data.get('local') or data.get('manager'):
        raise ValueError('Expected a clean public guide')
    data['presentation']=True
    encoded=json.dumps(data,ensure_ascii=False).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
    page=page[:m.start(2)]+encoded+page[m.end(2):]
    return w.rewrite_document_links(page,lambda m:m[0] if m[1].startswith(('#','https://')) else '').encode('utf8')


def startup_help(error):
    msg=str(error)
    if 'downgrade' in msg:return '本机版本更新。请从个人区根目录的 Open-Workbench.cmd 打开。'
    if 'operation is active' in msg:return '另一项资料操作正在进行，请待操作结束后重新打开。'
    if 'runtime' in msg.lower():return '随包运行库缺失或校验失败。请重新完整解压，保留现有用户目录。'
    if 'Protected' in msg or 'receipt' in msg or 'Unrecognized' in msg:return '本机程序或安装记录有变化。请保留原件，核对安装备份和当前版本。'
    if isinstance(error,PermissionError):return '个人目录无法读写，请检查文件占用与目录权限。'
    if isinstance(error,FileNotFoundError):return '缺少工作台文件。请完整解压，或先打开包中的离线手册。'
    return '请保留个人目录，核对解压文件和目录可读性。也可以先用离线阅读。'



# Only appearance preferences are writable here. Unrecognized files are left intact.
def valid_appearance(value):
    return (isinstance(value,dict) and set(value)=={'scene','motion'}
            and value['scene'] in ('auto','dawn','dusk','night') and type(value['motion']) is bool)


def appearance(area):
    path=w.relative(area,'workbench/appearance.json')
    if not path.exists():
        return {'scene':'auto','motion':True,'fingerprint':'new'}
    if path.stat().st_size>1024:
        raise ValueError('Unrecognized appearance file')
    raw=w.read_bytes(path)
    value=json.loads(raw.decode('utf-8'),object_pairs_hook=w.unique)
    if not valid_appearance(value):
        raise ValueError('Unrecognized appearance file')
    return {**value,'fingerprint':w.sha(raw)}


def set_appearance(area,request):
    expected=request.get('expected')
    choice={k:v for k,v in request.items() if k!='expected'}
    if not isinstance(expected,str) or not valid_appearance(choice):
        raise ValueError('Invalid appearance settings')
    with w.lock(area):
        current=appearance(area)
        if expected!=current['fingerprint']:
            return 409,{'status':'conflict','current':current}
        path=w.relative(area,'workbench/appearance.json')
        w.commit_files(area,{path:w.encode(choice)},'appearance')
        return 200,appearance(area)


# Only checked stages and anonymous counts are exposed by the startup page.
STAGES={'source':'读取创作指南','registry':'核对资料登记','mounts':'核对插件与附加资料',
        'personal':'读取个人资料','index':'整理本地索引','finish':'准备首页','ready':'准备就绪'}


def loading_page(progress, motion):
    markup="""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>正在打开 · LetsGal</title><style>
*{box-sizing:border-box}body{margin:0;min-height:100vh;display:grid;place-items:center;background:#f5f7fb;
font:14px/1.6 "Segoe UI","Microsoft YaHei",sans-serif;color:#132442}
main{width:min(400px,86vw);padding:24px 0}
header{display:flex;align-items:center;gap:12px;font-size:22px;font-weight:650}
small{color:#506c94;font-size:11px;letter-spacing:.2em;margin-left:auto}
.track{margin:46px 4px 15px;position:relative;height:3px;border-radius:4px;background:#ccd6ea}
.track:before{content:"";position:absolute;left:0;top:0;bottom:0;width:var(--distance);background:#3859ae}
#train{position:absolute;left:var(--distance);bottom:1px;transform:translateX(-50%);width:48px}
#phase{display:flex;justify-content:space-between;gap:12px;align-items:baseline;color:#445977}
#count{white-space:nowrap;font-variant-numeric:tabular-nums}#problem{line-height:1.8}
@media(prefers-reduced-motion:no-preference){
body[data-motion=on] #train{transition:left .21s ease-out}
body[data-motion=on] .track:before{transition:width .21s ease-out}}
</style></head><body data-motion="@@MOTION@@"><main>
<header><svg width="33" height="35" viewBox="0 0 40 40" aria-hidden="true">
<path fill="#1b969e" d="M2 11c8 0 12 3 16 6v18C12 31 8 30 2 30Z"/><path fill="#5269bd" d="M38 11c-8 0-12 3-16 6v18c6-4 10-5 16-5Z"/><path fill="#f29c51" d="M20 1c1 6 2 7 7 8-5 1-6 3-7 8-1-5-2-7-7-8 5-1 6-2 7-8Z"/></svg>
LetsGal <small>AUTHORING KIT</small></header>
<div class="track" aria-hidden="true"><svg id="train" viewBox="0 0 50 22">
<path fill="#243658" d="M2 16V6Q2 4 5 4H39Q45 4 47 14V18H2ZM10 4l4-3h8l-4 3Z"/>
<path fill="#ed8658" d="M2 12H46v4H2Z"/><path fill="#ffdf90" d="M5 7h6v4H5Zm9 0h6v4h-6Zm9 0h6v4h-6Zm12 0h7l2 4h-9Z"/>
<circle cx="10" cy="18" r="3" fill="#243658"/><circle cx="38" cy="18" r="3" fill="#243658"/></svg></div>
<div id="phase" role="status"><span id="message"></span><span id="count"></span></div>
<p id="problem" hidden>请检查是否完整解压、挂载资料是否可读，或是否还有资料操作未结束。保留个人目录，重新运行启动器。也可以先用离线阅读。</p>
<noscript>请稍候刷新页面，或打开离线阅读。</noscript></main>
<script>
const stages=@@STAGES@@;
function fail(){
 document.getElementById('message').textContent='工作台未能打开';
 document.getElementById('count').textContent='';
 document.getElementById('problem').hidden=false;
}
function show(s) {
 if (s.stage==='error') {fail();if(s.help)document.getElementById('problem').textContent=s.help;return}
 if (s.stage==='ready') {location.reload();return}
 const index=Object.keys(stages).indexOf(s.stage);
 const fraction=s.total?s.done/s.total:0;
 const pos=(index+fraction)/(Object.keys(stages).length-1);
 document.documentElement.style.setProperty('--distance',(8+pos*84)+'%');
 document.getElementById('message').textContent=stages[s.stage]+'…';
 document.getElementById('count').textContent=s.total?s.done+' / '+s.total:'';
 setTimeout(check,130);
}
async function check(){
 try{
  const res=await fetch('/api/startup',{cache:'no-store',headers:{'X-LetsGal-Session':location.pathname.split('/')[2]}});
  if(!res.ok) throw Error();
  show(await res.json());
 }catch{fail()}
}
show(@@STEP@@);
</script></body></html>"""
    return (markup.replace('@@MOTION@@','on' if motion else 'off')
            .replace('@@STAGES@@',json.dumps(STAGES,ensure_ascii=False))
            .replace('@@STEP@@',json.dumps(progress)).encode('utf-8'))


class Server(ThreadingHTTPServer):
    daemon_threads=True
    allow_reuse_address=False

    def __init__(self,area,port=0,idle_seconds=1800):
        self.area=w.ordinary(area)
        self.prepared_at=None
        self.finished=threading.Event()
        self.finished.set()
        self.progress={'stage':'ready'}
        self.token=secrets.token_urlsafe(32)
        self.last_activity=time.monotonic()
        self.idle_seconds=idle_seconds
        self.grace=min(600,idle_seconds/3)
        self.issues=[]
        self.receipt=None
        self.stopped=threading.Event()
        self.transaction=threading.RLock()
        super().__init__(('127.0.0.1',port),Handler)
        self.origin='http://127.0.0.1:'+str(self.server_port)
        self.entry='/session/'+self.token+'/'

    def update(self,stage,done=0,total=0):
        self.progress={'stage':stage,'done':done,'total':total}

    def prepare(self,job):
        # Set progress before allowing the first document request through.
        self.finished.clear()
        self.update('source')
        def run():
            try:
                result=job(self.update)
                if result.get('status')!='ready':
                    raise ValueError('Main workbench is not installed')
                self.issues=result.get('issues',[])
                self.receipt=marker(self.area)
                self.prepared_at=time.monotonic()
                self.update('ready')
            except Exception as error:
                self.progress={'stage':'error','help':startup_help(error)}
            finally:
                self.finished.set()
        thread=threading.Thread(target=run,daemon=False)
        thread.start()
        return thread

    def watch_idle(self):
        while not self.stopped.wait(min(10,self.idle_seconds)):
            if self.finished.is_set() and time.monotonic()-self.last_activity>self.idle_seconds+self.grace:
                self.shutdown();return


class Handler(BaseHTTPRequestHandler):
    server_version='LetsGalWiki/1'

    def log_message(self,*args):
        pass # Tokens and local document paths must not enter request logs.

    def send(self,status,payload,kind='application/json; charset=utf-8'):
        raw=w.encode(payload) if isinstance(payload,dict) else payload
        self.send_response(status)
        self.send_header('Content-Type',kind)
        self.send_header('Content-Length',str(len(raw)))
        self.send_header('Cache-Control','no-store')
        self.send_header('X-Content-Type-Options','nosniff')
        self.send_header('Referrer-Policy','no-referrer')
        self.send_header('Content-Security-Policy',"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; img-src data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")
        self.end_headers()
        try:self.wfile.write(raw)
        except ConnectionError:pass

    def authorize(self,api=True):
        s=self.server
        if self.headers.get('Host')!='127.0.0.1:'+str(s.server_port):return False
        origin=self.headers.get('Origin')
        if origin is not None and origin!=s.origin:return False
        if self.headers.get('Sec-Fetch-Site') in ('cross-site','same-site'):return False
        if api and not hmac.compare_digest(self.headers.get('X-LetsGal-Session',''),s.token):return False
        return True

    def valid_session(self):
        s=self.server
        if time.monotonic()-s.last_activity>s.idle_seconds:
            self.send(423,dict(status='idle',message='管理服务已休眠。请恢复连接后核对当前内容。'))
            return False
        if s.receipt and marker(s.area)!=s.receipt:
            self.send(409,dict(status='replaced',message='工作台版本已更新，请保留未保存文字并重新打开。'))
            return False
        return True

    def do_GET(self):
        s=self.server
        document=self.path.startswith(s.entry+'docs/')
        if not self.authorize(api=self.path not in (s.entry,'/showcase/') and not document):
            self.send(403,{'status':'forbidden'});return
        try:
            if self.path=='/api/startup':
                self.send(200,s.progress)
                return
            if self.path=='/showcase/' and s.finished.is_set() and s.progress['stage']=='ready':
                self.send(200,public_page(s.area),'text/html; charset=utf-8')
                return
            if self.path==s.entry:
                # No forced splash. Fast launches deliver the real page immediately.
                if not s.finished.wait(.16) or s.progress['stage']=='error':
                    try: motion=appearance(s.area)['motion']
                    except (ValueError,OSError,RecursionError): motion=False
                    self.send(200,loading_page(s.progress,motion),'text/html; charset=utf-8')
                    return
                if s.receipt and marker(s.area)!=s.receipt:
                    self.send(200,loading_page(dict(stage='error',help='工作台版本已更新，请从新版入口重新打开。'),False),'text/html; charset=utf-8')
                    return
                with s.transaction:
                    # setup just validated all sources. Reuse only this first page
                    # hand-off. Later loads always recheck the mounted sources.
                    ready=s.prepared_at
                    s.prepared_at=None
                    if ready is None or time.monotonic()-ready>2:
                        s.issues=w.refresh(s.area).get('issues',[])
                page=w.read_bytes(s.area/'workbench/MANUAL.html').decode('utf-8')
                pattern=r'(<script id="wiki-data" type="application/json">)(.*?)(</script>)'
                m=re.search(pattern,page,re.S)
                data=json.loads(m[2]);data['manager']={'api':s.origin,'token':s.token,'idle':s.idle_seconds,'grace':s.grace}
                data['issues']=s.issues
                try:
                    data['appearance']=appearance(s.area)
                except (ValueError,OSError,RecursionError):
                    data['appearance']=None
                encoded=json.dumps(data,ensure_ascii=False).replace('<','\\u003c').replace('>','\\u003e').replace('&','\\u0026')
                page=page[:m.start(2)]+encoded+page[m.end(2):]
                links=w.read_json(s.area/'workbench/document-links.json') if (s.area/'workbench/document-links.json').exists() else {}
                def rewrite(match):
                    href=html.unescape(match[1]);url=urlsplit(href);source=url._replace(fragment='',query='').geturl()
                    if source not in links:return match[0]
                    return 'href="'+s.entry+'docs/'+links[source]+'"'
                page=w.rewrite_document_links(page,rewrite)
                self.send(200,page.encode('utf-8'),'text/html; charset=utf-8')
            elif not s.finished.is_set() or s.progress['stage']!='ready':
                self.send(503,{'status':'not-ready'});return
            elif not self.valid_session():return
            elif document:
                key=self.path[len(s.entry+'docs/'):]
                links=w.read_json(s.area/'workbench/document-links.json')
                if not re.fullmatch('[a-f0-9]{24}',key) or key not in links.values():
                    self.send(404,{'status':'not-found'});return
                self.send(200,w.read_bytes(s.area/'workbench/documents'/(key+'.txt')),'text/plain; charset=utf-8')
            elif self.path=='/api/snapshot':
                with s.transaction,w.lock(s.area):result=snapshot(s.area)
                self.send(200,result)
            elif self.path.startswith('/api/personal/'):
                key=self.path[len('/api/personal/'):]
                with s.transaction,w.lock(s.area):result=personal.snapshot(s.area,key)
                self.send(200,result)
            elif self.path=='/api/packages':self.send(200,packages.catalog(s.area,issues=[]))
            elif self.path=='/api/library':self.send(200,packages.library(s.area,issues=[]))
            elif self.path=='/api/activity':self.send(200,{'status':'active'})
            elif self.path in ('/api/reader','/api/drafts'):
                with s.transaction:result=tools.profile(s.area,self.path[5:])
                self.send(200,result)
            elif self.path=='/api/handoffs':self.send(200,tools.activity(s.area))
            elif self.path in ('/api/diagnostics','/api/center','/api/inventory'):
                fn={'/api/diagnostics':tools.diagnostics,'/api/center':vault.center,'/api/inventory':vault.inventory}[self.path]
                with s.transaction,w.lock(s.area):result=fn(s.area)
                self.send(200,result)
            else:self.send(404,{'status':'not-found'});return
            s.last_activity=time.monotonic()
        except ConnectionError:return
        except INVALID as error:
            self.send(422,{'status':'error','message':str(error)})

    def do_POST(self):
        s=self.server
        if not self.authorize() or self.headers.get('Origin')!=s.origin:
            self.send(403,{'status':'forbidden'});return
        if self.headers.get('Content-Type','').split(';')[0]!='application/json':
            self.send(415,{'status':'json-required'});return
        try:
            if self.headers.get('Transfer-Encoding'):raise ValueError('Chunked requests are not accepted')
            length=int(self.headers.get('Content-Length','0'))
            limit={'/api/wiki/mount':12000000,'/api/personal/save':6500000,'/api/reader':150000,
                   '/api/drafts':1300000,'/api/vault':19000000}.get(self.path,8192)
            if not 0<length<=limit:raise ValueError('Invalid request size')
            value=json.loads(self.rfile.read(length).decode('utf-8'),object_pairs_hook=w.unique)
            if not isinstance(value,dict):raise ValueError('Expected an object')
            if not s.finished.is_set() or s.progress['stage']!='ready':
                self.send(503,{'status':'not-ready'});return
            if self.path=='/api/resume' and not value:
                if time.monotonic()-s.last_activity>s.idle_seconds+s.grace:
                    self.send(410,dict(status='expired'));return
                if s.receipt and marker(s.area)!=s.receipt:
                    self.send(409,dict(status='replaced'));return
                with s.transaction,w.lock(s.area):result=snapshot(s.area)
                self.send(200,result)
            elif not self.valid_session():return
            elif self.path in ('/api/reader','/api/drafts'):
                with s.transaction:status,result=tools.store(s.area,self.path[5:],value)
                self.send(status,result)
            elif self.path=='/api/vault':
                with s.transaction:result=vault.action(s.area,value)
                self.send(200,result)
            elif self.path=='/api/probe' and set(value)=={'studio'} and type(value['studio']) is bool:
                self.send(200,tools.probe(s.area,value['studio']))
            elif self.path=='/api/appearance':
                with s.transaction: status,result=set_appearance(s.area,value)
                self.send(status,result)
            elif self.path=='/api/state':
                if set(value)!={'key','patch','expected'} or not isinstance(value['expected'],str):raise ValueError('State fingerprint is required')
                with s.transaction:result=packages.change(s.area,value['key'],value['patch'],value['expected'])
                self.send(200,result)
            elif self.path=='/api/personal/save':
                if set(value)!={'document','content','expected'}:raise ValueError('Expected document, content and fingerprint')
                with s.transaction:result=personal.save(s.area,value['document'],value['content'],value['expected'])
                self.send(200,result)
            elif self.path=='/api/wiki/mount':
                from workbench_mounts import mount
                with s.transaction: result=mount(s.area,value)
                self.send(200,result)
            elif self.path=='/api/shutdown' and not value:
                self.send(200,{'status':'stopping'})
                threading.Thread(target=s.shutdown,daemon=True).start()
            else:self.send(404,{'status':'not-found'});return
            s.last_activity=time.monotonic()
        except ConnectionError:return
        except packages.Conflict as error:self.send(409,{'status':'conflict','message':str(error)})
        except INVALID as error:self.send(422,{'status':'error','message':str(error)})


def main(area=None, no_browser=False, prepared=None, prepare=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--user-area',type=Path,default=Path(__file__).resolve().parent.parent)
    parser.add_argument('--no-browser',action='store_true')
    args=parser.parse_args() if area is None else argparse.Namespace(user_area=area,no_browser=no_browser)
    try:
        if prepared is None and prepare is None:
            prepared=w.refresh(args.user_area)
        with Server(args.user_area) as server:
            if prepare is not None:
                server.prepare(prepare)
            else:
                server.receipt=marker(args.user_area)
                server.issues=(prepared or {}).get('issues',[])
                server.prepared_at=time.monotonic()
            threading.Thread(target=server.watch_idle,daemon=True).start()
            if args.no_browser:print(json.dumps({'url':server.origin+server.entry,'cached':prepared.get('cached',False)}),flush=True)
            else:
                # Finish early if already ready, otherwise overlap reading with browser startup.
                server.finished.wait(.33)
                if not webbrowser.open(server.origin+server.entry):
                    raise OSError('Please check your default browser or open MANUAL.html')
            try:server.serve_forever(poll_interval=0.5)
            finally:server.stopped.set()
        return 0
    except (ValueError,OSError,KeyboardInterrupt) as error:
        if area is not None:raise
        print(json.dumps({'status':'stopped','message':str(error)},ensure_ascii=False));return 1


if __name__=='__main__':raise SystemExit(main())
