export function createCreation(dialog,request){
  const $=name=>dialog.querySelector(`[data-create="${name}"]`);
  let snapshot,config,savedText='',dirty=false,saving=false,rendering=false,stale=false,epoch=0,pollTimer,verifyTimer,validateCurrent;
  const path=()=>'/projects/'+encodeURIComponent(snapshot.project_id);
  function error(message){$('error').textContent=message;$('error').hidden=!message;}
  function clearVideo(){const p=$('player');p.pause();p.removeAttribute('src');p.load();$('download-video').removeAttribute('href');$('result').hidden=true;}
  function actions(){
    $('save').disabled=stale||saving||!dirty||!$('text').value.trim();$('download-text').disabled=stale||!$('text').value.trim();
    $('text').disabled=stale||saving;
    $('save-state').textContent=saving?'正在保存…':dirty?'有未保存修改':'已按当前确认内容载入';
    $('characters').textContent=$('text').value.length+' 字';
  }
  function mode(){const value=dialog.querySelector('[name=creation-mode]:checked').value;$('script-panel').hidden=value!=='self';$('ai-panel').hidden=value!=='ai';$('export-panel').hidden=value!=='silent';}
  function showJob(job){
    if(job.project_id!==snapshot.project_id||job.revision!==snapshot.revision)throw new Error('导出版本与当前确认内容不一致。');
    rendering=['queued','running'].includes(job.status);
    $('generate').disabled=stale||rendering;$('generate').textContent=rendering?'正在导出…':job.status==='completed'?'查看已导出的动画':'重试无配音导出';
    $('redo').hidden=job.status!=='completed';$('redo').disabled=stale||rendering;
    $('progress').hidden=false;$('frames').max=job.frames_total;$('frames').value=job.frames_done;
    $('frame-count').textContent=job.frames_done+' / '+job.frames_total+' 帧';
    const phases={queued:'等待本机制片',structure:'准备确认内容',rendering:'绘制顺序思维导图',validating:'检查无配音成片',ready:'无配音动画已完成',failed:'导出未完成',interrupted:'导出已中断'};
    $('phase').textContent=phases[job.phase]||'正在导出';
    if(rendering)clearVideo();
    if(job.status==='failed')error(job.error||'导出未完成，可以重试。');
    if(job.status==='completed'){
      const url='/zhiframe/api'+path()+'/silent-video-jobs/'+encodeURIComponent(job.id)+'/video';
      if($('player').getAttribute('src')!==url)$('player').src=url;
      $('download-video').href=url+'?download=true';$('result').hidden=false;
    }
  }
  async function poll(job,token){
    if(token!==epoch||!snapshot||stale)return;
    try{const result=await request(path()+'/silent-video-jobs/'+encodeURIComponent(job.id),{cache:'no-store'});
      if(token!==epoch||stale)return;showJob(result.job);if(rendering)pollTimer=setTimeout(()=>void poll(result.job,token),800);
    }catch(e){if(token!==epoch)return;error(e.message);rendering=false;$('generate').disabled=stale;$('generate').textContent='重新检查导出';}
  }
  async function generate(redo=false){
    if(stale||rendering||!config)return;const token=epoch;$('generate').disabled=true;$('redo').disabled=true;error('');
    try{const result=await request(path()+'/silent-video-jobs',{method:'POST',body:JSON.stringify({revision:snapshot.revision,input_digest:config.input_digest,...(redo?{redo:true}:{})})});
      if(token!==epoch||stale)return;showJob(result.job);if(rendering)void poll(result.job,token);
    }catch(e){if(token===epoch){error(e.message);$('generate').disabled=false;$('redo').disabled=false;}}
  }
  async function verify(){
    if(!dialog.open||stale)return !stale;const token=epoch;let valid=false;
    try{valid=await validateCurrent();}catch(_){}
    if(token!==epoch)return false;
    if(!valid){stale=true;clearTimeout(pollTimer);clearVideo();$('text').value='';dirty=false;$('generate').disabled=true;$('redo').hidden=true;$('progress').hidden=true;actions();$('status').textContent='确认内容已变化或无法核实，已停止编辑和导出。请关闭后重新打开资料。';}
    return valid;
  }
  $('text').addEventListener('input',()=>{dirty=$('text').value!==savedText;actions();});
  dialog.querySelectorAll('[name=creation-mode]').forEach(n=>n.addEventListener('change',mode));
  $('save').addEventListener('click',async()=>{
    if($('save').disabled||!await verify())return;const token=epoch,text=$('text').value;saving=true;actions();
    try{const data=await request(path()+'/narration',{method:'PUT',body:JSON.stringify({revision:snapshot.revision,text})});
      if(token!==epoch||stale)return;savedText=data.text;$('text').value=data.text;dirty=false;$('status').textContent='讲解文案已保存到本机，确认稿和动画保持原样。';
    }catch(e){if(token===epoch)error(e.message);}
    finally{if(token===epoch){saving=false;actions();}}
  });
  $('download-text').addEventListener('click',async()=>{
    if($('download-text').disabled||!await verify())return;
    const url=URL.createObjectURL(new Blob([$('text').value],{type:'text/plain;charset=utf-8'}));
    const a=document.createElement('a');a.href=url;a.download='知象-讲解文案.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  $('generate').addEventListener('click',()=>void generate());$('redo').addEventListener('click',()=>void generate(true));
  function canClose(){return !dirty||window.confirm('讲解文案还有未保存修改，仍然关闭吗？');}
  $('close').addEventListener('click',()=>{if(canClose())dialog.close();});
  dialog.addEventListener('cancel',e=>{if(!canClose())e.preventDefault();});
  dialog.addEventListener('close',()=>{epoch++;clearTimeout(pollTimer);clearInterval(verifyTimer);clearVideo();snapshot=null;config=null;dirty=false;$('text').value='';});
  window.addEventListener('beforeunload',e=>{if(dialog.open&&dirty){e.preventDefault();e.returnValue='';}});
  window.addEventListener('focus',()=>{if(dialog.open)void verify();});
  return {open(value,check,initialMode='self'){
    dialog.querySelector('[name=creation-mode][value='+initialMode+']').checked=true;
    epoch++;const token=epoch;clearTimeout(pollTimer);clearInterval(verifyTimer);clearVideo();snapshot=value;validateCurrent=check;config=null;dirty=false;saving=false;rendering=false;stale=false;error('');
    $('text').value='';$('generate').disabled=true;$('generate').textContent='正在检查导出条件…';$('redo').hidden=true;$('progress').hidden=true;$('status').textContent='正在读取当前确认内容…';actions();mode();dialog.showModal();dialog.scrollTop=0;
    const base=path();
    void Promise.allSettled([
      request(base+'/narration?revision='+value.revision,{cache:'no-store'}).then(data=>{if(token!==epoch||stale)return;savedText=data.text;$('text').value=data.text;actions();$('status').textContent=data.notice;}),
      request(base+'/silent-video-config?revision='+value.revision,{cache:'no-store'}).then(data=>{if(token!==epoch||stale)return;config=data;$('generate').disabled=false;$('generate').textContent='导出无配音动画';if(data.job){showJob(data.job);if(rendering)void poll(data.job,token);}})
    ]).then(results=>{if(token===epoch){const failed=results.filter(r=>r.status==='rejected');if(failed.length)error(failed.map(r=>r.reason.message).join(' '));}});
    verifyTimer=setInterval(()=>void verify(),5000);
  }};
}
