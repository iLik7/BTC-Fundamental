#!/usr/bin/env python3
"""Ambil RSS/Atom dari news/sources.json -> tulis news.json (dipakai tab News): item + koin + sentimen bull/bear.
Stdlib saja. Jalan di GitHub Action tiap 20 menit; sumber yang gagal dicatat, tidak bikin crash."""
import json, re, sys, html, time, pathlib, concurrent.futures as cf
import urllib.request, urllib.error, xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from datetime import datetime, timezone

R = pathlib.Path(__file__).parent
CFG = json.loads((R / 'sources.json').read_text())
OUT = pathlib.Path(sys.argv[1] if len(sys.argv) > 1 else 'news.json')
UA = 'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36 BTCHubNews/1.0'
MAX_AGE_H = 72          # berita (feed 'maxh' bisa override, mis. SPX6900 yang jarang diberitain)
MAX_AGE_CT_H = 24 * 21  # tulisan CT/riset jarang update -> jendela 3 minggu
PER_SOURCE = 40         # biar Google News ga nguasain feed
NOW = time.time()

CRYPTO_RE = re.compile(r'\b(bitcoin|btc|crypto|ethereum|eth|solana|hyperliquid|spx6900|stablecoin|blockchain|defi|altcoin|token|saylor|microstrategy|mstr|etf|halving|miners?|mining|lightning network|satoshi)\b', re.I)

# Deteksi koin. Fokus: BTC, ETH, SOL, HYPE, SPX (= SPX6900, BUKAN S&P 500). Koin lain tetap dihitung.
COINS = [
    ('BTC',  r'bitcoin|\bbtc\b|\$btc|\bsats\b|satoshi|saylor|microstrategy|\bmstr\b|\bibit\b|halving|lightning network'),
    ('ETH',  r'ethereum|\beth\b|\$eth|\bether\b|vitalik|buterin|\betha\b'),
    ('SOL',  r'solana|\bsol\b|\$sol\b'),
    ('HYPE', r'hyperliquid|\$hype\b|\bhype (token|price|coin)|\bhyperevm\b'),
    ('SPX',  r'spx6900|spx 6900|\$spx\b|murad mahmudov|mustopmurad|muststopmurad'),
    ('XRP',  r'\bxrp\b|ripple'), ('BNB', r'\bbnb\b|binance coin'), ('DOGE', r'dogecoin|\bdoge\b'),
    ('ADA',  r'cardano|\bada\b'), ('TRX', r'\btron\b|\btrx\b'), ('LINK', r'chainlink|\blink token'),
    ('AVAX', r'avalanche|\bavax\b'), ('SUI', r'\bsui\b'), ('TON', r'toncoin|\bton\b network|telegram open network|\$ton\b'),
    ('PEPE', r'\bpepe\b'), ('SHIB', r'shiba inu|\bshib\b'), ('LTC', r'litecoin|\bltc\b'),
    ('DOT',  r'polkadot|\bdot\b token'), ('NEAR', r'\bnear protocol|\$near\b'), ('APT', r'aptos'),
    ('ARB',  r'arbitrum|\barb\b'), ('OP', r'optimism'), ('TAO', r'bittensor|\btao\b'),
    ('ENA',  r'ethena|\bena\b|\busde\b'), ('ONDO', r'\bondo\b'), ('WIF', r'dogwifhat|\bwif\b'),
    ('BONK', r'\bbonk\b'), ('TRUMP', r'\$trump|trump (meme ?)?coin|official trump'), ('XLM', r'stellar|\bxlm\b'),
    ('HBAR', r'hedera|\bhbar\b'), ('BCH', r'bitcoin cash|\bbch\b'), ('UNI', r'uniswap|\buni\b token'),
    ('AAVE', r'\baave\b'), ('XMR', r'monero|\bxmr\b'), ('ZEC', r'zcash|\bzec\b'), ('JUP', r'jupiter exchange|\bjup\b'),
    ('PENGU', r'pudgy|\bpengu\b'), ('FARTCOIN', r'fartcoin'), ('VIRTUAL', r'virtuals protocol'), ('PUMP', r'pump\.fun|\$pump\b'),
    ('USDT', r'tether|\busdt\b'), ('USDC', r'\busdc\b|circle internet'), ('WLD', r'worldcoin|\bwld\b'), ('KAS', r'kaspa'),
]
COINS = [(c, re.compile(p, re.I)) for c, p in COINS]

# Sentimen otomatis (kata kunci di judul + ringkasan). Kasar, tapi transparan.
BULL = re.compile(r'\b(surg\w*|soar\w*|rall(y|ies|ied)|jump\w*|gain\w*|ris(e|es|ing)|climb\w*|record high|all-time high|new high|\bath\b|break(s|ing)? out|breakout|inflows?|approv\w*|adopt\w*|accumulat\w*|buys?|bought|bullish|rebound\w*|recover\w*|upgrade\w*|launch\w*|partner\w*|outperform\w*|pump\w*|green|higher|beats?|reclaim\w*|spik\w*|boost\w*|wins?|integrat\w*|listing|lists|strategic reserve|uptrend|squeeze)\b', re.I)
BEAR = re.compile(r'\b(fall\w*|fell|drop\w*|plung\w*|crash\w*|slump\w*|tumbl\w*|sink\w*|sank|slip\w*|slid\w*|declin\w*|dump\w*|outflows?|sell-?off|liquidat\w*|hack\w*|exploit\w*|stolen|drain\w*|lawsuit|sues?|sued|bans?|banned|reject\w*|delay\w*|bearish|fears?|warn\w*|collaps\w*|fraud|probe|investigat\w*|lower|loss(es)?|weak\w*|scare|worr\w*|concern\w*|slid(e|es)?|bleed\w*|capitulat\w*|downtrend|risk-off|rug|scam|delist\w*|halt\w*|lows?|bottom\w*)\b', re.I)

JUNK_SRC = re.compile(r'^(bybit|binance|coinmarketcap|coingecko|kraken|okx|coinbase|crypto\.com|kucoin|gate\.io|mexc|bitget|htx|coinstats|coincodex|investing\.com|tradingview|livecoinwatch|cryptorank)\b', re.I)
JUNK_T = re.compile(r'^convert \d|price today|live price|price chart|to usd\b.*converter|price prediction 20\d\d', re.I)

# "Penting": peristiwa yang biasanya gerakin harga. Kata kunci + dibahas >=3 sumber.
IMPORTANT = re.compile(r'\b(hack(ed)?|exploit(ed)?|stolen|drained|breach|etf (approv\w*|reject\w*|launch\w*|filing)|approves? .*etf|sec (sues|charges|approv\w*|drops)|fomc|rate (cut|hike|decision)|fed (cuts|hikes|holds)|cpi (report|data)|listing on (binance|coinbase|upbit|robinhood)|(binance|coinbase|upbit|robinhood) (to )?lists?|delist\w*|liquidat\w* (of )?\$\d|\$\d+(\.\d+)? ?(billion|b\b)|bankrupt\w*|insolv\w*|arrest\w*|halt(s|ed)? (withdrawals|trading)|depeg\w*|executive order|strategic (bitcoin )?reserve|signed into law|all-time high|record high|flash crash)\b', re.I)

def coins_of(txt):
    return [c for c, rx in COINS if rx.search(txt)][:6]

def sentiment(txt):
    b, r = len(BULL.findall(txt)), len(BEAR.findall(txt))
    return 1 if b > r else -1 if r > b else 0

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
        if NOW - when > f.get('maxh', MAX_AGE_CT_H if f['kind'] == 'ct' else MAX_AGE_H) * 3600: continue
        if f.get('filter') and not CRYPTO_RE.search(title + ' ' + summ): continue
        if f.get('must') and not re.search(f['must'], title + ' ' + summ, re.I): continue
        src = f['name']
        if f.get('gn'):  # judul "Headline - Publisher"
            m = re.match(r'(.*) - ([^-]+)$', title)
            if m: title, src = m.group(1).strip(), (d.get('src2') or m.group(2)).strip() + ' (GN)'
            if JUNK_SRC.search(src) or JUNK_T.search(title): continue  # halaman harga/konversi exchange, bukan berita
            summ = ''
        res.append({'t': title, 'u': d['link'], 's': src, 'k': f['kind'], 'ts': int(when),
                    'x': summ, 'by': f.get('who') or strip(d.get('author', ''))[:40]})
    res.sort(key=lambda i: -i['ts'])
    return f, res[:f.get('cap', PER_SOURCE)], None, time.time() - t0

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
        it['c'] = coins_of(txt)
        it['se'] = sentiment(it['t']) or sentiment(txt)  # judul dulu, ringkasan buat tie-break
        imp = bool(IMPORTANT.search(it['t']))
        if it['k'] in ('news',):
            srcs = {uniq[j]['s'] for j in range(len(uniq)) if j != i and uniq[j]['k'] == 'news' and toks[i] and toks[j]
                    and len(toks[i] & toks[j]) / len(toks[i] | toks[j]) >= 0.34}
            srcs.discard(it['s'])
            it['h'] = len(srcs)
        else:
            it['h'] = 0
        it['im'] = 1 if (imp or it['h'] >= 3) else 0
    uniq = uniq[:600]
    data = {'updated': int(NOW), 'items': uniq, 'sources': sources,
            'ct': CFG.get('ct_accounts', []), 'focus': CFG.get('focus', [])}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(',', ':')))
    ok = sum(s['ok'] for s in sources)
    print(f'{len(uniq)} item, {ok}/{len(sources)} sumber ok')
    for s in sources: print(('  OK  ' if s['ok'] else '  ERR ') + f"{s['name']}: {s['n']} {s['err'] or ''}")

if __name__ == '__main__':
    main()
