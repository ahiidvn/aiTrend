from pathlib import Path
from datetime import date, datetime
from zoneinfo import ZoneInfo
import os, re
from typing import Literal
import yaml
from pydantic import BaseModel, Field, ConfigDict

ROOT = Path(__file__).resolve().parents[1]

class ConfigError(Exception): pass

# Accepted in old YAML for upgrade compatibility, but NEVER enforce these
# old aggregate budgets or read their environment variable overrides.
RETIRED_QUOTA_SETTINGS = frozenset({
    'max_requests_per_run', 'max_requests_per_day', 'max_requests_per_minute',
    'max_input_tokens_per_minute', 'request_interval_seconds',
})

class ModelRateLimit(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    rpm: int = Field(ge=0)
    tpm: int = Field(ge=0)
    rpd: int = Field(ge=0)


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
    max_input_tokens: int = Field(ge=1000, le=100000)
    max_output_tokens: int = Field(ge=1000, le=32000)
    max_retries: int = Field(ge=0, le=4)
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
    min_independent_sources: int = Field(default=2, ge=1, le=5)
    max_research_sources: int = Field(default=8, ge=2, le=12)
    min_accuracy_score: int = Field(default=18, ge=0, le=20)
    min_source_score: int = Field(default=12, ge=0, le=15)
    min_depth_score: int = Field(default=12, ge=0, le=15)
    min_utility_score: int = Field(default=12, ge=0, le=15)
    min_originality_score: int = Field(default=8, ge=0, le=10)
    min_seo_score: int = Field(default=8, ge=0, le=10)
    min_vietnamese_score: int = Field(default=8, ge=0, le=10)
    min_formatting_score: int = Field(default=4, ge=0, le=5)
    allow_primary_source_articles: bool = True
    model_cooldown_minutes: int = Field(default=45, ge=0, le=180)
    gemini_timeout_seconds: int = Field(default=150, ge=30, le=240)
    min_article_words: int = Field(default=750, ge=350, le=2000)
    editorial_depth_profile: Literal['deep','legacy'] = 'deep'
    # Legacy policy is retained only for compatibility with historical tests.
    prompt_format_policy: Literal['adaptive','legacy_fixed'] = 'adaptive'
    draft_generation_policy: Literal['section_first','whole_article'] = 'section_first'
    prompt_runtime_tests: bool = True
    fresh_discovery: bool = True
    # Fresh discovery is independent of editorial recovery. Production starts
    # every execution with a new candidate queue; legacy mode is opt-in only.
    editorial_run_policy: Literal['fresh_only','legacy_resume'] = 'fresh_only'
    published_dedup_enabled: bool = True
    published_require_complete_index: bool = False
    published_feed_max_pages: int = Field(default=30, ge=1, le=100)
    published_page_fetch_limit: int = Field(default=15, ge=0, le=100)
    published_sync_seconds: int = Field(default=120, ge=10, le=600)
    # Candidate attempts, not Gemini request limits. Legacy tests retain one active candidate.
    completion_candidate_attempts: int = Field(default=3, ge=1, le=10)
    # Continue with a few other current-scan topics only if output goal is unmet.
    completion_fallback_candidates: int = Field(default=3, ge=0, le=10)
    transient_recovery_rounds: int = Field(default=2, ge=0, le=4)
    transient_wait_seconds: int = Field(default=150, ge=1, le=300)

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
    query: str = ''
    evergreen: bool = False
    publisher: str = ''

def load_yaml(root, name):
    return yaml.safe_load((root / 'config' / (name+'.yaml')).read_text(encoding='utf-8'))

def fresh_only(settings):
    return getattr(settings,'editorial_run_policy','fresh_only') == 'fresh_only'

def load_config(root=ROOT):
    from .network import canonical_url
    raw=load_yaml(root,'settings')
    for key in RETIRED_QUOTA_SETTINGS: raw.pop(key, None)
    for key in ('max_input_tokens','max_output_tokens','max_retries'):
        if os.getenv(key.upper(), "").strip(): raw[key]=os.environ[key.upper()].strip()
    settings=Settings.model_validate(raw)
    if fresh_only(settings): settings.fresh_discovery=True
    if settings.auto_publish: raise ConfigError('Auto publishing is outside scope')
    ZoneInfo(settings.timezone); canonical_url(settings.target_website)
    categories=load_yaml(root,'categories'); scoring=load_yaml(root,'scoring'); models=load_yaml(root,'models')
    sources=[Source.model_validate(s) for s in load_yaml(root,'sources')]
    if settings.fresh_discovery:
        from .trends import discovery_sources
        existing={s.id for s in sources}
        sources.extend(s for s in discovery_sources(categories) if s.id not in existing)
    if len({s.id for s in sources}) != len(sources): raise ConfigError('Duplicate source IDs')
    for s in sources:
        canonical_url(s.url)
        if s.type not in {'feed','github','hn','links','page'} or s.category not in categories: raise ConfigError('Invalid source type/category')
    expected={'topic':{'freshness','trend','utility','search_intent','reliability','originality','depth'},'quality':{'accuracy','sources','depth','utility','originality','seo','vietnamese','formatting'}}
    for k,fields in expected.items():
        if set(scoring[k])!=fields or sum(scoring[k].values())!=100 or any(not isinstance(v,int) or v<0 for v in scoring[k].values()): raise ConfigError('Invalid scoring weights')
    return settings,sources,categories,scoring,models

def allowed_models(models, settings, today=None):
    """Only explicitly listed, reviewed free-text models; preserve configured order."""
    today=today or datetime.now(ZoneInfo(settings.timezone)).date()
    ordered=models.get('order',[])
    override=os.getenv('GEMINI_MODELS','').strip()
    if override: ordered=[x.strip() for x in override.split(',') if x.strip()]
    if not isinstance(ordered,list) or not ordered: raise ConfigError('No models: configure config/models.yaml order')
    result=[]
    for name in ordered:
        if not isinstance(name,str) or not re.fullmatch(r'gemini-[a-z0-9][a-z0-9.-]*',name): raise ConfigError('Invalid model ID in model order')
        entry=models.get('allowlist',{}).get(name,{})
        try: age=(today-date.fromisoformat(str(entry['verified_at']))).days
        except (ValueError,KeyError,TypeError): raise ConfigError('Model not in reviewed Free Tier allowlist: '+name) from None
        if entry.get('free_text') is not True or age>settings.model_verification_max_age_days or age < -2: raise ConfigError('Model review expired or invalid: '+name+'; review pricing and update config/models.yaml')
        if name not in result: result.append(name)
    model_rate_limits(models, result)
    return result

def model_rate_limits(models, ordered):
    """Exact operator-supplied AI Studio project limits, not global budgets."""
    result = {}
    profiles = models.get('rate_limits', {})
    for name in ordered:
        try:
            result[name] = ModelRateLimit.model_validate(profiles[name])
        except (ValueError, KeyError, TypeError):
            raise ConfigError('Missing/invalid Gemini rate profile for '+name+' in config/models.yaml; copy the project RPM/TPM/RPD from AI Studio') from None
    return result

def require_live_credentials():
    if not os.getenv('GEMINI_API_KEY','').strip(): raise ConfigError('Missing GEMINI_API_KEY: Settings > Secrets and variables > Actions > Secrets')
    if os.getenv('FREE_TIER_CONFIRMED','').strip().lower()!='true': raise ConfigError('FREE_TIER_CONFIRMED is missing or not true. After verifying the API project has no billing, set Settings > Secrets and variables > Actions > Variables > FREE_TIER_CONFIRMED = true, or select confirm_free_tier for a manual run.')
