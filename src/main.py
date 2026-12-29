import argparse, json, os, sys, re, time
from datetime import datetime
from pathlib import Path
from .config import ROOT,load_config,allowed_models,ConfigError,require_live_credentials
from .storage import State,StateError,atomic_json,atomic_text,stamp,digest,slug
from .network import Fetcher
from .collect import collect,sitemap_links
from .ai import Gemini,AIError,QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,reserve,finish_reservation,estimate_tokens,GUARD,budget_snapshot
from .schemas import TopicBatch,Article,Review,ResearchBrief
from .research import validate_brief, dossier_info, source_policy
from .selection import select_candidates
from .intelligence import score_topic,weighted,QUALITY_MAX,duplicate,rank_evidence,topic_key
from .editorial import validate_article,export,history_entry,find_internal,sitemap_overlap
from .content_audit import audit_article,review_value_errors,EDITORIAL_VERSION
from .source_context import build_evidence_context

STATUSES={'SUCCESS','PARTIAL_SUCCESS','NO_QUALIFIED_TOPICS','RATE_LIMITED','QUOTA_EXHAUSTED','CONFIG_ERROR','FAILED','DRY_RUN','DISCOVERY_ONLY','DEFERRED','QUALITY_REJECTED'}
def report_base(run,mode):
    return dict(run_id=run,mode=mode,started_at=stamp(),status='FAILED',sources_checked=0,sources_successful=0,sources_failed=0,discovered_topics=0,duplicate_topics=0,selected_topics=0,rejected_topics=0,generated_articles=0,quality_gate_results=[],research_reports=[],topic_decisions=[],stage_progress=[],models_used=[],model_attempts=[],model_skips=[],api_requests=0,token_usage=0,cache_hits=0,remaining_request_budget=0,warnings=[],errors=[],output_paths=[])
def prompt(root,*names):
    shared=('editorial_standard','content_contracts')
    return '\n\n'.join((root/'prompts'/f'{name}.md').read_text(encoding='utf-8') for name in (*shared,*names))
def bounded_data(evidence,other,prompt_text,s,schema):
    cap=min(s.max_input_tokens,s.max_input_tokens_per_minute)
    for length in (5000,3500,2500,1500,1000,500):
        data={**other,'evidence':build_evidence_context(evidence,length,other)}
        # Volatile access timestamps must not invalidate cached stages on the next run.
        if 'source_dossier' in data:
            data['source_dossier']={**data['source_dossier'],'observed_signals':[{k:v for k,v in x.items() if k!='observed_at'} for x in data['source_dossier']['observed_signals']]}
        full=GUARD+prompt_text+json.dumps(data,ensure_ascii=False,separators=(',',':'))+json.dumps(schema.model_json_schema(),ensure_ascii=False)
        if estimate_tokens(full)+128<cap: return data
    raise AIError('Research payload too large for configured budget')

def pending_add(state,t,evidence,reason,s):
    key=topic_key(t); rows=state.data['pending']; rows[:]=[p for p in rows if p.get('id')!=key]
    rows.insert(0,{'id':key,'title':t.title,'product':t.product,'topic':t.model_dump(),'urls':[e.url for e in evidence],'refs':[e.public() for e in evidence],'reason':reason,'at':stamp()}); state.prune(s); state.save()
def rejected_hold(state,t,evidence):
    rows=state.data.setdefault('editorial_rejections',{})
    rows[topic_key(t)]={'at':stamp(),'fingerprint':digest([(e.id,digest(e.text)) for e in evidence]),'editorial_version':EDITORIAL_VERSION}
    for key in list(rows)[:max(0,len(rows)-200)]: del rows[key]

def pending_remove(state,t):
    state.data['pending']=[p for p in state.data['pending'] if p.get('id')!=topic_key(t)]

def evaluate(root,s,t,a,ev,brief,ai,history,scoring,stage):
    errs,warns,count=validate_article(a,t,ev,history,s=s)
    audit=audit_article(a,t,s,brief)
    errs=list(dict.fromkeys([*errs,*audit['errors']]))
    warns=list(dict.fromkeys([*warns,*audit['warnings']]))
    p=prompt(root,'quality_review')
    ai.stage=stage
    data=bounded_data(ev,{'stage':stage,'topic':t.model_dump(),'research_brief':brief.model_dump(),'article':a.model_dump(),'deterministic_errors':errs,'content_audit':audit,'source_policy':source_policy(t,ev,s)},p,s,Review)
    code_errors=list(errs)
    review=ai.ask(p,data,Review,max_output=6000)
    q=weighted(review.scores,scoring['quality'],QUALITY_MAX)
    if not review.supported: errs.append('AI reviewer found unsupported claims')
    if not review.original: errs.append('AI reviewer found insufficient originality')
    if review.fake_experience: errs.append('AI reviewer found fabricated experience')
    if review.factual_issues: errs.append('AI reviewer flagged factual issues')
    errs.extend(review_value_errors(review))
    if q<s.min_article_quality_score: errs.append('Quality score below threshold')
    floors={'accuracy':s.min_accuracy_score,'sources':s.min_source_score,'depth':s.min_depth_score,'utility':s.min_utility_score,'originality':s.min_originality_score,'seo':s.min_seo_score,'vietnamese':s.min_vietnamese_score,'formatting':s.min_formatting_score}
    for dimension,minimum in floors.items():
        if getattr(review.scores,dimension)<minimum: errs.append(f'{dimension} score below mandatory floor {minimum}')
    result={**review.model_dump(),'quality_score':q,'stage':stage,'deterministic_errors':code_errors,'gate_errors':list(errs),'word_count':count,'content_audit':audit,'editorial_version':EDITORIAL_VERSION,'score_floors':floors,'gate_passed':not errs}
    return result,errs,warns,count

def repair_and_review(root,s,t,a,ev,brief,ai,history,scoring):
    # Every accepted article is reviewed, restructured, and independently reviewed again.
    first,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,'draft_review')
    rounds=[first]
    p=prompt(root,'article_writer','editorial_revision')
    data=bounded_data(ev,{'topic':t.model_dump(),'research_brief':brief.model_dump(),'article_to_repair':a.model_dump(),'review':first,'source_policy':source_policy(t,ev,s)},p,s,Article)
    ai.stage='revision'
    a=ai.ask(p,data,Article)
    final,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,'final_review')
    rounds.append(final)
    for attempt in range(s.max_repairs):
        if not errs: break
        p=prompt(root,'article_writer','editorial_revision','repair')
        data=bounded_data(ev,{'topic':t.model_dump(),'research_brief':brief.model_dump(),'article_to_repair':a.model_dump(),'review':final,'source_policy':source_policy(t,ev,s)},p,s,Article)
        ai.stage=f'repair_{attempt+1}'
        a=ai.ask(p,data,Article)
        final,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,f'final_review_after_repair_{attempt+1}')
        rounds.append(final)
    result={**final,'source_policy':source_policy(t,ev,s),'review_rounds':rounds,'score_change':round(final['quality_score']-first['quality_score'],1),'required_threshold':s.min_article_quality_score,'research_dossier':dossier_info(ev)}
    return a,result,errs,warns,count

def pipeline(root,args,run,report,ai_client=None,fetcher=None):
    s,sources,cats,scoring,models=load_config(root); state=State(root,write=args.mode!='dry-run')
    if args.category and args.category not in cats: raise ConfigError('Unknown category: '+args.category)
    if args.max_articles is not None and not 1<=args.max_articles<=10: raise ConfigError('Max articles must be 1–10')
    if args.mode=='dry-run':
        allowed_models(models,s); report['status']='DRY_RUN'; report['warnings'].append('Configuration/state checked; no network, AI, or repository writes'); return
    ai=None
    try:
        if args.mode in ('full','smoke-test'):
            # Production workflow reserves and pushes before API calls. Test harness may reserve locally.
            if not any(run in q.get('reservations',{}) for q in state.data['quota'].values()):
                if ai_client is None: raise ConfigError('Run budget must be reserved and persisted before generation')
                reserve(state,s,run)
            ai=Gemini(s,models,state,run,report,client=ai_client)
            if args.mode=='smoke-test':
                from pydantic import BaseModel
                class Smoke(BaseModel): ok:bool
                ai.stage='smoke_test'
                result=ai.ask('Trả về ok=true. Không dùng công cụ.',{},Smoke,max_output=1024)
                report['status']='SUCCESS' if result.ok else 'FAILED'; return
        fetcher=fetcher or Fetcher(s)
        ev=collect(s,sources,fetcher,state,report,args.category,args.product,args.topic,force=args.mode=='discovery-only')
        report['discovered_topics']=len(ev); state.save()
        if not ev:
            report['status']='FAILED' if report['sources_checked'] and not report['sources_successful'] else 'NO_QUALIFIED_TOPICS'; return
        candidates=rank_evidence(ev,s.max_candidate_topics); index={e.id:e for e in candidates}
        scored=select_candidates(ev,state,s,cats,scoring,args,report)
        if args.mode=='discovery-only':
            report['discovery']=[e.public() for e in candidates]; report['selected_topics']=len(scored); report['status']='DISCOVERY_ONLY'; return
        report['selected_topics']=len(scored)
        limit=args.max_articles or s.max_articles_per_run
        # Add only topics actually attempted to the pending queue; preserve older checkpoints.
        if not scored: report['status']='NO_QUALIFIED_TOPICS'; return
        sitemap=sitemap_links(fetcher,s.target_website) if s.internal_links else []
        for score,t,evidence in scored:
            if report['generated_articles']>=limit: break
            if duplicate(t,state.data['history']): report['duplicate_topics']+=1; pending_remove(state,t); continue
            pending_add(state,t,evidence,'qualified',s)
            p=prompt(root,'article_writer')
            try:
                rp=prompt(root,'research_brief')
                policy=source_policy(t,evidence,s)
                rd={'topic':t.model_dump(),'source_dossier':dossier_info(evidence),'source_policy':policy}
                ai.stage='research_brief'
                brief=ai.ask(rp,bounded_data(evidence,rd,rp,s,ResearchBrief),ResearchBrief,max_output=8000)
                brief_errors=validate_brief(brief,t,evidence,s)
                report['research_reports'].append({'topic':t.title,'status':'rejected' if brief_errors else 'verified_structure','errors':brief_errors,**dossier_info(evidence)})
                if brief_errors:
                    # One targeted correction instead of abandoning the candidate for a fixable schema/evidence mistake.
                    ai.stage='research_repair'
                    correction={**rd,'previous_brief':brief.model_dump(),'validation_errors':brief_errors}
                    repair_prompt=rp+'\nSửa chính xác các lỗi kiểm tra; không thêm dữ kiện không có trong nguồn.'
                    brief=ai.ask(repair_prompt,bounded_data(evidence,correction,repair_prompt,s,ResearchBrief),ResearchBrief,max_output=8000)
                    brief_errors=validate_brief(brief,t,evidence,s)
                    report['research_reports'].append({'topic':t.title,'status':'rejected' if brief_errors else 'verified_structure_after_repair','errors':brief_errors,**dossier_info(evidence)})
                if brief_errors:
                    report['rejected_topics']+=1; rejected_hold(state,t,evidence); pending_remove(state,t); state.save(); continue
                data=bounded_data(evidence,{'topic':t.model_dump(),'research_brief':brief.model_dump(),'website':s.target_website,'language':s.language,'source_policy':policy},p,s,Article)
                ai.stage='draft'
                article=ai.ask(p,data,Article)
                article,review,errors,warnings,count=repair_and_review(root,s,t,article,evidence,brief,ai,state.data['history'],scoring)
                overlap=sitemap_overlap(article,sitemap)
                if overlap:
                    warnings.append('An existing Blogger permalink has the same slug; review whether to update the existing post instead of publishing a new one')
                    review['existing_permalink_candidates']=overlap
                internal=find_internal(t,sitemap,fetcher,article,brief) if not errors else []
                status='rejected' if errors else 'ready'
                try: path=export(root,s,t,article,evidence,score,review,errors,warnings,count,internal,status,brief=brief)
                except (ValueError,FileExistsError) as e:
                    errors.append('Render/validation failed: '+type(e).__name__); review['gate_passed']=False; review['gate_errors']=list(errors); status='rejected'; path=export(root,s,t,article,evidence,score,review,errors,warnings,count,[],status,brief=brief)
                report['output_paths'].append(path); report['quality_gate_results'].append({'topic':t.title,'score':review.get('quality_score',0),'status':status,'errors':errors,'reader_value':review.get('reader_value',{}),'editorial_version':EDITORIAL_VERSION})
                if status=='ready':
                    state.data['history'].append(history_entry(t,article,path,evidence,brief)); report['generated_articles']+=1
                    for e in evidence: state.data['processed'][e.url]={'updated':e.updated or e.published,'at':stamp()}
                    pending_remove(state,t)
                else:
                    report['rejected_topics']+=1; rejected_hold(state,t,evidence); pending_remove(state,t)
                state.prune(s); state.save()
            except (QuotaExhausted,RateLimited,RequestBudget,ProviderUnavailable,ConfigError):
                pending_add(state,t,evidence,'resume interrupted editorial stages',s); raise
            except AIError as exc:
                report['warnings'].append(str(exc)); report['research_reports'].append({'topic':t.title,'status':'processing_failed','errors':[str(exc)]}); pending_add(state,t,evidence,'AI generation/review failure',s)
        report['status']='SUCCESS' if report['generated_articles'] and not report['sources_failed'] and not any(x['status']=='rejected' for x in report['quality_gate_results']) else 'PARTIAL_SUCCESS' if report['generated_articles'] else 'FAILED' if any(x['status']=='processing_failed' for x in report['research_reports']) else 'QUALITY_REJECTED' if report['quality_gate_results'] or report['research_reports'] else 'FAILED'
    finally:
        if ai: report['remaining_request_budget']=ai.remaining()
        if args.mode in ('full','smoke-test'): finish_reservation(state,run)
        state.prune(s); state.save()
        report['budget']=budget_snapshot(state,s,run)
        report['pending_topics']=len(state.data['pending'])

def summary(report):
    # No untrusted text in Markdown table / GitHub commands.
    lines=['# AI Trend & Blog Intelligence',f"Status: **{report['status']}**",'', '| Metric | Value |','|---|---:|']
    for k in ('sources_checked','sources_successful','sources_failed','discovered_topics','duplicate_topics','selected_topics','rejected_topics','generated_articles','api_requests','token_usage','cache_hits','remaining_request_budget'): lines.append(f'| {k.replace("_"," ")} | {report[k]} |')
    lines.extend(['','Model(s): '+', '.join(report['models_used']),'','## Editorial quality','| Article | Score | Status |','|---|---:|---|'])
    for i,row in enumerate(report['quality_gate_results'],1): lines.append(f"| {i} | {row['score']} | {row['status']} |")
    lines.extend(['','## Topic selection',f"Eligible: {report.get('qualified_topics',0)}; rejected: {report['rejected_topics']}",'See topic_decisions for each score, source policy and rejection reason.','## Editorial checkpoints'])
    for stage in report.get('stage_progress',[]): lines.append(f"- {stage.get('stage','unknown')}: {stage.get('status','unknown')}")
    budget=report.get('budget')
    if budget:
        lines.extend(['','## Request budget',f"Pacific day: {budget['pacific_day']}",f"Accounted requests: {budget['accounted_requests']}/{budget['configured_daily_limit']}",f"Remaining configured requests: {budget['configured_daily_remaining']}",f"Next Pacific midnight in configured timezone: {budget['next_reset_local']}",f"Pending topics: {report.get('pending_topics',0)}"] )
    lines.extend(['','## Model attempts','| Stage | Model | Outcome | Seconds |','|---|---|---|---:|'])
    for attempt in report.get('model_attempts',[]):
        safe=lambda x: re.sub(r'[^a-zA-Z0-9_.-]','_',str(x))[:100]
        lines.append(f"| {safe(attempt.get('stage',''))} | {safe(attempt.get('model',''))} | {safe(attempt.get('response_error',attempt.get('outcome','')))} | {safe(attempt.get('duration_seconds',''))} |")
    lines.append('Full research evidence, review rounds and output paths are stored in the execution JSON.')
    return '\n'.join(lines)+'\n'

def main(argv=None,root=ROOT):
    parser=argparse.ArgumentParser(); parser.add_argument('--mode',choices=['full','discovery-only','dry-run','smoke-test','reserve','validate','preflight'],default='full'); parser.add_argument('--max-articles',type=int); parser.add_argument('--category',default=''); parser.add_argument('--product',default=''); parser.add_argument('--topic',default=''); args=parser.parse_args(argv)
    run=re.sub(r'[^a-zA-Z0-9_-]','-',os.getenv('GITHUB_RUN_ID','test')+'-'+os.getenv('GITHUB_RUN_ATTEMPT','1'))[:100]
    if args.mode in ('reserve','validate','preflight'):
        try:
            s,_,_,_,models=load_config(root); state=State(root)
            allowed_models(models,s)
            if args.mode in ('reserve','preflight'): require_live_credentials()
            if args.mode=='reserve': reserve(state,s,run)
            print('Budget reserved' if args.mode=='reserve' else 'Configuration valid: '+', '.join(allowed_models(models,s))); return 0
        except QuotaExhausted as exc:
            report=report_base(run,'reserve'); report['status']='QUOTA_EXHAUSTED'; report['finished_at']=stamp(); report['duration_seconds']=0
            report['budget']=budget_snapshot(state,s,run); report['pending_topics']=len(state.data['pending']); report['warnings'].append(str(exc))
            atomic_json(root/'reports'/f'{run}.json',report); print(summary(report))
            if os.getenv('GITHUB_STEP_SUMMARY'):
                with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as f: f.write(summary(report))
            return 3
        except Exception as e:
            detail=str(e) if isinstance(e,(ConfigError,StateError)) else 'Check config YAML, required fields and state ('+type(e).__name__+')'
            print('Configuration/state error: '+detail,file=sys.stderr)
            if os.getenv('GITHUB_STEP_SUMMARY'):
                with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as f: f.write('Configuration/state error: '+detail+'\n')
            return 1
    start=time.monotonic(); report=report_base(run,args.mode)
    try: pipeline(root,args,run,report)
    except QuotaExhausted as exc: report['status']='PARTIAL_SUCCESS' if report['generated_articles'] else 'QUOTA_EXHAUSTED'; report['warnings'].append(str(exc))
    except RateLimited as exc: report['status']='PARTIAL_SUCCESS' if report['generated_articles'] else 'RATE_LIMITED'; report['warnings'].append(str(exc))
    except (RequestBudget,ProviderUnavailable) as exc: report['status']='PARTIAL_SUCCESS' if report['generated_articles'] else 'DEFERRED'; report['warnings'].append(str(exc))
    except (ConfigError,StateError) as exc: report['status']='CONFIG_ERROR'; report['errors'].append(str(exc))
    except Exception as exc: report['status']='FAILED'; report['errors'].append('Pipeline failure: '+type(exc).__name__)
    report['finished_at']=stamp(); report['duration_seconds']=round(time.monotonic()-start,2)
    dest=root/'reports'/f'{run}.json'; atomic_json(dest,report)
    print(summary(report))
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as f: f.write(summary(report))
    return 1 if report['status'] in ('FAILED','CONFIG_ERROR','QUALITY_REJECTED') else 0
if __name__=='__main__': sys.exit(main())
