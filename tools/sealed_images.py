"""Base d'images des produits scellés (displays, ETB, bundles, tins, coffrets…).
Liste : recherche PokéWallet (product_type « sealed », secret POKEWALLET_KEY), mots-clés puis extension par extension,
reprise d'un passage à l'autre (vendor/sealed-state.json) ; liste refaite quand tout est passé.
Images : CDN public TCGplayer (sans quota), réduites en WebP 300 px dans vendor/sealed/<id>.webp.
Index : vendor/sealed.json = [{i: id TCGplayer, n: nom, s: extension}], lu par l'appli (fiche article > 🔎 Image du produit)."""
import io, json, os, re, sys, time
import requests
from PIL import Image
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pw_quota  # noqa: E402

PW = 'https://api.pokewallet.io'
KEY = os.environ.get('POKEWALLET_KEY', '').strip()
OUT, DIR, STATE = 'vendor/sealed.json', 'vendor/sealed', 'vendor/sealed-state.json'
BUDGET = int(sys.argv[sys.argv.index('--budget') + 1]) if '--budget' in sys.argv else 80
QUERIES = ['Hidden Fates', 'Premium Powers', 'Booster Box', 'Display', 'Elite Trainer Box', 'Booster Bundle', 'Booster Pack', 'Sleeved Booster', 'Blister',
           'Tin', 'Collection', 'Premium', 'Build & Battle', 'Theme Deck', 'Box']
SKIP = re.compile(r'\b(case|code card|digital)\b', re.I)
used = 0


def pw(path, params=None):
    global used
    if used >= BUDGET or not pw_quota.disponible():
        return None
    used += 1
    for i in range(3):
        pw_quota.noter()
        r = requests.get(PW + path, params=params, headers={'X-API-Key': KEY}, timeout=60)
        pw_quota.reponse(r.status_code)
        if used == 1:   # en-têtes de quota éventuels, pour vérification dans le journal
            print('en-têtes :', {k: v for k, v in r.headers.items() if 'limit' in k.lower() or 'quota' in k.lower() or 'retry' in k.lower()})
        if r.status_code == 429:
            print('quota PokéWallet atteint'); used = BUDGET; return None
        if r.status_code >= 500 and i < 2:
            time.sleep(3 + 5 * i); continue
        r.raise_for_status()
        return r.json()


def hist(im):
    """Histogramme couleur 52 cases (12 teintes x 2 saturations x 2 luminosités + 4 gris), fond blanc ignoré,
    racine carrée (Hellinger) sur 0-255, en base64. Doit rester identique à sealedHist (index.html)."""
    import base64
    import numpy as np
    a = np.asarray(im.convert('RGB').resize((48, 48), Image.BILINEAR), dtype=np.float32) / 255
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx, mn = a.max(-1), a.min(-1)
    v, d = mx, mx - mn
    sat = np.where(mx > 0, d / np.maximum(mx, 1e-6), 0)
    h = np.zeros_like(mx)
    m = d > 1e-6
    rr, gg, bb = (mx == r) & m, (mx == g) & m & (mx != r), (mx == b) & m & (mx != r) & (mx != g)
    h[rr] = ((g - b)[rr] / d[rr]) % 6
    h[gg] = (b - r)[gg] / d[gg] + 2
    h[bb] = (r - g)[bb] / d[bb] + 4
    h = h * 60
    keep = ~((v > 0.92) & (sat < 0.08))
    gray = (sat < 0.2) | (v < 0.15)
    idx = np.where(gray, 48 + np.minimum(3, (v * 4).astype(int)),
                   np.minimum(11, (h / 30).astype(int)) * 4 + (sat >= 0.55) * 2 + (v >= 0.55))
    cnt = np.bincount(idx[keep].ravel(), minlength=52).astype(np.float64)
    if cnt.sum():
        cnt /= cnt.sum()
    return base64.b64encode(np.round(np.sqrt(cnt) * 255).astype(np.uint8).tobytes()).decode()


def main():
    try:
        db = {str(x['i']): x for x in json.load(open(OUT))}
    except FileNotFoundError:
        db = {}
    try:
        st = json.load(open(STATE))
    except FileNotFoundError:
        st = {'todo': None, 'done': []}
    if KEY:
        pw_quota.charger()
        global BUDGET
        if pw_quota.plan == 'pro':
            BUDGET = 10 ** 6   # plan Pro : plus besoin de laisser la priorité aux images JP
        # Recherche extension par extension (toutes les langues sauf JP) : reprise là où le passage précédent s'est arrêté
        if not st['todo'] and time.time() - st.get('fini', 0) < 7 * 86400:
            print('liste à jour (refaite chaque semaine)'); st['todo'] = []
        elif not st['todo']:
            sets = (pw('/sets') or {}).get('data') or []
            st['todo'] = QUERIES + sorted({x.get('name') for x in sets if x.get('language') != 'jap' and x.get('name')})
            st['done'] = []
        while st['todo'] and used < BUDGET:
            q, page, ok = st['todo'][0], 1, True
            while True:
                j = pw('/search', {'q': q, 'limit': 100, 'page': page})
                if not j:
                    ok = False; break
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
            if not ok:
                break
            st['done'].append(st['todo'].pop(0))
        if not st['todo'] and st['done']:
            st['fini'], st['done'] = int(time.time()), []
        json.dump(st, open(STATE, 'w'), ensure_ascii=False, indent=0)
        pw_quota.sauver()
        print(f'reste {len(st["todo"])} recherches')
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
    # Empreinte couleur de chaque image (même calcul que sealedHist dans index.html) pour le scanner de scellé
    for k, x in db.items():
        f = f'{DIR}/{k}.webp'
        if 'h' not in x and os.path.exists(f):
            try:
                x['h'] = hist(Image.open(f))
            except Exception as e:
                print('empreinte', k, e)
    out = sorted((x for x in db.values()), key=lambda x: (x['s'], x['n']))
    json.dump(out, open(OUT, 'w'), ensure_ascii=False, separators=(',', ':'))
    print(f'{ok} images ajoutées, {sum(1 for x in out if not x.get("no"))} produits avec image')


main()
