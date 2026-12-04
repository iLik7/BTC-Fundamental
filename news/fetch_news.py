#!/usr/bin/env python3
"""Ambil RSS/Atom dari news/sources.json -> tulis news.json (dipakai tab News).
Stdlib saja. Jalan di GitHub Action tiap 20 menit; sumber yang gagal dicatat, tidak bikin crash."""
import json, re, sys, html, time, pathlib, concurrent.futures as cf
import urllib.request, urllib.error, xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone

R = pathlib.Path(__file__).parent
CFG = json.loads((R / 'sources.json').read_text())
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else 'news.json')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36 BTCHubNews/1.0'
MAX_AGE_H = 72          # berita
MAX_AGE_CT_H = 24 * 21  # tulisan CT/riset jarang update -> jendela 3 minggu
PER_SOURCE = 40         # biar Google News ga nguasain feed
NOW = time.time()

BTC_RE = re.compile(r'\b(bitcoin|btc|sats?|satoshi|saylor|microstrategy|strategy inc|mstr|lightning network|halving|hashrate|miners?|mining|ibit|fbtc|spot etf|etf flows?|blackrock|fidelity|ordinals|taproot|segwit|mempool|bip-?\d+|el salvador|strategic reserve|bitcoin reserve)\b', re.I)
TAGS = [
    ('ETF',      r'\betfs?\b|ibit|fbtc|gbtc|blackrock|fidelity|inflows?|outflows?|balchunas|seyffart'),
    ('Macro',    r'\bfed\b|fomc|powell|rate (cut|hike)|inflation|\bcpi\b|\bpce\b|treasur|yields?|dollar|\bdxy\b|liquidity|recession|tariff|jobs report|payrolls'),
    ('Regulasi', r'\bsec\b|cftc|regulat|congress|senate|bill\b|lawsuit|court|ban\b|tax|stablecoin act|clarity act|reserve'),
    ('Treasury', r'saylor|microstrategy|strategy|mstr|treasury compan|corporate|metaplanet|buys? \d|acquire|holdings'),
    ('Mining',   r'\bmin(er|ers|ing)\b|hashrate|hash rate|difficulty|hashprice'),
    ('On-chain', r'on-?chain|glassnode|cryptoquant|whale|long-term holders?|\blth\b|\bsth\b|realized|mvrv|exchange reserves?|utxo'),
    ('Dev',      r'\bbip\b|bip-?\d|core|taproot|lightning|op_cat|covenant|soft ?fork|quantum|optech|mempool|ordinals|opreturn|op_return|knots'),
    ('Harga',    r'price|rall(y|ies)|surge|plunge|dump|pump|all-time high|\bath\b|\$\d{2,3}[,.]?\d*k|liquidat|short squeeze|correction|crash'),
]
TAGS = [(t, re.compile(p, re.I)) for t, p in TAGS]
STOP = set('the a an of to in on for and or is are as at by with from its it this that be has have was will after over amid into new says say us bitcoin btc crypto'.split())

def get(url, timeout=20, tries=2):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/rss+xml, application/atom+xml, application/xml, text/xml, */*'})
    for n in range(tries):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code in (429, 502, 503) and n + 1 < tries: time.sleep(6); continue
            raise

def strip(s, n=None):
    s = html.unescape(re.sub(r'<[^>]+>', ' ', s or ''))
    s = re.sub(r'\s+', ' ', s).strip()
    return (s[:n].rsplit(' ', 1)[0] + '…') if n and len(s) > n else s

def ts(s):
    if not s: return None
    s = s.strip()
    try: return parsedate_to_datetime(s).timestamp()
    except Exception: pass
    try: return datetime.fromisoformat(s.replace('Z', '+00:00')).timestamp()
    except Exception: return None

def local(tag): return tag.rsplit('}', 1)[-1]

def parse(raw):
    """RSS 2.0 / Atom -> list of dict(title, link, date, summary, author)."""
    root = ET.fromstring(raw)
    out = []
    for it in root.iter():
        if local(it.tag) not in ('item', 'entry'): continue
        d = {}
        for c in it:
            k = local(c.tag)
            if k == 'title': d['title'] = c.text or ''
            elif k == 'link':
                href = c.get('href')
                if href and c.get('rel', 'alternate') == 'alternate': d['link'] = href
                elif c.text and 'link' not in d: d['link'] = c.text.strip()
            elif k in ('pubDate', 'published', 'updated', 'date') and 'date' not in d: d['date'] = c.text
            elif k in ('description', 'summary') and 'summary' not in d: d['summary'] = c.text or ''
            elif k == 'encoded' and not d.get('summary'): d['summary'] = c.text or ''
            elif k in ('creator', 'author'):
                nm = c.find('{http://www.w3.org/2005/Atom}name')
                d['author'] = (nm.text if nm is not None else c.text) or ''
            elif k == 'source' and c.text: d['src2'] = c.text
        if d.get('title') and d.get('link'): out.append(d)
    return out

def norm_tokens(t):
    return {w for w in re.findall(r'[a-z0-9$]+', t.lower()) if w not in STOP and len(w) > 2}

def fetch_feed(f):
    t0 = time.time()
    try:
        items = parse(get(f['url']))
    except Exception as e:
        return f, [], f'{type(e).__name__}: {str(e)[:80]}', time.time() - t0
    res = []
    for d in items:
        title = strip(d['title'])
        summ = strip(d.get('summary', ''), 260)
        when = ts(d.get('date')) or NOW
        if NOW - when > (MAX_AGE_CT_H if f['kind'] == 'ct' else MAX_AGE_H) * 3600: continue
        if not f.get('btc_only') and not BTC_RE.search(title + ' ' + summ): continue
        src = f['name']
        if f['name'] == 'Google News':  # judul "Headline - Publisher"
            m = re.match(r'(.*) - ([^-]+)$', title)
            if m: title, src = m.group(1).strip(), (d.get('src2') or m.group(2)).strip() + ' (GN)'
            summ = ''
        res.append({'t': title, 'u': d['link'], 's': src, 'k': f['kind'], 'ts': int(when),
                    'x': summ, 'by': f.get('who') or strip(d.get('author', ''))[:40]})
    res.sort(key=lambda i: -i['ts'])
    return f, res[:PER_SOURCE], None, time.time() - t0

def fetch_nitter():
    """Coba mirror X (Nitter). Kebanyakan instance mati/blokir RSS -> wajar kalau 0."""
    accts = CFG.get('ct_accounts', [])
    alive, status = [], {}
    for inst in CFG.get('nitter_instances', []):
        try:
            items = parse(get(f"{inst}/{accts[0]['h']}/rss", timeout=12))
            if items: alive.append(inst)
            status[inst] = f'ok ({len(items)})' if items else 'kosong'
        except Exception as e:
            status[inst] = f'{type(e).__name__}'
        if alive: break
    out = []
    if not alive: return out, status
    inst = alive[0]
    def one(a):
        try: return a, parse(get(f"{inst}/{a['h']}/rss", timeout=12))
        except Exception: return a, []
    with cf.ThreadPoolExecutor(6) as ex:
        for a, items in ex.map(one, accts):
            for d in items[:15]:
                when = ts(d.get('date')) or NOW
                if NOW - when > MAX_AGE_H * 3600: continue
                title = strip(d.get('summary') or d['title'], 280)
                link = re.sub(r'^https?://[^/]+', 'https://x.com', d['link']).split('#')[0]
                out.append({'t': title, 'u': link, 's': 'X', 'k': 'x', 'ts': int(when), 'x': '', 'by': '@' + a['h']})
    return out, status

def main():
    items, sources = [], []
    with cf.ThreadPoolExecutor(8) as ex:
        for f, res, err, dt in ex.map(fetch_feed, CFG['feeds']):
            sources.append({'name': f['name'], 'kind': f['kind'], 'ok': err is None, 'n': len(res), 'err': err})
            items += res
    xs, nstat = fetch_nitter()
    items += xs
    sources.append({'name': 'X via Nitter', 'kind': 'x', 'ok': bool(xs), 'n': len(xs), 'err': None if xs else 'semua instance mati / RSS diblokir', 'detail': nstat})

    # dedupe link + judul mirip
    seen, uniq = set(), []
    for it in sorted(items, key=lambda i: -i['ts']):
        key = re.sub(r'[?#].*$', '', it['u']).rstrip('/').lower()
        tk = re.sub(r'\W+', '', it['t'].lower())[:80]
        if key in seen or tk in seen: continue
        seen.update((key, tk)); uniq.append(it)

    # tag + "hot" = berapa sumber lain yang bahas berita mirip (Jaccard token judul)
    toks = [norm_tokens(i['t']) for i in uniq]
    for i, it in enumerate(uniq):
        txt = it['t'] + ' ' + it['x']
        it['tg'] = [t for t, rx in TAGS if rx.search(txt)][:3]
        if it['k'] in ('news',):
            srcs = {uniq[j]['s'] for j in range(len(uniq)) if j != i and uniq[j]['k'] == 'news' and toks[i] and toks[j]
                    and len(toks[i] & toks[j]) / len(toks[i] | toks[j]) >= 0.34}
            srcs.discard(it['s'])
            it['h'] = len(srcs)
        else:
            it['h'] = 0
    uniq = uniq[:400]
    data = {'updated': int(NOW), 'items': uniq, 'sources': sources,
            'ct': CFG.get('ct_accounts', [])}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')))
    ok = sum(s['ok'] for s in sources)
    print(f'{len(uniq)} item, {ok}/{len(sources)} sumber ok')
    for s in sources: print(('  OK  ' if s['ok'] else '  ERR ') + f"{s['name']}: {s['n']} {s['err'] or ''}")

if __name__ == '__main__':
    main()
