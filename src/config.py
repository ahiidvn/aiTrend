from pathlib import Path
from datetime import date, datetime
from zoneinfo import ZoneInfo
import os
import yaml
from pydantic import BaseModel, Field, ConfigDict

ROOT = Path(__file__).resolve().parents[1]

class ConfigError(Exception): pass

class Settings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    timezone: str
    language: str
    target_website: str
    auto_publish: bool
    max_articles_per_run: int = Field(ge=1, le=10)
    discovery_lookback_days: int = Field(ge=1, le=90)
    min_topic_score: int = Field(ge=0, le=100)
    min_article_quality_score: int = Field(ge=0, le=100)
    max_candidate_topics: int = Field(ge=1, le=50)
    max_requests_per_run: int = Field(ge=1, le=100)
    max_requests_per_day: int = Field(ge=1, le=200)
    max_input_tokens: int = Field(ge=1000, le=100000)
    max_output_tokens: int = Field(ge=1000, le=32000)
    max_input_tokens_per_minute: int = Field(ge=1000, le=1000000)
    max_requests_per_minute: int = Field(ge=1, le=60)
    max_retries: int = Field(ge=0, le=4)
    request_interval_seconds: float = Field(ge=0, le=120)
    max_source_items: int = Field(ge=1, le=50)
    max_fetch_pages: int = Field(ge=1, le=100)
    max_page_bytes: int = Field(ge=10000, le=10000000)
    http_timeout_seconds: int = Field(ge=1, le=30)
    max_source_chars: int = Field(ge=500, le=30000)
    max_evidence_per_topic: int = Field(ge=1, le=8)
    max_cache_entries: int = Field(ge=0, le=200)
    max_pending_topics: int = Field(ge=1, le=200)
    max_repairs: int = Field(ge=0, le=2)
    model_verification_max_age_days: int = Field(ge=1, le=90)
    internal_links: bool

class Source(BaseModel):
    model_config = ConfigDict(extra='forbid')
    id: str = Field(pattern=r'^[a-z0-9_-]+$')
    name: str
    url: str
    type: str
    category: str
    language: str
    reliability: int = Field(ge=0, le=100)
    priority: int = Field(ge=0, le=10)
    official: bool
    enabled: bool
    interval_hours: int = Field(ge=0, le=168)
    link_pattern: str = ''

def load_yaml(root, name):
    return yaml.safe_load((root / 'config' / (name+'.yaml')).read_text(encoding='utf-8'))

def load_config(root=ROOT):
    from .network import canonical_url
    raw=load_yaml(root,'settings')
    for key in ('max_requests_per_run','max_requests_per_day','max_input_tokens','max_output_tokens','max_retries','request_interval_seconds','max_requests_per_minute','max_input_tokens_per_minute'):
        if os.getenv(key.upper()): raw[key]=os.environ[key.upper()]
    settings=Settings.model_validate(raw)
    if settings.auto_publish: raise ConfigError('Auto publishing is outside scope')
    ZoneInfo(settings.timezone); canonical_url(settings.target_website)
    categories=load_yaml(root,'categories'); scoring=load_yaml(root,'scoring'); models=load_yaml(root,'models')
    sources=[Source.model_validate(s) for s in load_yaml(root,'sources')]
    if len({s.id for s in sources}) != len(sources): raise ConfigError('Duplicate source IDs')
    for s in sources:
        canonical_url(s.url)
        if s.type not in {'feed','github','hn','links'} or s.category not in categories: raise ConfigError('Invalid source type/category')
    expected={'topic':{'freshness','trend','utility','search_intent','reliability','originality','depth'},'quality':{'accuracy','sources','depth','utility','originality','seo','vietnamese','formatting'}}
    for k,fields in expected.items():
        if set(scoring[k])!=fields or sum(scoring[k].values())!=100 or any(not isinstance(v,int) or v<0 for v in scoring[k].values()): raise ConfigError('Invalid scoring weights')
    return settings,sources,categories,scoring,models

def allowed_models(models, settings, today=None):
    today=today or datetime.now(ZoneInfo(settings.timezone)).date()
    result=[]
    for role in ('primary','fallback'):
        name=os.getenv('GEMINI_MODEL_'+role.upper()) or models.get(role)
        if not name: continue
        entry=models.get('allowlist',{}).get(name,{})
        try: age=(today-date.fromisoformat(str(entry['verified_at']))).days
        except (ValueError,KeyError): raise ConfigError('Model not in verified Free Tier allowlist') from None
        # Allow clock skew / test environments; expired entries fail closed.
        if entry.get('free_text') is not True or age>settings.model_verification_max_age_days or age < -2: raise ConfigError('Model verification expired or invalid: '+name)
        if name not in result: result.append(name)
    if not result: raise ConfigError('No verified model configured')
    return result
