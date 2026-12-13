/* The banner never owns navigation, scrolling or the startup path. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const hero = $('hero'), panel = $('scene-panel'), opener = $('scene-open');
  const choose = [...panel.querySelectorAll('button[data-choice]')];
  const replay = $('scene-replay'), motion = $('scene-motion'), message = $('scene-message');
  const reduce = matchMedia('(prefers-reduced-motion: reduce)');
  const model = JSON.parse($('wiki-data').textContent);
  const local = model.manager;
  const names = {dawn:'晨曦', dusk:'黄昏', night:'星夜'};
  const key = 'letsgal.vista.v1';
  const valid = v => v && ['auto','dawn','dusk','night'].includes(v.scene) && typeof v.motion === 'boolean';
  const byTime = hour => hour < 5 || hour >= 19 ? 'night' : hour < 15 ? 'dawn' : 'dusk';
  let saved = model.appearance;
  if (!local && !window.LetsGalWiki.presenting) {
    try { saved = JSON.parse(localStorage.getItem(key)); } catch {}
  }
  let pref = valid(saved) ? {scene:saved.scene, motion:saved.motion} : {scene:'auto', motion:true};
  let fingerprint = saved?.fingerprint;
  let note = local && !fingerprint ? '这次选择仅在本页生效。' : '';
  let writing = false, queued = false;
  let clock, onScreen = true, firstVisit = true;
  const active = () => pref.motion && !reduce.matches;
  function report() {
    message.textContent = [reduce.matches ? '系统已开启减少动态效果。' : '', note].filter(Boolean).join(' ');
    panel.setAttribute('aria-busy',String(writing));
  }
  // A different loopback port is used at every launch. Store only explicit choices,
  // never clock ticks, in the user area. File-only readers use browser storage.
  async function save() {
    if(window.LetsGalWiki.presenting)return;
    if (!local && !window.LetsGalWiki.presenting) {
      try { localStorage.setItem(key,JSON.stringify(pref)); note=''; }
      catch { note='浏览器没有保存设置，这次选择仅在本页生效。'; }
      report(); return;
    }
    if (!fingerprint) return;
    if (writing) { queued=true; return; }
    writing=true;
    note=''; report();
    try {
      do {
        queued=false;
        const res=await window.LetsGalWiki.sessionRequest('/api/appearance',{
          method:'POST',cache:'no-store',
          headers:{'Content-Type':'application/json','X-LetsGal-Session':local.token},
          body:JSON.stringify({...pref,expected:fingerprint})
        });
        const result=await res.json();
        if (res.status===409 && valid(result.current)) {
          fingerprint=result.current.fingerprint;
          pref={scene:result.current.scene,motion:result.current.motion};
          note='另一窗口更新了外观，已保留它的设置。请重新选择。';
          render(); break;
        }
        if (!res.ok || !result.fingerprint) throw Error();
        fingerprint=result.fingerprint;
      } while (queued);
    } catch {
      note='未能保存外观。这次选择仅在本页生效，请重新打开工作台后再试。';
    } finally { writing=false; report(); }
  }
  function pause() {
    hero.classList.toggle('away',document.hidden || !onScreen || hero.hidden);
  }
  function arrive() {
    if (!active() || hero.hidden) return;
    hero.classList.remove('arriving');
    void hero.offsetWidth;
    hero.classList.add('arriving');
  }
  hero.addEventListener('animationend', e => {
    if (e.animationName==='arrival' && e.target.classList.contains('rail-coaches')) hero.classList.remove('arriving');
  });
  function render() {
    const now = new Date(), current=byTime(now.getHours());
    const scene=pref.scene==='auto' ? current : pref.scene;
    hero.dataset.scene=scene;
    $('scene-name').textContent=names[scene];
    $('scene-current').textContent=names[current];
    opener.setAttribute('aria-label','首页景色与动效，'+(pref.scene==='auto'?'自动 · ':'')+names[scene]);
    choose.forEach(b => b.setAttribute('aria-pressed',String(b.dataset.choice===pref.scene)));
    motion.disabled=reduce.matches;
    motion.setAttribute('aria-checked',String(active()));
    replay.hidden=!active();
    if (!active()) hero.classList.remove('arriving');
    document.body.dataset.motion=active()?'on':'off';
    report(); pause();
    clearTimeout(clock);
    if (!document.hidden && (pref.scene==='auto' || !panel.hidden)) {
      clock=setTimeout(render,60025 - now.getSeconds()*1000 - now.getMilliseconds());
    }
  }
  function position() {
    if (panel.hidden) return;
    const box=$('scenery').getBoundingClientRect();
    const bottom=innerHeight - panel.offsetHeight - 10;
    const top=box.bottom+8 <= bottom ? box.bottom+8 : Math.max(10,Math.min(bottom,box.top-panel.offsetHeight-8));
    panel.style.top=top+'px';
    panel.style.left=Math.max(10,Math.min(innerWidth-10,box.right)-panel.offsetWidth)+'px';
  }
  function close(focus=false) {
    panel.hidden=true; opener.setAttribute('aria-expanded','false');
    if (focus) opener.focus({preventScroll:true});
  }
  opener.addEventListener('click',()=>{
    if (!panel.hidden) return close();
    panel.hidden=false; opener.setAttribute('aria-expanded','true');
    render(); position();
    choose.find(b=>b.dataset.choice===pref.scene)?.focus({preventScroll:true});
  });
  $('scene-close').addEventListener('click',()=>close(true));
  document.addEventListener('keydown',e=>{
    if (!panel.hidden && e.key==='Escape') { e.preventDefault(); e.stopPropagation(); close(true); }
  },true);
  function dismiss(e) {
    if (!panel.hidden && !panel.contains(e.target) && !opener.contains(e.target)) close();
  }
  document.addEventListener('pointerdown',dismiss,true);
  document.addEventListener('focusin',dismiss);
  addEventListener('resize',position);
  addEventListener('scroll',()=>{if (!panel.hidden) close();},{passive:true});
  choose.forEach(b=>b.addEventListener('click',()=>{
    if (pref.scene===b.dataset.choice) return;
    pref.scene=b.dataset.choice; render(); save();
  }));
  motion.addEventListener('click',()=>{
    pref.motion=!pref.motion; render(); position(); save();
  });
  replay.addEventListener('click',()=>{close();arrive();});
  if ('IntersectionObserver' in window) {
    new IntersectionObserver(([entry])=>{onScreen=entry.isIntersecting;pause();}).observe(hero);
  }
  reduce.addEventListener('change',render);
  document.addEventListener('visibilitychange',render);
  addEventListener('pageshow',render);
  let last='';
  const views={home:'home-view',module:'module-directory',reader:'articles',all:'reader-view',
    editor:'personal-editor',space:'space-view','ai-guides':'ai-shelf',packages:'packages',help:'help-view',missing:'unavailable-view'};
  function showView() {
    const view=document.body.dataset.view;
    const route=location.hash.split('--')[0];
    const page=view+'/'+route;
    if (last===page) return;
    close(); pause();
    if (view==='home' && firstVisit) { firstVisit=false; arrive(); }
    if (view!=='home') hero.classList.remove('arriving');
    const target=$(views[view]);
    if (last && active() && target) {
      target.classList.remove('rail-enter'); void target.offsetWidth;
      target.classList.add('rail-enter');
    }
    last=page;
  }
  $('scenery').hidden=false;
  render(); showView();
  window.addEventListener('letsgal-view',showView);
})();
