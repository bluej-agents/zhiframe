const $=id=>document.getElementById(id);
const DEFAULT_PROVIDERS={
  deepseek:{id:'deepseek',label:'DeepSeek',base_url:'https://api.deepseek.com',default_model:'deepseek-flash',requires_key:true,key_url:'https://platform.deepseek.com/api_keys',key_hint:'在 DeepSeek 开放平台创建 API Key。'},
  qwen:{id:'qwen',label:'通义千问 (Qwen)',base_url:'https://dashscope.aliyuncs.com/compatible-mode/v1',default_model:'qwen-plus',requires_key:true,key_url:'https://bailian.console.aliyun.com/',key_hint:'在阿里云百炼控制台创建 API Key（OpenAI 兼容模式，支持 qwen-plus / qwen-max / qwen3 等）。'},
  glm:{id:'glm',label:'智谱 GLM',base_url:'https://open.bigmodel.cn/api/paas/v4',default_model:'glm-4-flash',requires_key:true,key_url:'https://open.bigmodel.cn/',key_hint:'在智谱 AI 开放平台（BigModel）创建 API Key（支持 glm-4-flash / glm-4.5-air / glm-4-plus 等）。'},
  kimi:{id:'kimi',label:'Kimi（月之暗面）',base_url:'https://api.moonshot.cn/v1',default_model:'kimi-k3',requires_key:true,key_url:'https://platform.moonshot.cn/',key_hint:'在 Moonshot 开放平台创建 API Key（支持 kimi-k3 / kimi-k3.1-pro 等当前可用模型）。'},
  openai:{id:'openai',label:'OpenAI (GPT)',base_url:'https://api.openai.com/v1',default_model:'gpt-4o-mini',requires_key:true,key_url:'https://platform.openai.com/api-keys',key_hint:'在 OpenAI Platform 创建 API Key。'},
  gemini:{id:'gemini',label:'Google Gemini',base_url:'https://generativelanguage.googleapis.com/v1beta/openai',default_model:'gemini-2.5-flash',requires_key:true,key_url:'https://aistudio.google.com/apikey',key_hint:'在 Google AI Studio 创建 API Key（通过 OpenAI 兼容接口调用）。'},
  ollama:{id:'ollama',label:'Ollama（本机模型）',base_url:'http://127.0.0.1:11434/v1',default_model:'qwen2.5:7b',requires_key:false,key_url:'',key_hint:'本机 Ollama 默认无需 API Key；请先在本机启动 Ollama 并拉取对应模型。'},
  custom:{id:'custom',label:'自定义 OpenAI 兼容',base_url:'',default_model:'',requires_key:false,key_url:'',key_hint:'填写兼容 OpenAI Chat Completions 的接口地址；远程地址须使用 https://，本机地址可用 http://。'},
};
let current,dirty=false,busy=false,previewUrl;
function providerMeta(id){
  const list=current?.llm?.providers;
  if(Array.isArray(list)){const hit=list.find(p=>p.id===id);if(hit)return hit;}
  return DEFAULT_PROVIDERS[id]||DEFAULT_PROVIDERS.deepseek;
}
function isLoopback(url){
  try{const host=new URL(url).hostname.toLowerCase();return host==='127.0.0.1'||host==='localhost'||host==='::1'||host==='[::1]';}catch(_){return false;}
}
function selectedRequiresKey(){
  const pid=$('llm-provider').value;
  if(pid==='ollama')return false;
  if(pid==='custom'){const u=$('llm-base-url').value.trim();return Boolean(u)&&!isLoopback(u);}
  return Boolean(providerMeta(pid).requires_key);
}
async function request(path,options={}){
  const r=await fetch('/zhiframe/api/local-settings'+path,{credentials:'same-origin',...options,headers:{'Content-Type':'application/json',...(options.headers||{})}});
  if(!r.ok){let data;try{data=await r.json();}catch(_){}throw new Error(data?.error?.message||'本机设置操作未完成，请稍后重试。');}
  return r;
}
function message(text,error=false){$('settings-message').textContent=text;$('settings-message').className='notice '+(error?'error':'success');$('settings-message').hidden=false;}
function updateProviderHint(){
  const meta=providerMeta($('llm-provider').value);
  const link=$('llm-key-link');
  if(link){
    if(meta.key_url){link.href=meta.key_url;link.textContent=`获取 ${meta.label} API Key`;link.hidden=false;}
    else{link.hidden=true;}
  }
  const hint=$('llm-provider-hint');
  if(hint)hint.textContent=meta.key_hint+' 保存不会发起模型请求。';
  const mhelp=$('llm-model-help');
  if(mhelp)mhelp.textContent=meta.default_model?`推荐默认 ${meta.default_model}；可按实际账户或本机模型修改。`:'填写该兼容服务支持的模型名称。';
}
function actions(){
  for(const kind of ['llm','speech'])$(''+kind+'-key').disabled=busy||$(kind+'-key-action').value!=='replace'||!current?.writable||current[kind].key_source==='environment';
  $('llm-provider').disabled=busy||!current?.writable;
  $('llm-base-url').disabled=busy||!current?.writable;
  $('save-settings').disabled=busy||!current?.writable;
  $('save-speech-settings').disabled=busy||!current?.writable;
  $('speech-preview').disabled=busy||dirty||!current?.speech.configured||!current?.speech.enabled||!$('allow-preview-charge').checked;
}
function render(data){
  current=data;dirty=false;
  const pid=data.llm.provider_id||'deepseek';
  $('llm-provider').value=DEFAULT_PROVIDERS[pid]?pid:'deepseek';
  $('llm-model').value=data.llm.model;
  $('llm-base-url').value=data.llm.base_url||providerMeta(pid).base_url||'https://api.deepseek.com';
  $('speech-model').value=data.speech.model;$('speech-base-url').value=data.speech.base_url;
  $('speech-voice').value=data.speech.voice;$('speech-speed').value=data.speech.speed;$('speech-enabled').checked=data.speech.enabled;
  const preset=Array.from($('voice-preset').options).some(o=>o.value===data.speech.voice);$('voice-preset').value=preset?data.speech.voice:'custom';
  for(const kind of ['llm','speech']){
    $(kind+'-key').value='';
    const needsKey=kind==='llm'?selectedRequiresKey():true;
    $(kind+'-key-action').value=kind==='llm'&&needsKey&&!data.llm.configured&&data.writable&&data.llm.key_source!=='environment'?'replace':'keep';
    $(kind+'-status').textContent=data[kind].configured?(kind==='llm'&&!needsKey?'本机模型已配置':'已配置 · 尚未联网验证'):'尚未配置';
    $(kind+'-key-help').textContent=data[kind].key_source==='environment'?'由启动环境变量管理，请在启动环境修改。':!needsKey?'本机模型默认无需 API Key，留空即可。':data[kind].configured?'已有 Key 已保留；无需重复填写。':kind==='llm'?'直接粘贴你自己的 Key，再点击下方保存。':'选择“填写／替换 Key”后输入；暂不配音可以跳过。';
    $(kind+'-key-action').disabled=!data.writable||data[kind].key_source==='environment';
  }
  updateProviderHint();
  if(!data.writable)message('当前服务使用固定启动配置，页面仅查看。',true);
  actions();
}
function body(){
  const llmAction=!current.llm.configured&&$('llm-key-action').value==='replace'&&!$('llm-key').value?'keep':$('llm-key-action').value;
  return {revision:current.revision,llm_provider:$('llm-provider').value,llm_model:$('llm-model').value,llm_base_url:$('llm-base-url').value.trim(),llm_key:{action:llmAction,value:$('llm-key').value},
    speech_model:$('speech-model').value,speech_key:{action:$('speech-key-action').value,value:$('speech-key').value},
    speech_voice:$('speech-voice').value,speech_speed:Number($('speech-speed').value),speech_base_url:$('speech-base-url').value,speech_enabled:$('speech-enabled').checked};
}
$('llm-provider').addEventListener('change',()=>{
  const meta=providerMeta($('llm-provider').value);
  if(meta.base_url)$('llm-base-url').value=meta.base_url;
  if(meta.default_model)$('llm-model').value=meta.default_model;
  if(!selectedRequiresKey()){
    $('llm-key-action').value='keep';
    $('llm-key').value='';
  }else if(current?.writable&&current.llm.key_source!=='environment'&&$('llm-provider').value!==(current.llm.provider_id||'deepseek')){
    $('llm-key-action').value='replace';
  }
  updateProviderHint();
  dirty=true;
  actions();
});
$('settings-form').addEventListener('input',e=>{if(e.target.id!=='allow-preview-charge'){dirty=true;actions();}});
$('settings-form').addEventListener('change',e=>{if(e.target.id!=='allow-preview-charge'){dirty=true;actions();}});
$('voice-preset').addEventListener('change',()=>{if($('voice-preset').value!=='custom')$('speech-voice').value=$('voice-preset').value;actions();});
$('settings-form').addEventListener('submit',async e=>{
  e.preventDefault();if(busy||!current||!$('settings-form').reportValidity())return;
  if(e.submitter?.id==='save-settings'&&selectedRequiresKey()&&!current.llm.configured&&$('llm-key-action').value==='replace'&&!$('llm-key').value){
    message(`请先粘贴你的 ${providerMeta($('llm-provider').value).label} API Key，再保存。暂时不配置也可以返回资料页。`,true);$('llm-key').focus();return;
  }
  busy=true;actions();
  try{const response=await request('',{method:'PUT',body:JSON.stringify(body())});render(await response.json());message(current.llm.configured?'已保存到本机。返回资料页即可继续提炼或上传新资料。保存未联网验证 Key 或余额，也没有调用模型或配音服务。':'已保存到本机。大模型 Key 尚未配置，提炼功能暂不可用；保存没有调用服务。');$('allow-preview-charge').checked=false;}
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
