"""Images des vieilles cartes japonaises absentes de TCGdex (ADV, PCG, DP, BW…), récupérées une fois
via l'API PokéWallet (clé gratuite dans le secret POKEWALLET_KEY) et gardées dans le dépôt :
  - vendor/jp/<set>-<n>.webp : miniature affichée par l'appli (l'appli ne dépend plus de PokéWallet) ;
  - vendor/hashes.json (langue ja) : empreinte de l'illustration, pour la reconnaissance par l'image ;
  - vendor/jp-state.json : où en est le remplissage (correspondance des extensions, cartes faites).
Le compte gratuit permet 100 requêtes/heure et 1 000/jour : chaque passage s'arrête à --budget requêtes,
le workflow le relance toutes les 2 heures jusqu'à ce que tout soit fait.
Usage : POKEWALLET_KEY=... python tools/jp_images.py [--budget 90]
"""
import base64, io, json, os, re, sys, time

import requests
from PIL import Image

sys.path.insert(0, os.path.dirname(__file__))
from art_hashes import API, OUT, art_hash, get  # noqa: E402
import pw_quota  # noqa: E402

PW = 'https://api.pokewallet.io'
STATE = 'vendor/jp-state.json'
PWLIST = 'vendor/jp-pokewallet-sets.json'
# Noms anglais (normalisés, morceau distinctif) des vieilles extensions JP sans code chez PokéWallet → code TCGdex.
# Complété d'après vendor/jp-pokewallet-sets.json.
ALIAS = {
    'pokemonjungle': 'PMCG2',
    'mysteryofthefossils': 'PMCG3',
    'rocketgang': 'PMCG4',
    'leadersstadium': 'PMCG5',
    'challengefromthedarkness': 'PMCG6',
    'tonewworld': 'neo1',
    'crossingtheruins': 'neo2',
    'awakeninglegends': 'neo3',
    'andtolight': 'neo4',
    'pokemonvs': 'VS1',
    'pokemonweb': 'web1',
    'basicexpansionpack': 'E1',
    'baseexpansionpack': 'E1',
    'townonnomap': 'E2',
    'windfromthesea': 'E3',
    'splitearth': 'E4',
    'mysteriousmountains': 'E5',
    'miracleofthedesert': 'ADV2',
    'rulersoftheheavens': 'ADV3',
    'doublecrisis': 'ADV4',
    'undoneseal': 'ADV5',
    'flightofthelegends': 'PCG1',
    'clashofthebluesky': 'PCG1',
    'rocketgangstrikesback': 'PCG2',
    'goldenskysilveryocean': 'PCG3',
    'mirageforest': 'PCG4',
    'holonresearchtower': 'PCG5',
    'holonphantom': 'PCG6',
    'miraclecrystal': 'PCG7',
    'furthestends': 'PCG8',
    'diamondcollection': 'DP1a',
    'pearlcollection': 'DP1b',
    'secretofthelakes': 'DP2',
    'shiningdarkness': 'DP3',
    'moonlitpursuit': 'DP4a',
    'dawndash': 'DP4b',
    'cryfromthemysterious': 'DP5a',
    'templeofanger': 'DP5b',
    'destroyedsky': 'DP6',
    'galacticsconquest': 'Pt1',
    'bondstotheendoftime': 'Pt2',
    'beatofthefrontier': 'Pt3',
    'adventofarceus': 'Pt4',
    'heartgoldcollection': 'L1a',
    'soulsilvercollection': 'L1b',
    'blackcollection': 'BW1a',
    'whitecollection': 'BW1b',
    'psychodrive': 'BW3a',
    'hailblizzard': 'BW3b',
    'dragonblast': 'BW5a',
    'dragonblade': 'BW5b',
    'freezebolt': 'BW6a',
    'coldflare': 'BW6b',
    'spiralforce': 'BW8a',
    'thunderknuckle': 'BW8b',
    'collectionx': 'XY1a',
    'collectiony': 'XY1b',
    'gaiavolcano': 'XY5a',
    'tidalstorm': 'XY5b',
    'blueshock': 'XY8a',
    'redflash': 'XY8b',
    'explosivefighter': 'XY11a',
    'feverburstfighter': 'XY11a',
    'twoambitions': 'ADV4',
    'expansionpack': 'PMCG1',
    'crueltraitor': 'XY11b',
}
IMGDIR = 'vendor/jp'
KEY = os.environ.get('POKEWALLET_KEY', '').strip()
BUDGET = int(sys.argv[sys.argv.index('--budget') + 1]) if '--budget' in sys.argv else 1000   # plafond en plus du quota partagé
used = 0


class Budget(Exception):
    pass


def pw(path, params=None, raw=False):
    global used
    if used >= BUDGET or not pw_quota.disponible():
        raise Budget()
    used += 1
    for i in range(3):
        pw_quota.noter()
        r = requests.get(PW + path, params=params, headers={'X-API-Key': KEY}, timeout=60)
        pw_quota.reponse(r.status_code, r.headers)
        if used == 1:   # en-têtes de quota éventuels, pour vérification dans le journal
            print('en-têtes :', {k: v for k, v in r.headers.items() if 'limit' in k.lower() or 'quota' in k.lower() or 'retry' in k.lower()})
        if r.status_code == 429:
            raise Budget()
        if r.status_code >= 500 and i < 2:
            time.sleep(3 + 5 * i); continue
        r.raise_for_status()
        return r.content if raw else r.json()


norm = lambda s: re.sub(r'[^a-z0-9]', '', str(s or '').lower())
num0 = lambda s: str(int(s)) if str(s).isdigit() else str(s)


def card_num(c):
    """Numéro dans l'extension : « 031/053 » → 31 ; sinon « (ADV2 031) » dans le nom."""
    info = c.get('card_info') or {}
    m = re.match(r'\s*0*(\d+)', str(info.get('card_number') or ''))
    if m:
        return m.group(1)
    m = re.search(r'\(\s*[A-Za-z0-9-]+\s+0*(\d+)\s*\)', str(info.get('name') or ''))
    return m.group(1) if m else ''


def codes_of(s, cards=()):
    """Codes d'extension possibles d'un set PokéWallet (set_code, début du nom, codes vus dans les noms)."""
    out = set()
    code = str(s.get('set_code') or '')
    if code and not re.fullmatch(r'-?\d+', code):
        out.add(norm(code))
    m = re.match(r'\s*([A-Za-z0-9-]+)\s*[:_]', str(s.get('name') or ''))
    if m:
        out.add(norm(m.group(1)))
    for c in cards:
        for m in re.finditer(r'\(\s*([A-Za-z][A-Za-z0-9-]*)\s+\d+\s*\)', str((c.get('card_info') or {}).get('name') or '')):
            out.add(norm(m.group(1)))
    return out


def set_cards(sid):
    out, page = [], 1
    while True:
        j = pw('/sets/' + str(sid), {'page': page, 'limit': 200})
        cards = j.get('cards') or []
        out += cards
        total = int((j.get('set') or {}).get('total_cards') or 0)
        if len(cards) < 200 or (total and len(out) >= total):
            return out
        page += 1


def main():
    if not KEY:
        print('POKEWALLET_KEY absent : rien à faire'); return
    pw_quota.charger()
    if not pw_quota.disponible():
        print('quota PokéWallet déjà utilisé (heure ou 24 h) : rien à faire'); return
    try:
        st = json.load(open(STATE))
    except FileNotFoundError:
        st = {'map': {}, 'done': {}, 'none': []}

    # 1. Cartes JP sans image dans TCGdex : extensions sans liste de cartes, ou cartes listées sans image
    sets = json.loads(get(API + 'ja/sets'))
    cards = json.loads(get(API + 'ja/cards'))
    with_cards, missing = set(), {}
    for c in cards:
        sid = c['id'].rsplit('-', 1)[0]
        with_cards.add(sid)
        if not c.get('image'):
            missing.setdefault(sid, {})[num0(c.get('localId') or c['id'].rsplit('-', 1)[1])] = c['id']
    empty = {s['id'] for s in sets if s['id'] not in with_cards}
    # extensions connues de la base maison (vendor/db/ja.json) mais absentes de l'API (ex. DP2, Pt1) : à remplir aussi
    try:
        jdb = json.load(open('vendor/db/ja.json'))
    except Exception:
        jdb = {'sets': {}, 'cards': {'id': [], 'en': [], 'dex': []}}
    empty |= {k for k in jdb['sets'] if k not in with_cards and k not in missing}
    targets = {norm(k): k for k in empty | set(missing)}
    # Cartes sans numéro imprimé (PMCG, neo…) : retrouvées par leur nom anglais (fiche, ou espèce d'après le n° Pokédex)
    esp = {}
    try:
        esp = {r[0]: r[1] for r in json.load(open('vendor/db/species.json'))}
    except Exception:
        pass
    par_nom = {}   # set → nom anglais normalisé → [numéros]
    jc = jdb['cards']
    for i, cid in enumerate(jc['id']):
        k, loc = cid.rsplit('-', 1)
        en = (jc.get('en') or [''] * len(jc['id']))[i] or esp.get((jc.get('dex') or [0] * len(jc['id']))[i], '')
        if en:
            par_nom.setdefault(k, {}).setdefault(norm(en), []).append(num0(loc))
    print(f'TCGdex ja : {len(empty)} extensions sans cartes, {sum(map(len, missing.values()))} cartes sans image')

    try:
        db = json.load(open(OUT))
    except FileNotFoundError:
        db = {'v': 1, 'langs': {}}
    ja = db['langs'].setdefault('ja', {'ids': [], 'h': '', 'n': [], 'img': [], 'sets': {}})
    known = set(ja['ids'])
    ja_h = bytearray(base64.b64decode(ja['h']))
    for k in ('n', 'img'):
        ja[k] = (ja.get(k) or []) + [''] * (len(ja['ids']) - len(ja.get(k) or []))
    os.makedirs(IMGDIR, exist_ok=True)
    added = 0

    def ajoute(cid, name, img_rel, hsh):
        nonlocal added
        if cid in known:
            i = ja['ids'].index(cid)
            ja_h[i * 16:i * 16 + 16] = hsh; ja['img'][i] = img_rel; ja['n'][i] = ja['n'][i] or name
        else:
            known.add(cid); ja['ids'].append(cid); ja['n'].append(name); ja['img'].append(img_rel); ja_h.extend(hsh)
        added += 1

    try:
        sortie = {k: v[2] for k, v in json.load(open('vendor/db/ja.json'))['sets'].items() if len(v) > 2}
    except Exception:
        sortie = {}
    compte = {}    # nombre officiel de cartes par extension
    jp_noms = {}   # nom japonais (normalisé) → code TCGdex, pour les extensions PokéWallet sans code
    try:
        for k, v in json.load(open('vendor/db/ja.json'))['sets'].items():
            if k in targets.values():
                jp_noms[re.sub(r'\s+', '', v[0])] = k
            compte[k] = v[1] if len(v) > 1 and isinstance(v[1], int) else 0
    except Exception:
        pass

    try:
        # 2. Extensions japonaises de PokéWallet → code TCGdex (une fois, gardé dans l'état)
        pws = [s for s in (pw('/sets').get('data') or []) if s.get('language') == 'jap']
        # liste gardée dans le dépôt : sert à vérifier les correspondances (et à compléter ALIAS)
        with open(PWLIST, 'w') as f:
            json.dump(sorted(({'id': str(s.get('set_id')), 'code': s.get('set_code'), 'name': s.get('name'),
                               'total': s.get('total_cards'), 'tcgdex': st['map'].get(str(s.get('set_id')))} for s in pws),
                             key=lambda x: x['id']), f, ensure_ascii=False, indent=0)
        for s in pws:
            sid = str(s.get('set_id'))
            if sid in st['map']:
                continue
            # nom connu (table ALIAS ou nom japonais de l'extension) : correspondance sans requête,
            # y compris pour les extensions écartées lors d'un passage précédent
            nom = str(s.get('name') or '')
            # morceau le plus long d'abord (« rocketgangstrikesback » avant « rocketgang »)
            hit = [v for k, v in sorted(ALIAS.items(), key=lambda kv: -len(kv[0])) if k in norm(nom) and v in targets.values()][:1]
            hit = hit or [v for k, v in jp_noms.items() if k == re.sub(r'\s+', '', nom)]
            # garde-fou : nombre de cartes cohérent avec l'extension (variantes et promos comprises)
            tot, off = int(s.get('total_cards') or 0), int((compte.get(hit[0]) or 0) if hit else 0)
            if hit and tot and off and not (0.6 * off <= tot <= 3 * off):
                print('  correspondance écartée :', nom, tot, 'cartes ≠', hit[0], off); hit = []
            if hit:
                st['map'][sid] = hit[0]
                if sid in st['none']:
                    st['none'].remove(sid)
                continue
            if sid in st['none']:
                continue
            hit = [targets[c] for c in codes_of(s) if c in targets]
            if not hit and not codes_of(s):
                # pas de code dans le nom : on regarde les noms de cartes (« Dusclops (ADV2 031) »)
                first = pw('/sets/' + sid, {'page': 1, 'limit': 20}).get('cards') or []
                hit = [targets[c] for c in codes_of(s, first) if c in targets]
            if hit:
                st['map'][sid] = hit[0]
            else:
                st['none'].append(sid)
        # 3. Images manquantes, extension par extension : de la plus ancienne à la plus récente
        # (date de sortie de la base maison vendor/db/ja.json ; inconnue = à la fin)
        for sid, tid in sorted(st['map'].items(), key=lambda kv: (sortie.get(kv[1]) or '9999', kv[1])):
            if tid not in empty and tid not in missing:
                continue
            want = None if tid in empty else missing[tid]          # None = toute l'extension
            done_l = st['done'].setdefault(tid, [])
            done = set(done_l)
            if want is not None and not set(want) - done:
                continue
            if tid in empty and st['done'].get(tid + '#complet'):
                continue
            seen = {}
            for c in set_cards(sid):
                if (c.get('card_info') or {}).get('product_type', 'card') != 'card':
                    continue
                n = card_num(c)
                if not n and want is not None:
                    nm = re.sub(r'\s*\(.*?\)\s*', ' ', str((c.get('card_info') or {}).get('name') or ''))
                    nm = norm(re.sub(r'\s*-\s*\d+(/\d+)?\s*$', '', nm))
                    l = (par_nom.get(tid) or {}).get(nm) or []
                    n = l[0] if len(l) == 1 else ''          # nom en double dans l'extension : on ne devine pas
                variante = lambda x: '(' in str((x.get('card_info') or {}).get('name') or '')
                # une seule version par numéro : de préférence celle sans mention entre parenthèses
                if n and (n not in seen or (variante(seen[n]) and not variante(c))):
                    seen[n] = c
            for n, c in sorted(seen.items(), key=lambda x: int(x[0])):
                if n in done or (want is not None and n not in want):
                    continue
                try:
                    img = Image.open(io.BytesIO(pw('/images/' + str(c['id']), {'size': 'low'}, raw=True))).convert('RGB')
                except Budget:
                    raise
                except Exception as e:
                    print('  échec', tid, n, e); done.add(n); done_l.append(n); continue
                cid = want[n] if want is not None else f'{tid}-{n}'
                rel = f'{IMGDIR}/{cid}.webp'
                w = 245
                img.resize((w, round(img.height * w / img.width)), Image.LANCZOS).save(rel, 'WEBP', quality=72)
                name = re.sub(r'\s*\(.*?\)\s*', ' ', str((c.get('card_info') or {}).get('name') or '')).strip()
                name = re.sub(r'\s*-\s*\d+(/\d+)?\s*$', '', name)
                ajoute(cid, name, rel, art_hash(img))
                done.add(n); done_l.append(n)
            if tid in empty:
                st['done'][tid + '#complet'] = True
            print(f'{tid} : {len(done)} images')
    except Budget:
        print(f'budget atteint ({used} requêtes) : la suite au prochain passage')
        open('.more', 'w').write('1')
    finally:
        pw_quota.sauver()
        ja['h'] = base64.b64encode(bytes(ja_h)).decode()
        db['date'] = time.strftime('%Y-%m-%d')
        with open(OUT, 'w') as f:
            json.dump(db, f, separators=(',', ':'))
        with open(STATE, 'w') as f:
            json.dump(st, f, separators=(',', ':'), ensure_ascii=False)
        print(f'+{added} cartes, {used} requêtes')


if __name__ == '__main__':
    main()
