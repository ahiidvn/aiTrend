from types import SimpleNamespace
from datetime import timedelta
import socket,json,pytest
from src.network import canonical_url,public_addresses,Fetcher,FetchError
from src.collect import feed_items,extract_page,date_parse,items_for,collect
from src.storage import State,now,stamp
from src.main import report_base

@pytest.mark.parametrize('url',['file:///etc/passwd','http://localhost/x','https://127.0.0.1/','http://169.254.169.254/latest','https://10.0.0.1/','https://user:pass@example.com','https://example.com:8080','https://example.com\\@localhost','https://[::1]/','javascript:alert(1)','https://foo.internal/a','https://example.com\n/x'])
def test_invalid_urls(url):
    with pytest.raises(FetchError): canonical_url(url)
def test_canonical(): assert canonical_url('HTTPS://Example.COM/a?utm_source=x&b=2#here')=='https://example.com/a?b=2'
def test_dns_reject_mixed(monkeypatch):
    monkeypatch.setattr(socket,'getaddrinfo',lambda *a,**kw:[(0,0,0,'',('8.8.8.8',443)),(0,0,0,'',('127.0.0.1',443))])
    with pytest.raises(FetchError): public_addresses('example.com',443)
def test_dns_public(monkeypatch):
    monkeypatch.setattr(socket,'getaddrinfo',lambda *a,**kw:[(0,0,0,'',('8.8.8.8',443))]); assert public_addresses('example.com',443)==['8.8.8.8']
def test_redirect_revalidated(config,monkeypatch):
    f=Fetcher(config[0]); monkeypatch.setattr(f,'_robots_allowed',lambda u:True); monkeypatch.setattr(f,'_request',lambda u,l:(302,{'location':'http://169.254.169.254/'},b''))
    with pytest.raises(FetchError): f.get('https://example.com')
def test_robots_denial(config,monkeypatch):
    f=Fetcher(config[0]); monkeypatch.setattr(f,'_request',lambda u,l:(200,{},b'User-agent: *\nDisallow: /private\n'))
    with pytest.raises(FetchError): f.get('https://example.com/private/a')
def test_rss():
    x=b'<rss version="2.0"><channel><item><title>AI &amp; research</title><link>https://example.com/a</link><pubDate>Mon, 28 Dec 2026 08:00:00 GMT</pubDate><description><![CDATA[<b>Hello</b>]]></description></item></channel></rss>'
    item=feed_items(x)[0]; assert item['title']=='AI & research' and item['summary']=='Hello' and item['published'].startswith('2026-12-28')
def test_atom():
    x=b'<feed xmlns="http://www.w3.org/2005/Atom"><entry><title>AI</title><link href="https://example.com/a"/><updated>2026-12-28T08:00:00Z</updated></entry></feed>'
    item=feed_items(x)[0]; assert item['url']=='https://example.com/a' and item['updated']
def test_xml_entity_blocked():
    with pytest.raises(Exception): feed_items(b'<!DOCTYPE rss [<!ENTITY x SYSTEM "file:///etc/passwd">]><rss>&x;</rss>')
def test_date(): assert date_parse('2026-12-28T15:00:00+07:00').hour==8 and date_parse('invalid') is None
def test_html_extraction():
    r=extract_page(b'<html><head><title>Demo</title><meta property="article:published_time" content="2026-12-28T08:00:00Z"></head><body><nav>menu</nav><article><p>Main fact test@example.com</p><script>bad</script></article></body></html>',1000)
    assert r['title']=='Demo' and 'menu' not in r['text'] and 'bad' not in r['text'] and 'test@example.com' not in r['text']
def test_github_json(config):
    s,sources,*_=config; source=next(x for x in sources if x.type=='github')
    class F:
        def get(self,url):
            assert 'created' in url
            return url,json.dumps({'items':[{'full_name':'x/ai','html_url':'https://github.com/x/ai','created_at':stamp(),'stargazers_count':25}]}).encode(),{}
    assert items_for(source,F(),s)[0]['signal']==25
def test_collection_independent_failure(root,config):
    s,sources,*_=config; sources=[x for x in sources if x.id in ('openai','google')]; report=report_base('1','discovery-only'); state=State(root)
    class F:
        def get(self,url):
            if 'openai.com' in url: raise FetchError('unavailable')
            if '/rss/' in url: return url,f'<rss><channel><item><title>AI release</title><link>https://blog.google/article</link><pubDate>{stamp()}</pubDate></item></channel></rss>'.encode(),{}
            return url,('<article>'+('A supported feature description and documented details. '*10)+'</article>').encode(),{}
    ev=collect(s,sources,F(),state,report); assert len(ev)==1 and report['sources_failed']==1 and ev[0].official
