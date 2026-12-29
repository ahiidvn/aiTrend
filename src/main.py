import argparse, json, os, sys, re, time
from datetime import datetime
from pathlib import Path
from .config import ROOT,load_config,allowed_models,ConfigError,require_live_credentials
from .storage import State,StateError,atomic_json,atomic_text,stamp,digest,slug
from .network import Fetcher
from .collect import collect,sitemap_links
from .ai import Gemini,AIError,QuotaExhausted,RateLimited,RequestBudget,reserve,finish_reservation,estimate_tokens,GUARD
from .schemas import TopicBatch,Article,Review,ResearchBrief
from .research import diverse_evidence, independent_sources, validate_brief, dossier_info
from .intelligence import score_topic,weighted,QUALITY_MAX,duplicate,rank_evidence,topic_key
from .editorial import validate_article,export,history_entry,find_internal

STATUSES={'SUCCESS','PARTIAL_SUCCESS','NO_QUALIFIED_TOPICS','RATE_LIMITED','QUOTA_EXHAUSTED','CONFIG_ERROR','FAILED','DRY_RUN','DISCOVERY_ONLY'}
def report_base(run,mode):
    return dict(run_id=run,mode=mode,started_at=stamp(),status='FAILED',sources_checked=0,sources_successful=0,sources_failed=0,discovered_topics=0,duplicate_topics=0,selected_topics=0,rejected_topics=0,generated_articles=0,quality_gate_results=[],research_reports=[],models_used=[],model_attempts=[],model_skips=[],api_requests=0,token_usage=0,cache_hits=0,remaining_request_budget=0,warnings=[],errors=[],output_paths=[])
def prompt(root,name): return (root/'prompts'/f'{name}.md').read_text(encoding='utf-8')
def bounded_data(evidence,other,prompt_text,s,schema):
    cap=min(s.max_input_tokens,s.max_input_tokens_per_minute)
    for length in (14000,10000,7000,5000,3500,2000,1000,500):
        data={**other,'evidence':[e.ai(length) for e in evidence]}
        full=GUARD+prompt_text+json.dumps(data,ensure_ascii=False,separators=(',',':'))+json.dumps(schema.model_json_schema(),ensure_ascii=False)
        if estimate_tokens(full)+128<cap: return data
    raise AIError('Research payload too large for configured budget')

def pending_add(state,t,evidence,reason,s):
    key=topic_key(t); rows=state.data['pending']; rows[:]=[p for p in rows if p.get('id')!=key]
    rows.insert(0,{'id':key,'title':t.title,'product':t.product,'urls':[e.url for e in evidence],'refs':[e.public() for e in evidence],'reason':reason,'at':stamp()}); state.prune(s); state.save()
def pending_remove(state,t):
    state.data['pending']=[p for p in state.data['pending'] if p.get('id')!=topic_key(t)]

def evaluate(root,s,t,a,ev,brief,ai,history,scoring,stage):
    errs,warns,count=validate_article(a,t,ev,history,s=s)
    p=prompt(root,'quality_review')
    data=bounded_data(ev,{'stage':stage,'topic':t.model_dump(),'research_brief':brief.model_dump(),'article':a.model_dump(),'deterministic_errors':errs},p,s,Review)
    review=ai.ask(p,data,Review,max_output=4500)
    q=weighted(review.scores,scoring['quality'],QUALITY_MAX)
    if not review.supported: errs.append('AI reviewer found unsupported claims')
    if not review.original: errs.append('AI reviewer found insufficient originality')
    if review.fake_experience: errs.append('AI reviewer found fabricated experience')
    if review.factual_issues: errs.append('AI reviewer flagged factual issues')
    if q<s.min_article_quality_score: errs.append('Quality score below threshold')
    for dimension,minimum in [('accuracy',s.min_accuracy_score),('sources',s.min_source_score),('depth',s.min_depth_score),('utility',s.min_utility_score)]:
        if getattr(review.scores,dimension)<minimum: errs.append(f'{dimension} score below mandatory floor {minimum}')
    result={**review.model_dump(),'quality_score':q,'stage':stage,'deterministic_errors':list(errs),'word_count':count}
    return result,errs,warns,count

def repair_and_review(root,s,t,a,ev,brief,ai,history,scoring):
    # Every accepted article is reviewed, restructured, and independently reviewed again.
    first,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,'draft_review')
    rounds=[first]
    if ai.remaining()<2: raise RequestBudget('Need editorial revision and final review; article not accepted')
    p=prompt(root,'article_writer')+'\n'+prompt(root,'editorial_revision')
    data=bounded_data(ev,{'topic':t.model_dump(),'research_brief':brief.model_dump(),'article_to_repair':a.model_dump(),'review':first},p,s,Article)
    a=ai.ask(p,data,Article)
    final,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,'final_review')
    rounds.append(final)
    for attempt in range(s.max_repairs):
        if not errs or ai.remaining()<2: break
        p=prompt(root,'article_writer')+'\n'+prompt(root,'repair')+'\n'+prompt(root,'editorial_revision')
        data=bounded_data(ev,{'topic':t.model_dump(),'research_brief':brief.model_dump(),'article_to_repair':a.model_dump(),'review':final},p,s,Article)
        a=ai.ask(p,data,Article)
        final,errs,warns,count=evaluate(root,s,t,a,ev,brief,ai,history,scoring,f'final_review_after_repair_{attempt+1}')
        rounds.append(final)
    result={**final,'review_rounds':rounds,'score_change':round(final['quality_score']-first['quality_score'],1),'required_threshold':s.min_article_quality_score,'research_dossier':dossier_info(ev)}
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
                result=ai.ask('Trả về ok=true. Không dùng công cụ.',{},Smoke,max_output=128)
                report['status']='SUCCESS' if result.ok else 'FAILED'; return
        fetcher=fetcher or Fetcher(s)
        ev=collect(s,sources,fetcher,state,report,args.category,args.product,args.topic,force=args.mode=='discovery-only')
        report['discovered_topics']=len(ev); state.save()
        if not ev:
            report['status']='FAILED' if report['sources_checked'] and not report['sources_successful'] else 'NO_QUALIFIED_TOPICS'; return
        candidates=rank_evidence(ev,s.max_candidate_topics); index={e.id:e for e in candidates}
        if args.mode=='discovery-only':
            report['discovery']=[e.public() for e in candidates]; report['status']='DISCOVERY_ONLY'; return
        p=prompt(root,'topic_analysis')
        compact=[e.ai(700) for e in candidates]
        history=[{'product':h.get('product_id'),'title':h.get('title'),'event':h.get('event_id'),'intent':h.get('intent_id')} for h in state.data['history'][-30:]]
        data={'category_filter':args.category,'target_product':args.product,'target_topic':args.topic,'categories':cats,'history':history,'evidence':compact}
        while len(compact)>1 and estimate_tokens(GUARD+p+json.dumps(data,ensure_ascii=False)+json.dumps(TopicBatch.model_json_schema(),ensure_ascii=False))>min(s.max_input_tokens,s.max_input_tokens_per_minute)-256: compact.pop()
        used_ids={e['id'] for e in compact}
        batch=ai.ask(p,data,TopicBatch,max_output=min(s.max_output_tokens,7500)); scored=[]; seen=set()
        for t in batch.topics[:s.max_candidate_topics]:
            if t.category not in cats or (args.category and t.category!=args.category) or not t.product.strip() or not t.event.strip() or t.release_status=='rumor' or not t.evidence_ids or any(i not in used_ids for i in t.evidence_ids): report['rejected_topics']+=1; continue
            evidence=diverse_evidence(t,[index[i] for i in dict.fromkeys(t.evidence_ids)][:s.max_evidence_per_topic],ev,s)
            publishers=independent_sources(evidence)
            if publishers<s.min_independent_sources or (not any(e.official for e in evidence) and publishers<max(3,s.min_independent_sources)):
                report['rejected_topics']+=1; report['research_reports'].append({'topic':t.title,'status':'insufficient_source_diversity',**dossier_info(evidence)}); continue
            key=topic_key(t)
            if key in seen or duplicate(t,state.data['history']): report['duplicate_topics']+=1; continue
            seen.add(key); score=score_topic(t,evidence,scoring['topic'],s.discovery_lookback_days)
            if score<s.min_topic_score: report['rejected_topics']+=1; continue
            scored.append((score,t,evidence))
        scored.sort(key=lambda x:x[0],reverse=True); report['selected_topics']=len(scored)
        limit=args.max_articles or s.max_articles_per_run
        for score,t,evidence in scored:
            pending_add(state,t,evidence,'qualified',s)
        if not scored: report['status']='NO_QUALIFIED_TOPICS'; return
        sitemap=sitemap_links(fetcher,s.target_website) if s.internal_links else []
        for score,t,evidence in scored:
            if report['generated_articles']>=limit: break
            if duplicate(t,state.data['history']): report['duplicate_topics']+=1; pending_remove(state,t); continue
            if ai.remaining()<5: raise RequestBudget('Insufficient budget for research, draft, critique, revision and final review')
            p=prompt(root,'article_writer')
            try:
                rp=prompt(root,'research_brief')
                brief=ai.ask(rp,bounded_data(evidence,{'topic':t.model_dump(),'source_dossier':dossier_info(evidence)},rp,s,ResearchBrief),ResearchBrief,max_output=6000)
                brief_errors=validate_brief(brief,t,evidence,s)
                report['research_reports'].append({'topic':t.title,'status':'rejected' if brief_errors else 'verified_structure','errors':brief_errors,**dossier_info(evidence)})
                if brief_errors:
                    report['rejected_topics']+=1; pending_add(state,t,evidence,'research quality insufficient',s); continue
                data=bounded_data(evidence,{'topic':t.model_dump(),'research_brief':brief.model_dump(),'website':s.target_website,'language':s.language},p,s,Article)
                article=ai.ask(p,data,Article)
                article,review,errors,warnings,count=repair_and_review(root,s,t,article,evidence,brief,ai,state.data['history'],scoring)
                internal=find_internal(t,sitemap,fetcher) if not errors else []
                status='rejected' if errors else 'ready'
                try: path=export(root,s,t,article,evidence,score,review,errors,warnings,count,internal,status,brief=brief)
                except (ValueError,FileExistsError) as e:
                    errors.append('Render/validation failed: '+type(e).__name__); status='rejected'; path=export(root,s,t,article,evidence,score,review,errors,warnings,count,[],status,brief=brief)
                report['output_paths'].append(path); report['quality_gate_results'].append({'topic':t.title,'score':review.get('quality_score',0),'status':status,'errors':errors})
                if status=='ready':
                    state.data['history'].append(history_entry(t,article,path,evidence)); report['generated_articles']+=1
                    for e in evidence: state.data['processed'][e.url]={'updated':e.updated or e.published,'at':stamp()}
                    pending_remove(state,t)
                else:
                    report['rejected_topics']+=1; pending_remove(state,t)
                state.prune(s); state.save()
            except (QuotaExhausted,RateLimited,RequestBudget,ConfigError): raise
            except AIError as exc:
                report['warnings'].append(str(exc)); report['research_reports'].append({'topic':t.title,'status':'processing_failed','errors':[str(exc)]}); pending_add(state,t,evidence,'AI generation/review failure',s)
        report['status']='SUCCESS' if report['generated_articles'] and not report['sources_failed'] and not any(x['status']=='rejected' for x in report['quality_gate_results']) else 'PARTIAL_SUCCESS' if report['generated_articles'] else 'FAILED' if any(x['status']=='processing_failed' for x in report['research_reports']) else 'NO_QUALIFIED_TOPICS' if report['quality_gate_results'] or report['research_reports'] else 'FAILED'
    finally:
        if ai: report['remaining_request_budget']=ai.remaining()
        if args.mode in ('full','smoke-test'): finish_reservation(state,run)
        state.prune(s); state.save()

def summary(report):
    # No untrusted text in Markdown table / GitHub commands.
    lines=['# AI Trend & Blog Intelligence',f"Status: **{report['status']}**",'', '| Metric | Value |','|---|---:|']
    for k in ('sources_checked','sources_successful','sources_failed','discovered_topics','duplicate_topics','selected_topics','rejected_topics','generated_articles','api_requests','token_usage','cache_hits','remaining_request_budget'): lines.append(f'| {k.replace("_"," ")} | {report[k]} |')
    lines.extend(['','Model(s): '+', '.join(report['models_used']),'','## Editorial quality','| Article | Score | Status |','|---|---:|---|'])
    for i,row in enumerate(report['quality_gate_results'],1): lines.append(f"| {i} | {row['score']} | {row['status']} |")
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
        except QuotaExhausted:
            report=report_base(run,'reserve'); report['status']='QUOTA_EXHAUSTED'; report['finished_at']=stamp(); report['duration_seconds']=0; atomic_json(root/'reports'/f'{run}.json',report); print(summary(report)); return 3
        except Exception as e:
            detail=str(e) if isinstance(e,(ConfigError,StateError)) else 'Check config YAML, required fields and state ('+type(e).__name__+')'
            print('Configuration/state error: '+detail,file=sys.stderr)
            if os.getenv('GITHUB_STEP_SUMMARY'):
                with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as f: f.write('Configuration/state error: '+detail+'\n')
            return 1
    start=time.monotonic(); report=report_base(run,args.mode)
    try: pipeline(root,args,run,report)
    except QuotaExhausted as exc: report['status']='QUOTA_EXHAUSTED'; report['warnings'].append(str(exc))
    except (RateLimited,RequestBudget) as exc: report['status']='RATE_LIMITED'; report['warnings'].append(str(exc))
    except (ConfigError,StateError) as exc: report['status']='CONFIG_ERROR'; report['errors'].append(str(exc))
    except Exception as exc: report['status']='FAILED'; report['errors'].append('Pipeline failure: '+type(exc).__name__)
    report['finished_at']=stamp(); report['duration_seconds']=round(time.monotonic()-start,2)
    dest=root/'reports'/f'{run}.json'; atomic_json(dest,report)
    print(summary(report))
    if os.getenv('GITHUB_STEP_SUMMARY'):
        with open(os.environ['GITHUB_STEP_SUMMARY'],'a',encoding='utf-8') as f: f.write(summary(report))
    return 1 if report['status'] in ('FAILED','CONFIG_ERROR') else 0
if __name__=='__main__': sys.exit(main())
