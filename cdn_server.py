# cdnlivetv -> TiviMate yerel çözücü (geil_server.py mantığıyla)
# Kurulum gerekmez, sadece Python 3 yeterli.
# Çalıştır:  python cdn_server.py
# TiviMate'e ekle:  http://<BILGISAYAR-IP>:8090/playlist.m3u   (IP'yi açılışta ekrana yazar)

import base64, json, re, socket, threading, time, urllib.parse, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PORT = 8090
PROXY = False   # kanal açılmazsa True yap: yayın da bu program üzerinden geçer

UA = 'Mozilla/5.0 (Linux; Android 15) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/149.0.0.0 Mobile Safari/537.36'
SITE = 'https://cdnlivetv.tv'
API = 'https://api.cdnlivetv.tv/api/v1/channels/?user=cdnlivetv&plan=free'
PLAYER = 'https://cdnlivetv.tv/api/v1/channels/player/'
HDRS = {'User-Agent': UA, 'Referer': SITE + '/', 'Origin': SITE, 'Accept': '*/*'}

cache, lock = {}, threading.Lock()


def get(url, accept='*/*'):
    req = urllib.request.Request(url, headers={**HDRS, 'Accept': accept})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.status, r.headers.get('Content-Type', ''), r.read()


def b64url(s):
    s = s.replace('-', '+').replace('_', '/')
    s += '=' * (-len(s) % 4)
    return base64.b64decode(s).decode('utf-8', 'replace')


def extract_stream(html):
    vars_ = dict(re.findall(r"var\s+(\w+)\s*=\s*'([A-Za-z0-9_\-+/=]*)'", html))
    src = re.search(r'source\s*:\s*\{\s*src\s*:\s*(\w+)', html)
    src = src.group(1) if src else None
    exprs = re.findall(r'var\s+(\w+)\s*=\s*((?:\w+\(\w+\)\s*\+?\s*){3,});', html)
    expr = next((e for e in exprs if e[0] == src), exprs[0] if exprs else None)
    if expr:
        args = re.findall(r'\w+\((\w+)\)', expr[1])
        if all(a in vars_ for a in args):
            url = ''.join(b64url(vars_[a]) for a in args)
            if re.match(r'https?://.+\.m3u8', url):
                return url
    m = re.search(r'https?://[^"\'\s]+\.m3u8[^"\'\s]*', html)
    return m.group(0) if m else None


def token_expiry(url):
    try:
        tok = urllib.parse.parse_qs(urllib.parse.urlparse(url).query)['token'][0]
        return int(b64url(tok).split(':')[1]) / 1000
    except Exception:
        return 0


def resolve(name):
    with lock:
        c = cache.get(name)
        if c and c[1] > time.time() + 600:
            return c[0]
    q = urllib.parse.urlencode({'name': name, 'code': '', 'user': 'cdnlivetv', 'plan': 'free'})
    st, _, body = get(PLAYER + '?' + q, 'text/html')
    url = extract_stream(body.decode('utf-8', 'replace'))
    if not url:
        raise RuntimeError('yayın linki bulunamadı (kanal kapalı olabilir)')
    with lock:
        cache[name] = (url, token_expiry(url) or time.time() + 1800)
    return url


# ---------- liste ----------
CC = {'DK':'DK','SE':'SE','DE':'DE','FI':'FI','AT':'AT','UK':'UK','US':'US','KSA':'ARAP','RU':'RU','CA':'CA','ES':'ES','PL':'PL','TR':'TR','NL':'NL','PT':'PT','RO':'RO','FR':'FR','LAM':'LATAM','BE':'BE','BR':'BR','ARG':'ARG','UY':'UY','MX':'MX','AU':'AU','NZ':'NZ','BG':'BG','GR':'GR','CY':'CY','IL':'IL'}
SPORT = re.compile(r'sport|spor|espn|dazn|bein|eurosport|tnt sports|golf|tennis|cricket|nba|nfl|nhl|mlb|wwe|laliga|la liga|f1|deportes|teledeporte|tsn|rds|tva|match|benfica|porto|canal 11|ziggo|eleven|polsat sport|tvp sport|digi|prima sport|diema|max sport|ring|cosmote|cytavision|one \d|combate|premiere|tyc|tudn|golazo|marquee|msg|nesn|masn|monumental|willow|altitude|stan|astro|red bull|sportnet|space city|yes network|chsn|canal\+ (foot|premier|sport|live)|rmc|premier sports|viaplay|v sport|tv2 sport|tv3 sport|tv3 max|sportkanalen|sportdigital|bundesliga|abu dhabi|starz play|trt 3|vtv plus', re.I)


def group_of(nm):
    if nm.startswith('MLB |'):
        return 'US', nm.replace('MLB |', 'MLB:')
    t = nm.split()
    for i in range(1, len(t)):
        if t[i] in CC:
            return CC[t[i]], ' '.join(t[:i] + t[i+1:])
    if re.match(r'(Teledeporte|Movistar|DAZN F1|DAZN La Liga)', nm):
        return 'ES', nm
    if nm.startswith('ASTRO'):
        return 'ASYA', nm
    return 'ARAP', nm


def build_playlist(host):
    _, _, body = get(API, 'application/json')
    groups = {}
    for c in json.loads(body)['channels']:
        nm = c['name'].strip()
        cc, core = group_of(nm)
        vip = core.startswith('VIP ')
        core = re.sub(r'^VIP\s+', '', core)
        core = re.sub(r'\[.*?\]', '', core)
        core = re.sub(r'\b(FHD|UHD|HD|SD|4K)\b', '', core, flags=re.I)
        core = re.sub(r'\s+', ' ', core).strip(' .')
        if cc == 'TR':
            g = 'TR | ' + ('ULUSAL' if re.fullmatch(r'TRT [12]', core) else 'SPOR')
        else:
            g = f"{cc} | {'SPOR' if SPORT.search(nm) else 'GENEL'}"
        if vip:
            g += ' VİP'
        logo = f' tvg-logo="{c["image"]}"' if c.get('image') else ''
        link = f'http://{host}/play?name={urllib.parse.quote(nm)}'
        kapali = c.get('status') == 'offline'
        if kapali:   # kapalı kanallar en alttaki KAPALI grubuna, hangi gruptan geldiği adında yazar
            groups.setdefault('KAPALI', []).append((g, f'#EXTINF:-1 tvg-name="{core}"{logo} group-title="KAPALI",{core} ({g})\n{link}'))
        else:
            groups.setdefault(g, []).append(f'#EXTINF:-1 tvg-name="{core}"{logo} group-title="{g}",{core}\n{link}')
    order = ['TR | ULUSAL', 'TR | SPOR'] + sorted(k for k in groups if not k.startswith('TR |') and k != 'KAPALI')
    kap = [x for _, x in sorted(groups.get('KAPALI', []), key=lambda t: (not t[0].startswith('TR |'), t[0]))]
    return '#EXTM3U\n' + '\n'.join([x for k in order if k in groups for x in groups[k]] + kap) + '\n'


# ---------- sunucu ----------
class H(BaseHTTPRequestHandler):
    def send(self, code, body, ctype='text/plain; charset=utf-8', extra=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != 'HEAD':
            self.wfile.write(body)

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = urllib.parse.parse_qs(u.query)
        host = self.headers.get('Host') or f'{local_ip()}:{PORT}'
        try:
            if u.path in ('/', '/playlist.m3u'):
                return self.send(200, build_playlist(host), 'audio/x-mpegurl; charset=utf-8')
            if u.path == '/play':
                name = q.get('name', [''])[0]
                stream = resolve(name)
                print(time.strftime('%H:%M:%S'), 'açılıyor:', name)
                if not PROXY:
                    return self.send(302, '', extra={'Location': stream})
                return self.proxy(stream, host)
            if u.path == '/p':
                return self.proxy(q['u'][0], host)
            if u.path == '/debug':
                name = q.get('name', ['TRT Spor FHD TR'])[0]
                url = resolve(name)
                st, _, b = get(url)
                return self.send(200, f'kanal: {name}\nlink: {url}\nm3u8 status: {st}\n{b[:300].decode("utf-8", "replace")}')
            self.send(404, 'yok')
        except Exception as e:
            print(time.strftime('%H:%M:%S'), 'HATA:', u.path, e)
            self.send(502, f'hata: {e}')

    def proxy(self, target, host):
        if not re.match(r'https://([a-z0-9-]+\.)*cdnlivetv\.tv/', target):
            return self.send(403, 'izin yok')
        st, ct, body = get(target)
        if 'mpegurl' in ct.lower() or '.m3u8' in target:
            base = target
            def wrap(x):
                return f'http://{host}/p?u=' + urllib.parse.quote(urllib.parse.urljoin(base, x), safe='')
            lines = []
            for line in body.decode('utf-8', 'replace').split('\n'):
                t = line.strip()
                if t and not t.startswith('#'):
                    line = wrap(t)
                else:
                    line = re.sub(r'URI="([^"]+)"', lambda m: f'URI="{wrap(m.group(1))}"', line)
                lines.append(line)
            return self.send(200, '\n'.join(lines), 'application/vnd.apple.mpegurl')
        self.send(200, body, ct or 'video/mp2t')

    def log_message(self, *a):
        pass


def local_ip():
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(('8.8.8.8', 80))
        return s.getsockname()[0]
    except Exception:
        return '127.0.0.1'
    finally:
        s.close()


if __name__ == '__main__':
    ip = local_ip()
    print('cdnlivetv çözücü çalışıyor')
    print(f'TiviMate\'e bu adresi ekle:  http://{ip}:{PORT}/playlist.m3u')
    print(f'Test için tarayıcıda aç:    http://{ip}:{PORT}/debug')
    print('Kapatmak için bu pencereyi kapat.\n')
    ThreadingHTTPServer(('0.0.0.0', PORT), H).serve_forever()
