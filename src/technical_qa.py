"""Static, evidence-scoped technical QA. Never execute product or generated code.

Documentary support is NOT proof of runtime behavior. Command syntax checking
uses bash parse-only with an empty environment, bounded input/time and no startup
files. Other shells / interactive CLIs are explicitly not shell-tested.
"""
from functools import lru_cache
import re
import shlex
import shutil
import subprocess
from urllib.parse import urlsplit
from markdown_it import MarkdownIt

MD = MarkdownIt('commonmark', {'html': False}).enable('table')
SHELL_LANGS = {'bash','sh','shell','zsh','console','terminal','shellscript'}
OTHER_SHELLS = {'powershell','ps1','cmd','bat'}
GENERIC = set('git node npm npx yarn pnpm bun bunx uv uvx pip pip3 pipx python python3 py conda docker docker-compose podman kubectl helm curl wget brew winget choco scoop apt apt-get dnf pacman gh make bash sh zsh pwsh powershell go cargo dotnet sudo cd ls mkdir cp mv rm cat echo export source chmod grep sed awk printf env command which where type test jq'.split())
INSTALLERS = re.compile(r'^(?:npx|uvx|bunx|pnpm\s+dlx|yarn\s+dlx|/plugin\s+(?:install|marketplace\s+add)|pipx\s+install|(?:python\d*\s+-m\s+)?pip3?\s+install|uv\s+(?:tool\s+install|sync|run)|npm\s+(?:install|i|exec|ci)|docker\s+(?:run|pull|compose)|docker-compose\s+up|brew\s+install|winget\s+install|gh\s+(?:skill|extension)\s+install)\b',re.I)
SUBCOMMANDS = {'inspect','review','install','setup','init','run','start','serve','build','doctor','check','validate','config','configure','login','auth','test','deploy','export','import','sync','update','upgrade','list','search','generate','scan','status','help','version','create','add','remove','convert','analyze','analyse','verify','download','launch','plugin','skill','agent','chat','exec','compose','pull','clone','tool','uninstall','infer','render','lint','format','benchmark','evaluate','reset','train','predict','report','show','get','set'}
EXEC = re.compile(r'^(?:[A-Za-z0-9_][\w.-]*|\.{1,2}[/\\][^\s]+|/(?:plugin|skill|extensions?))$')
PLACEHOLDER = re.compile(r'(?<![\w])(?:<[A-Za-z_][\w./ -]{1,80}>|\[(?:path|file|harness|target|model|backend|api[_ -]?key|your[_ -]?[^\]]+)\])',re.I)
CODE_START = re.compile(r'^(?:def\s+\w+\s*\(|class\s+\w+\s*[:(]|from\s+\w+\s+import\b|import\s+\w+(?:\s|$)|(?:const|let|var)\s+\w+\s*=|(?:async\s+)?function\s+\w+\s*\(|(?:SELECT|INSERT INTO|UPDATE|DELETE FROM|CREATE TABLE)\s+.+|\{\s*[\"\'])',re.I)


def clean_command(line):
    line = line.strip()
    if line.startswith('`') and line.endswith('`') and line.count('`')==2: line=line[1:-1].strip()
    line = re.sub(r'^(?:\$\s+|>\s+|PS(?:\s+[^>\n]+)?>\s*)','',line)
    return line.strip()


def logical_lines(text):
    text = re.sub(r'\\[ \t]*\r?\n[ \t]*',' ',text.strip())
    # Remove only an outer, complete Markdown fence, not embedded code in a prompt.
    m = re.fullmatch(r'(`{3,}|~{3,})[^\n]*\n(.*?)\n\1\s*',text,re.S)
    if m: text=m.group(2)
    return [clean_command(x) for x in text.splitlines() if x.strip() and not x.lstrip().startswith('#')]


def argv(text):
    try:
        # shlex is used only for documentary token comparison, not execution.
        quote=None; escaped=False; end=len(text)
        for i,ch in enumerate(text):
            if escaped: escaped=False; continue
            if ch=='\\' and quote!="'": escaped=True; continue
            if quote:
                if ch==quote: quote=None
            elif ch in ("'",'"'): quote=ch
            elif ch=='#' and (i==0 or text[i-1].isspace()): end=i; break
        return shlex.split(text[:end],comments=False,posix=True)
    except ValueError:
        return []


def product_names(evidence, product=''):
    names=set()
    for value in [product,*[urlsplit(e.url).path.strip('/') for e in evidence if urlsplit(e.url).hostname=='github.com']]:
        value=value.strip().split('/')[-1].removesuffix('.git').casefold()
        if re.fullmatch(r'[\w.-]+',value) and len(value)>=3:
            names.add(value)
            for suffix in ('-core','-cli','-app','-python','-js','-sdk'):
                if value.endswith(suffix) and len(value)>len(suffix)+2: names.add(value[:-len(suffix)])
    # Learn executable names from literal source examples. The discovery rule
    # is conservative: a known CLI verb/flag rather than arbitrary first words.
    for e in evidence:
        for line in logical_lines(e.text):
            a=argv(line)
            if len(a)>=2 and EXEC.fullmatch(a[0]) and (a[1].startswith('-') or a[1].casefold() in SUBCOMMANDS and any(v.startswith('-') or '/' in v or '.' in v for v in a[2:])) and a[0]==a[0].lower():
                if a[0] not in GENERIC and not a[0].startswith('/'):
                    names.add(a[0].casefold())
    return names


# Known executable grammars; these are recognition rules, not evidence or permission.
OPERAND_COMMANDS={'mkdir','rmdir','cd','ls','cat','cp','mv','rm','touch','chmod','chown','pwd','echo','printf','which','where','grep','head','tail','wc','test','command'}
DOCKER_GROUPS={'volume':{'create','ls','inspect','rm','prune'},'network':{'create','ls','inspect','rm','connect','disconnect','prune'},'container':{'ls','run','start','stop','inspect','rm','logs','exec'},'image':{'ls','pull','inspect','rm','build','tag'},'compose':{'up','down','ps','logs','config','build','pull','run','exec','start','stop'}}
GENERIC_VERBS={'docker':{'ps','logs','stop','restart','kill','rm','rmi','images','info','version','exec','inspect','run','pull','build','start','tag','login','logout'},'git':{'status','diff','log','fetch','branch','checkout','switch','sparse-checkout','rev-parse','clone','pull','push','add','commit','remote','config','show'},'npm':{'i','ci','install','run','exec','test','start','build','list','ls','init','uninstall'},'pnpm':{'i','install','run','exec','dlx','add','build','test','start','dev','list'},'pip':{'install','list','show','freeze','uninstall'}}

def shell_like(line,names=()):
    a=argv(line)
    # A malformed command still needs validation.
    first=line.split(maxsplit=1)[0] if line.split() else ''
    if not EXEC.fullmatch(first): return False
    if first.startswith(('./','../','/plugin','/skill','/extension')): return True
    exe=first.casefold()
    if a and first==exe:
        if exe in OPERAND_COMMANDS and (len(a)>1 or exe in {'pwd','ls'}):
            # Avoid treating an English imperative/prose paragraph as a CLI.
            if len(a)<=4 or any(x.startswith(('-', './','/')) or '/' in x for x in a[1:]): return True
        if exe in {'docker','podman'} and len(a)>=3 and a[1] in DOCKER_GROUPS and a[2] in DOCKER_GROUPS[a[1]]: return True
        if len(a)>=2 and a[1] in GENERIC_VERBS.get(exe,set()): return True
        if exe in {'docker','podman'} and a[1:2] in (['ps'],['images'],['info']): return True
    if first.casefold() in set(names)|GENERIC:
        if len(a)==1: return first.casefold() in names
        if len(a)>=2 and (a[1].startswith('-') or a[1].casefold() in SUBCOMMANDS or first in GENERIC and any(x.startswith(('-', './','/')) or '/' in x or '.' in x for x in a[1:])): return True
    return bool(len(a)>=2 and first==first.lower() and (a[1].startswith('--') or a[1].lower() in SUBCOMMANDS and any(v.startswith('-') or '/' in v for v in a[2:])) and re.fullmatch(r'[a-z][a-z0-9_.-]+',first))


def workflow_kind(step,evidence=(),product=''):
    """Positive classification only. Ambiguous prose is NOT automatically relabelled."""
    text=step.prompt.strip(); names=product_names(evidence,product)
    lines=logical_lines(text)
    if lines and all(shell_like(line,names) for line in lines): return 'command'
    if re.match(r'^\s*```(?:python|py|javascript|js|typescript|ts|sql|json|yaml|xml|html)\b',text,re.I) or (CODE_START.match(text) and ('\n' in text or bool(re.search(r'[=();]|^SELECT\s+.+\s+FROM\s+',text,re.I)))): return 'code'
    # A command declared by the writer is validated even if detection is inconclusive.
    return 'command' if step.kind=='command' else step.kind


def can_reclassify(step,evidence=(),product=''):
    return step.kind=='ai_prompt' and workflow_kind(step,evidence,product) in ('command','code')


def normalize_kind(article,evidence,product=''):
    """Fix labels only when the body is unambiguously a CLI; no code mutation."""
    result=article.model_copy(deep=True)
    for step in result.workflow_steps:
        if step.kind!='command' and workflow_kind(step,evidence,product)=='command':
            # workflow_kind may infer a shell from one ambiguous token. Require
            # an actual recognizable invocation for all non-comment lines.
            lines=logical_lines(step.prompt); names=product_names(evidence,product)
            if lines and all(shell_like(line,names) for line in lines):
                step.kind='command'
    return result


def shell_language(text):
    if re.match(r'^\s*(?:/plugin|/skill|/extensions?)\b',text): return 'text'
    if re.match(r'^\s*(?:PS(?:\s+[^>\n]+)?>|\$env:|(?:Get|Set|New|Remove|Invoke|Start|Stop|Test|Write|Copy|Move)-[A-Za-z]+\b)',text,re.I): return 'powershell'
    if re.match(r'^\s*(?:set\s+\w+=|%\w+%|@echo\b)',text,re.I): return 'bat'
    return 'bash'


@lru_cache(maxsize=512)
def bash_parse(text):
    """Only syntax: no execution, substitution, install, network or credentials."""
    binary=shutil.which('bash')
    if not binary: return 'not_available'
    if len(text)>16000 or '\x00' in text: return 'invalid'
    try:
        p=subprocess.run([binary,'--noprofile','--norc','-n'],input=text,text=True,
                         stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                         env={'PATH':'/usr/bin:/bin','LC_ALL':'C'},timeout=2,check=False)
        return 'parsed' if p.returncode==0 else 'invalid'
    except (OSError,subprocess.TimeoutExpired): return 'not_available'


def specific_command(line,names):
    a=argv(line)
    if not a: return False
    first=a[0].casefold()
    return bool(INSTALLERS.match(line) or first in names-GENERIC or first.startswith(('./','../','/plugin','/skill','/extension')) or (first not in GENERIC and shell_like(line,names)))


def shell_segments(line):
    """Separate literal shell command chains, respecting quotes/escapes.

    This is intentionally not a shell interpreter. Complex shell evaluation
    is left to semantic review, and no substitutions are performed.
    """
    quote=None; escaped=False; start=0; i=0
    while i<len(line):
        c=line[i]
        if escaped: escaped=False
        elif c=='\\' and quote!="'": escaped=True
        elif quote:
            if c==quote: quote=None
        elif c in ("'",'"'): quote=c
        elif c=='#' and (i==0 or line[i-1].isspace()):
            if line[start:i].strip(): yield line[start:i].strip()
            return
        elif c in ';&|':
            if line[start:i].strip(): yield line[start:i].strip()
            if i+1<len(line) and line[i+1]==c: i+=1
            start=i+1
        i+=1
    if line[start:].strip(): yield line[start:].strip()


def source_commands(evidence,names):
    """Only complete contiguous source invocations, never union flags from snippets."""
    rows=[]
    for e in evidence:
        # Keep full source lines AND explicit Markdown code spans/fences.
        # Never assemble flags from different snippets or strip an argument.
        examples=list(logical_lines(e.text))
        for tok in MD.parse(e.text):
            if tok.type in ('fence','code_block'): examples.extend(logical_lines(tok.content))
            elif tok.type=='inline':
                for child in tok.children or []:
                    if child.type=='code_inline': examples.extend(logical_lines(child.content))
        for raw in dict.fromkeys(examples):
            for line in shell_segments(raw):
                a=argv(line)
                if a and specific_command(line,names): rows.append((e.id,line,a))
    return rows


def supported_by(tokens,source):
    # Preserve command identity, versions, options and enum values. Exact
    # token comparison tolerates harmless quote differences only. Deliberately
    # do not infer arbitrary optional flag combinations or replace target paths.
    return bool(tokens and tokens==source)


def _blocks(article):
    return [('intro',article.introduction),*((f'section_{i}',s.markdown) for i,s in enumerate(article.sections,1)),('conclusion',article.conclusion),*((f'limitation_{i}',x) for i,x in enumerate(article.limitations,1))]


def article_invocations(article,evidence,product=''):
    names=product_names(evidence,product)
    for block,text in _blocks(article):
        for token in MD.parse(text):
            if token.type in ('fence','code_block'):
                lang=token.info.strip().split()[0].lower() if token.info.strip() else ''
                if lang in SHELL_LANGS|OTHER_SHELLS or lang in ('','text') and any(shell_like(line,names) for line in logical_lines(token.content)):
                    yield block,token.content,lang or shell_language(token.content),False
            elif token.type=='inline':
                for child in token.children or []:
                    if child.type=='code_inline' and shell_like(child.content,names):
                        a=argv(child.content)
                        # "diodebug inspect" in a paragraph is a command name,
                        # not a complete copy/paste example. Review semantics.
                        mention=len(a)==2 and a[1].lower() in SUBCOMMANDS
                        yield block,child.content,shell_language(child.content),mention
    for i,step in enumerate(article.workflow_steps,1):
        if workflow_kind(step,evidence,product)=='command' and any(shell_like(line,names) for line in logical_lines(step.prompt)):
            yield f'workflow_{i}',step.prompt,shell_language(step.prompt),False
        # Also inspect actual code spans in instructions, validation and handoff.
        for text in (step.input,step.validation,step.handoff,step.expected_output):
            for token in MD.parse(text):
                if token.type=='inline':
                    for child in token.children or []:
                        if child.type=='code_inline' and shell_like(child.content,names):
                            a=argv(child.content); yield f'workflow_{i}',child.content,shell_language(child.content),len(a)==2 and a[1].lower() in SUBCOMMANDS


def downloaded_script_execution(text):
    """Conservative static tracking of common curl/wget-to-file execution.

    Not a shell sandbox. Never run the command. A same-block download/run
    sequence is rejected even with cosmetic `cat`/`ls` in between: inspection
    and verification must be separate explicit actions, not automatic chaining.
    """
    from pathlib import PurePosixPath
    downloaded=set()
    segments=[segment for line in logical_lines(text) for segment in shell_segments(line)]
    for segment in segments:
        args=argv(segment.strip())
        if not args: continue
        if args[0]=='sudo': args=args[1:]
        if not args: continue
        exe=PurePosixPath(args[0]).name
        if exe in ('curl','wget') and any(re.match(r'https?://',x,re.I) for x in args):
            for i,token in enumerate(args[1:],1):
                if token in ('-o','-O','--output','--output-document') and i+1<len(args):
                    # curl -O means use remote filename, not next token.
                    if exe=='curl' and token=='-O': continue
                    downloaded.add(args[i+1].removeprefix('./'))
                elif token.startswith(('--output=','--output-document=')):
                    downloaded.add(token.split('=',1)[1].removeprefix('./'))
                elif (exe=='curl' and token.startswith('-o') or exe=='wget' and token.startswith('-O')) and len(token)>2:
                    downloaded.add(token[2:].removeprefix('./'))
            for i,token in enumerate(args):
                if token in ('>','1>') and i+1<len(args): downloaded.add(args[i+1].removeprefix('./'))
                elif token.startswith(('>','1>')) and len(token.lstrip('1>')): downloaded.add(token.lstrip('1>').removeprefix('./'))
            if (exe=='curl' and '-O' in args) or (exe=='wget' and not any(x in args for x in ('-O','--output-document'))):
                from urllib.parse import urlsplit
                for u in args:
                    if re.match(r'https?://',u,re.I): downloaded.add(PurePosixPath(urlsplit(u).path).name)
        elif exe in ('bash','sh','zsh','dash','ksh','source','.'):
            if any(x.removeprefix('./') in downloaded for x in args[1:]): return True
        elif args[0].removeprefix('./') in downloaded: return True
    return False


def remote_shell_download(text):
    # Only an observable hazardous pattern, not a full shell security parser.
    # The app never downloads or runs a generated command. Even an official
    # example must be converted to a download/review/verify workflow.
    text=re.sub(r'\\[ \t]*\r?\n[ \t]*',' ',text)
    if downloaded_script_execution(text): return True
    return bool(re.search(r'\b(?:curl|wget)\b[^\n;]*https?://[^\n;]*\|\s*(?:sudo\s+)?(?:/bin/)?(?:bash|sh|zsh|dash|ksh)\b',text,re.I) or re.search(r'\b(?:bash|sh|zsh|source|eval)\b[^\n]*(?:<\(|\$\()\s*(?:curl|wget)\b',text,re.I))


def technical_checks(article,evidence,product=''):
    names=product_names(evidence,product); catalog=source_commands(evidence,names)
    errors=[]; commands=[]; kinds=[]; syntax=[]; locations=[]
    def issue(block,reason,field='prompt',text=''):
        errors.append(f'{block}: {reason}')
        locations.append({'block_id':block,'field':field,'reason':reason,'text':text[:1000]})
    for i,step in enumerate(article.workflow_steps,1):
        actual=workflow_kind(step,evidence,product)
        kinds.append({'block_id':f'workflow_{i}','declared_kind':step.kind,'detected_kind':actual})
        if actual=='code':
            issue(f'workflow_{i}','Code snippet is not an AI prompt or shell command; use a language-labelled section and a concrete action',text=step.prompt)
        elif actual!=step.kind:
            issue(f'workflow_{i}',f'Workflow kind mismatch: {step.kind} contains a terminal command',text=step.prompt)
        if step.kind=='command' and actual=='command' and not any(shell_like(x,names) for x in logical_lines(step.prompt)):
            issue(f'workflow_{i}','Command step lacks a recognizable executable invocation',text=step.prompt)
    seen=set()
    for block,text,lang,mention in article_invocations(article,evidence,product):
        lines=logical_lines(text)
        if not mention and remote_shell_download(text): issue(block,'Remote script execution must be replaced by download, inspect and verify before running',field='command',text=text)
        if not mention and lines:
            # Keep newlines/continuations, but remove copied terminal prompt prefixes.
            script='\n'.join(lines)+'\n'
            if lang in SHELL_LANGS|{'bash'} and all(shell_language(x)=='bash' for x in lines):
                status=bash_parse(script)
                syntax.append({'block_id':block,'command':text,'status':status,'scope':'bash parse only'})
                if status=='invalid': issue(block,'Invalid shell syntax: '+text[:160],field='command',text=text)
            else: syntax.append({'block_id':block,'command':text,'status':'not_tested','scope':lang})
        for line in (segment for raw in lines for segment in shell_segments(raw)):
            # Explicit template placeholders are not runnable examples. Quoting
            # them only hides the redirection bug; choose a real sample or a
            # shell variable whose value/setup is given in the article.
            key=(block,tuple(argv(line)) or (line,),mention)
            if key in seen: continue
            seen.add(key)
            if not mention and PLACEHOLDER.search(line):
                issue(block,'Unresolved CLI placeholder: '+line[:160],field='command',text=line)
            if not specific_command(line,names): continue
            a=argv(line)
            if mention:
                matches=[sid for sid,_,src in catalog if src[:len(a)]==a]
            else:
                matches=[sid for sid,_,src in catalog if supported_by(a,src)]
            ids=list(dict.fromkeys(matches)); row={'block_id':block,'command':line,'source_ids':ids,'scope':'mention' if mention else 'complete_invocation','status':'documented' if ids else 'unconfirmed'}
            commands.append(row)
            if not ids and not mention:
                issue(block,'Product CLI command not found in collected documentation: '+line[:180],field='command',text=line)
    # Provide context, including negative constraints and requirements, to the
    # existing semantic reviewer. These are untrusted contiguous source lines,
    # not automatic approvals and not another knowledge source.
    return {'errors':list(dict.fromkeys(errors)),'command_evidence':commands,'workflow_classification':kinds,'syntax_checks':syntax,'locations':locations,
            'scope':'Static classification, complete documentary command matching and Bash syntax only. No product execution; semantic compatibility and prerequisites require review.'}


def constraint_passages(evidence,limit=12):
    """Retain nearby explicit restrictions, data handling and prerequisites."""
    pattern=re.compile(r'\b(?:only|restricted|restriction[s]?|not supported|unsupported|cannot|must|requires?|requirements?|not (?:send|store|retain)|off your machine|off-machine|privacy|credentials?|api key|billing|charges?|retention|limitations?|not replace|experimental|false positives?|false negatives?|does not|do not|available for|except)\b',re.I)
    out=[]
    for e in evidence:
        blocks=re.split(r'\n\s*\n',e.text)
        ranked=[]
        for i,b in enumerate(blocks):
            hits=len(pattern.findall(b))
            if hits:
                # Prefer the contiguous passage containing the actual restriction.
                # Keep the payload bounded even for a long documentation paragraph.
                if len(b)>1000:
                    match=pattern.search(b); start=max(0,match.start()-200)
                    b=b[start:start+1000]
                ranked.append((hits,i,b.strip()))
        for _,i,b in sorted(ranked,key=lambda r:(-r[0],r[1]))[:limit]:
            out.append({'source_id':e.id,'passage':b})
    return out[:limit*2]
