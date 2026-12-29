"""Regression tests for the v2.8 80-request, zero-ready incident.

The provider is mocked; this suite does not certify the truth of a live article.
"""
import json
from pathlib import Path
import re
import yaml
from src.workflow_format import canonical_prompt, split_prompt, StructuredStep, PromptFields
from src.depth import prompt_metrics, profile, measure
from src.schemas import WorkflowStep, DepthPatch, SectionReplacement
from src.completion import recover_revision, expand_if_needed
from src.main import checkpoint, report_base, pipeline, prompt, bounded_data
from src.intelligence import words, topic_key
from src.config import ROOT
from src.selection import make_topic
from test_ai import Fake, Reply, setup
from test_recovery_v21 import ARGS, configure
from test_depth_v27 import deep, deep_article, analyzed_topic, audit_reply
from test_recovery_v28 import action


def long_prompt():
    return re.findall(r'```text\n(.*?)\n```',(ROOT/'docs/EXAMPLE-VIDEO-WORKFLOW-v2.7.md').read_text(),re.S)[0]


def test_inline_serialization_does_not_lose_prompt_words(deep,topic):
    original=long_prompt(); inline=' '.join(original.split()); c=profile(topic,deep)
    assert prompt_metrics(original,c)['deficit']==0
    assert prompt_metrics(inline,c)==prompt_metrics(original,c)
    canonical=canonical_prompt(inline)
    assert words(canonical)==words(inline)
    assert all(f'[{x.upper()}]\n' in canonical for x in c['prompt_fields'])
    assert canonical_prompt(canonical)==canonical


def test_implicit_input_marker_preserved_and_duplicates_rejected(deep,topic):
    text=long_prompt(); c=profile(topic,deep)
    fields,_=split_prompt(text)
    # Gemini sometimes omits the explicit [INPUT] heading, retaining the
    # variable as its first input marker. Only the exact ordered case is repaired.
    variable=re.search(r'\[INPUT:[^\]]+\]',fields['input'][0]).group()
    value=fields['input'][0].replace(variable,'').strip()
    modified=text.replace('[INPUT]\n'+fields['input'][0],variable+' '+value)
    assert '[INPUT]' not in modified and prompt_metrics(modified,c)['deficit']==0
    assert prompt_metrics(text+' [CONTEXT] extra',c)['deficit']>0
    assert prompt_metrics('Unrecognized preamble '+text,c)['deficit']>0
    assert prompt_metrics(text.replace('[QUALITY CHECK]','[CHECK]'),c)['deficit']>0


def test_structured_reply_canonicalizes_without_word_padding(deep,topic):
    original=long_prompt(); fields,complete=split_prompt(original); assert complete
    step=action(1).model_dump(); step.pop('prompt'); step['kind']='ai_prompt'
    structured=StructuredStep(**step,instruction='',prompt_fields=PromptFields(**{k:fields[v][0] for k,v in [('context','context'),('input_spec','input'),('task','task'),('constraints','constraints'),('output_spec','output'),('quality_check','quality check')]}))
    rendered=structured.to_step()
    assert words(rendered.prompt)==words(original)
    assert prompt_metrics(rendered.prompt,profile(topic,deep))['deficit']==0
    bad=structured.model_copy(deep=True); bad.prompt_fields.input_spec='Dữ liệu'
    assert prompt_metrics(bad.to_step().prompt,profile(topic,deep))['deficit']>0


def test_rejected_patch_cache_is_not_replayed(root,config):
    ai,fake,state,report=setup(root,config,['{"ok":false}','{"ok":true}'])
    assert not ai.ask('repair',{'stage':'same'},Reply).ok
    ai.discard_last_cached_response()
    assert ai.ask('repair',{'stage':'same'},Reply).ok
    assert len(fake.calls)==2 and report['cache_hits']==0


def test_recover_prior_inline_patch_exact_dossier(root,deep,analyzed_topic,deep_article,brief,evidence,second_evidence):
    ev=[evidence,second_evidence]; article=deep_article.model_copy(deep=True)
    old=action(1); old.kind='ai_prompt'; old.prompt='Câu hỏi ngắn chưa hoàn chỉnh.'
    article.workflow_steps=[old]
    replacement=old.model_copy(update={'prompt':' '.join(long_prompt().split())})
    r=report_base('290-1','full')
    checkpoint(root,'290-1',analyzed_topic,ev,'research_brief',brief,r)
    checkpoint(root,'290-1',analyzed_topic,ev,'best_revision',article,r)
    checkpoint(root,'290-1',analyzed_topic,ev,'deepen_step_resumed_1_1',replacement,r)
    # A different title cannot silently substitute an unrelated step.
    checkpoint(root,'290-1',analyzed_topic,ev,'deepen_step_resumed_1_2',replacement.model_copy(update={'title':'Wrong task'}),r)
    report={}; got=recover_revision(root,analyzed_topic,ev,deep,'291-1',report)
    assert got and got[1].sections==article.sections
    assert got[1].workflow_steps[0].prompt==canonical_prompt(replacement.prompt)
    assert measure(got[1],analyzed_topic,deep)['deficit']<measure(article,analyzed_topic,deep)['deficit']
    assert len(report['reused_workflow_patches'])==1 and not report['reused_workflow_patches'][0]['publishable']
    assert recover_revision(root,analyzed_topic,[evidence],deep,'291-1',{}) is None


def test_independent_section_patch_retains_valid_sibling(root,deep,analyzed_topic,deep_article,brief,evidence,second_evidence):
    short=deep_article.model_copy(deep=True); short.sections[0].markdown='Phần thiếu.'; short.sections[1].markdown='Phần khác chưa đủ.'
    class AI:
        run_id='v29-sibling'; report=report_base(run_id,'full'); stage=''
        def ask(self,p,data,schema,**kw):
            assert {1,2}<=set(data['target_section_indices'])
            # One valid and one duplicated/invalid replacement.
            return DepthPatch(replacements=[SectionReplacement(index=1,section=deep_article.sections[0]),SectionReplacement(index=2,section=deep_article.sections[0])],additional_sections=[],workflow_steps=[])
    ai=AI(); candidate,_=expand_if_needed(root,deep,analyzed_topic,short,[evidence,second_evidence],brief,ai,[],'draft',prompt,bounded_data,checkpoint)
    assert candidate.sections[0]==deep_article.sections[0] and candidate.sections[1]==short.sections[1]
    assert ai.report['depth_completion_attempts'][0]['accepted_section_indices']==[1]


def test_one_active_candidate_not_six_and_no_wasted_review(root,config,deep_article,brief,evidence,second_evidence,monkeypatch):
    path=root/'config/settings.yaml'; settings=yaml.safe_load(path.read_text()); settings.pop('editorial_depth_profile'); path.write_text(yaml.safe_dump(settings))
    ev=[evidence,second_evidence]; configure(monkeypatch,ev)
    t=make_topic(evidence,ARGS,config[2]); t.evidence_ids=[e.id for e in ev]
    alternatives=[(80,t.model_copy(update={'event':f'Other candidate {i}','title':f'Other candidate {i}'}),ev) for i in range(1,7)]
    monkeypatch.setattr('src.main.select_candidates',lambda *a,**k:[(90,t,ev),*alternatives])
    short=deep_article.model_copy(deep=True); short.sections=short.sections[:4]
    for sec in short.sections: sec.markdown=' '.join(sec.markdown.split()[:70])
    noop=DepthPatch(replacements=[],additional_sections=[],workflow_steps=[])
    fake=Fake([brief.model_dump_json(),short.model_dump_json(),noop.model_dump_json(),noop.model_dump_json()])
    r=report_base('v29-queue','full'); pipeline(root,ARGS,'v29-queue',r,ai_client=fake,fetcher=object())
    assert r['selected_topics']==7 and len(r['completion_queue'])==1 and r['generated_articles']==0
    assert r['quality_gate_results'][0]['score'] is None and r['preflight_deferrals']
    assert r['api_requests']==5 and not any(x['stage'].startswith(('final_review','draft_review')) for x in r['stage_progress'])
    assert r['status']=='DEFERRED' and not list((root/'output').rglob('article.html'))
