"""Offline verifier of a completed full-run report and its ready artifacts.
Use after a real Actions run. This is not a substitute for human editorial review,
not a claim that a live integration run has been executed, and makes no API calls.
"""
import argparse,json,sys
from pathlib import Path
from .strict_release import POLICY,GATES
from .main import APPLICATION_VERSION

FLOORS={'accuracy':18,'sources':12,'depth':12,'utility':12,'originality':8,'seo':8,'vietnamese':8,'formatting':4}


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
            if not all((dest/x).is_file() and (dest/x).stat().st_size>0 for x in ('article.md','article.html','evidence-snapshot.json','research.json','sources.json')):errors.append('Missing ready article/evidence artifact: '+rel)
            dig=meta['article_digest']; matches=[x for x in rows if x.get('quality_article_digest')==dig]
            if len(matches)!=1: errors.append('Ready output does not match exactly one report digest: '+rel)
            st=r['strict_release']; cov=st['coverage']; integ=r['integrity_audit']
            if q.get('status')!='ready' or q.get('errors') or r.get('gate_errors') or r.get('gate_passed') is not True or q.get('quality_score',0)<90 or any(r.get('scores',{}).get(k,0)<v for k,v in FLOORS.items()):errors.append('Quality criteria not established: '+rel)
            if st.get('policy')!=POLICY or st.get('passed') is not True or st.get('issues') or not cov.get('expected_units') or cov.get('expected_units')!=cov.get('reviewed_units') or cov.get('expected_gates')!=len(GATES) or cov.get('reviewed_gates')!=len(GATES) or cov.get('seo_profiles')!=1:errors.append('Independent audit incomplete: '+rel)
            if not dig or any(x!=dig for x in (r.get('quality_article_digest'),st.get('article_digest'),integ.get('article_digest'))) or integ.get('passed') is not True:errors.append('Final article digest/integrity mismatch: '+rel)
            if meta.get('editorial_version')!=APPLICATION_VERSION or meta.get('human_approval_status')!='pending' or meta.get('publication_state')!='unconfirmed' or meta.get('release_state')!='machine_accepted' or any(meta.get(k) is not True for k in ('strict_release_audit_passed','integrity_review_passed','publication_qa_passed','risk_review_passed')):errors.append('Publication lifecycle not established: '+rel)
            if len(matches)==1 and (matches[0].get('strict_release',{}).get('passed') is not True or matches[0].get('integrity_passed') is not True):errors.append('Run report disagrees with output: '+rel)
        except (OSError,ValueError,KeyError,TypeError,AttributeError) as exc:errors.append('Unreadable or incomplete output: '+rel+' ('+type(exc).__name__+')')
    return {'machine_output_acceptance':not errors,'generated_articles':report.get('generated_articles',0),'errors':errors,'human_editorial_review_required':True,'scope':'Report/artifact consistency only; no external truth or live execution verification.'}


def main(argv=None):
    p=argparse.ArgumentParser();p.add_argument('report',type=Path);p.add_argument('--root',type=Path,default=Path.cwd());args=p.parse_args(argv)
    try: result=assess(json.loads(args.report.read_text(encoding='utf-8')),args.root)
    except (OSError,ValueError,TypeError,AttributeError) as exc:result={'machine_output_acceptance':False,'errors':['Invalid report: '+type(exc).__name__]}
    print(json.dumps(result,ensure_ascii=False,indent=2));return 0 if result['machine_output_acceptance'] else 1

if __name__=='__main__':sys.exit(main())
