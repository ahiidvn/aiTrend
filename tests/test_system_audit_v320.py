"""Production-path regression, without live provider credentials or web calls."""
from dataclasses import replace
from types import SimpleNamespace
import json
import pytest
from src.config import Settings
from src.depth import measure, profile, _has_command
from src.drafting import Blueprint, SectionPlan, DraftBatch, DraftSection
from src.completion import _record_progress, workflow_targets
from src.editorial import validate_article, export, _allowed_markdown_content, _code_urls_allowed
from src.content_audit import audit_article
from src.collect import is_official, publisher_for
from src.selection import related, make_topic
from src.main import pipeline, report_base, checkpoint, main
from src.storage import digest, State
from src.schemas import Claim
from src.network import canonical_url, FetchError
from test_ai import Fake, ApiFailure
from test_fresh_discovery_v310 import enable_fresh, observed
from test_recovery_v21 import ARGS
from test_depth_v27 import deep_article, audit_reply
from test_adaptive_v30 import step, plan as trial_plan, output as trial_output, verdict as trial_verdict
from test_evidence_recovery_v24 import repo_fixture

@pytest.fixture
def production(root):
    return enable_fresh(root,editorial_depth_profile='deep',prompt_format_policy='adaptive',prompt_runtime_tests=True,draft_generation_policy='section_first')[0]


def test_default_section_first(config):
    d=config[0].model_dump(); d.pop('draft_generation_policy')
    assert Settings.model_validate(d).draft_generation_policy=='section_first'


def test_plain_and_code_urls_distinguished(evidence):
    ev=[evidence]
    assert _allowed_markdown_content('Mở `http://localhost:3000` trong trình duyệt.',ev,adaptive=True)
    assert _allowed_markdown_content('```bash\ncurl http://127.0.0.1:8080/health\n```',ev,adaptive=True)
    assert not _allowed_markdown_content('http://localhost:3000',ev,adaptive=True)
    assert not _allowed_markdown_content('[Mở](http://localhost:3000)',ev,adaptive=True)
    assert not _allowed_markdown_content('`http://localhost@unknown.example/`',ev,adaptive=True)
    assert not _allowed_markdown_content('`http://192.168.0.1:3000`',ev,adaptive=True)
    assert not _allowed_markdown_content('`https://unknown.example/`',ev,adaptive=True)
    assert not _allowed_markdown_content('<script>alert(1)</script>',ev,adaptive=True)
    with pytest.raises(FetchError): canonical_url('http://localhost:3000')


def test_agent_install_step_not_duplicated(production,topic,deep_article):
    topic.product='owner/project'; a=deep_article.model_copy(deep=True)
    a.title=a.seo_title='Hướng dẫn cài đặt công cụ'
    a.workflow_steps=[step().model_copy(update={'kind':'command','prompt':'Run the installation wizard'})]
    m=measure(a,topic,production)
    assert 'Repository installation title lacks a concrete executable command' in m['errors']
    assert workflow_targets(a,m)==[1]
    a.workflow_steps[0].prompt='/plugin install example@catalog'
    assert _has_command(a)
    assert 'Repository installation title lacks a concrete executable command' not in measure(a,topic,production)['errors']
    a.workflow_steps=[]; a.sections[0].markdown+='\n\nChạy lệnh `npx example init` theo tài liệu.'
    assert _has_command(a)


def test_audit_uses_same_narrative_counter(production,topic,deep_article,brief):
    a=deep_article.model_copy(deep=True); a.sections[0].markdown+='\n\n### Heading excluded\n\n- One two three four five six\n\n```text\nother payload\n```'
    m=measure(a,topic,production); audit=audit_article(a,topic,production,brief)
    assert m['narrative_words']==audit['narrative_words']
    assert [x['words'] for x in m['sections']]==audit['section_narrative_words']


def test_invalid_claim_preview_does_not_abort_or_leave_stale_file(root,production,topic,deep_article,brief,evidence,second_evidence):
    ev=[evidence,second_evidence]; report=report_base('preview-audit','full'); ai=SimpleNamespace(run_id='preview-audit',stage='draft',report=report)
    _record_progress(root,production,topic,deep_article,ev,brief,ai,[],checkpoint)
    progress=next(iter(report['editorial_progress'].values())); preview=root/progress['preview_path']; assert preview.exists()
    a=deep_article.model_copy(deep=True); a.introduction_claims.append(Claim(claim='unknown',source_id='nonexistent',excerpt='not valid source evidence'))
    _record_progress(root,production,topic,a,ev,brief,ai,[],checkpoint)
    assert not preview.exists() and 'Unknown claim evidence ID' in next(iter(report['editorial_progress'].values()))['remaining_errors']


def test_different_repository_not_independent_corroboration(evidence,second_evidence):
    anchor=replace(evidence,title='Example AI agent workflow automation')
    repo=repo_fixture(second_evidence)
    other=replace(repo,title='Example AI agent workflow automation guide',text=repo.text+' Example AI agent workflow automation '*30)
    assert not related(anchor,other)
    assert related(replace(anchor,text=anchor.text+' example/research-workspace'),other)


def test_github_blog_alias_is_not_arbitrary_subdomain(config):
    source=next(x for x in config[1] if x.id=='githubblog')
    assert is_official(source,'https://blog.github.com/changelog/example/')
    assert publisher_for(source,'https://blog.github.com/changelog/example/',{})=='github'
    assert not is_official(source,'https://unrelated.github.com/other')
    assert not is_official(source,'https://blog.github.com.example.org/other')


def test_export_rechecks_review_digest_and_numeric_score(root,production,topic,deep_article,brief,evidence,second_evidence,review):
    ev=[evidence,second_evidence]; data={**review.model_dump(),'quality_score':100,'gate_passed':True}
    with pytest.raises(ValueError,match='exact final article'):
        export(root,production,topic,deep_article,ev,90,data,[],[],1500,[],brief=brief)
    data['quality_article_digest']=digest(deep_article.model_dump()); data['scores']['accuracy']=0
    with pytest.raises(ValueError,match='mandatory score'):
        export(root,production,topic,deep_article,ev,90,data,[],[],1500,[],brief=brief)
    assert not list((root/'output').iterdir())


def test_version_guard_before_live_api(root,monkeypatch,capsys):
    monkeypatch.setenv('AI_TREND_EXPECTED_VERSION','0.0.0')
    assert main(['--mode','validate'],root=root)==1
    assert 'Application version mismatch' in capsys.readouterr().err


def test_section_first_pipeline_repairs_missing_slot_and_exports(root,production,deep_article,brief,evidence,second_evidence,review,monkeypatch):
    ev=[observed(evidence),observed(second_evidence)]
    monkeypatch.setattr('src.main.collect',lambda *a,**k:ev)
    monkeypatch.setattr('src.main.sitemap_links',lambda *a:[])
    a=deep_article.model_copy(deep=True); a.workflow_steps=[step()]
    a.conclusion='Người đọc nên thử trên một tài liệu nhỏ trước khi áp dụng quy trình cho cả nhóm, rồi điều chỉnh theo mục tiêu đã thống nhất.'
    from src.local_completion import LocalPatch
    from src.schemas import SectionReplacement
    bad=review.model_copy(deep=True); bad.scores.depth=10; bad.reader_value.specific_analysis=False; bad.blocking_issues=['Section 2 needs a clearer conditional example']
    revised=a.sections[1].model_copy(deep=True)
    revised.markdown+='\n\nMột tình huống giả định khác là nhóm phụ trách tài liệu chỉ có một giờ để bàn giao kết quả. Khi đó, chọn những câu hỏi ảnh hưởng trực tiếp đến quyết định hiện tại, đánh dấu các câu hỏi ít quan trọng cần xử lý sau và thống nhất tiêu chí hoàn tất trước khi chia sẻ.'
    correction=LocalPatch(metadata=[],lists=[],prose=[],sections=[SectionReplacement(index=2,section=revised)],steps=[],additional_sections=[],additional_steps=[])
    b=Blueprint(**a.model_dump(exclude={'sections'}),section_plans=[SectionPlan(heading=x.heading,reader_question=f'What problem is addressed by section {i}?',contribution=x.heading) for i,x in enumerate(a.sections,1)])
    class Provider(Fake):
        def __init__(self):
            super().__init__([brief.model_dump_json(),bad.model_dump_json(),correction.model_dump_json(),review.model_dump_json(),trial_plan().model_dump_json(),trial_output().model_dump_json(),trial_verdict().model_dump_json()],integrity_reply=audit_reply)
            self.section_requests=[]; self.failed_once=False
        def generate_content(self,**kw):
            props=kw['config'].get('response_json_schema',{}).get('properties',{})
            payload=json.loads(kw['contents'].rsplit('\nDATA_JSON:\n',1)[1]); item=None
            if 'section_plans' in props:
                item=b.model_dump_json()
            elif set(props)=={'sections'} and 'targets' in payload:
                ids=[x['index'] for x in payload['targets']]; attempt=payload['attempt']; self.section_requests.append((ids,attempt))
                # Partial batch and then a fresh single-slot request. All
                # actual texts are synthetic fixtures, not live AI output.
                if ids==[5,6] and attempt==1 and not self.failed_once:
                    self.failed_once=True; self.calls.append(kw); raise ApiFailure(503)
                chosen=[i for i in ids if not (i==2 and attempt==1)]
                sections=[DraftSection(index=i,markdown=a.sections[i-1].markdown,claims=a.sections[i-1].claims) for i in chosen]
                if ids==[3,4] and attempt==1:
                    sections[0].claims=[Claim(claim='Unknown synthetic claim',source_id='wrong',excerpt='Not in the actual evidence')]
                item=DraftBatch(sections=sections).model_dump_json()
            if item is None: return super().generate_content(**kw)
            self.calls.append(kw)
            return SimpleNamespace(text=item,usage_metadata=SimpleNamespace(total_token_count=10,prompt_token_count=5))
    fake=Provider(); r=report_base('system-audit','full')
    pipeline(root,ARGS,'system-audit',r,ai_client=fake,fetcher=object())
    assert r['generated_articles']==1, (r['quality_gate_results'],r['research_reports'],r.get('draft_section_attempts'))
    assert r['draft_generation_policy']=='section_first' and r['drafting_contracts'][0]['written_sections']==len(a.sections)
    assert ([1,2],1) in fake.section_requests and ([2],2) in fake.section_requests and ([3],2) in fake.section_requests
    assert any(x['outcome']=='HTTP_503' for x in r['model_attempts'])
    assert not r['resumed_checkpoints'] and not State(root).data['pending']
    assert r['integrity_reviews'][0]['passed'] and r['prompt_trial_results'][0]['status']=='text_trial_passed'
    assert r['semantic_patch_attempts'][0]['accepted'] and r['semantic_patch_attempts'][0]['changed_blocks']==['section_2']
    dest=root/r['ready_output_paths'][0]; assert all((dest/f).is_file() for f in ('article.md','article.html','metadata.json','quality-report.json'))
    q=json.loads((dest/'quality-report.json').read_text())
    assert q['review']['quality_article_digest']==q['review']['integrity_audit']['article_digest']
    assert q['quality_score']>=production.min_article_quality_score
    assert 'Một tình huống giả định khác' in (dest/'article.md').read_text()


def test_attempt_diversification_keeps_top_and_only_current_alternative(config,evidence,second_evidence):
    from src.selection import diversify_attempts
    from src.intelligence import topic_key
    r1=repo_fixture(evidence)
    r2=replace(repo_fixture(second_evidence),url='https://github.com/another/tool',publisher='github:another',title='Another automation tool')
    r3=replace(r2,id='r3',url='https://github.com/third/tool',publisher='github:third',title='Third automation tool')
    off=replace(evidence,id='official-recent',title='Official recent feature')
    stale=replace(evidence,id='stale',title='Unconfirmed feature')
    ev=[r1,r2,r3,stale,off]
    ranked=[(100-i,make_topic(e,ARGS,config[2]),[e]) for i,e in enumerate(ev)]
    decisions=[{'topic_id':topic_key(t),'source_policy':'project_primary_only' if i<3 else 'official_primary_only','current_signal_band':'current_attention' if i<3 else 'unconfirmed' if i==3 else 'recent_activity'} for i,(_,t,_) in enumerate(ranked)]
    ordered=diversify_attempts(ranked,decisions)
    assert ordered[0]==ranked[0] and ordered[1]==ranked[4] and ordered[2]==ranked[1]


def test_primary_only_disclosure_is_deterministic(root,production,deep_article,brief,evidence,config):
    from src.local_completion import complete_local
    from src.main import prompt,bounded_data
    from src.research import source_policy
    repo=replace(repo_fixture(evidence),category='coding',evergreen=False)
    t=make_topic(repo,ARGS,config[2]); ev=[repo]; assert source_policy(t,ev,production)=='project_primary_only'
    a=deep_article.model_copy(deep=True); a.category=t.category
    for sec in a.sections: sec.claims=[c for c in sec.claims if c.source_id==repo.id]
    a.limitations=['Cần kiểm tra sản phẩm trước khi dùng.']
    class NoProvider:
        run_id='disclosure'; stage='draft'; report=report_base('disclosure','full')
        def ask(self,*args,**kwargs): pytest.fail('Known disclosure does not need a model request')
    s=production.model_copy(update={'max_repairs':0})
    assert 'Disclose lack of independent verification in limitations' in validate_article(a,t,ev,[],s=s)[0]
    out=complete_local(root,s,t,a,ev,brief,NoProvider(),[],prompt,bounded_data,checkpoint)
    assert 'Disclose lack of independent verification in limitations' not in validate_article(out,t,ev,[],s=s)[0]
    assert out.sections==a.sections and out.introduction_claims==a.introduction_claims


def test_depth_deficit_zero_for_permitted_short_section(production,topic,deep_article):
    # An optional support section may be shorter; once all mandatory gates
    # pass, its advisory weakness must not count as a blocking deficit.
    a=deep_article.model_copy(deep=True)
    a.sections.append(a.sections[0].model_copy(update={'heading':'Short supplemental note','markdown':' '.join(a.sections[0].markdown.split()[:85]),'claims':[]}))
    m=measure(a,topic,production)
    assert not m['errors'] and m['deficit']==0
