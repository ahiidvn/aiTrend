import json,re
from types import SimpleNamespace
import pytest,yaml
from bs4 import BeautifulSoup
from src.editorial import validate_article,export,assemble,render_html,history_entry
from src.intelligence import score_topic,duplicate,fingerprint,jaccard
from src.schemas import TopicBatch
from src.storage import State,StateError,safe_path
from src.main import pipeline,report_base
from test_ai import Fake

def test_scoring(topic,evidence,config):
    score=score_topic(topic,[evidence],config[3]['topic'],7); assert 75<=score<=100
    evidence.official=False; evidence.reliability=10; assert score_topic(topic,[evidence],config[3]['topic'],7)<score

def test_duplicate(topic,article,evidence):
    old=history_entry(topic,article,'output/demo',[evidence]); assert duplicate(topic,[old])
    assert jaccard(fingerprint('one two three four five'),fingerprint('one two three four five'))==1

def test_article_valid(topic,article,evidence):
    errors,warnings,count=validate_article(article,topic,[evidence],[]); assert not errors,errors; assert count>350
@pytest.mark.parametrize('bad',['<script>alert(1)</script>','[test](https://evil.example/a)','## H2 nested','{{placeholder}}','![img](https://evil.example/a)'])
def test_bad_article(topic,article,evidence,bad):
    article.sections[0].markdown+= '\n\n'+bad
    assert validate_article(article,topic,[evidence],[])[0]
def test_fake_excerpt(topic,article,evidence):
    article.introduction_claims[0].excerpt='Entirely fabricated quote not in evidence'
    assert any('excerpt' in e.lower() for e in validate_article(article,topic,[evidence],[])[0])
def test_unknown_source(topic,article,evidence):
    article.introduction_claims[0].source_id='made-up'; assert validate_article(article,topic,[evidence],[])[0]
def test_markdown_html(root,config,topic,article,evidence,review):
    p=export(root,config[0],topic,article,[evidence],91,{'quality_score':95},[],[],500,[])
    d=root/p; md=(d/'article.md').read_text(); fragment=(d/'article.html').read_text(); soup=BeautifulSoup(fragment,'html.parser')
    assert md.startswith('---\n') and yaml.safe_load(md.split('---',2)[1])['editorial_status']=='awaiting_human_review'
    assert not soup.find(['h1','script','head','body','html']) and soup.find('h2') and soup.find('a')['href']==evidence.url
    assert 'Nguồn tham khảo' in fragment and article.title not in fragment
    assert json.loads((d/'quality-report.json').read_text())['human_reviewed'] is False

def test_table_code_sanitization():
    h=render_html('## Heading\n\n| X | Y |\n|---|---|\n| 1 | 2 |\n\n```html\n<script>x</script>\n```',set()); soup=BeautifulSoup(h,'html.parser')
    assert soup.find('table') and soup.find('div')['style'] and soup.find('code') and not soup.find('script')
def test_unsafe_href():
    with pytest.raises(ValueError): render_html('[evil](https://evil.example/)',set())
def test_safe_path(root):
    with pytest.raises(StateError): safe_path(root,'../secret')
def test_corrupt_state(root):
    (root/'state/state.json').write_text('bad');
    with pytest.raises(StateError): State(root)
def test_reject_not_ready(root,config,topic,article,evidence):
    p=export(root,config[0],topic,article,[evidence],80,{'quality_score':70},['bad'],[],400,[],'rejected'); assert p.startswith('rejected/') and not (root/p/'article.html').exists()
def test_full_pipeline(root,config,topic,long_article,evidence,second_evidence,brief,review,monkeypatch):
    article=long_article
    topic.evidence_ids.append(second_evidence.id)
    monkeypatch.setenv("MAX_REQUESTS_PER_MINUTE","60"); monkeypatch.setenv("MAX_INPUT_TOKENS_PER_MINUTE","1000000")
    monkeypatch.setattr('src.main.collect',lambda *a,**k:[evidence,second_evidence]); monkeypatch.setattr('src.main.sitemap_links',lambda *a:[]); monkeypatch.setattr('src.ai.time.sleep',lambda x:None); monkeypatch.setenv('REQUEST_INTERVAL_SECONDS','0')
    fake=Fake([TopicBatch(topics=[topic]).model_dump_json(),brief.model_dump_json(),article.model_dump_json(),review.model_dump_json(),article.model_dump_json(),review.model_dump_json()]); args=SimpleNamespace(mode='full',category='',product='',topic='',max_articles=1); r=report_base('integration','full')
    pipeline(root,args,'integration',r,ai_client=fake,fetcher=object()); assert r['generated_articles']==1,r; assert r['status']=='SUCCESS' and len(fake.calls)==6
    assert (root/r['output_paths'][0]/'article.html').exists(); assert len(json.loads((root/r['output_paths'][0]/'quality-report.json').read_text())['review']['review_rounds'])==2; assert State(root).data['history'] and State(root).quota()['requests']==6
    # Replay same topic: no second article and no repeat writing request.
    r2=report_base('integration2','full'); pipeline(root,args,'integration2',r2,ai_client=Fake([TopicBatch(topics=[topic]).model_dump_json()]),fetcher=object()); assert r2['duplicate_topics']==1 and r2['generated_articles']==0

def test_dry_run_no_writes(root):
    before=(root/'state/state.json').read_bytes(); r=report_base('dry','dry-run'); args=SimpleNamespace(mode='dry-run',category='',product='',topic='',max_articles=None)
    pipeline(root,args,'dry',r); assert r['status']=='DRY_RUN' and (root/'state/state.json').read_bytes()==before

def test_pipeline_rejects_unsupported(root,config,topic,long_article,evidence,second_evidence,brief,review,monkeypatch):
    article=long_article
    topic.evidence_ids.append(second_evidence.id)
    monkeypatch.setenv("MAX_REQUESTS_PER_MINUTE","60"); monkeypatch.setenv("MAX_INPUT_TOKENS_PER_MINUTE","1000000")
    monkeypatch.setattr('src.main.collect',lambda *a,**k:[evidence,second_evidence]); monkeypatch.setattr('src.main.sitemap_links',lambda *a:[]); monkeypatch.setenv('REQUEST_INTERVAL_SECONDS','0'); monkeypatch.setattr('src.ai.time.sleep',lambda x:None)
    review.supported=False; review.factual_issues=['unsupported claim']
    # One repair, still unsupported, so only a rejected draft is saved.
    args=SimpleNamespace(mode='full',category='',product='',topic='',max_articles=1); r=report_base('rejected-integration','full')
    # Identical repair input must have its own cache key; provide repair response.
    fake=Fake([TopicBatch(topics=[topic]).model_dump_json(),brief.model_dump_json(),article.model_dump_json(),review.model_dump_json(),article.model_dump_json(),review.model_dump_json(),article.model_dump_json(),review.model_dump_json()]); pipeline(root,args,'rejected-integration',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==0 and r['output_paths'][0].startswith('rejected/') and not list((root/'output').rglob('article.html'))

def test_no_topics_is_not_success(root,config,evidence,monkeypatch):
    monkeypatch.setattr('src.main.collect',lambda *a,**k:[evidence]); monkeypatch.setenv('REQUEST_INTERVAL_SECONDS','0')
    fake=Fake([TopicBatch(topics=[]).model_dump_json()]); args=SimpleNamespace(mode='full',category='',product='',topic='',max_articles=1); r=report_base('none','full')
    pipeline(root,args,'none',r,ai_client=fake,fetcher=object()); assert r['status']=='NO_QUALIFIED_TOPICS' and r['generated_articles']==0

def test_discovery_only_no_ai(root,evidence,monkeypatch):
    monkeypatch.setattr('src.main.collect',lambda *a,**k:[evidence]); args=SimpleNamespace(mode='discovery-only',category='',product='',topic='',max_articles=None); r=report_base('discovery','discovery-only')
    pipeline(root,args,'discovery',r,fetcher=object()); assert r['status']=='DISCOVERY_ONLY' and r['api_requests']==0 and r['discovery'][0]['url']==evidence.url
