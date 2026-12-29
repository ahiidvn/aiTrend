import json, hashlib, os, tempfile, re, unicodedata
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

class StateError(Exception): pass

def now(): return datetime.now(timezone.utc)
def stamp(): return now().isoformat()
def digest(value): return hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True,default=str).encode()).hexdigest()
def slug(text):
    text=unicodedata.normalize('NFKD',text.lower().replace('đ','d'))
    return re.sub(r'[^a-z0-9]+','-',text.encode('ascii','ignore').decode()).strip('-')[:100].strip('-')
def atomic_text(path,text):
    for key in ('GEMINI_API_KEY','GITHUB_TOKEN','GH_TOKEN'):
        secret=os.getenv(key,'')
        if secret and len(secret)>=8 and secret in text: raise StateError('Credential detected in output; refusing write')
    path.parent.mkdir(parents=True,exist_ok=True)
    fd,temp=tempfile.mkstemp(prefix='.write-',suffix='.tmp',dir=path.parent)
    try:
        with os.fdopen(fd,'w',encoding='utf-8') as f: f.write(text); f.flush(); os.fsync(f.fileno())
        os.replace(temp,path)
    finally:
        if os.path.exists(temp): os.unlink(temp)
def atomic_json(path,value): atomic_text(path,json.dumps(value,ensure_ascii=False,indent=2,default=str)+'\n')

def safe_path(root,*parts):
    if any(not re.fullmatch(r'[a-zA-Z0-9_-]+',p) for p in parts): raise StateError('Unsafe output path')
    path=root.joinpath(*parts)
    if not path.resolve().is_relative_to(root.resolve()): raise StateError('Output path escapes root')
    return path

class State:
    def __init__(self,root,write=True):
        self.path=root/'state/state.json'; self.write=write
        try: self.data=json.loads(self.path.read_text(encoding='utf-8'))
        except (OSError,ValueError): raise StateError('Invalid state; restore last good version from Git') from None
        if self.data.get('version')!=1 or any(not isinstance(self.data.get(k),t) for k,t in {'history':list,'pending':list,'sources':dict,'processed':dict,'quota':dict,'cache':dict}.items()): raise StateError('Invalid state schema')
    def save(self):
        if self.write: atomic_json(self.path,self.data)
    def quota(self):
        day=now().astimezone(ZoneInfo('America/Los_Angeles')).date().isoformat()
        return self.data['quota'].setdefault(day,{'requests':0,'tokens':0,'blocked':False})
    def prune(self,s):
        for k,n in [('cache',s.max_cache_entries),('processed',10000),('quota',35)]:
            d=self.data[k]
            for key in list(d)[:max(0,len(d)-n)]: del d[key]
        self.data['pending']=self.data['pending'][:s.max_pending_topics]
        stalls=self.data.get('completion_stalls',{})
        for key in list(stalls)[:max(0,len(stalls)-200)]: del stalls[key]
