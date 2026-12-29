"""Public Blogger index, no Gemini calls for confirmed duplicates, candidate fallback."""
from dataclasses import replace
from types import SimpleNamespace
from urllib.parse import urlsplit, parse_qs
from xml.sax.saxutils import escape
import json
import pytest
import yaml
from src.published import Post, parse_feed, sync, match, post_url, title_match
from src.storage import State
from src.network import FetchError
from src.main import pipeline, report_base, checkpoint, workflow_integrity_targets
from src.selection import make_topic
from src.schemas import Article
from test_ai import Fake
from test_recovery_v21 import configure, ARGS
from test_depth_v27 import deep_article, audit_reply, analyzed_topic
from test_adaptive_v30 import step

SITE='https://ahi.id.vn'
URL=SITE+'/2026/12/cursor-voice-chat-agent.html'

def rss(rows):
    return ('<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel>'+''.join(
        '<item><title>'+escape(title)+'</title><link>'+escape(url)+'</link><description>'+escape(desc)+'</description></item>'
        for url,title,desc in rows)+'</channel></rss>').encode()

class Fetch:
    def __init__(self,pages=None,atom=None,body=None,fail=False,sitemap=()): self.pages=pages or {}; self.atom=atom; self.body=body; self.fail=fail; self.sitemap=sitemap; self.calls=[]
    def get(self,url):
        self.calls.append(url); u=urlsplit(url)
        if self.fail: raise FetchError('offline')
        if u.path=='/sitemap.xml': return url,('<urlset>'+''.join('<url><loc>'+escape(x)+'</loc></url>' for x in self.sitemap)+'</urlset>').encode(),{}
        if u.path.startswith('/feeds/'):
            q=parse_qs(u.query)
            if q.get('alt')!=['rss'] and self.atom is not None: return url,self.atom,{}
            value=self.pages.get(int(q.get('start-index',['1'])[0]),rss([]))
            if isinstance(value,Exception): raise value
            return url,value,{}
        if self.body: return url,self.body,{}
        raise FetchError('no page')


def test_rss_and_atom_content_are_extracted_safely():
    x=b'''<rss xmlns:content="http://purl.org/rss/1.0/modules/content/"><channel><item><title>Voice Chat</title><link>https://www.ahi.id.vn/2026/12/cursor-voice-chat-agent.html?m=1</link><description>Short</description><content:encoded><![CDATA[<h2>Useful heading</h2><p>Real content <a href="https://cursor.com/changelog/voice-chat">source</a></p><script>evil()</script><pre>not prose</pre>]]></content:encoded></item></channel></rss>'''
    rows,n,bad,_,_=parse_feed(x,SITE); assert n==1 and bad==0
    p=rows[0]; assert p.url==URL and p.content_kind=='feed_content' and p.headings==['Useful heading']
    assert 'evil' not in p.text and 'not prose' not in p.text and p.links==['https://cursor.com/changelog/voice-chat']
    a=b'''<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Article</title><link rel="self" href="https://other.example.org/feed"/><link rel="alternate" href="https://ahi.id.vn/2026/12/cursor-voice-chat-agent.html"/><category term="AI"/><content type="html">&lt;p&gt;Full body&lt;/p&gt;</content></entry></feed>'''
    rows,*_=parse_feed(a,SITE); assert rows[0].text=='Full body' and rows[0].labels==['AI']
    assert post_url('https://other.example.org/2026/12/cursor-voice-chat-agent.html',SITE)==''


def test_feed_paginates_refreshes_and_preserves_cache_on_failure(root,config):
    rows=[(SITE+f'/2026/12/post-{i}.html',f'Article {i}','A useful description') for i in range(21)]
    s=config[0].model_copy(update={'published_page_fetch_limit':0})
    report={ 'warnings':[]}; f=Fetch({1:rss(rows[:20]),21:rss(rows[20:])})
    posts=sync(root,s,f,report); assert len(posts)==21 and report['published_feed']['status']=='synced' and report['published_feed']['pages']==2
    assert (root/'state/published-posts.json').exists()
    r={'warnings':[]}; assert len(sync(root,s,Fetch(fail=True),r))==21 and r['published_feed']['status']=='cached'
    assert r['warnings']
    r={'warnings':[]}; assert len(sync(root,s,Fetch({1:rss(rows[:2])}),r))==2 and r['published_feed']['status']=='synced'


def test_partial_feed_keeps_old_rows_and_detects_repeat(root,config):
    rows=[(SITE+f'/2026/12/post-{i}.html',f'Article {i}','Summary') for i in range(22)]
    s=config[0].model_copy(update={'published_page_fetch_limit':0}); sync(root,s,Fetch({1:rss(rows[:20]),21:rss(rows[20:])}),{'warnings':[]})
    r={'warnings':[]}; posts=sync(root,s,Fetch({1:rss(rows[:20]),21:rss(rows[:20])}),r)
    assert len(posts)==22 and r['published_feed']['status']=='partial' and any('repeated' in x for x in r['published_feed']['errors'])


def test_atom_fallback_short_feed_hydration_and_cache(root,config):
    atom=f'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>Cursor Voice Chat</title><link rel="alternate" href="{URL}"/><summary>Short</summary></entry></feed>'.encode()
    body=b'<html><nav>navigation</nav><article><h1>Cursor Voice Chat</h1><div class="post-body"><p>Useful actual content from the article.</p></div></article></html>'
    f=Fetch({1:FetchError('RSS unavailable')},atom=atom,body=body)
    r={'warnings':[]}; posts=sync(root,config[0],f,r)
    assert posts[0].content_kind=='page_content' and 'navigation' not in posts[0].text and r['published_feed']['feed_type']=='atom'


def test_sitemap_fallback_reads_real_body(root,config):
    f=Fetch({1:FetchError('RSS disabled')},body=b'<html><h1>Title from page</h1><div class="post-body"><p>Actual post body from sitemap fallback.</p></div></html>',sitemap=[URL])
    r={'warnings':[]}; posts=sync(root,config[0],f,r)
    assert posts[0].title=='Title from page' and posts[0].content_kind=='page_content' and r['published_feed']['status']=='sitemap_fallback'


def test_bilingual_title_and_distinct_feature_versions(topic):
    t=topic.model_copy(update={'title':'Voice Chat with Agents · Cursor','event':'Voice Chat with Agents · Cursor','feature':'Voice Chat with Agents · Cursor','primary_keyword':'Voice Chat with Agents · Cursor','product':'Cursor Changelog'})
    p=Post(URL,'Cursor: trò chuyện bằng giọng nói với tác nhân AI')
    assert match(t,[p])['decision']=='duplicate'
    other=Post(SITE+'/2026/12/cursor-tab-completion.html','Cursor: Tab Completion nâng cao')
    assert not match(t,[other]) or match(t,[other])['decision']=='related'
    assert not title_match('n8n 2.50.20 release','n8n 2.50.21 release')[1]
    assert not title_match('Cursor Voice Chat comparison','Cursor Voice Chat troubleshooting')[1]


def test_repository_tutorial_source_match_not_product_only(topic):
    u='https://github.com/harry0703/MoneyPrinterTurbo'
    t=topic.model_copy(update={'title':'GitHub - harry0703/MoneyPrinterTurbo: AI Generate HD short videos from a topic','event':'GitHub - harry0703/MoneyPrinterTurbo: AI Generate HD short videos from a topic','feature':'GitHub - harry0703/MoneyPrinterTurbo: AI Generate HD short videos from a topic','primary_keyword':'MoneyPrinterTurbo','product':'harry0703/MoneyPrinterTurbo','search_intent':'Tutorial'})
    p=Post(SITE+'/2026/12/huong-dan-moneyprinterturbo.html','Hướng dẫn cài đặt MoneyPrinterTurbo',links=[u])
    assert match(t,[p],u)['decision']=='duplicate'
    p.links=[]; hit=match(t,[p],u); assert not hit or hit['decision']=='related'


def test_body_overlap_and_slug_guard(topic,long_article):
    from src.published import article_text
    p=Post(SITE+'/2026/12/unrelated-title.html','Completely different heading',text=article_text(long_article))
    assert match(topic,[p],article=long_article)['reason']=='substantial_body_overlap'
    p=Post(SITE+'/2026/12/'+long_article.slug+'.html','Unrelated name')
    assert match(topic,[p],article=long_article)['reason']=='same_permalink_slug'


def test_pipeline_duplicate_before_any_gemini_request(root,evidence,monkeypatch):
    configure(monkeypatch,[evidence]); fake=Fake([])
    f=Fetch({1:rss([(SITE+'/2026/12/example-ai-research.html',evidence.title,'Published already')])})
    r=report_base('dup-before-research','full'); pipeline(root,ARGS,'dup-before-research',r,ai_client=fake,fetcher=f)
    assert r['status']=='NO_QUALIFIED_TOPICS' and r['api_requests']==0 and not fake.calls and r['published_duplicates_skipped']==1
    assert r['topic_decisions'][0]['published_match']['url'].endswith('example-ai-research.html')


def test_duplicate_restored_draft_is_not_reaudited(root,config,evidence,second_evidence,brief,long_article,monkeypatch):
    ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    t=make_topic(evidence,ARGS,config[2]); t.evidence_ids=[e.id for e in ev]
    # Force a candidate whose early English title is unrelated to final Vietnamese title.
    t.title=t.event=t.feature=t.primary_keyword='Distinct source title for candidate'
    monkeypatch.setattr('src.main.select_candidates',lambda *a,**k:[(90,t,ev)])
    checkpoint(root,'100-1',t,ev,'research_brief',brief,report_base('100-1','full'))
    checkpoint(root,'100-1',t,ev,'revision',long_article,report_base('100-1','full'))
    f=Fetch({1:rss([(SITE+'/2026/12/'+long_article.slug+'.html',long_article.title,'Published already')])})
    r=report_base('101-1','full'); fake=Fake([]); pipeline(root,ARGS,'101-1',r,ai_client=fake,fetcher=f)
    assert not fake.calls and r['publication_skips'][0]['stage']=='restored_draft' and not r['ready_output_paths']


def test_strict_index_failure_defers_without_discovery_or_ai(root,monkeypatch):
    p=root/'config/settings.yaml'; d=yaml.safe_load(p.read_text()); d['published_require_complete_index']=True; p.write_text(yaml.safe_dump(d))
    monkeypatch.setattr('src.main.collect',lambda *a,**k:pytest.fail('must not discover'))
    r=report_base('strict','full'); fake=Fake([]); pipeline(root,ARGS,'strict',r,ai_client=fake,fetcher=Fetch(fail=True))
    assert r['status']=='DEFERRED' and not fake.calls


def test_mixed_integrity_defects_target_only_workflow():
    errors=['Depth review found incomplete reasoning or utility: workflow_1','Reader answer has no traceable evidence: 0']
    feedback={'integrity_audit':{'depth_checks':[{'block_id':'workflow_1','verdict':'revise','missing':['observable acceptance criteria']}],'block_checks':[]}}
    targets=workflow_integrity_targets(feedback,errors)
    assert list(targets)==[1] and targets[1]['assessments'][0]['missing']
    assert not workflow_integrity_targets(feedback,errors[1:])
    assert not workflow_integrity_targets(feedback,errors+['Integrity claim not supported: intro:1 (unsupported)'])


def test_candidate_fallback_produces_ready_after_first_rejection(root,config,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    settings=root/'config/settings.yaml'; d=yaml.safe_load(settings.read_text()); d.update(editorial_depth_profile='deep',prompt_format_policy='adaptive',prompt_runtime_tests=False,fresh_discovery=False,max_repairs=0,completion_candidate_attempts=3); settings.write_text(yaml.safe_dump(d))
    ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    t=make_topic(evidence,ARGS,config[2]); t.evidence_ids=[e.id for e in ev]
    t2=t.model_copy(update={'title':'Another candidate','event':'Different documented event','feature':'Different documented event','primary_keyword':'Another candidate'})
    a=deep_article.model_copy(deep=True); a.workflow_steps=[step()]; a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    for item in (t,t2):
        checkpoint(root,'100-1',item,ev,'research_brief',brief,report_base('100-1','full'))
        checkpoint(root,'100-1',item,ev,'revision',a,report_base('100-1','full'))
    monkeypatch.setattr('src.main.select_candidates',lambda *a,**k:[(90,t,ev),(89,t2,ev)])
    def audit(data):
        x=audit_reply(data)
        if data['topic']['title']==t.title:
            next(v for v in x['depth_checks'] if v['block_id']=='workflow_1')['missing']=['Needs a real acceptance criterion']
        return x
    r=report_base('101-1','full'); pipeline(root,ARGS,'101-1',r,ai_client=Fake([review.model_dump_json(),review.model_dump_json()],integrity_reply=audit),fetcher=Fetch())
    assert r['generated_articles']==1 and [x['status'] for x in r['completion_queue']]==['rejected','ready'],r['quality_gate_results']
    out=root/r['ready_output_paths'][0]; assert (out/'article.md').is_file() and (out/'article.html').is_file()
    assert any(p['id']==r['completion_queue'][0]['topic_id'] for p in State(root).data['pending'])


def test_semantic_workflow_repair_keeps_prose_and_rechecks_all_gates(root,config,analyzed_topic,deep_article,brief,evidence,second_evidence,review):
    from src.schemas import EditorialPlan
    from src.ai import Gemini
    from src.main import repair_and_review
    from integrity_fixtures import mock_plan
    s=config[0].model_copy(update={'editorial_depth_profile':'deep','prompt_format_policy':'adaptive','prompt_runtime_tests':False,'max_repairs':1})
    a=deep_article.model_copy(deep=True); a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    fixed=a.workflow_steps[0].model_copy(update={'prompt':a.workflow_steps[0].prompt+' Thêm cột bằng chứng và ghi rõ mục nào chưa được xác minh.'})
    calls=[]
    def audit(data):
        x=audit_reply(data); calls.append(data['article_digest'])
        if len(calls)==1:
            next(v for v in x['depth_checks'] if v['block_id']=='workflow_1')['missing']=['Needs observable acceptance criteria']
            x['answer_checks'][0]['excerpt']='A nonexistent excerpt that is not part of the actual article text.'
        return x
    r=report_base('workflow-local','full'); ai=Gemini(s,config[-1],State(root),'workflow-local',r,client=Fake([review.model_dump_json(),fixed.model_dump_json(),review.model_dump_json()],integrity_reply=audit))
    plan=EditorialPlan.model_validate(mock_plan({'research_brief':brief.model_dump()}))
    result,q,errs,_,_=repair_and_review(root,s,analyzed_topic,a,[evidence,second_evidence],brief,ai,[],config[3],resumed=True,plan=plan)
    assert not errs and q['gate_passed'] and q['integrity_audit']['passed']
    assert result.sections==a.sections and result.introduction==a.introduction and result.workflow_steps==[fixed]
    assert len(set(calls))==2 and any(x['stage'].startswith('deepen_step_integrity_1_') for x in r['stage_progress'])
    assert not any(x['stage']=='repair_1' for x in r['stage_progress'])


def test_post_repair_publication_guard_prevents_ready_export(root,config,evidence,second_evidence,brief,long_article,review,monkeypatch):
    ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    t=make_topic(evidence,ARGS,config[2]); t.evidence_ids=[e.id for e in ev]; t.title=t.event=t.feature=t.primary_keyword='A different candidate title'
    a=long_article.model_copy(update={'title':'An original unrelated editorial draft','seo_title':'An original unrelated editorial draft','slug':'unique-draft'})
    monkeypatch.setattr('src.main.select_candidates',lambda *a,**k:[(90,t,ev)])
    checkpoint(root,'100-1',t,ev,'research_brief',brief,report_base('100-1','full')); checkpoint(root,'100-1',t,ev,'revision',a,report_base('100-1','full'))
    # Mock a repair that accidentally introduces an already-published title/slug.
    monkeypatch.setattr('src.main.repair_and_review',lambda *a,**k:(long_article,{'gate_passed':True,'quality_score':100},[],[],1000))
    f=Fetch({1:rss([(SITE+'/2026/12/'+long_article.slug+'.html',long_article.title,'Published already')])})
    r=report_base('101-1','full'); pipeline(root,ARGS,'101-1',r,ai_client=Fake([]),fetcher=f)
    assert r['publication_skips'][0]['stage']=='before_export' and r['completion_queue'][0]['status']=='duplicate'
    assert not list((root/'output').rglob('article.html')) and r['generated_articles']==0
