export function createCreation(dialog,request){
  const $=name=>dialog.querySelector(`[data-create="${name}"]`);
  let snapshot,config,voicedConfig,savedText='',dirty=false,saving=false,rendering=false,voicedRendering=false,stale=false,epoch=0,pollTimer,voicedPollTimer,verifyTimer,validateCurrent;
  let tpRunning=false,tpRaf=0,tpLast=0;
  const path=()=>'/projects/'+encodeURIComponent(snapshot.project_id);
  function error(message){$('error').textContent=message;$('error').hidden=!message;}
  function clearVideo(){const p=$('player');p.pause();p.removeAttribute('src');p.load();$('download-video').removeAttribute('href');$('result').hidden=true;}
  function clearVoicedVideo(){
    const p=$('voiced-player');if(!p)return;
    p.pause();p.removeAttribute('src');p.load();
    $('voiced-download')?.removeAttribute('href');$('voiced-download-srt')?.removeAttribute('href');
    if($('voiced-result'))$('voiced-result').hidden=true;
  }
  function stopTeleprompter(){
    tpRunning=false;cancelAnimationFrame(tpRaf);
    if($('tp-play'))$('tp-play').textContent='开始滚动';
  }
  function syncTeleprompter(){
    const vp=$('tp-viewport');if(!vp)return;
    vp.textContent=$('text').value||'';
    vp.style.fontSize=($('tp-size')?.value||28)+'px';
    vp.style.transform=$('tp-mirror')?.checked?'scaleX(-1)':'none';
  }
  function tickTeleprompter(now){
    if(!tpRunning||!dialog.open)return;
    const vp=$('tp-viewport');
    if(!tpLast)tpLast=now;
    const dt=(now-tpLast)/1000;tpLast=now;
    const speed=Number($('tp-speed')?.value||42);
    vp.scrollTop+=speed*dt;
    if(vp.scrollTop+vp.clientHeight>=vp.scrollHeight-2){stopTeleprompter();return;}
    tpRaf=requestAnimationFrame(tickTeleprompter);
  }
  function actions(){
    $('save').disabled=stale||saving||!dirty||!$('text').value.trim();$('download-text').disabled=stale||!$('text').value.trim();
    if($('teleprompter-toggle'))$('teleprompter-toggle').disabled=stale||!$('text').value.trim();
    if($('download-srt')){
      if(stale||!snapshot)$('download-srt').removeAttribute('href');
      else $('download-srt').href='/zhiframe/api'+path()+'/narration.srt?revision='+snapshot.revision;
    }
    $('text').disabled=stale||saving;
    $('save-state').textContent=saving?'正在保存…':dirty?'有未保存修改':'已按当前确认内容载入';
    $('characters').textContent=$('text').value.length+' 字';
  }
  function showVoicedJob(job){
    if(!snapshot||job.project_id!==snapshot.project_id||job.revision!==snapshot.revision)return;
    voicedRendering=['queued','running'].includes(job.status);
    if($('voiced-generate')){$('voiced-generate').disabled=stale||voicedRendering||!voicedConfig?.available;$('voiced-generate').textContent=voicedRendering?'正在生成有声动画…':job.status==='completed'?'查看已生成有声动画':'重试生成有声动画';}
    if($('voiced-redo')){$('voiced-redo').hidden=job.status!=='completed';$('voiced-redo').disabled=stale||voicedRendering;}
    if($('voiced-progress'))$('voiced-progress').hidden=false;
    const voiceProgress=typeof job.phase==='string'&&job.phase.startsWith('voice:')?job.phase.slice(6).split('/').map(Number):null;
    if(voiceProgress&&voiceProgress.length===2&&voiceProgress[1]>0){
      if($('voiced-frames')){$('voiced-frames').max=voiceProgress[1];$('voiced-frames').value=voiceProgress[0];}
      if($('voiced-frame-count'))$('voiced-frame-count').textContent=`第 ${voiceProgress[0]} / ${voiceProgress[1]} 段配音`;
      if($('voiced-phase'))$('voiced-phase').textContent=`正在免费合成中文配音（${voiceProgress[0]} / ${voiceProgress[1]} 段）`;
    }else{
      if($('voiced-frames')){$('voiced-frames').max=Math.max(1,job.frames_total||1);$('voiced-frames').value=job.frames_done||0;}
      if($('voiced-frame-count'))$('voiced-frame-count').textContent=(job.frames_done||0)+' / '+(job.frames_total||0)+' 帧';
      const phases={queued:'等待本机制片',structure:'准备确认内容',voice:'正在免费合成中文配音',rendering:'绘制思维导图画面',muxing:'合成配音与视频',ready:'有声动画已完成',failed:'生成未完成',interrupted:'生成已中断'};
      if($('voiced-phase'))$('voiced-phase').textContent=phases[job.phase]||'正在制作';
    }
    if(voicedRendering)clearVoicedVideo();
    if(job.status==='failed')error(job.error||'有声动画未完成，请重试。');
    if(job.status==='completed'){
      const base='/zhiframe/api'+path()+'/voiced-video-jobs/'+encodeURIComponent(job.id);
      const url=base+'/video';
      if($('voiced-player')&&$('voiced-player').getAttribute('src')!==url)$('voiced-player').src=url;
      if($('voiced-download'))$('voiced-download').href=url+'?download=true';
      if($('voiced-download-srt'))$('voiced-download-srt').href=base+'/subtitles.srt';
      if($('voiced-result'))$('voiced-result').hidden=false;
    }
  }
  async function pollVoiced(job,token){
    if(token!==epoch||!snapshot||stale)return;
    try{
      const result=await request(path()+'/voiced-video-jobs/'+encodeURIComponent(job.id),{cache:'no-store'});
      if(token!==epoch||stale)return;showVoicedJob(result.job);
      if(voicedRendering)voicedPollTimer=setTimeout(()=>void pollVoiced(result.job,token),800);
    }catch(e){if(token===epoch){error(e.message);voicedRendering=false;if($('voiced-generate'))$('voiced-generate').disabled=stale;}}
  }
  async function loadVoicedConfig(){
    if(!snapshot||stale||!$('voiced-generate'))return;
    const token=epoch;
    const voice=$('voiced-voice')?.value||'zh-CN-YunxiNeural';
    const speed=$('voiced-speed')?.value||'1';
    $('voiced-generate').disabled=true;
    try{
      const data=await request(`${path()}/voiced-video-config?revision=${snapshot.revision}&voice=${encodeURIComponent(voice)}&speed=${encodeURIComponent(speed)}`,{cache:'no-store'});
      if(token!==epoch||stale)return;
      voicedConfig=data;
      if($('voiced-notice'))$('voiced-notice').textContent=data.notice;
      $('voiced-generate').disabled=!data.available;
      $('voiced-generate').textContent=data.available?'生成有声动画 MP4':'需先安装 edge-tts';
      if(data.job){showVoicedJob(data.job);if(voicedRendering)void pollVoiced(data.job,token);}
      else{clearVoicedVideo();if($('voiced-progress'))$('voiced-progress').hidden=true;if($('voiced-redo'))$('voiced-redo').hidden=true;}
    }catch(_){
      // Gracefully keep AI settings panel usable even when voiced endpoint is unavailable in minimal mocks.
    }
  }
  async function generateVoiced(redo=false){
    if(stale||voicedRendering||!voicedConfig?.available)return;
    const token=epoch;
    $('voiced-generate').disabled=true;if($('voiced-redo'))$('voiced-redo').disabled=true;error('');
    try{
      const result=await request(path()+'/voiced-video-jobs',{method:'POST',body:JSON.stringify({
        revision:snapshot.revision,voice:voicedConfig.voice,speed:voicedConfig.speed,
        input_digest:voicedConfig.input_digest,...(redo?{redo:true}:{}),
      })});
      if(token!==epoch||stale)return;showVoicedJob(result.job);
      if(voicedRendering)void pollVoiced(result.job,token);
    }catch(e){if(token===epoch){error(e.message);$('voiced-generate').disabled=false;if($('voiced-redo'))$('voiced-redo').disabled=false;}}
  }
  function mode(){
    const value=dialog.querySelector('[name=creation-mode]:checked').value;
    $('script-panel').hidden=value!=='self';$('ai-panel').hidden=value!=='ai';$('export-panel').hidden=value!=='silent';
    if(value!=='self')stopTeleprompter();
    if(value==='ai'&&snapshot&&!stale&&!voicedConfig)void loadVoicedConfig();
  }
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
    if(!valid){stale=true;clearTimeout(pollTimer);clearTimeout(voicedPollTimer);stopTeleprompter();clearVideo();clearVoicedVideo();$('text').value='';dirty=false;$('generate').disabled=true;$('redo').hidden=true;$('progress').hidden=true;if($('voiced-generate'))$('voiced-generate').disabled=true;actions();$('status').textContent='确认内容已变化或无法核实，已停止编辑和导出。请关闭后重新打开资料。';}
    return valid;
  }
  $('text').addEventListener('input',()=>{dirty=$('text').value!==savedText;syncTeleprompter();actions();});
  dialog.querySelectorAll('[name=creation-mode]').forEach(n=>n.addEventListener('change',mode));
  $('save').addEventListener('click',async()=>{
    if($('save').disabled||!await verify())return;const token=epoch,text=$('text').value;saving=true;actions();
    try{const data=await request(path()+'/narration',{method:'PUT',body:JSON.stringify({revision:snapshot.revision,text})});
      if(token!==epoch||stale)return;savedText=data.text;$('text').value=data.text;dirty=false;syncTeleprompter();$('status').textContent='讲解文案已保存到本机，确认稿和动画保持原样。';
    }catch(e){if(token===epoch)error(e.message);}
    finally{if(token===epoch){saving=false;actions();}}
  });
  $('download-text').addEventListener('click',async()=>{
    if($('download-text').disabled||!await verify())return;
    const url=URL.createObjectURL(new Blob([$('text').value],{type:'text/plain;charset=utf-8'}));
    const a=document.createElement('a');a.href=url;a.download='知象-讲解文案.txt';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  });
  $('teleprompter-toggle')?.addEventListener('click',()=>{
    const panel=$('teleprompter-panel');if(!panel)return;
    panel.hidden=!panel.hidden;
    if(!panel.hidden){syncTeleprompter();}else{stopTeleprompter();}
  });
  $('tp-play')?.addEventListener('click',()=>{
    if(tpRunning){stopTeleprompter();}
    else{syncTeleprompter();tpRunning=true;tpLast=0;$('tp-play').textContent='暂停滚动';tpRaf=requestAnimationFrame(tickTeleprompter);}
  });
  $('tp-reset')?.addEventListener('click',()=>{stopTeleprompter();if($('tp-viewport'))$('tp-viewport').scrollTop=0;});
  $('tp-size')?.addEventListener('input',syncTeleprompter);
  $('tp-mirror')?.addEventListener('change',syncTeleprompter);
  $('voiced-voice')?.addEventListener('change',()=>{voicedConfig=null;void loadVoicedConfig();});
  $('voiced-speed')?.addEventListener('change',()=>{voicedConfig=null;void loadVoicedConfig();});
  $('voiced-generate')?.addEventListener('click',()=>void generateVoiced(false));
  $('voiced-redo')?.addEventListener('click',()=>void generateVoiced(true));
  $('generate').addEventListener('click',()=>void generate());$('redo').addEventListener('click',()=>void generate(true));
  function canClose(){return !dirty||window.confirm('讲解文案还有未保存修改，仍然关闭吗？');}
  $('close').addEventListener('click',()=>{if(canClose())dialog.close();});
  dialog.addEventListener('cancel',e=>{if(!canClose())e.preventDefault();});
  dialog.addEventListener('close',()=>{epoch++;clearTimeout(pollTimer);clearTimeout(voicedPollTimer);clearInterval(verifyTimer);stopTeleprompter();clearVideo();clearVoicedVideo();snapshot=null;config=null;voicedConfig=null;dirty=false;$('text').value='';if($('teleprompter-panel'))$('teleprompter-panel').hidden=true;});
  window.addEventListener('beforeunload',e=>{if(dialog.open&&dirty){e.preventDefault();e.returnValue='';}});
  window.addEventListener('focus',()=>{if(dialog.open)void verify();});
  return {open(value,check,initialMode='self'){
    dialog.querySelector('[name=creation-mode][value='+initialMode+']').checked=true;
    epoch++;const token=epoch;clearTimeout(pollTimer);clearTimeout(voicedPollTimer);clearInterval(verifyTimer);stopTeleprompter();clearVideo();clearVoicedVideo();snapshot=value;validateCurrent=check;config=null;voicedConfig=null;dirty=false;saving=false;rendering=false;voicedRendering=false;stale=false;error('');
    $('text').value='';$('generate').disabled=true;$('generate').textContent='正在检查导出条件…';$('redo').hidden=true;$('progress').hidden=true;if($('voiced-progress'))$('voiced-progress').hidden=true;if($('voiced-redo'))$('voiced-redo').hidden=true;if($('teleprompter-panel'))$('teleprompter-panel').hidden=true;$('status').textContent='正在读取当前确认内容…';actions();mode();dialog.showModal();dialog.scrollTop=0;
    const base=path();
    void Promise.allSettled([
      request(base+'/narration?revision='+value.revision,{cache:'no-store'}).then(data=>{if(token!==epoch||stale)return;savedText=data.text;$('text').value=data.text;syncTeleprompter();actions();$('status').textContent=data.notice;}),
      request(base+'/silent-video-config?revision='+value.revision,{cache:'no-store'}).then(data=>{if(token!==epoch||stale)return;config=data;$('generate').disabled=false;$('generate').textContent='导出无配音动画';if(data.job){showJob(data.job);if(rendering)void poll(data.job,token);}})
    ]).then(results=>{if(token===epoch){const failed=results.filter(r=>r.status==='rejected');if(failed.length)error(failed.map(r=>r.reason.message).join(' '));}});
    verifyTimer=setInterval(()=>void verify(),5000);
  }};
}
