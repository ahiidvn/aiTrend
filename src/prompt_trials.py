"""Exercise authored text prompts with Gemini using synthetic, non-sensitive data.

No tools, shell, network actions, generated code execution, other providers, or
media-generation calls. The trial tests a text response in a JSON harness, not
an external application or unrestricted chat session. Preserve actual output and
review evidence, and distinguish manual-only tests from text tests.
"""
from typing import Literal
from collections import Counter
from .schemas import Strict
from .storage import digest
from .intelligence import words,topic_key
from .evidence_ids import normalized
from .ai import AIError
from .publication import simulation_misuse


class TrialPlan(Strict):
    mode: Literal['text','external']
    sample_input: str
    criteria: list[str]
    required_capability: str
    manual_checks: list[str]


class TrialOutput(Strict):
    result: str
    capability_missing: bool
    limitations: list[str]


class TrialCheck(Strict):
    index: int
    verdict: Literal['pass','fail']
    excerpt: str
    reason: str


class TrialVerdict(Strict):
    checks: list[TrialCheck]
    failures: list[str]


def test_article_prompts(root,s,t,article,ev,ai,checkpoint):
    records=[]; errors=[]
    def read(name): return (root/'prompts'/f'{name}.md').read_text(encoding='utf-8')
    def ask(stage,payload,schema,name,cap):
        ai.stage=stage
        result=ai.ask(read(name),payload,schema,max_output=cap)
        checkpoint(root,ai.run_id,t,ev,stage,result,ai.report)
        return result
    def discard():
        fn=getattr(ai,'discard_last_cached_response',None)
        if fn: fn()
    previous=None
    for index,step in enumerate(article.workflow_steps,1):
        if step.kind!='ai_prompt':
            # We have not executed a human/terminal step, so never pretend
            # that its output is available to the next model.
            previous=None
            continue
        identity=digest(step.model_dump()); suffix=str(index)+'_'+identity[:12]
        from .technical_qa import can_reclassify
        if simulation_misuse(step) or can_reclassify(step,ev,t.product):
            row={'index':index,'step_hash':identity,'status':'failed','failures':['Synthetic execution evidence cannot authorize real actions' if simulation_misuse(step) else 'A literal command/code is not a text AI prompt']}
            errors.append(f'Prompt trial failed: workflow_{index}')
            records.append(row); previous=None
            ai.report.setdefault('prompt_trial_results',[]).append({'topic_id':topic_key(t),**row})
            checkpoint(root,ai.run_id,t,ev,'prompt_trial_result_'+suffix,row,ai.report,row['failures'])
            continue
        payload={'topic':t.title,'step':step.model_dump(),'previous_trial_output':previous,'test_harness':'text only; no tools; synthetic inputs'}
        plan=ask('prompt_trial_plan_'+suffix,payload,TrialPlan,'prompt_test_plan',2000)
        row={'index':index,'step_hash':identity,'plan':plan.model_dump(),'criteria':plan.criteria,'status':'failed','failures':[]}
        if plan.mode=='external':
            if plan.required_capability.strip() and any(x.strip() for x in plan.manual_checks):
                row.update(status='external_not_tested',failures=[],test_scope='Manual verification required: no external tool or media was executed.')
            else:
                row['failures']=['External prompt lacks a concrete capability and manual acceptance checks']
                discard()
            previous=None
        elif not plan.sample_input.strip() or not plan.criteria or any(not x.strip() for x in plan.criteria) or len(set(plan.criteria))!=len(plan.criteria):
            row['failures']=['Test plan lacks sample input or distinct observable criteria']; discard(); previous=None
        else:
            out=ask('prompt_trial_run_'+suffix,{'prompt_under_test':step.prompt,'synthetic_input':plan.sample_input,'previous_trial_output':previous},TrialOutput,'prompt_test_run',min(s.max_output_tokens,6000))
            row['actual_output']=out.model_dump()
            # The actual output is returned by Gemini. Store model attribution
            # including a cached stage; never claim another tool was tested.
            stage_info=next((x for x in reversed(ai.report.get('stage_progress',[])) if x.get('stage')==ai.stage),{})
            row['model']=stage_info.get('model','not reported')
            row['test_scope']='Gemini text-only JSON harness, synthetic input; not a real external execution or cross-model guarantee.'
            if out.capability_missing or not words(out.result):
                row['failures']=['No usable text artifact returned or a required capability was unavailable']; discard(); previous=None
            else:
                verdict=ask('prompt_trial_judge_'+suffix,{'step':step.model_dump(),'test_plan':plan.model_dump(),'actual_output':out.model_dump()},TrialVerdict,'prompt_test_judge',4000)
                row['judgment']=verdict.model_dump()
                failures=list(verdict.failures)
                if Counter(c.index for c in verdict.checks)!=Counter(range(len(plan.criteria))):
                    failures.append('Reviewer did not cover each test criterion exactly once')
                for c in verdict.checks:
                    if c.verdict!='pass': failures.append(c.reason or f'Criterion {c.index} failed')
                    if not c.reason.strip() or (c.verdict=='pass' and (not words(c.excerpt) or normalized(c.excerpt) not in normalized(out.result))):
                        failures.append(f'Criterion {c.index} has no traceable actual output evidence')
                row['failures']=sorted(set(failures)); row['status']='failed' if failures else 'text_trial_passed'
                if failures:
                    discard(); previous=None
                else: previous=out.result
        if row['status']=='failed': errors.append(f'Prompt trial failed: workflow_{index}')
        records.append(row)
        ai.report.setdefault('prompt_trial_results',[]).append({'topic_id':topic_key(t),**row})
        checkpoint(root,ai.run_id,t,ev,'prompt_trial_result_'+suffix,row,ai.report,row['failures'])
    return records,errors


def validate_trial_records(article,records):
    expected={i:digest(step.model_dump()) for i,step in enumerate(article.workflow_steps,1) if step.kind=='ai_prompt'}
    errors=[f'Prompt trial invalid for step {i}: synthetic execution evidence' for i,step in enumerate(article.workflow_steps,1) if simulation_misuse(step)]
    if not isinstance(records,list) or any(not isinstance(x,dict) for x in records) or Counter(x.get('index') for x in records)!=Counter(expected.keys()):
        return ['Prompt test records do not cover every AI step']
    for row in records:
        i=row['index']
        if row.get('step_hash')!=expected[i] or row.get('failures'):
            errors.append(f'Prompt trial invalid for step {i}'); continue
        try:
            plan=TrialPlan.model_validate(row['plan'])
            if row.get('status')=='external_not_tested':
                if plan.mode!='external' or not plan.required_capability.strip() or not any(x.strip() for x in plan.manual_checks): raise ValueError()
            elif row.get('status')=='text_trial_passed':
                out=TrialOutput.model_validate(row['actual_output']); verdict=TrialVerdict.model_validate(row['judgment'])
                if plan.mode!='text' or not plan.sample_input.strip() or not plan.criteria or len(set(plan.criteria))!=len(plan.criteria) or any(not x.strip() for x in plan.criteria) or out.capability_missing or not words(out.result) or verdict.failures: raise ValueError()
                if Counter(c.index for c in verdict.checks)!=Counter(range(len(plan.criteria))): raise ValueError()
                if any(c.verdict!='pass' or not c.reason.strip() or not words(c.excerpt) or normalized(c.excerpt) not in normalized(out.result) for c in verdict.checks): raise ValueError()
            else: raise ValueError()
        except (ValueError,KeyError,TypeError): errors.append(f'Prompt trial not passed for step {i}')
    return errors
