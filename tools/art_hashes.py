"""Empreintes des illustrations des cartes (reconnaissance par l'image dans l'appli).

Pour chaque carte TCGdex (en, fr, ja) qui a une image, calcule une empreinte de 128 bits de son
illustration (dHash horizontal + vertical, 8x8) et l'écrit dans vendor/hashes.json.
Le calcul doit rester identique à artHash() dans index.html.
Incrémental : les cartes déjà présentes dans le fichier ne sont pas re-téléchargées.
Usage : python tools/art_hashes.py [--selftest N]
"""
import base64, io, json, random, sys, time
from concurrent.futures import ThreadPoolExecutor

import numpy as np
import requests
import urllib3

urllib3.disable_warnings(urllib3.exceptions.InsecureRequestWarning)
from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

OUT = 'vendor/hashes.json'
API = 'https://api.tcgdex.net/v2/'
UA = {'User-Agent': 'card-collector-hashes/1.0'}
# Zone de l'illustration, en fraction de la carte (identique à ART dans index.html)
X0, Y0, X1, Y1 = 0.10, 0.12, 0.90, 0.50


def get(url, tries=4):
    for i in range(tries):
        try:
            try:
                r = requests.get(url, headers=UA, timeout=30)
            except requests.exceptions.SSLError as e:
                # Certificat de l'API expiré (déc. 2026) : la liste publique des cartes est relue sans vérification,
                # choix validé par l'utilisateur. Les images (assets.tcgdex.net) restent toujours vérifiées.
                if not url.startswith(API) or 'expired' not in str(e):
                    raise
                r = requests.get(url, headers=UA, timeout=30, verify=False)
            r.raise_for_status()
            return r.content
        except Exception as e:
            if getattr(getattr(e, 'response', None), 'status_code', 0) == 404 or i == tries - 1:
                raise
            time.sleep(1 + 2 * i)


def art_hash(img):
    """128 bits : 64 de dHash horizontal (grille 8 lignes x 9 colonnes) puis 64 de vertical (9 x 8)."""
    img = img.convert('RGB')
    w, h = img.size
    g = img.crop((round(w * X0), round(h * Y0), round(w * X1), round(h * Y1))).convert('L')
    a = np.asarray(g.resize((288, 288), Image.BILINEAR), dtype=np.float64).reshape(72, 4, 72, 4).mean((1, 3))
    gh = a.reshape(8, 9, 9, 8).mean((1, 3))     # 8 lignes de 9 px, 9 colonnes de 8 px
    gv = a.reshape(9, 8, 8, 9).mean((1, 3))     # 9 lignes de 8 px, 8 colonnes de 9 px
    bits = np.concatenate([(gh[:, 1:] > gh[:, :-1]).ravel(), (gv[1:, :] > gv[:-1, :]).ravel()])
    return np.packbits(bits).tobytes()


def hamming(a, b):
    return int(np.unpackbits(np.bitwise_xor(np.frombuffer(a, np.uint8), np.frombuffer(b, np.uint8))).sum())


def load():
    try:
        with open(OUT) as f:
            j = json.load(f)
        # Fiches déjà présentes (dont les cartes JP ajoutées par jp_images.py, absentes de TCGdex) : conservées
        for l, v in j.get('langs', {}).items():
            OLDMETA[l] = {i: (n, im) for i, n, im in zip(v['ids'], v.get('n', []), v.get('img', []))}
        return {l: dict(zip(v['ids'], [base64.b64decode(v['h'])[i * 16:i * 16 + 16] for i in range(len(v['ids']))]))
                for l, v in j.get('langs', {}).items()}
    except FileNotFoundError:
        return {}


# Fiches minimales embarquées (nom, chemin de l'image, extensions) : l'appli trouve la carte même sans l'API
META, SETS, OLDMETA = {}, {}, {}
ASSETS = 'https://assets.tcgdex.net/'


def save(db):
    langs = {}
    for l, d in db.items():
        ids = sorted(d)
        m = dict(OLDMETA.get(l, {}))
        for i, (n, im) in META.get(l, {}).items():
            o = m.get(i, ('', ''))
            m[i] = (n or o[0], im or o[1])   # image venue de vendor/jp/ gardée si TCGdex n'en a pas
        langs[l] = {'ids': ids, 'h': base64.b64encode(b''.join(d[i] for i in ids)).decode(),
                    'n': [m.get(i, ('', ''))[0] for i in ids], 'img': [m.get(i, ('', ''))[1] for i in ids],
                    'sets': SETS.get(l, {})}
    with open(OUT, 'w') as f:
        json.dump({'v': 1, 'date': time.strftime('%Y-%m-%d'), 'langs': langs}, f, separators=(',', ':'))


# Galeries (Trainer Gallery TG, Galarian Gallery GG) : TCGdex n'a pas leurs images. On les prend chez
# pokemontcg.io (images publiques), sous l'identifiant TCGdex (« swsh11tg-TG16 ») pour que l'appli les retrouve.
GALERIES = {'swsh9tg': 'swsh9tg', 'swsh10tg': 'swsh10tg', 'swsh11tg': 'swsh11tg', 'swsh12tg': 'swsh12tg',
            'swsh12.5gg': 'swsh12pt5gg',
            # Autres extensions sans images chez TCGdex : Shining Fates (coffre chromatique SV), Légendes Brillantes, Majesté des Dragons
            'swsh4.5sv': 'swsh45sv', 'sm3.5': 'sm35', 'sm7.5': 'sm75',
            # Promos Black Star : quelques cartes sans image chez TCGdex
            'svp': 'svp', 'swshp': 'swshp', 'smp': 'smp', 'mep': 'mep'}


def num_norm(x):
    """« SWSH050 » et « SWSH50 », « 085 » et « 85 » : même numéro."""
    import re
    m = re.match(r'^([A-Za-z]*)0*(\d+)$', str(x))
    return (m.group(1).upper() + m.group(2)) if m else str(x)


def ptcg_cartes(pid):
    """Toutes les cartes d'une extension pokemontcg.io (par pages de 100 : 250 d'un coup renvoie parfois 500)."""
    out, page = [], 1
    while True:
        j = json.loads(get(f'https://api.pokemontcg.io/v2/cards?q=set.id:{pid}&pageSize=100&page={page}&select=id,name,number,images'))
        out += j.get('data', [])
        if len(out) >= j.get('totalCount', 0) or not j.get('data'):
            return out
        page += 1


def norm_nom(x):
    import re
    return re.sub(r'[^a-z0-9]', '', (x or '').lower().replace('&', 'and'))


RAPPORT = []


def galeries(d):
    """Complète la base anglaise avec pokemontcg.io pour toute extension où il manque des cartes
    (images absentes de TCGdex : galeries TG/GG, coffres SV, promos…). Les extensions inconnues de
    TCGdex gardent l'identifiant pokemontcg.io."""
    out = []
    try:
        psets = json.loads(get('https://api.pokemontcg.io/v2/sets?pageSize=250&select=id,name,total,printedTotal')).get('data', [])
    except Exception as e:
        print(f'  pokemontcg.io indisponible : {e}', flush=True)
        return out
    tsets = SETS.get('en', {})
    parnom = {norm_nom(v[0]): k for k, v in tsets.items()}
    inv = {v: k for k, v in GALERIES.items()}
    compte = {}
    for i in d:
        k = i.rsplit('-', 1)[0]; compte[k] = compte.get(k, 0) + 1
    for ps in psets:
        pid = ps['id']
        tid = inv.get(pid) or (pid if pid in tsets else None) or parnom.get(norm_nom(ps.get('name')))
        if not tid:
            tid = pid
            tsets[pid] = [ps.get('name') or '', ps.get('printedTotal') or '']
        if compte.get(tid, 0) >= (ps.get('total') or 0):
            continue
        time.sleep(1.5)   # pokemontcg.io sans clé : limite de débit, sinon erreurs 500/429
        try:
            try:
                cartes = ptcg_cartes(pid)
            except Exception:
                time.sleep(20)
                cartes = ptcg_cartes(pid)
        except Exception as e:
            print(f'  {pid} : {e}', flush=True)
            RAPPORT.append((tid, pid, compte.get(tid, 0), ps.get('total'), 'erreur'))
            continue
        n = 0
        deja = {num_norm(i.rsplit('-', 1)[1]) for i in d if i.rsplit('-', 1)[0] == tid}
        for c in cartes:
            cid, img = f"{tid}-{c['number']}", (c.get('images') or {}).get('small')
            if not img or (cid not in d and num_norm(c['number']) in deja):   # déjà là sous l'écriture TCGdex
                continue
            META['en'][cid] = (c.get('name') or '', img)
            if cid not in d:
                out.append({'id': cid, '_img': img}); n += 1; deja.add(num_norm(c['number']))
        RAPPORT.append((tid, pid, compte.get(tid, 0), ps.get('total'), f'+{n}'))
    print(f'  pokemontcg.io : {len(psets)} extensions, {len(out)} cartes à ajouter', flush=True)
    return out


def build():
    db = load()
    for lang in ('en', 'fr', 'ja'):
        cards = json.loads(get(API + lang + '/cards'))
        META[lang] = {c['id']: (c.get('name') or '', (c.get('image') or '').replace(ASSETS, '')) for c in cards}
        SETS[lang] = {x['id']: [x.get('name') or '', (x.get('cardCount') or {}).get('official') or '']
                      for x in json.loads(get(API + lang + '/sets'))}
        d = db.setdefault(lang, {})
        skip = set(db.get('en', {})) if lang == 'fr' else set()   # même id = même carte, illustration identique
        todo = [c for c in cards if c.get('image') and c['id'] not in d and c['id'] not in skip]
        print(f'{lang}: {len(cards)} cartes, {len(d)} déjà faites, {len(todo)} à faire', flush=True)

        if lang == 'en':
            todo += galeries(d)
        sans = {}
        for c in cards:
            if not c.get('image'):
                k = c['id'].rsplit('-', 1)[0]; sans[k] = sans.get(k, 0) + 1
        print(f'{lang}: cartes sans image par extension : {sorted(sans.items(), key=lambda x: -x[1])[:15]}', flush=True)

        def one(c):
            try:
                return c['id'], art_hash(Image.open(io.BytesIO(get(c.get('_img') or c['image'] + '/low.webp'))))
            except Exception as e:
                return c['id'], None

        ok = ko = 0
        with ThreadPoolExecutor(24) as ex:
            for k, (cid, hsh) in enumerate(ex.map(one, todo)):
                if hsh:
                    d[cid] = hsh; ok += 1
                else:
                    ko += 1
                if k % 2000 == 1999:
                    print(f'  {lang} {k + 1}/{len(todo)}', flush=True)
                    save(db)
        print(f'{lang}: +{ok}, {ko} échecs', flush=True)
        save(db)
    print('Couverture (extension, id pokemontcg, déjà là, total pokemontcg, ajout) :', flush=True)
    for r in RAPPORT:
        print('  ', *r, flush=True)
    for l, dd in db.items():
        print(f'{l}: {len(dd)} empreintes au total', flush=True)
    return db


def degrade(img, rnd):
    """Simule une photo : cadrage imparfait, lumière, flou, reflet, JPEG."""
    w, h = img.size
    dx, dy = w * 0.02, h * 0.02
    j = lambda v: rnd.uniform(-v, v)
    quad = [j(dx), j(dy), j(dx), h + j(dy), w + j(dx), h + j(dy), w + j(dx), j(dy)]
    img = img.transform((w, h), Image.QUAD, quad, Image.BILINEAR)
    img = ImageEnhance.Brightness(img).enhance(rnd.uniform(0.7, 1.3))
    img = ImageEnhance.Contrast(img).enhance(rnd.uniform(0.7, 1.2))
    img = img.filter(ImageFilter.GaussianBlur(rnd.uniform(0, 1.5)))
    if rnd.random() < 0.5:   # reflet
        ov = Image.new('L', (w, h), 0)
        cx, cy, r = rnd.uniform(0, w), rnd.uniform(0, h * 0.5), rnd.uniform(w * 0.1, w * 0.3)
        ImageDraw.Draw(ov).ellipse((cx - r, cy - r, cx + r, cy + r), fill=int(rnd.uniform(60, 140)))
        img = Image.composite(Image.new('RGB', (w, h), 'white'), img, ov.filter(ImageFilter.GaussianBlur(r / 3)))
    b = io.BytesIO(); img.save(b, 'JPEG', quality=60)
    return Image.open(io.BytesIO(b.getvalue()))


def selftest(db, n):
    """Distance photo simulée -> sa carte, et distance à la carte la plus proche d'une autre illustration."""
    rnd = random.Random(1)
    allids = [(l, i) for l in db for i in db[l]]
    H = np.unpackbits(np.frombuffer(b''.join(db[l][i] for l, i in allids), np.uint8).reshape(-1, 16), axis=1)
    sample = rnd.sample(allids, min(n, len(allids)))
    names = {}
    for lang in db:
        for c in json.loads(get(API + lang + '/cards')):
            names[(lang, c['id'])] = c.get('name', '')
    vrai, autre, rang = [], [], []
    for l, cid in sample:
        try:
            img = Image.open(io.BytesIO(get(json.loads(get(API + l + '/cards/' + cid))['image'] + '/high.webp')))
        except Exception:
            continue
        hb = np.unpackbits(np.frombuffer(art_hash(degrade(img.convert('RGB'), rnd)), np.uint8))
        d = (H != hb).sum(1)
        me = allids.index((l, cid))
        own = d[me]
        nm = names.get((l, cid), '')
        # même langue seulement : une carte ja et sa version en ont le même dessin mais des noms différents
        others = [d[k] for k, x in enumerate(allids) if x[0] == l and names.get(x, '') != nm]
        vrai.append(int(own)); autre.append(int(min(others)))
        rang.append(int((d < own).sum()))
    pc = lambda a, q: int(np.percentile(a, q)) if a else -1
    print(f'selftest {len(vrai)} cartes')
    print('  distance a la bonne carte : p50', pc(vrai, 50), 'p90', pc(vrai, 90), 'p98', pc(vrai, 98), 'max', max(vrai))
    print('  plus proche autre Pokemon : min', min(autre), 'p2', pc(autre, 2), 'p10', pc(autre, 10), 'p50', pc(autre, 50))
    print('  bonne carte au 1er rang (ou ex aequo) :', sum(1 for r in rang if r == 0), '/', len(rang))
    for t in (10, 14, 18, 22, 26):
        print(f'  seuil {t}: trouvees {sum(v <= t for v in vrai)}, faux positifs {sum(a <= t for a in autre)}')


if __name__ == '__main__':
    db = build()
    n = int(sys.argv[sys.argv.index('--selftest') + 1]) if '--selftest' in sys.argv else 0
    if n > 0:
        selftest(db, n)
