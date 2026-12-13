/* Private workstation controls. Public mode starts with a separate, registration-free manual. */
(() => {
  'use strict';
  const $=id=>document.getElementById(id), wiki=window.LetsGalWiki, requests=window.LetsGalRequests;
  const data=JSON.parse($('wiki-data').textContent), session=data.manager;
  const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!==undefined)n.textContent=text;if(cls)n.className=cls;return n;};
  const link=(label,href)=>{const a=el('a',label);a.href=href;return a;};
  const button=(label,fn,cls)=>{const b=el('button',label,cls);b.type='button';b.addEventListener('click',async()=>{
    if(b.disabled)return;b.disabled=true;try{await fn();}catch(error){tell(error.message,true);}finally{b.disabled=false;}
  });return b;};
  const relativeTime=value=>new Date(value).toLocaleString('zh-CN',{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'});
  const desk=$('studio-desk'), body=$('desk-space'), notice=$('desk-note'), alert=$('local-alert'), bar=$('session-note');
  const next=$('continue-reading'), openButton=$('work-tools'), share=$('showcase'), favorite=$('favorite');
  const managerEvent=()=>window.dispatchEvent(new Event('letsgal-refresh'));
  function recommend(){
    const target=$('related');target.replaceChildren();const rows=wiki.relatedSections();
    if(rows.length){target.append(el('b','相关章节'));for(const row of rows)target.append(link(row.title,'#'+row.id));}
    target.hidden=!rows.length;
  }
  window.addEventListener('letsgal-view',recommend);recommend();
  if(wiki.presenting){
    const tag=el('span','公开展示','presenting-label');
    $('print-manual').before(tag);
    const clear=()=>{
      for(const node of document.querySelectorAll('a[href="#packages"],a[href*="#personal-edit/"],a[href="#module/personal"],option[value="personal"],option[value="module/personal"]')){
        if(!node.closest('.article'))node.hidden=true;
      }
      $('search').setAttribute('autocomplete','off');
    };
    clear();window.addEventListener('letsgal-view',clear);
    return;
  }
  if(session || location.protocol==='file:'){
    share.href=session?'/showcase/':data.local?'current/MANUAL.public.html?present=1':location.pathname+'?present=1';
    share.hidden=false;share.title='另开只含随包指南的展示页，保留本页未保存内容';
    const publicGuide=share.cloneNode(true);
    publicGuide.id='desk-showcase';
    $('desk-close').before(publicGuide);
  }
  let current='reader',sequence=0,offline=false,disconnected=false;
  function tell(text,error=false){
    if(disconnected&&!desk.open)return;
    const node=desk.open?notice:bar;
    node.classList.toggle('problem',error);node.textContent=text;node.hidden=!text;
    clearTimeout(node.hideTimer);
    if(!desk.open&&text)node.hideTimer=setTimeout(()=>{node.hidden=true;},error?8000:3200);
  }
  let serverIssues=[];
  function issueBanner(incoming=serverIssues){
    serverIssues=incoming||[];
    const issues=serverIssues.concat(wiki.renderIssues());
    alert.replaceChildren();alert.hidden=!issues?.length;
    if(issues?.length)alert.append(el('span',issues.length+' 项资料需要检查，其余指南可继续阅读。'),button('查看原因',()=>openDesk('health')));
  }
  issueBanner(data.issues);
  window.addEventListener('letsgal-render-check',()=>issueBanner());
  window.addEventListener('letsgal-session',e=>connection(e.detail.lost));
  let lastUse=Date.now(),touchPending=false;
  function connection(lost){
    if(!session || offline)return;
    disconnected=true;
    if(desk.open){notice.before(bar);$('desk-content').scrollTop=0;}
    bar.replaceChildren();bar.hidden=false;clearTimeout(bar.hideTimer);
    bar.classList.add('problem');
    bar.append(el('span',lost?'管理连接已断开。保留本页文字，重新运行 Open-Workbench.cmd。':'管理已休眠。恢复后再核对保存内容。'));
    if(!lost)bar.append(button('恢复连接',async()=>{
      const result=await api('resume',{});
      disconnected=false;bar.hidden=true;bar.replaceChildren();
      if(!window.LetsGalPersonal?.dirty()){wiki.registerSnapshot(result.library);managerEvent();}
      issueBanner(result.issues);
      if(desk.open)await openDesk(current);
      tell('已恢复连接。未重发操作，保存前将核对版本。');
    }));
    const editor=window.LetsGalPersonal?.dirty();
    if(editor)bar.append(button('另存个人草稿',()=>download('LetsGal-个人草稿.txt',$('personal-content').value,'text/plain')));
    if($('request-text').value.trim())bar.append(button('另存需求文字',()=>download('LetsGal-需求草稿.txt',$('request-text').value,'text/plain')));
  }
  async function api(path,body){
    if(offline||!session)throw Error('请从 Open-Workbench.cmd 打开本机工作台。');
    const opts={cache:'no-store',headers:{'X-LetsGal-Session':session.token}};
    if(body!==undefined){opts.method='POST';opts.headers['Content-Type']='application/json';opts.body=JSON.stringify(body);}
    let r;
    try{r=await wiki.sessionRequest('/api/'+path,opts);}
    catch{throw Error('连接中断。未确认的操作请先核对，避免重复。');}
    const value=await r.json();
    if(!r.ok){
      const e=Error(r.status===409?'另一页面已更改内容，请重新核对后再试。':value.message||'操作未完成。');
      e.status=r.status;e.record=value;throw e;
    }
    lastUse=Date.now();return value;
  }
  async function touch(){
    if(!session||offline||disconnected||document.hidden||touchPending||Date.now()-lastUse<Math.min(45000,session.idle*400))return;
    touchPending=true;try{await api('activity');}catch{}finally{touchPending=false;}
  }
  if(session){
    for(const ev of ['pointerdown','input','keydown','scroll','focus'])window.addEventListener(ev,touch,{passive:true});
    document.addEventListener('visibilitychange',touch);
    window.addEventListener('letsgal-manager-disconnected',()=>{offline=true;bar.hidden=true;});
  }
  function download(name,source,mime='application/json'){
    const url=URL.createObjectURL(new Blob([source],{type:mime+';charset=utf-8'}));
    const a=link('',url);a.download=name;document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),10000);
  }
  function picker(label,max,fn){
    const file=el('input');file.type='file';file.accept='application/json,.json';file.hidden=true;
    const trigger=button(label,()=>file.click(),'subtle');
    file.addEventListener('change',async()=>{
      const f=file.files?.[0];if(!f)return;
      try{if(f.size>max)throw Error('文件过大，请分次迁移。');await fn(JSON.parse(await f.text()));}
      catch(error){tell('文件未应用。'+error.message,true);}finally{file.value='';}
    });
    const wrap=el('span');wrap.append(trigger,file);return wrap;
  }
  function row(title,detail,...actions){
    const node=el('div',undefined,'desk-row'),info=el('div');
    info.append(el('strong',title));if(detail)info.append(el('small',detail));node.append(info);
    if(actions.length){const tools=el('div',undefined,'desk-controls');tools.append(...actions);node.append(tools);}
    return node;
  }
  function lead(title,help){body.append(el('h3',title),el('p',help,'hint'));}
  function block(title){body.append(el('h4',title));}
  function locked(){
    if(session&&!offline)return false;
    body.append(el('p','此窗口仅供离线阅读。运行 Open-Workbench.cmd 后可使用本机管理功能。','hint'));return true;
  }
  function ready(ticket){return desk.open&&ticket===sequence;}
  const tabs=[
    ['reader','阅读记录',readerPanel],['drafts','草稿与任务',draftPanel],['shelf','挂载资料',shelfPanel],
    ['backup','备份与迁移',backupPanel],['health','环境检查',healthPanel]
  ];
  async function openDesk(id=current){
    const ticket=++sequence;current=id;
    if(!desk.open)desk.showModal();
    if(disconnected)notice.before(bar);
    document.body.classList.add('desk-open');
    for(const node of $('desk-nav').children)node.setAttribute('aria-pressed',String(node.dataset.key===id));
    notice.textContent='';notice.classList.remove('problem');body.replaceChildren();
    $('desk-content').scrollTop=0;
    try{await tabs.find(t=>t[0]===id)[2](ticket);}catch(e){if(ready(ticket))tell('当前内容未改动。'+e.message,true);}
  }
  for(const [id,label] of tabs){const b=button(label,()=>openDesk(id));b.dataset.key=id;$('desk-nav').append(b);}
  desk.addEventListener('close',()=>{if(!desk.open){desk.after(bar);++sequence;document.body.classList.remove('desk-open');}});
  $('desk-close').onclick=()=>desk.close();
  openButton.onclick=()=>openDesk();
  desk.addEventListener('click',e=>{if(e.target===desk&&e.clientX<desk.getBoundingClientRect().left)desk.close();});
  const initial={favorites:[],recent:[],font:16,remember:true}, storageKey='letsgal.reader.1:'+location.pathname;
  let reader={value:{...initial},fingerprint:'new'},pending=Promise.resolve(),timer,position,readyToSave=false;
  async function getReader(){
    if(session)return api('reader');
    try{
      const v=JSON.parse(localStorage.getItem(storageKey));
      if(v&&Array.isArray(v.favorites)&&Array.isArray(v.recent)&&Number.isInteger(v.font)&&typeof v.remember==='boolean'){
        for(const list of [v.favorites,v.recent])if(list.some(r=>typeof r?.anchor!=='string'||!Number.isInteger(r.ratio)))return reader;
        return {value:v};
      }
    }catch{}
    return reader;
  }
  function saveRead(change){
    pending=pending.catch(()=>{}).then(async()=>{
      if(!readyToSave)await loading;
      if(!readyToSave)throw Error('暂时无法保存阅读设置，请检查本机记录。');
      for(let i=0;i<2;i++){
        const value=change(reader.value);
        if(JSON.stringify(value)===JSON.stringify(reader.value))break;
        if(!session){
          try{localStorage.setItem(storageKey,JSON.stringify(value));}
          catch{tell('当前浏览器未保存记录，仅在本页保留。',true);}
          reader={value};break;
        }
        try{reader=await api('reader',{expected:reader.fingerprint,value});break;}
        catch(e){if(i||e.status!==409||!e.record?.value)throw e;reader=e.record;}
      }
      renderReader();
    });
    return pending;
  }
  function locate(anchor){
    const node=$(anchor),fallback=$(anchor.split('--')[0]);
    return node?.closest('.article')?node:fallback?.matches('.article')?fallback:null;
  }
  function title(r){
    const n=locate(r.anchor);if(!n)return '该章节暂不可用';
    const a=n.closest('.article'),head=a.querySelector('h1')?.textContent||a.querySelector('.eyebrow')?.textContent||'指南';
    return head+(n===a||n.textContent===head?'':' · '+n.textContent.slice(0,64));
  }
  function at(){
    const a=wiki.article();if(!a||!a.isConnected)return null;
    const top=document.querySelector('.topbar').getBoundingClientRect().bottom+22;
    const elements=[a,...a.querySelectorAll('h2[id],h3[id]')];
    const node=elements.filter(n=>n.getBoundingClientRect().top<=top).pop()||a;
    // A personal heading may contain a private sentence. Remember the article id only.
    const id=a.dataset.area==='personal'?a.id:node.id;
    const anchor=/^[\p{L}\p{N}_.-]{1,350}$/u.test(id)?id:a.id;
    const ratio=Math.max(0,Math.min(10000,Math.round((top-a.getBoundingClientRect().top)*10000/Math.max(1,a.offsetHeight))));
    return {anchor,ratio};
  }
  function renderReader(){
    const r=reader.value.recent.find(x=>locate(x.anchor));next.hidden=!r||document.body.dataset.view!=='home';
    next.replaceChildren();
    if(!next.hidden)next.append(el('span','上次读到 · '+title(r)),button('继续阅读',()=>jump(r,true)));
    const starred=reader.value.favorites.some(x=>x.anchor===at()?.anchor);
    favorite.setAttribute('aria-pressed',String(starred));favorite.textContent=starred?'已收藏':'收藏';
  }
  function jump(r,restore=false){
    const target=locate(r.anchor);if(!target)return;
    if(desk.open)desk.close();
    function positionTarget(){
      const a=target.closest('.article');if(!a||wiki.article()!==a)return;
      if(restore)window.scrollTo(0,Math.max(0,scrollY+a.getBoundingClientRect().top+a.offsetHeight*r.ratio/10000-document.querySelector('.topbar').getBoundingClientRect().bottom-22));
      else target.scrollIntoView({block:'start'});
    }
    const url=new URL(location.href);url.hash=target.id;
    if(url.hash===location.hash){requestAnimationFrame(positionTarget);return;}
    // Hash navigation scrolls to the heading. Restore the finer position only after that scroll.
    window.addEventListener('letsgal-positioned',e=>{if(e.detail===target.id)positionTarget();},{once:true});
    location.hash=target.id;
  }
  function remember(r){
    if(!r||!reader.value.remember)return;
    saveRead(v=>!v.remember?v:{...v,recent:[r,...v.recent.filter(x=>locate(x.anchor)?.closest('.article')!==locate(r.anchor)?.closest('.article'))].slice(0,20)})
      .catch(()=>{if(!offline&&bar.hidden)tell('未写入阅读记录。可继续阅读。',true);});
  }
  function moved(){
    if(!readyToSave||!wiki.article())return;
    clearTimeout(timer);position=at();renderReader();
    timer=setTimeout(()=>{remember(position);position=null;},850);
  }
  const loading=getReader().then(record=>{
    reader=record;readyToSave=true;wiki.restoreFont(record.value.font);renderReader();moved();
  }).catch(()=>{tell('阅读设置未载入，原记录已保留。',true);});
  window.addEventListener('letsgal-view',()=>{
    if(position){clearTimeout(timer);remember(position);position=null;}
    renderReader();requestAnimationFrame(()=>requestAnimationFrame(moved));
  });
  window.addEventListener('scroll',moved,{passive:true});
  window.addEventListener('letsgal-font',e=>saveRead(v=>({...v,font:e.detail})).catch(()=>tell('字号仅在当前页面生效。',true)));
  function unstar(r){return saveRead(v=>({...v,favorites:v.favorites.filter(x=>x.anchor!==r.anchor)}));}
  favorite.onclick=async()=>{
    const r=at();if(!r)return;
    try{
      if(reader.value.favorites.some(x=>x.anchor===r.anchor))await unstar(r);
      else await saveRead(v=>{if(v.favorites.length>=120)throw Error('收藏夹已满，请先移除一些收藏。');return {...v,favorites:[r,...v.favorites.filter(x=>x.anchor!==r.anchor)]};});
      tell(favorite.getAttribute('aria-pressed')==='true'?'已收藏本节':'已移除收藏');
    }catch(e){tell(e.message,true);}
  };
  async function readerPanel(ticket){
    lead('阅读记录',session?'本机只记章节标识、位置和字号。书签会随资料重新挂载而恢复。':'离线记录仅保留在当前浏览器和文件位置。');
    await loading;await pending.catch(()=>{});
    if(!ready(ticket))return;
    const keep=el('label',undefined,'desk-check'),cb=el('input');cb.type='checkbox';cb.checked=reader.value.remember;
    cb.onchange=async()=>{try{await saveRead(v=>({...v,remember:cb.checked}));}catch(e){cb.checked=!cb.checked;tell(e.message,true);}};
    keep.append(cb,'记住最近阅读和位置');body.append(keep);
    for(const [name,label] of [['favorites','我的收藏'],['recent','最近阅读']]){
      const list=reader.value[name];block(label+' · '+list.length);
      if(!list.length)body.append(el('p',name==='favorites'?'阅读时点右上角的收藏，随时回到这一节。':'阅读章节后，可从首页继续。','hint'));
      for(const r of list){
        const actions=[];
        if(locate(r.anchor))actions.push(button(name==='recent'?'继续':'打开',()=>jump(r,name==='recent')));
        if(name==='favorites')actions.push(button('移除',async()=>{await unstar(r);await openDesk('reader');},'plain'));
        body.append(row(title(r),name==='recent'?Math.round(r.ratio/100)+'%':null,...actions));
      }
      if(name==='recent'&&list.length)body.append(button('清空最近阅读',async()=>{await saveRead(v=>({...v,recent:[]}));await openDesk('reader');},'plain'));
    }
  }

  if(session){
    $('draft-links').hidden=false;
    $('draft-history').onclick=()=>openDesk('drafts');
    $('save-draft').onclick=async()=>{
      const n=$('save-draft');n.disabled=true;
      try{
        const item={...requests.current(),time:Date.now()};
        if(!item.text.trim()||item.text.length>6000)throw Error('正文需为 1 至 6000 个字符。');
        const {fingerprint,value}=await api('drafts');
        if(value.items.length>=40)throw Error('已经存满 40 份，请先移除一份旧草稿。');
        await api('drafts',{expected:fingerprint,value:{items:[item,...value.items]}});
        tell('已在本机保存需求正文。未保存权限、目标范围或录制授权。');
      }catch(e){tell(e.message,true);}finally{n.disabled=false;}
    };
  }
  function reuse(task,value){
    if(window.LetsGalPersonal?.dirty()){tell('请先处理正在编辑的个人文档。',true);return;}
    if(!confirm('将替换这个练习输入框的内容，操作范围重置为只给建议。继续吗？'))return;
    desk.close();location.hash='home';
    requestAnimationFrame(()=>{requests.reuse(task,value);$('request-text').scrollIntoView({block:'center'});});
  }
  async function draftPanel(ticket){
    lead('草稿与任务','只有点“存为本机草稿”才会保存需求正文。复用只填入输入框，始终从“只给建议”开始。');
    if(locked())return;
    const [drafts,handoffs]=await Promise.all([api('drafts'),api('handoffs')]);if(!ready(ticket))return;
    const items=drafts.value.items;
    block('任务交接 · '+handoffs.tasks.length);
    if(!handoffs.tasks.length)body.append(el('p','暂无可接续记录。使用 Skill 记录的编辑进度会显示在这里。','hint'));
    const phases={claimed:'已占用',prepared:'待核实',verified:'已验证',held:'已暂停',closed:'已完成'};
    for(const job of handoffs.tasks){
      const title=job.label||'未命名任务',state=job.expired?'占用已过期，先核对结果':phases[job.phase];
      const text='请先核对工程指纹前缀 '+job.project+'、任务 '+job.id+' 的实际进度。记录状态为“'+state+'”。核对现状、原目标和已完成项，保留后续修改。上次备注只作线索，不继承权限，不重放结果不明的写入。';
      body.append(row(title+' · '+state,relativeTime(job.updated*1000)+' · '+job.project,button('接着上次做',()=>reuse(5,text))));
      if(job.note)body.append(el('p',job.note,'hint'));
    }
    block('本机草稿 · '+items.length+' / 40');
    if(!items.length)body.append(el('p','这里还没有保存的需求。','hint'));
    items.forEach((item,i)=>{
      const remove=button('移除',async()=>{
        if(!confirm('从草稿列表移除这一份？原有本机恢复备份会保留。'))return;
        await api('drafts',{expected:drafts.fingerprint,value:{items:items.filter((x,j)=>i!==j)}});
        await openDesk('drafts');
      },'plain');
      body.append(row(requests.label(item.task),relativeTime(item.time),button('复用',()=>reuse(item.task,item.text)),remove),el('p',item.text,'desk-excerpt'));
    });
  }
  const vault=record=>api('vault',record);
  function showDiff(rows,parent){
    const result=el('div',undefined,'desk-diff');
    for(const d of rows){
      const label={added:'新增',changed:'修改',same:'相同',removed:'移出'}[d.change];
      result.append(el('p',label+' · '+d.title,d.change==='same'?'hint':''));
      if(d.before||d.after)result.append(el('pre','原文  '+d.before+'\n新稿  '+d.after));
    }
    if(!rows.length)result.append(el('p','没有展示中的正文可比较。','hint'));
    parent.append(result);
  }
  async function refreshed(){
    const snap=await api('snapshot');wiki.registerSnapshot(snap.library);managerEvent();issueBanner(snap.issues);
    reader=await getReader();wiki.restoreFont(reader.value.font);renderReader();
  }
  async function previewRestore(request){
    if(window.LetsGalPersonal?.dirty())throw Error('请先保存或取消未提交的个人资料。');
    const ticket=++sequence;
    const plan=await vault({...request,action:'preview'});if(!ready(ticket))return;
    body.replaceChildren();$('desk-content').scrollTop=0;
    lead('核对即将应用的内容','只写入下列新增和替换项。已有内容先备份，登记的插件正文不被阅读副本覆盖。');
    const labels={same:'相同',new:'新增',replace:'替换',protected:'已有独立安装，跳过'};
    for(const item of plan.items){
      body.append(row(item.title,labels[item.status]+(item.enabled===undefined?'':item.enabled?' · AI 将启用':' · AI 将暂停')));
      if(item.diff)showDiff(item.diff,body);
      if(item.excerpt!==undefined)body.append(el('pre','当前正文节选\n'+item.previous+'\n\n待恢复正文节选\n'+item.excerpt,'desk-excerpt'));
    }
    const actions=el('div',undefined,'desk-actions');
    actions.append(button('返回',()=>openDesk(current),'plain'));
    if(plan.items.some(i=>['new','replace'].includes(i.status)))actions.append(button('确认应用',async()=>{
      if(window.LetsGalPersonal?.dirty())throw Error('请先处理未保存的编辑。');
      const result=await vault({...request,action:'restore',expected:plan.expected});
      await refreshed();await openDesk(current);
      tell((result.backup?'已应用并留存恢复记录。':'已核对，无需替换。')+(request.keys?.includes('appearance')?'景色设置下次打开时生效。':''));
    },'primary'));
    body.append(actions);
  }
  async function shelfPanel(ticket){
    lead('挂载资料','这里管理阅读副本。解除挂载会从阅读和搜索中移除该版本，保留原文件、书签及 AI 启停状态。');
    if(locked())return;
    const top=el('div',undefined,'desk-actions');
    top.append(picker('从 Wiki JSON 更新',12000000,library=>previewRestore({library})),
      button('管理 AI 启停',()=>{desk.close();location.hash='packages';},'plain'));
    body.append(top);
    const {entries,issues,fingerprint}=await api('inventory');if(!ready(ticket))return;
    if(issues.length)body.append(button('有 '+issues.length+' 项异常，查看原因',()=>openDesk('health'),'plain'));
    if(!entries.length)body.append(el('p','暂无挂载的资料。可载入一份 Wiki JSON。','hint'));
    const groups=new Map();
    for(const r of entries){
      const id=r.section+'/'+r.id;
      if(!groups.has(id))groups.set(id,[]);groups.get(id).push(r);
    }
    for(const versions of groups.values()){
      block(versions[0].title);
      for(const r of versions){
        const toggle=button(r.hidden?'重新挂载':'解除挂载',async()=>{
          if(!r.hidden&&!confirm('只解除这个阅读版本的挂载，原件和 AI 状态不变。继续吗？'))return;
          await vault({action:'toggle',uid:r.uid,expected:fingerprint});await refreshed();await openDesk('shelf');tell(r.hidden?'已重新挂载。':'已解除挂载。');
        });
        body.append(row(r.version+' · '+r.revision,(r.managed?'登记资料':r.copy?'阅读副本':'旧版资料')+' · '+(r.hidden?'已解除挂载':r.count?r.count+' 篇':'正文已隐藏'),toggle));
      }
      if(versions.length>1){
        const controls=el('div',undefined,'desk-actions'),out=el('div');
        const selects=['原版本','比较版本'].map((label,i)=>{
          const node=el('select');node.setAttribute('aria-label',label);
          for(const r of versions)node.add(new Option(r.version+' · '+r.revision,r.uid));
          node.selectedIndex=i;node.onchange=()=>out.replaceChildren();return node;
        });
        controls.append(...selects,button('比较版本',async()=>{
          const result=await vault({action:'compare',uid:selects[0].value,other:selects[1].value,expected:fingerprint});
          out.replaceChildren();showDiff(result.diff,out);
        }));
        body.append(controls,out);
      }
    }
  }
  function choices(parent,items,label,action){
    const group=el('div',undefined,'desk-choices');
    for(const item of items){
      const wrap=el('label',undefined,'desk-check'),box=el('input');box.type='checkbox';box.value=item.key;
      wrap.append(box,el('span',item.title),el('small',Math.max(1,Math.ceil(item.size/1024))+' KB'));group.append(wrap);
    }
    const controls=el('div',undefined,'desk-actions');
    controls.append(button(label,async()=>{
      const keys=[...group.querySelectorAll('input:checked')].map(n=>n.value);
      if(!keys.length)throw Error('请先选择需要的项目。');
      await action(keys);
    },'primary'));
    parent.append(group,controls);
  }
  async function backupPanel(ticket){
    lead('备份与迁移','文件以明文保存在本机。请妥善保管，导入前确认来源。换机后先安装同版插件，再按需恢复配置。阅读副本不会启用插件。');
    if(locked())return;
    body.append(picker('选择迁移文件',18000000,async transfer=>{
      const result=await vault({action:'inspect',transfer});if(!ready(ticket))return;
      body.replaceChildren();lead('选择要恢复的项目','恢复个人包会影响 AI 能读到的内容。只选择已核对的项目。');
      choices(body,result.items,'预览恢复',keys=>previewRestore({transfer,keys}));
    }));
    const {items,backups,invalid,other}=await api('center');if(!ready(ticket))return;
    block('选择导出内容');
    if(items.length)choices(body,items,'导出所选',async keys=>{
      const data=await vault({action:'export',keys});
      download('LetsGal-本机迁移-'+new Date().toISOString().slice(0,10)+'.json',JSON.stringify(data,null,2)+'\n');
      tell('已请求浏览器保存迁移文件。请勿公开发送。');
    });
    block('本机恢复记录');
    if(invalid)body.append(el('p',invalid+' 份记录未通过校验，已保留原件。','hint'));
    if(other)body.append(el('p',other+' 份其他格式的备份保留在原处，请用对应插件的恢复方式。','hint'));
    if(!backups.length)body.append(el('p','暂无可选择的备份。修改本机内容时，会先保留被替换的版本。','hint'));
    for(const record of backups){
      const entry=el('details'),stamp=record.id.slice(0,15).replace(/(\d{4})(\d\d)(\d\d)-(\d\d)(\d\d)(\d\d)/,'$1-$2-$3 $4:$5:$6');
      entry.append(el('summary',stamp+' · '+record.items.map(i=>i.title).join('、').slice(0,75)));
      choices(entry,record.items,'核对这一版',keys=>previewRestore({backup:record.id,keys}));body.append(entry);
    }
  }

  const reasons={
    render:'章节标识或页面结构无法显示。请检查重复的章节标识或文档结构。',
    integrity:'校验值不一致。请从可信来源核对这一版文件，再刷新。',
    format:'登记或文件格式无效。请核对 JSON、版本和资料清单。',
    encoding:'正文编码不可读。请用原件恢复 UTF-8 文本。',
    location:'目录有链接或超出资料范围。请检查实际目录。',
    unreadable:'缺少文件、超出大小限制或无读取权限。请核对完整副本。',
    limit:'资料超过阅读容量。请减少单份资料大小或分批挂载。',
    identity:'版本身份重复或登记冲突。请核对资料来源与修订。'
  };
  async function healthPanel(ticket){
    lead('环境检查','启动时只核对本地文件。连接检测需手动运行，只读取 Studio 状态与工具列表，不播放、不录制。');
    if(locked()){body.append(row('随包手册',data.version+' · '+data.revision));return;}
    const state=await api('diagnostics');if(!ready(ticket))return;
    issueBanner(state.issues);
    state.issues=state.issues.concat(wiki.renderIssues());
    const refresh=button('重新核对',async()=>{await refreshed();await openDesk('health');});
    body.append(row('工作台 '+state.kit,state.revision,refresh),row('Python '+state.python,state.runtime==='portable'?'随包运行库':'本机解释器'),
      row('主 Skill',state.version?state.channel+' '+state.version+' · '+state.skill_revision+' · '+(state.skill==='verified'?'文件已核对':'文件有改动'):'未在本机默认入口找到可核对的安装收据'),
      row('录制助手',state.review==='verified'?'随包脚本已核对，未启动录制':'请检查随包脚本'),
      row('本机指南',state.mounts+' 个版本 · '+state.documents+' 篇 · '+state.issues.length+' 项需要检查'));
    if(state.issues.length){
      for(const item of state.issues)body.append(row(item.key+(item.version?' · '+item.version:''),reasons[item.reason]));
      body.append(el('p','异常项原件仍在。修复资料后点“重新核对”，无需卸载工作台。','hint'));
    }
    block('按需检测');
    const result=el('div'),tools=el('div',undefined,'desk-actions');
    async function probe(studio){
      result.replaceChildren(el('p','正在检查本机组件…','hint'));
      const facts=await api('probe',{studio});result.replaceChildren();
      result.append(row('进程录音',facts.audio==='loaded'?'组件可加载，尚未验证项目隔离或实际声音':'组件不可用，仍可查看画面与原素材'),
        row('视频编码',({windows:'Windows 组件可加载','ffmpeg-present':'已找到 FFmpeg','check-config':'需核对编码器配置'})[facts.video]||'未确认可用'));
      if(studio){
        const text=facts.studio==='reached'?facts.version+' · '+({read:'仅可读取',write:'连接可写，仍需任务授权','pending-or-unknown':'待批准或权限未知'})[facts.access]:'未连通，请检查 Studio 和本机 MCP 配置。'+(facts.reason||'');
        result.append(row('Studio 连接',text));
        if(facts.tools)result.append(row('已列出的相关工具',facts.tools.join(' · ')||'未发现相关工具'));
      }
      result.append(row('模型输入','请在本次对话用实际样本确认图像、视频与音频能力。工作台无法代替模型判断。'));
    }
    tools.append(button('检查录制组件',()=>probe(false)),button('同时检查 Studio 连接',()=>probe(true)));
    body.append(tools,result);
  }
})();
