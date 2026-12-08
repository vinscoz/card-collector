"""Base de cartes de l'appli (vendor/db/*.json), construite sans aucune API.

Sources (dépôts publics GitHub, clonés par le workflow .github/workflows/db.yml) :
- tcgdex/cards-database : noms EN/FR/JA, extensions, numéros, raretés, finitions, identifiants Cardmarket ;
- PokemonTCG/pokemon-tcg-data : cartes anglaises manquantes (galeries TG/GG…), raretés, codes d'extension, images ;
- PokeAPI/pokeapi (CSV) : noms des Pokémon en français, anglais et japonais ;
- vendor/hashes.json (déjà dans le dépôt) : quelles cartes ont une image, et où (TCGdex, pokemontcg, vendor/jp).

Sorties (lues par index.html, hors ligne) :
- vendor/db/cards.json : cartes anglaises/françaises, colonnes { id, en, fr, r, v, cm, img, p, dex } + sets + rarities ;
- vendor/db/ja.json    : cartes japonaises, colonnes { id, ja, en, r, v, cm, img, dex } + sets + rarities ;
- vendor/db/species.json : [[n° Pokédex, en, fr, ja], ...].
Une source illisible ne vide jamais la base : le fichier précédent est gardé.

Usage : python -I tools/build_db.py --tcgdex DIR --ptcg DIR [--species CSV]
"""
import csv, glob, json, os, re, sys, time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from tcgdex_parse import parse_ts  # noqa: E402

OUT = 'vendor/db'
HASHES = 'vendor/hashes.json'
# Extensions sans équivalent papier (TCG Pocket) : exclues
SERIES_EXCLUES = {'tcgp'}
# Extensions TCGdex -> pokemontcg.io dont le nom diffère (repris de tools/art_hashes.py)
GALERIES = {'swsh9tg': 'swsh9tg', 'swsh10tg': 'swsh10tg', 'swsh11tg': 'swsh11tg', 'swsh12tg': 'swsh12tg',
            'swsh12.5gg': 'swsh12pt5gg', 'swsh4.5sv': 'swsh45sv', 'sm3.5': 'sm35', 'sm7.5': 'sm75',
            'svp': 'svp', 'swshp': 'swshp', 'smp': 'smp', 'mep': 'mep', '30th-c': 'me55c'}
# Extensions de rééditions : TCGdex numérote 001-030, pokemontcg.io garde le numéro d'origine (imprimé sur la carte,
# ex. Dracaufeu 4/102) et en répète certains. Les cartes y sont appariées par nom, dans l'ordre.
PAR_NOM = {'30th-c'}
VAR = {'normal': 'n', 'holo': 'h', 'reverse': 'r', 'normal1': 'N', 'holo1': 'H'}


def arg(name, default=None):
    return sys.argv[sys.argv.index(name) + 1] if name in sys.argv else default


def num_norm(x):
    m = re.match(r'^([A-Za-z]*)0*(\d+)$', str(x))
    return (m.group(1).upper() + m.group(2)) if m else str(x).upper()


def num_aff(local):
    """Numéro affiché : « 004 » -> « 4 », « TG05 » gardé."""
    return str(int(local)) if re.fullmatch(r'\d+', local) else local


def date(x, lang='en'):
    if isinstance(x, dict):
        x = x.get(lang) or next(iter(x.values()), '')
    return str(x or '').replace('/', '-')


def norm_nom(x):
    return re.sub(r'[^a-z0-9]', '', (x or '').lower().replace('&', 'and'))


def lire_tcgdex(root):
    """Extensions et cartes du dépôt tcgdex/cards-database (lecture sans exécution, voir tcgdex_parse)."""
    sets, cards, erreurs = {}, [], 0
    for asia, d in ((False, 'data'), (True, 'data-asia')):
        base = os.path.join(root, d)
        for sf in sorted(glob.glob(os.path.join(base, '*.ts'))):
            try:
                serie = parse_ts(open(sf, encoding='utf-8').read()) or {}
            except Exception:
                erreurs += 1; continue
            sdir = sf[:-3]
            for tf in sorted(glob.glob(os.path.join(glob.escape(sdir), '*.ts'))):
                try:
                    s = parse_ts(open(tf, encoding='utf-8').read())
                except Exception:
                    erreurs += 1; continue
                if not s or not s.get('id'):
                    continue
                s['serie'], s['asia'] = serie.get('id') or '', asia
                sets[(asia, s['id'])] = s
                for cf in sorted(glob.glob(os.path.join(glob.escape(tf[:-3]), '*.ts'))):
                    try:
                        c = parse_ts(open(cf, encoding='utf-8').read())
                    except Exception:
                        erreurs += 1; continue
                    if not c or not isinstance(c.get('name'), dict):
                        continue
                    c['localId'], c['_set'], c['_asia'] = os.path.basename(cf)[:-3], s['id'], asia
                    cards.append(c)
    print(f'tcgdex : {len(sets)} extensions, {len(cards)} cartes, {erreurs} fichiers illisibles', flush=True)
    return sets, cards


def variantes(c):
    v = c.get('variants')
    if isinstance(v, list):
        keys = [(x or {}).get('type', '') + ('1' if '1st-edition' in ((x or {}).get('stamp') or []) else '') for x in v]
    elif isinstance(v, dict):
        keys = [k + ('1' if k == 'firstEdition' else '') for k, ok in v.items() if ok]
        keys = ['normal1' if k == 'firstEdition1' else k for k in keys]
    else:
        keys = []
    return ''.join(sorted({VAR[k] for k in keys if k in VAR}))


def cm_id(c):
    t = (c.get('thirdParty') or {}).get('cardmarket')
    if t:
        return int(t)
    for x in c.get('variants') or [] if isinstance(c.get('variants'), list) else []:
        t = ((x or {}).get('thirdParty') or {}).get('cardmarket')
        if t:
            return int(t)
    return 0


def lire_hashes():
    try:
        j = json.load(open(HASHES))
        return {l: {i: (n, im) for i, n, im in zip(v['ids'], v.get('n', []), v.get('img', []))} | {'_sets': v.get('sets', {})}
                for l, v in j['langs'].items()}
    except Exception as e:
        print('hashes.json illisible :', e)
        return {}


def lire_ptcg(root):
    sets = {s['id']: s for s in json.load(open(os.path.join(root, 'sets', 'en.json'), encoding='utf-8'))}
    cards = {}
    for sid in sets:
        f = os.path.join(root, 'cards', 'en', sid + '.json')
        if os.path.exists(f):
            cards[sid] = json.load(open(f, encoding='utf-8'))
    print(f'pokemon-tcg-data : {len(sets)} extensions, {sum(map(len, cards.values()))} cartes', flush=True)
    return sets, cards


class Rar:
    def __init__(self):
        self.l, self.i = [''], {'': 0}

    def __call__(self, r):
        r = (r or '').strip()
        if r.lower() == 'none':
            r = ''
        if r not in self.i:
            self.i[r] = len(self.l); self.l.append(r)
        return self.i[r]


def img_code(im):
    """Chemin d'image compact : « en/swsh/swsh1/1 » (TCGdex), « @base1/1 » (pokemontcg), « vendor/jp/… »."""
    m = re.match(r'^https://images\.pokemontcg\.io/(.+)\.png$', im or '')
    return '@' + m.group(1) if m else (im or '')


def build_intl(tsets, tcards, psets, pcards, H):
    hen, hfr = H.get('en', {}), H.get('fr', {})
    rar = Rar()
    # Extensions TCGdex <-> pokemontcg.io : même id, table GALERIES, même nom, même code
    intl = {k[1]: s for k, s in tsets.items() if not k[0] and s['serie'] not in SERIES_EXCLUES}
    exclus = {k[1] for k, s in tsets.items() if s['serie'] in SERIES_EXCLUES}
    parnom = {}
    for pid, ps in psets.items():
        parnom.setdefault(norm_nom(ps.get('name')), pid)
    t2p = {}
    for tid, s in intl.items():
        nm = s.get('name') or {}
        pid = GALERIES.get(tid) or (tid if tid in psets else None) or parnom.get(norm_nom(nm.get('en')))
        if not pid:
            code = s.get('tcgOnline') or (s.get('abbreviations') or {}).get('official')
            pid = next((p for p, ps in psets.items() if code and ps.get('ptcgoCode') == code), None)
        if pid and pid not in t2p.values():
            t2p[tid] = pid
    p2t = {p: t for t, p in t2p.items()}

    sets = {}
    for tid, s in intl.items():
        nm, ps = s.get('name') or {}, psets.get(t2p.get(tid), {})
        sets[tid] = [nm.get('en') or '', nm.get('fr') or '', (s.get('cardCount') or {}).get('official') or ps.get('printedTotal') or '',
                     ps.get('ptcgoCode') or s.get('tcgOnline') or (s.get('abbreviations') or {}).get('official') or '',
                     date(s.get('releaseDate') or ps.get('releaseDate')), s['serie'], t2p.get(tid, ''),
                     int(((s.get('thirdParty') or {}).get('cardmarket')) or 0)]
    for pid, ps in psets.items():   # extensions connues de pokemontcg.io seulement
        if pid not in p2t:
            sets[pid] = [ps.get('name') or '', '', ps.get('printedTotal') or '', ps.get('ptcgoCode') or '',
                         date(ps.get('releaseDate')), '', pid, 0]
            p2t[pid] = pid

    pidx = {}   # (set TCGdex, numéro normalisé) -> carte pokemontcg.io
    for pid, cl in pcards.items():
        for c in cl:
            pidx[(p2t.get(pid, pid), num_norm(c['number']))] = c

    cols = {k: [] for k in ('id', 'en', 'fr', 'r', 'v', 'cm', 'img', 'p', 'dex')}
    vus, pris = set(), set()   # pris : ids pokemontcg.io déjà appariés par nom

    def par_nom(tid, en):
        cl, n = pcards.get(t2p.get(tid), []), norm_nom(en)
        libres = [c for c in cl if c['id'] not in pris]
        pc = next((c for c in libres if norm_nom(c['name']) == n), None) or \
            next((c for c in libres if n and norm_nom(c['name']).startswith(n)), None)
        if pc:
            pris.add(pc['id'])
        return pc

    def add(cid, en, fr, r, v, cm, img, p, dex):
        k = cid.rsplit('-', 1)
        vus.add(cid); vus.add((k[0], num_norm(k[1])))
        for k, x in zip(cols, (cid, en, fr, rar(r), v, cm, img, p, dex)):
            cols[k].append(x)

    for c in tcards:
        tid = c['_set']
        if c['_asia'] or tid not in intl:
            continue
        nm, cid, aff = c['name'], f"{tid}-{c['localId']}", num_aff(c['localId'])
        if not (nm.get('en') or nm.get('fr')):
            continue
        pc = par_nom(tid, nm.get('en')) if tid in PAR_NOM else pidx.pop((tid, num_norm(c['localId'])), None)
        he, hf = hen.get(cid), hfr.get(cid)
        img = (he and he[1]) or (pc and pc['images'].get('small')) or (hf and hf[1]) or ''
        p = '' if not pc else ('=' if pc['number'] == aff else pc['number'])
        dex = (c.get('dexId') or [0])[0] or ((pc or {}).get('nationalPokedexNumbers') or [0])[0]
        add(cid, nm.get('en') or (pc or {}).get('name') or '', nm.get('fr') or '', (pc or {}).get('rarity') or c.get('rarity'),
            variantes(c), cm_id(c), img_code(img), p, int(dex or 0))
    # Cartes de pokemontcg.io absentes de TCGdex (galeries, promos, extensions inconnues de TCGdex)
    for (tid, _), pc in sorted(pidx.items(), key=lambda x: x[0]):
        cid = f"{tid}-{pc['number']}"
        if tid in PAR_NOM or cid in vus or (tid, num_norm(pc['number'])) in vus:
            continue
        he = hen.get(cid)
        add(cid, pc.get('name') or '', '', pc.get('rarity'), '', 0, img_code((he and he[1]) or pc['images'].get('small') or ''), '=',
            int((pc.get('nationalPokedexNumbers') or [0])[0] or 0))
    # Cartes déjà dans vendor/hashes.json mais dans aucune des deux sources
    for l, hh in (('en', hen), ('fr', hfr)):
        for cid, v in hh.items():
            k = cid.rsplit('-', 1)
            if cid == '_sets' or cid in vus or len(k) < 2 or (k[0], num_norm(k[1])) in vus or not v[0] or k[0] in exclus or p2t.get(k[0]) in PAR_NOM:
                continue
            n, im = v
            k = cid.rsplit('-', 1)[0]
            if k not in sets:
                st = hh['_sets'].get(k) or ['', '']
                sets[k] = [st[0] if l == 'en' else '', st[0] if l == 'fr' else '', st[1] if len(st) > 1 else '', '', '', '', '', 0]
            add(cid, n if l == 'en' else '', n if l == 'fr' else '', '', '', 0, img_code(im), '', 0)
    print(f'cards.json : {len(cols["id"])} cartes, {len(sets)} extensions, {sum(1 for x in cols["img"] if x)} avec image, '
          f'{sum(1 for x in cols["cm"] if x)} avec identifiant Cardmarket', flush=True)
    return {'v': 1, 'date': time.strftime('%Y-%m-%d'), 'sets': sets, 'rarities': rar.l, 'cards': cols}


def build_ja(tsets, tcards, H):
    hja = H.get('ja', {})
    rar = Rar()
    sets = {}
    for (asia, sid), s in tsets.items():
        nm = s.get('name') or {}
        if asia and nm.get('ja'):
            sets[sid] = [nm['ja'], (s.get('cardCount') or {}).get('official') or '', date(s.get('releaseDate'), 'ja'),
                         s['serie'], int(((s.get('thirdParty') or {}).get('cardmarket')) or 0)]
    cols = {k: [] for k in ('id', 'ja', 'en', 'r', 'v', 'cm', 'img', 'dex')}
    vus = set()
    for c in tcards:
        if not c['_asia'] or not c['name'].get('ja') or c['_set'] not in sets:
            continue
        cid = f"{c['_set']}-{c['localId']}"
        h = hja.get(cid)
        vus.add(cid)
        for k, x in zip(cols, (cid, c['name']['ja'], c['name'].get('en') or '', rar(c.get('rarity')), variantes(c), cm_id(c),
                                img_code((h and h[1]) or ''), int((c.get('dexId') or [0])[0] or 0))):
            cols[k].append(x)
    # Vieilles cartes japonaises sans fiche TCGdex, ajoutées par tools/jp_images.py (nom anglais, image vendor/jp)
    for cid, v in hja.items():
        if cid == '_sets' or cid in vus:
            continue
        n, im = v
        k = cid.rsplit('-', 1)[0]
        if k not in sets:
            st = hja['_sets'].get(k) or ['', '']
            sets[k] = [st[0], st[1] if len(st) > 1 else '', '', '', 0]
        for kk, x in zip(cols, (cid, '', n, 0, '', 0, img_code(im), 0)):
            cols[kk].append(x)
    print(f'ja.json : {len(cols["id"])} cartes, {len(sets)} extensions, {sum(1 for x in cols["img"] if x)} avec image', flush=True)
    return {'v': 1, 'date': time.strftime('%Y-%m-%d'), 'sets': sets, 'rarities': rar.l, 'cards': cols}


def build_species(path):
    """Noms des Pokémon (CSV PokeAPI pokemon_species_names) : 9 = en, 5 = fr, 11 = ja (kanji/kana)."""
    by = {}
    with open(path, encoding='utf-8') as f:
        for row in csv.DictReader(f):
            lang = {'9': 1, '5': 2, '11': 3, '1': 4}.get(row['local_language_id'])
            if lang:
                by.setdefault(int(row['pokemon_species_id']), {})[lang] = row['name']
    out = [[i, x.get(1, ''), x.get(2) or x.get(1, ''), x.get(3) or x.get(4, '')] for i, x in sorted(by.items()) if x.get(1)]
    print(f'species.json : {len(out)} Pokémon', flush=True)
    return out


def ecrire(name, data, mini):
    path = os.path.join(OUT, name)
    n = len(data) if isinstance(data, list) else len(data['cards']['id'])
    try:
        old = json.load(open(path))
        old_n = len(old) if isinstance(old, list) else len(old['cards']['id'])
    except Exception:
        old, old_n = None, 0
    sans_date = lambda x: {k: v for k, v in x.items() if k != 'date'} if isinstance(x, dict) else x
    if old is not None and sans_date(old) == sans_date(data):
        print(f'{name} : inchangé', flush=True)
        return
    if n < mini or n < old_n * 0.9:   # source incomplète : on garde l'ancienne base
        print(f'{name} : {n} entrées (avant {old_n}, minimum {mini}) -> NON écrit', flush=True)
        return
    os.makedirs(OUT, exist_ok=True)
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
    print(f'{name} : écrit ({os.path.getsize(path) // 1024} Ko)', flush=True)


if __name__ == '__main__':
    H = lire_hashes()
    tsets, tcards = lire_tcgdex(arg('--tcgdex'))
    psets, pcards = lire_ptcg(arg('--ptcg'))
    ecrire('cards.json', build_intl(tsets, tcards, psets, pcards, H), 15000)
    ecrire('ja.json', build_ja(tsets, tcards, H), 3000)
    if arg('--species'):
        ecrire('species.json', build_species(arg('--species')), 1000)
