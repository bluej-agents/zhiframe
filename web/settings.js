const $=id=>document.getElementById(id);
let current,dirty=false,busy=false,previewUrl;
async function request(path,options={}){
  const r=await fetch('/zhiframe/api/local-settings'+path,{credentials:'same-origin',...options,headers:{'Content-Type':'application/json',...(options.headers||{})}});
  if(!r.ok){let data;try{data=await r.json();}catch(_){}throw new Error(data?.error?.message||'本机设置操作未完成，请稍后重试。');}
  return r;
}
function message(text,error=false){$('settings-message').textContent=text;$('settings-message').className='notice '+(error?'error':'success');$('settings-message').hidden=false;}
function actions(){
  for(const kind of ['llm','speech'])$(''+kind+'-key').disabled=busy||$(kind+'-key-action').value!=='replace'||!current?.writable||current[kind].key_source==='environment';
  $('save-settings').disabled=busy||!current?.writable;
  $('save-speech-settings').disabled=busy||!current?.writable;
  $('speech-preview').disabled=busy||dirty||!current?.speech.configured||!current?.speech.enabled||!$('allow-preview-charge').checked;
}
function render(data){
  current=data;dirty=false;
  $('llm-model').value=data.llm.model;$('speech-model').value=data.speech.model;$('speech-base-url').value=data.speech.base_url;
  $('speech-voice').value=data.speech.voice;$('speech-speed').value=data.speech.speed;$('speech-enabled').checked=data.speech.enabled;
  const preset=Array.from($('voice-preset').options).some(o=>o.value===data.speech.voice);$('voice-preset').value=preset?data.speech.voice:'custom';
  for(const kind of ['llm','speech']){
    $(kind+'-key').value='';
    $(kind+'-key-action').value=kind==='llm'&&!data.llm.configured&&data.writable&&data.llm.key_source!=='environment'?'replace':'keep';
    $(kind+'-status').textContent=data[kind].configured?'已配置 · 尚未联网验证':'尚未配置';
    $(kind+'-key-help').textContent=data[kind].key_source==='environment'?'由启动环境变量管理，请在启动环境修改。':data[kind].configured?'已有 Key 已保留；无需重复填写。':kind==='llm'?'直接粘贴你自己的 Key，再点击下方保存。':'选择“填写／替换 Key”后输入；暂不配音可以跳过。';
    $(kind+'-key-action').disabled=!data.writable||data[kind].key_source==='environment';
  }
  if(!data.writable)message('当前服务使用固定启动配置，页面仅查看。',true);
  actions();
}
function body(){
  const llmAction=!current.llm.configured&&$('llm-key-action').value==='replace'&&!$('llm-key').value?'keep':$('llm-key-action').value;
  return {revision:current.revision,llm_model:$('llm-model').value,llm_key:{action:llmAction,value:$('llm-key').value},
    speech_model:$('speech-model').value,speech_key:{action:$('speech-key-action').value,value:$('speech-key').value},
    speech_voice:$('speech-voice').value,speech_speed:Number($('speech-speed').value),speech_base_url:$('speech-base-url').value,speech_enabled:$('speech-enabled').checked};
}
$('settings-form').addEventListener('input',e=>{if(e.target.id!=='allow-preview-charge'){dirty=true;actions();}});
$('settings-form').addEventListener('change',e=>{if(e.target.id!=='allow-preview-charge'){dirty=true;actions();}});
$('voice-preset').addEventListener('change',()=>{if($('voice-preset').value!=='custom')$('speech-voice').value=$('voice-preset').value;actions();});
$('settings-form').addEventListener('submit',async e=>{
  e.preventDefault();if(busy||!current||!$('settings-form').reportValidity())return;
  if(e.submitter?.id==='save-settings'&&!current.llm.configured&&$('llm-key-action').value==='replace'&&!$('llm-key').value){
    message('请先粘贴你的 DeepSeek API Key，再保存。暂时不配置也可以返回资料页。',true);$('llm-key').focus();return;
  }
  busy=true;actions();
  try{const response=await request('',{method:'PUT',body:JSON.stringify(body())});render(await response.json());message(current.llm.configured?'已保存到本机。可以返回资料页，点击“选择资料”开始使用。保存未联网验证 Key 或余额，也没有调用模型或配音服务。':'已保存到本机。DeepSeek Key 尚未配置，提炼功能暂不可用；保存没有调用服务。');$('allow-preview-charge').checked=false;}
  catch(error){message(error.message,true);}
  finally{busy=false;actions();}
});
$('allow-preview-charge').addEventListener('change',actions);
$('speech-preview').addEventListener('click',async()=>{
  if($('speech-preview').disabled)return;
  busy=true;actions();$('speech-preview-message').textContent='正在使用已保存的配置生成短句，不会自动重试…';
  try{const r=await request('/speech-preview',{method:'POST',body:JSON.stringify({allow_charge:true})});const blob=await r.blob();
    if(previewUrl)URL.revokeObjectURL(previewUrl);previewUrl=URL.createObjectURL(blob);$('speech-preview-player').src=previewUrl;$('speech-preview-player').hidden=false;
    $('speech-preview-message').textContent='短句已生成，请点击播放。再次生成可能再次产生费用。';
  }catch(error){$('speech-preview-message').textContent=error.message;}
  finally{busy=false;$('allow-preview-charge').checked=false;actions();}
});
window.addEventListener('beforeunload',e=>{if(dirty){e.preventDefault();e.returnValue='';}});
window.addEventListener('pagehide',()=>{if(previewUrl)URL.revokeObjectURL(previewUrl);$('llm-key').value='';$('speech-key').value='';});
try{render(await(await request('')).json());}catch(error){message(error.message,true);}
