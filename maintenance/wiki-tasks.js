/* Examples remain in memory. Local saving is explicit and includes only the goal. */
(() => {
  'use strict';
  const tasks = [
    {
      label:'改一句话', title:'换个说法，保留原来的演出',
      steps:['找到花园路线，记下原句、文字样式和配音。','只把“门旁”改成“门边”，再试听这一句。','回看石桥路线，确认两条路仍在同一句汇合。'],
      link:'wiki03--再做一次局部改字', guide:'练习带配音的改字',
      goal:'把“花园门旁放着一把尚未收起的伞。”中的“门旁”换成“门边”。保留样式、原声和其他语言，指出录音是否需要重录。'
    },
    {
      label:'设计分支', title:'让两个选择回到同一条主线',
      steps:['在练习章设置“查看石桥”和“查看花园”。','石桥只看到划痕，花园只看到伞。','从头分别走完两路，确认共同尾句只出现一次。'],
      link:'wiki03--从一句话到两个选择', guide:'查看完整的路口练习',
      goal:'设计一段路口戏。石桥路线只看到桥栏的划痕，花园路线只看到门旁的伞。两路汇合后继续主线，保留原有入口。'
    },
    {
      label:'编排演出', title:'让一张插图随镜头移动',
      steps:['在 Studio 3.5 的演出段里加入一张插图。','设置起点、终点和淡出，决定是否跟随镜头。','从前一句预览，检查人物遮挡、移动和退场。'],
      link:'wiki04--studio-35-的演出和游戏设置', guide:'查看插图与镜头设置',
      goal:'让插图从左移到右，在角色说完话后淡出。保留原镜头和人物动作，检查移动途中有没有挡住脸、退场后有没有残影。'
    },
    {
      label:'调整声音', title:'把两首背景音乐自然接起来',
      steps:['在 Studio 3.5 的同一条背景音乐轨道上安排换曲。','开启交替过渡，先试 1.6 秒，再按节奏微调。','从换曲前试听，确认新旧两首有交叠、对白清楚。'],
      link:'wiki04--怎样换曲让两首背景音乐自然衔接', guide:'查看换曲操作',
      goal:'两首背景音乐换曲时想让前一首渐弱、后一首渐强。保留对白和其他音轨。根据能听到的材料标出突变或空白的位置。'
    },
    {
      label:'核对存档', title:'分清读档后恢复了什么',
      steps:['记录存档前的对白、变量和画面，再推进到不同状态。','从游戏读档页返回，比较刚载入时和画面稳定后的效果。','继续下一句，核对分支、色调和声音是否一起恢复。'],
      link:'wiki04--怎样开启玩家自动存档', guide:'查看玩家自动存档', extra:['wiki07--studio-350-的黑白读档复测','读档后黑白变彩色'],
      goal:'读档后画面变回彩色。请分别核对剧情位置、变量、镜头状态和可见画面，说明录屏中可复查的时刻和还缺的证据。'
    },
    {
      label:'接着上次做', title:'先看上次做到哪里',
      steps:['找出原目标、允许改动的对象和上次确认的结果。','对照现状，分清已完成、未完成和后来改过的内容。','只补缺项，已落地的追加、奖励和导出不要重复。'],
      link:'wiki07--中断后怎样接着做', guide:'查看续作示例',
      goal:'请对照上次的目标、原稿和现在的内容，分清已经完成、结果不明、后来有人改过的部分。保留后续编辑，优先处理还没完成的部分。'
    }
  ];
  const $ = id => document.getElementById(id);
  const mode=$('request-mode'), target=$('request-target'), goal=$('request-text');
  const copy=$('request-copy'), fallback=$('request-fallback'), status=$('request-status');
  const preview=$('request-preview'), output=$('request-output');
  let active = 0, generation = 0, restore=null;
  const drafts = tasks.map(task=>({goal:task.goal,target:''}));
  const review=$('review-mode');
  const buttons=tasks.map((task,i)=>{
    const tab=document.createElement('button');
    tab.type='button';tab.id='task-tab-'+i;tab.setAttribute('role','tab');
    tab.setAttribute('aria-controls','task-detail');tab.textContent=task.label;
    const icon=document.createElementNS('http://www.w3.org/2000/svg','svg');
    icon.setAttribute('viewBox','0 0 24 24');icon.setAttribute('aria-hidden','true');icon.classList.add('glyph');
    const path=document.createElementNS(icon.namespaceURI,'path');
    path.setAttribute('d',[
      'M14 5l5 5M4 20l5-1L21 7l-5-5L4 14zM13 20h8',
      'M6 4v10a5 5 0 0 0 5 5h8m0 0-3-3m3 3-3 3M6 13c0-5 5-6 13-6m-3-3 3 3-3 3',
      'M3 9h18v11H3zM3 9 2 5l18-3 1 4zM8 4l-2 4m8-5-2 4m6-4-2 3M10 12l5 2.5-5 2.5z',
      'M3 10v4m4-8v12m5-15v18m5-14v10m4-7v4',
      'M4 3h13l4 4v14H3V3zM7 3v6h9V3M7 21v-8h10v8',
      'M3 4v6h6M3 10a9 9 0 1 1 2 8M12 7v5l4 2'
    ][i]);icon.append(path);tab.prepend(icon);
    tab.addEventListener('click',()=>{if(active!==i)select(i);});
    tab.addEventListener('keydown',ev=>{
      const next={ArrowRight:(i+1)%tasks.length,ArrowLeft:(i+tasks.length-1)%tasks.length,Home:0,End:tasks.length-1}[ev.key];
      if(typeof next==='number'){ev.preventDefault();buttons[next].focus();select(next);}
    });
    return tab;
  });
  $('task-tabs').replaceChildren(...buttons);
  function update(){
    restore=null;$('request-reset').textContent='还原示例';
    generation++;fallback.hidden=true;fallback.value='';
    document.querySelector('.lesson-number').textContent='练习 '+String(active+1).padStart(2,'0');
    const edit=mode.value==='edit';
    $('request-target-row').hidden=!edit;target.disabled=!edit;
    $('review-row').hidden=!edit;
    review.disabled=!edit||!target.value.trim();
    if(review.disabled||target.value!==drafts[active].target)review.value='none';
    copy.disabled=!goal.value.trim()||(edit&&!target.value.trim());
    status.textContent=!goal.value.trim()?'请填写需求':copy.disabled?'先填可改范围':'仅复制，不会发送';
    drafts[active]={goal:goal.value,target:target.value};
    preview.disabled=copy.disabled;
    showPreview(!preview.disabled&&!output.hidden);
  }
  function showPreview(open){
    preview.setAttribute('aria-expanded',String(open));
    output.hidden=!open;
    preview.textContent=open?'收起全文':'预览全文';
    output.textContent=open?request():'';
  }
  function select(i){
    showPreview(false);
    active=i;
    const task=tasks[i];
    buttons.forEach((b,j)=>{b.tabIndex=i===j?0:-1;b.setAttribute('aria-selected',String(i===j));});
    $('task-detail').setAttribute('aria-labelledby',buttons[i].id);
    $('task-title').textContent=task.title;
    $('task-steps').replaceChildren(...task.steps.map(step=>{const li=document.createElement('li');li.textContent=step;return li;}));
    const link=$('task-guide');link.href='#'+task.link;link.textContent=task.guide+' →';
    $('task-extra')?.remove();
    if(task.extra){const extra=document.createElement('a');extra.id='task-extra';extra.href='#'+task.extra[0];extra.textContent=task.extra[1]+' →';link.after(extra);}
    review.value='none';mode.value='draft';goal.value=drafts[i].goal;target.value=drafts[i].target;
    update();
  }
  function request(){
    const permission = {
      draft:'只根据我提供的材料给建议或草稿，不连接或修改工程。',
      inspect:'只读核对目标工程或我提供的材料。不要写入、切换工程或运行构建。',
      edit:'仅允许修改以下范围。先核对目标工程和恢复点，保留无关内容及后来编辑。\n'+target.value.trim()
    }[mode.value];
    let test=mode.value==='draft'?'':'本次不要录制画面或声音。';
    if(mode.value==='edit'&&!review.disabled&&review.value!=='none'){
      const media=review.value==='mix'?'目标游戏画面和能单独取得的 Studio 游戏声。先听范围内的音频文件，再听实际混音。保持电脑音量和静音状态，不干扰其他应用播放。不能隔离声音时只录画面。多工程错开复验，不动其他窗口，不录共享声音。Windows 下录音或控制预览时通过录制助手自动排队，轮到时重新核对目标。':'目标游戏画面，不录声音。';
      test='允许在本机预览上述片段并短录'+media+'不录桌面、麦克风或其他内容，不上传。请看实际过程，在允许范围内优化后按同一路线复验，指出没能验证的部分。';
    }
    const finish = mode.value==='edit'?'改后从目标读回，说明实际验证结果和未验证项。此请求不包含删除独有内容、不可逆覆盖、外部服务或发布。':'请说明判断依据和仍需核实的部分。';
    const heading={draft:'我想达到的效果',inspect:'请核对以下目标与现状',edit:'请在指定范围内实现'}[mode.value];
    return ['请使用 $letsgal-authoring。'+permission,heading+'\n'+goal.value.trim(),test,finish].filter(Boolean).join('\n\n');
  }
  mode.addEventListener('change',update);
  review.addEventListener('change',update);
  for(const field of [target,goal])field.addEventListener('input',update);
  $('request-reset').addEventListener('click',()=>{
    const prior={...drafts[active]};
    if(restore){drafts[active]=restore;select(active);return;}
    drafts[active]={goal:tasks[active].goal,target:''};select(active);
    restore=prior;$('request-reset').textContent='撤销还原';
  });
  copy.addEventListener('click',async()=>{
    if(copy.disabled)return;
    const message=request(),ticket=++generation;
    try{
      await navigator.clipboard.writeText(message);
      if(generation===ticket)status.textContent='已复制，未发送';
    }catch{
      if(generation!==ticket)return;
      fallback.value=message;fallback.hidden=false;fallback.focus();fallback.select();
      status.textContent='已选中，请手动复制';
    }
  });
  preview.addEventListener('click',()=>showPreview(output.hidden));
  // Keep unsent drafts per task, but never carry write scope through navigation.
  function revokeMode(){
    if(mode.value!=='draft'||!output.hidden||!fallback.hidden){
      mode.value='draft';showPreview(false);update();
    }
  }
  window.addEventListener('hashchange',revokeMode);
  window.addEventListener('pageshow',e=>{if(e.persisted)revokeMode();});
  window.LetsGalRequests=Object.freeze({
    current:()=>({task:active,text:goal.value}),
    reuse:(task,value)=>{
      if(!tasks[task]||typeof value!=='string')return;
      drafts[task]={goal:value,target:''};select(task);revokeMode();
      review.value='none';goal.focus();
    },
    label:task=>tasks[task]?.label
  });
  select(0);
})();
