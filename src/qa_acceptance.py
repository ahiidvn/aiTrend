"""Offline verifier of a completed full-run report and its ready artifacts.
Use after a real Actions run. This is not a substitute for human editorial review,
not a claim that a live integration run has been executed, and makes no API calls.
"""
import argparse,json,sys
from pathlib import Path
from .strict_release import POLICY,GATES
from .main import APPLICATION_VERSION

FLOORS={'accuracy':18,'sources':12,'depth':12,'utility':12,'originality':8,'seo':8,'vietnamese':8,'formatting':4}


def verify_artifacts(dest,meta,q):
    """Replay the exact approved manuscript and reader artifacts offline.

    Hashes detect drift, not authenticity or factual truth. The full content
    is independently re-rendered from the stored structured manuscript.
    """
    from hashlib import sha256
    import re,yaml
    from .schemas import Article,Topic,ResearchBrief,EditorialPlan,IntegrityReview
    from .collect import Evidence
    from .storage import digest
    from .editorial import assemble,render_html,markdown_escape
    from .citation_rendering import visible_marker_errors
    from .editorial_substance import workflow_closure_errors
    from .substance import SWEEP_CHARS,primary,validate_record as validate_substance
    from .evidence_ids import normalized
    from .strict_release import validate_record
    from .integrity import article_manifest,integrity_errors
    from .depth import review_errors
    from .prompt_trials import validate_trial_records
    def load(name):return json.loads((dest/name).read_text(encoding='utf-8'))
    errors=[]; r=q['review']; pub=q.get('publication_validation',{})
    a=Article.model_validate(load('manuscript.json')); research=load('research.json'); t=Topic.model_validate(research['topic']); brief=ResearchBrief.model_validate(research['research_brief']); ev=[]
    for row in load('evidence-snapshot.json'):
        if digest(row['text'])!=row['sha256']:errors.append('Evidence snapshot digest mismatch')
        ev.append(Evidence(**row['source'],text=row['text']))
    article_digest=digest(a.model_dump()); anchor=primary(t,ev)
    needs=bool(anchor and len(normalized(anchor.text))>=SWEEP_CHARS)
    if article_digest!=meta.get('article_digest'):errors.append('Structured manuscript digest mismatch')
    if pub.get('policy')!='reader-artifacts-3.3.4' or pub.get('passed') is not True or pub.get('article_digest')!=article_digest or pub.get('source_substance_required') is not needs or meta.get('source_substance_required') is not needs:
        errors.append('Publication artifact validation not established')
    if needs:
        plan=EditorialPlan.model_validate(research['editorial_plan'])
        if r.get('editorial_plan')!=research['editorial_plan'] or meta.get('source_substance_passed') is not True:errors.append('Source substance approval missing')
        errors.extend(validate_substance(r.get('source_substance'),a,t,ev,plan))
    errors.extend('Independent release replay: '+x['code'] for x in validate_record(r.get('strict_release'),a,t,brief,ev))
    integ=IntegrityReview.model_validate({k:r['integrity_audit'][k] for k in IntegrityReview.model_fields if k in r['integrity_audit']}); manifest=article_manifest(a)
    errors.extend(integrity_errors(integ,manifest));errors.extend(review_errors(integ,manifest,brief,adaptive=True));errors.extend(workflow_closure_errors(a))
    if r.get('prompt_trials') is not None:errors.extend(validate_trial_records(a,r['prompt_trials']))
    md_bytes=(dest/'article.md').read_bytes();html_bytes=(dest/'article.html').read_bytes()
    if sha256(md_bytes).hexdigest()!=pub.get('markdown_sha256') or sha256(html_bytes).hexdigest()!=pub.get('html_sha256'):errors.append('Reader artifact hash mismatch')
    md=md_bytes.decode('utf-8');html=html_bytes.decode('utf-8');front=re.match(r'\A---\n(.*?)\n---\n\n(.*)\Z',md,re.S)
    try: parsed_front=yaml.safe_load(front[1]) if front else None
    except yaml.YAMLError: parsed_front=None
    if parsed_front!=meta:errors.append('Markdown front matter differs from metadata')
    body=assemble(a,t,ev,meta.get('verified_internal_links',[]),r.get('prompt_trials'),r.get('risk_checks',[]),r['strict_release'])
    expected_md='# '+markdown_escape(a.title)+'\n\n'+body
    if not front or front[2]!=expected_md:errors.append('Markdown differs from exact approved manuscript rendering')
    expected_html=render_html(body,{e.url for e in ev}|set(meta.get('suggested_internal_links',[])))
    if html!=expected_html:errors.append('HTML differs from exact approved manuscript rendering')
    errors.extend(visible_marker_errors(body,html,{e.id for e in ev}))
    return list(dict.fromkeys(errors))


def assess(report,root):
    errors=[]; root=Path(root).resolve()
    if report.get('application_version')!=APPLICATION_VERSION or report.get('mode')!='full': errors.append('Wrong version or not a full run')
    if report.get('editorial_run_policy')!='fresh_only' or report.get('pending_topics')!=0 or report.get('resumed_checkpoints'):errors.append('Fresh-only policy not established')
    if report.get('status') not in ('SUCCESS','PARTIAL_SUCCESS'):errors.append('Run did not produce a successful result')
    paths=report.get('ready_output_paths',[]); rows=[x for x in report.get('quality_gate_results',[]) if x.get('status')=='ready']
    if not paths or len(paths)!=report.get('generated_articles') or len(paths)!=len(rows) or len(set(paths))!=len(paths):errors.append('No complete matching ready output count')
    for rel in paths:
        dest=(root/rel).resolve()
        if not dest.is_relative_to(root/'output') or dest==root/'output':errors.append('Invalid ready output path');continue
        try:
            meta=json.loads((dest/'metadata.json').read_text(encoding='utf-8')); q=json.loads((dest/'quality-report.json').read_text(encoding='utf-8')); r=q['review']
            if not all((dest/x).is_file() and (dest/x).stat().st_size>0 for x in ('article.md','article.html','manuscript.json','evidence-snapshot.json','research.json','sources.json')):errors.append('Missing ready article/evidence artifact: '+rel)
            dig=meta['article_digest']; matches=[x for x in rows if x.get('quality_article_digest')==dig]
            if len(matches)!=1: errors.append('Ready output does not match exactly one report digest: '+rel)
            st=r['strict_release']; cov=st['coverage']; integ=r['integrity_audit']
            if q.get('status')!='ready' or q.get('errors') or r.get('gate_errors') or r.get('gate_passed') is not True or q.get('quality_score',0)<90 or any(r.get('scores',{}).get(k,0)<v for k,v in FLOORS.items()):errors.append('Quality criteria not established: '+rel)
            if st.get('policy')!=POLICY or st.get('passed') is not True or st.get('issues') or not cov.get('expected_units') or cov.get('expected_units')!=cov.get('reviewed_units') or cov.get('expected_gates')!=len(GATES) or cov.get('reviewed_gates')!=len(GATES) or cov.get('seo_profiles')!=1:errors.append('Independent audit incomplete: '+rel)
            if not dig or any(x!=dig for x in (r.get('quality_article_digest'),st.get('article_digest'),integ.get('article_digest'))) or integ.get('passed') is not True:errors.append('Final article digest/integrity mismatch: '+rel)
            if meta.get('editorial_version')!=APPLICATION_VERSION or meta.get('human_approval_status')!='pending' or meta.get('publication_state')!='unconfirmed' or meta.get('release_state')!='machine_accepted' or any(meta.get(k) is not True for k in ('strict_release_audit_passed','integrity_review_passed','publication_qa_passed','risk_review_passed')):errors.append('Publication lifecycle not established: '+rel)
            if len(matches)==1 and (matches[0].get('strict_release',{}).get('passed') is not True or matches[0].get('integrity_passed') is not True):errors.append('Run report disagrees with output: '+rel)
            errors.extend(x+': '+rel for x in verify_artifacts(dest,meta,q))
        except (OSError,ValueError,KeyError,TypeError,AttributeError) as exc:errors.append('Unreadable or incomplete output: '+rel+' ('+type(exc).__name__+')')
    return {'machine_output_acceptance':not errors,'generated_articles':report.get('generated_articles',0),'errors':errors,'human_editorial_review_required':True,'scope':'Offline exact-manuscript, source-audit and reader-artifact consistency only; no external truth, human approval or live execution verification.'}


def main(argv=None):
    p=argparse.ArgumentParser();p.add_argument('report',type=Path);p.add_argument('--root',type=Path,default=Path.cwd());args=p.parse_args(argv)
    try: result=assess(json.loads(args.report.read_text(encoding='utf-8')),args.root)
    except (OSError,ValueError,TypeError,AttributeError) as exc:result={'machine_output_acceptance':False,'errors':['Invalid report: '+type(exc).__name__]}
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['machine_output_acceptance'] else 1

if __name__=='__main__':sys.exit(main())
