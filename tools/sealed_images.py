"""Base d'images des produits scellés (displays, ETB, bundles, tins, coffrets…).
Liste : recherche PokéWallet (product_type « sealed », secret POKEWALLET_KEY, ~40 requêtes).
Images : CDN public TCGplayer (sans quota), réduites en WebP 300 px dans vendor/sealed/<id>.webp.
Index : vendor/sealed.json = [{i: id TCGplayer, n: nom, s: extension}], lu par l'appli (fiche article > 🔎 Image du produit)."""
import io, json, os, re, sys, time
import requests
from PIL import Image

PW = 'https://api.pokewallet.io'
KEY = os.environ.get('POKEWALLET_KEY', '').strip()
OUT, DIR = 'vendor/sealed.json', 'vendor/sealed'
BUDGET = int(sys.argv[sys.argv.index('--budget') + 1]) if '--budget' in sys.argv else 80
QUERIES = ['Booster Box', 'Display', 'Elite Trainer Box', 'Booster Bundle', 'Booster Pack', 'Sleeved Booster', 'Blister',
           'Tin', 'Collection', 'Premium', 'Build & Battle', 'Theme Deck', 'Box']
SKIP = re.compile(r'\b(case|code card|digital)\b', re.I)
used = 0


def pw(path, params):
    global used
    if used >= BUDGET:
        return None
    used += 1
    for i in range(3):
        r = requests.get(PW + path, params=params, headers={'X-API-Key': KEY}, timeout=60)
        if r.status_code == 429:
            print('quota PokéWallet atteint'); used = BUDGET; return None
        if r.status_code >= 500 and i < 2:
            time.sleep(3 + 5 * i); continue
        r.raise_for_status()
        return r.json()


def main():
    try:
        db = {str(x['i']): x for x in json.load(open(OUT))}
    except FileNotFoundError:
        db = {}
    if KEY:
        for q in QUERIES:
            page = 1
            while True:
                j = pw('/search', {'q': q, 'limit': 100, 'page': page})
                if not j:
                    break
                for c in j.get('results') or []:
                    info = c.get('card_info') or {}
                    m = re.search(r'/product/(\d+)', str((c.get('tcgplayer') or {}).get('url') or ''))
                    if info.get('product_type') != 'sealed' or not m or SKIP.search(str(info.get('name') or '')):
                        continue
                    db.setdefault(m.group(1), {'i': int(m.group(1)), 'n': info.get('name') or '', 's': info.get('set_name') or ''})
                pg = j.get('pagination') or {}
                if page >= int(pg.get('total_pages') or 1):
                    break
                page += 1
        print(f'{used} requêtes PokéWallet, {len(db)} produits')
    os.makedirs(DIR, exist_ok=True)
    s = requests.Session(); s.headers['User-Agent'] = 'Mozilla/5.0'
    ok = 0
    for k, x in list(db.items()):
        f = f'{DIR}/{k}.webp'
        if os.path.exists(f) or x.get('no'):
            continue
        try:
            r = s.get(f'https://tcgplayer-cdn.tcgplayer.com/product/{k}_in_400x400.jpg', timeout=30)
            if r.status_code == 404:
                x['no'] = 1; continue
            r.raise_for_status()
            im = Image.open(io.BytesIO(r.content)).convert('RGB')
            im.thumbnail((300, 300))
            im.save(f, 'WEBP', quality=72, method=6); ok += 1
        except Exception as e:
            print('image', k, e)
    out = sorted((x for x in db.values()), key=lambda x: (x['s'], x['n']))
    json.dump(out, open(OUT, 'w'), ensure_ascii=False, separators=(',', ':'))
    print(f'{ok} images ajoutées, {sum(1 for x in out if not x.get("no"))} produits avec image')


main()
