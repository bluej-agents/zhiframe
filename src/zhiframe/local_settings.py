"""Local-only, write-only credentials. Saving never calls a supplier."""
from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
import threading
from pathlib import Path
from typing import Literal

from dotenv import dotenv_values, set_key
from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from .config import Settings
from .errors import ProductError
from .llm import (LLM_PROVIDERS, normalize_provider, provider_info,
                  provider_label, provider_requires_key, validate_llm_base_url)


class SecretChange(BaseModel):
    model_config = ConfigDict(extra='forbid')
    action: Literal['keep', 'replace', 'clear'] = 'keep'
    value: SecretStr = SecretStr('')

    @field_validator('value')
    @classmethod
    def safe_secret(cls, value):
        raw = value.get_secret_value()
        if len(raw) > 4096 or any(ord(c) < 33 or ord(c) > 126 for c in raw):
            raise ValueError('Invalid credential')
        return value


class LocalSettingsRequest(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: str = Field(pattern=r'^[a-f0-9]{64}$')
    llm_provider: Literal['deepseek', 'qwen', 'glm', 'kimi', 'openai', 'gemini', 'ollama', 'custom'] | None = None
    llm_model: str = Field(min_length=1, max_length=100)
    llm_base_url: str | None = Field(default=None, max_length=300)
    llm_key: SecretChange = Field(default_factory=SecretChange)
    speech_model: Literal['speech-2.8-hd','speech-2.8-turbo','speech-2.6-hd','speech-2.6-turbo','speech-02-hd','speech-02-turbo','speech-01-hd','speech-01-turbo']
    speech_key: SecretChange = Field(default_factory=SecretChange)
    speech_voice: str = Field(min_length=1, max_length=120)
    speech_speed: float = Field(ge=.5, le=2, allow_inf_nan=False)
    speech_enabled: bool
    speech_base_url: Literal['https://api.minimax.cn/v1','https://api.minimaxi.com/v1','https://api.minimax.io/v1']

    @field_validator('llm_model', 'speech_voice')
    @classmethod
    def one_line(cls, value):
        value=value.strip()
        if not value or any(ord(c)<32 or ord(c)==127 for c in value):raise ValueError('Invalid single-line setting')
        return value


class LocalSettings:
    def __init__(self, path: Path, *, writable=True):
        self.path=Path(path)
        self.writable=writable
        self.lock=threading.Lock()

    def revision(self):
        return hashlib.sha256(self.path.read_bytes() if self.path.exists() else b'').hexdigest()

    def public(self, config: Settings):
        local=dotenv_values(self.path)
        def source(key):return 'environment' if os.environ.get(key) else 'file' if local.get(key) else 'none'
        provider=normalize_provider(config.provider)
        key_env='DEEPSEEK_API_KEY' if provider=='deepseek' else 'LLM_API_KEY'
        key_source=source(key_env)
        if provider=='deepseek' and key_source=='none':
            key_source=source('LLM_API_KEY')
        providers=[{
            'id': p['id'], 'label': p['label'], 'base_url': p['base_url'],
            'default_model': p['default_model'], 'requires_key': p['requires_key'],
            'key_url': p['key_url'], 'key_hint': p['key_hint'],
        } for p in LLM_PROVIDERS.values()]
        return {'revision':self.revision(),'writable':self.writable,
            'llm':{'provider':provider_label(provider),'provider_id':provider,'model':config.model,
                   'base_url':config.base_url,'requires_key':provider_requires_key(provider,config.base_url),
                   'configured':config.model_ready,'key_source':key_source,'providers':providers},
            'speech':{'provider':'MiniMax','model':config.speech_model,'configured':bool(config.speech_api_key),
                'key_source':source('MINIMAX_API_KEY'),'enabled':config.speech_enabled,'voice':config.speech_voice,
                'speed':config.speech_speed,'base_url':config.speech_base_url},
            'notice':'设置仅保存在本机 .env。密钥不会回显；保存不调用模型或语音服务。'}

    def save(self, body: LocalSettingsRequest, config: Settings):
        if not self.writable:raise ProductError('当前运行方式使用固定配置，请修改启动配置。',code='settings_read_only',status=409)
        provider=normalize_provider(body.llm_provider or config.provider)
        preset=provider_info(provider)
        raw_base_url=(body.llm_base_url if body.llm_base_url is not None else (
            config.base_url if provider==config.provider else preset['base_url']
        )).strip()
        if not raw_base_url and preset['base_url']:
            raw_base_url=preset['base_url']
        try:
            validated_url=validate_llm_base_url(raw_base_url,provider)
        except ValueError:
            raise ProductError('大模型接口地址无效：远程地址必须使用 https://，本机 Ollama/自定义服务可使用 http://127.0.0.1。',
                               code='invalid_base_url',status=422) from None
        mapping={
            'MINIMAX_SPEECH_MODEL':(body.speech_model,config.speech_model),
            'MINIMAX_VOICE_ID':(body.speech_voice,config.speech_voice),
            'MINIMAX_SPEECH_SPEED':(str(body.speech_speed),str(config.speech_speed)),
            'ZHIFRAME_SPEECH_ENABLED':(str(body.speech_enabled).lower(),str(config.speech_enabled).lower()),
            'MINIMAX_BASE_URL':(body.speech_base_url,config.speech_base_url),
        }
        if provider!=config.provider:
            mapping['LLM_PROVIDER']=(provider,config.provider)
        if provider=='deepseek':
            mapping['DEEPSEEK_MODEL']=(body.llm_model,config.model if config.provider=='deepseek' else '')
            if body.llm_base_url is not None or (config.provider=='deepseek' and validated_url!=config.base_url):
                mapping['DEEPSEEK_BASE_URL']=(validated_url,config.base_url if config.provider=='deepseek' else '')
            llm_key_env='DEEPSEEK_API_KEY'
        else:
            mapping['LLM_MODEL']=(body.llm_model,config.model if config.provider==provider else '')
            mapping['LLM_BASE_URL']=(validated_url,config.base_url if config.provider==provider else '')
            llm_key_env='LLM_API_KEY'
        updates={k:v for k,(v,old) in mapping.items() if v!=old}
        for key, change in [(llm_key_env,body.llm_key),('MINIMAX_API_KEY',body.speech_key)]:
            if change.action=='replace':
                raw=change.value.get_secret_value()
                if not raw:raise ProductError('替换密钥时请填写新Key。',code='empty_key',status=422)
                updates[key]=raw
            elif change.action=='clear':updates[key]=''
        if any(os.environ.get(k) for k in updates):
            raise ProductError('部分设置由启动环境变量管理，请在启动环境中修改。',code='settings_environment_managed',status=409)
        with self.lock:
            if body.revision!=self.revision():raise ProductError('设置已在其他页面更新，请重新载入后再保存。',code='settings_conflict',status=409)
            if not updates:return
            temporary=None
            try:
                self.path.parent.mkdir(parents=True,exist_ok=True)
                fd,name=tempfile.mkstemp(prefix='.zhiframe-settings-',dir=self.path.parent);os.close(fd);temporary=Path(name)
                if self.path.exists():shutil.copyfile(self.path,temporary)
                for key,value in updates.items():set_key(temporary,key,value,quote_mode='always')
                temporary.chmod(0o600)
                temporary.replace(self.path)
            except OSError:
                raise ProductError('无法保存本机设置，请检查文件写入权限。',code='settings_write_failed',status=503) from None
            finally:
                if temporary is not None:temporary.unlink(missing_ok=True)
