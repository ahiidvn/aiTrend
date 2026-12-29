"""Public HTTP only. DNS pinned to the inspected IP, TLS validated for original host."""
import http.client
import gzip
import io
import ipaddress
import re
import socket
import ssl
import time
from urllib.parse import urlsplit, urlunsplit, urljoin, parse_qsl, urlencode, quote
from urllib.robotparser import RobotFileParser

UA='AITrendBlogIntelligence/1.0 (research; https://ahi.id.vn)'
class FetchError(Exception): pass

def canonical_url(url):
    if not isinstance(url,str) or len(url)>2048 or re.search(r'[\s\\\x00-\x1f\x7f]',url): raise FetchError('Invalid URL')
    try:
        u=urlsplit(url); host=u.hostname; port=u.port
        if u.scheme not in ('https','http') or not host or u.username or u.password or port not in (None,443 if u.scheme=='https' else 80): raise ValueError()
        host=host.encode('idna').decode().lower().rstrip('.')
        if '.' not in host or host.endswith(('.local','.localhost','.internal','.test','.invalid','.home','.lan','.onion')): raise ValueError()
        try:
            ip=ipaddress.ip_address(host)
            if not ip.is_global or ip.is_multicast: raise ValueError()
        except ValueError:
            # Only syntactically normal public DNS names; reject IP-literal hosts entirely.
            if ':' in host or re.fullmatch(r'[0-9.]+',host): raise
        if not re.fullmatch(r'[a-z0-9.-]+',host): raise ValueError()
        q=[(k,v) for k,v in parse_qsl(u.query,keep_blank_values=True) if not k.lower().startswith('utm_') and k.lower() not in {'fbclid','gclid'}]
        return urlunsplit((u.scheme,host,quote(u.path or '/',safe='/%:@!$&()*+,;=-._~'),urlencode(q),''))
    except (ValueError,UnicodeError): raise FetchError('Invalid or unsafe URL') from None

def public_addresses(host,port):
    try: infos=socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)
    except OSError: raise FetchError('DNS unavailable') from None
    addresses=[]
    for info in infos:
        addr=info[4][0]; ip=ipaddress.ip_address(addr)
        if not ip.is_global or ip.is_multicast or ip.is_reserved or ip.is_loopback or ip.is_link_local or ip.is_private or getattr(ip,'ipv4_mapped',None): raise FetchError('Non-public DNS address')
        if addr not in addresses: addresses.append(addr)
    if not addresses: raise FetchError('Empty DNS response')
    return addresses

class PinnedHTTPS(http.client.HTTPSConnection):
    def __init__(self,host,ip,timeout):
        super().__init__(host,443,timeout=timeout,context=ssl.create_default_context()); self.ip=ip
    def connect(self):
        sock=socket.create_connection((self.ip,self.port),self.timeout)
        try: self.sock=self._context.wrap_socket(sock,server_hostname=self.host)
        except Exception: sock.close(); raise

class PinnedHTTP(http.client.HTTPConnection):
    def __init__(self,host,ip,timeout):
        super().__init__(host,80,timeout=timeout); self.ip=ip
    def connect(self): self.sock=socket.create_connection((self.ip,self.port),self.timeout)

class Fetcher:
    def __init__(self,settings):
        self.settings=settings; self.cache={}; self.robots={}; self.robots_errors={}; self.last={}
    def _request(self,url,limit):
        u=urlsplit(url); port=443 if u.scheme=='https' else 80
        ips=public_addresses(u.hostname,port)
        for ip in ips[:2]:
            conn=(PinnedHTTPS if port==443 else PinnedHTTP)(u.hostname,ip,self.settings.http_timeout_seconds)
            try:
                conn.request('GET',u.path+('?' + u.query if u.query else ''),headers={'User-Agent':UA,'Accept':'application/rss+xml, application/atom+xml, application/json, text/html, text/plain, */*','Accept-Encoding':'gzip, identity','Connection':'close'})
                res=conn.getresponse(); headers={k.lower():v for k,v in res.getheaders()}
                if res.status in (301,302,303,307,308): return res.status,headers,b''
                if res.status!=200: return res.status,headers,b''
                encoding=headers.get('content-encoding','identity').strip().lower()
                if encoding not in ('identity','','gzip','x-gzip'): raise FetchError('Unsupported content encoding: '+encoding[:24])
                start=time.monotonic(); data=bytearray()
                while True:
                    if time.monotonic()-start>self.settings.http_timeout_seconds*2: raise FetchError('Read deadline exceeded')
                    block=res.read1(min(65536,limit+1-len(data)))
                    if not block: break
                    data.extend(block)
                    if len(data)>limit: raise FetchError('Response too large')
                if encoding in ('gzip','x-gzip'):
                    try:
                        with gzip.GzipFile(fileobj=io.BytesIO(data)) as zipped:
                            decoded=zipped.read(limit+1)
                    except (OSError,EOFError,ValueError) as exc: raise FetchError('Invalid gzip response') from exc
                    if len(decoded)>limit: raise FetchError('Decompressed response too large')
                    data=decoded
                return res.status,headers,bytes(data)
            except (OSError,http.client.HTTPException,ssl.SSLError): continue
            finally: conn.close()
        raise FetchError('Network request failed')
    def _robots_allowed(self,url):
        u=urlsplit(url); origin=f'{u.scheme}://{u.netloc}'
        if origin not in self.robots:
            try:
                target=origin+'/robots.txt'; seen=set()
                # Blogger/custom domains may redirect the robots resource.
                # Resolve safely, with the same public DNS/TLS protections.
                for _ in range(5):
                    if target in seen: raise FetchError('robots.txt redirect loop')
                    seen.add(target)
                    status,headers,body=self._request(target,250000)
                    if status not in (301,302,303,307,308): break
                    next_url=canonical_url(urljoin(target,headers.get('location','')))
                    if target.startswith('https:') and not next_url.startswith('https:'): raise FetchError('robots.txt HTTPS downgrade blocked')
                    target=next_url
                else: raise FetchError('robots.txt too many redirects')
                if status in (404,410): self.robots[origin]=True
                elif status==200:
                    text=body.decode('utf-8-sig','replace')
                    if re.search(r'<(?:!doctype\s+html|html\b|head\b|body\b)',text[:1000],re.I):
                        raise FetchError('robots.txt returned HTML, not robots policy')
                    robot=RobotFileParser(); robot.parse(text.splitlines()); self.robots[origin]=robot
                else: raise FetchError(f'robots.txt HTTP {status}')
            except FetchError as exc:
                self.robots[origin]=False; self.robots_errors[origin]=str(exc)[:150]
        rule=self.robots[origin]
        if isinstance(rule,bool): return rule
        return rule.can_fetch(UA,url)
    def get(self,url):
        url=canonical_url(url); initial=url
        if initial in self.cache: return self.cache[initial]
        for _ in range(5):
            if not self._robots_allowed(url):
                u=urlsplit(url); reason=self.robots_errors.get(f'{u.scheme}://{u.netloc}','explicit robots exclusion')
                raise FetchError('Robots policy unavailable or disallowed: '+reason)
            host=urlsplit(url).hostname
            rule=self.robots.get(f'{urlsplit(url).scheme}://{urlsplit(url).netloc}')
            interval=1
            if isinstance(rule,RobotFileParser):
                interval=max(interval,rule.crawl_delay(UA) or 0)
                rate=rule.request_rate(UA)
                if rate and rate.requests: interval=max(interval,rate.seconds/rate.requests)
            if interval>30: raise FetchError('Robots crawl interval exceeds run budget')
            gap=interval-(time.monotonic()-self.last.get(host,0))
            if gap>0: time.sleep(gap)
            self.last[host]=time.monotonic()
            try: status,headers,body=self._request(url,self.settings.max_page_bytes)
            except FetchError: raise
            if status in (301,302,303,307,308):
                target=canonical_url(urljoin(url,headers.get('location','')))
                if url.startswith('https:') and not target.startswith('https:'): raise FetchError('HTTPS downgrade blocked')
                url=target; continue
            if status in (500,502,503,504):
                time.sleep(2); status,headers,body=self._request(url,self.settings.max_page_bytes)
            if status!=200: raise FetchError(f'HTTP {status}')
            result=(url,body,headers); self.cache[initial]=result
            if len(self.cache)>60: self.cache.pop(next(iter(self.cache)))
            return result
        raise FetchError('Too many redirects')
