"""Test : PokéWallet fournit-il le scellé (displays, ETB…) avec des images ?
Lancé à la main (workflow « Test scellé PokéWallet »). Écrit vendor/sealed-probe.json, n'utilise que ~12 requêtes."""
import json, os, requests

KEY = os.environ.get('POKEWALLET_KEY', '').strip()
PW = 'https://api.pokewallet.io'
out = {}


def get(path, params=None, raw=False):
    r = requests.get(PW + path, params=params, headers={'X-API-Key': KEY}, timeout=60)
    return r.status_code, (r.content if raw else (r.json() if 'json' in r.headers.get('content-type', '') else r.text[:500]))


for q in ['Elite Trainer Box', 'Booster Box', 'Booster Bundle', 'Prismatic Evolutions', 'Display']:
    code, j = get('/search', {'q': q, 'limit': 10})
    out['search:' + q] = {'status': code, 'sample': j if not isinstance(j, dict) else {k: (v[:10] if isinstance(v, list) else v) for k, v in j.items()}}

# 1er résultat « Elite Trainer Box » : l'image existe-t-elle ?
try:
    res = out['search:Elite Trainer Box']['sample']
    items = res.get('results') or res.get('data') or res.get('cards') or []
    for it in items[:3]:
        code, b = get('/images/' + str(it.get('id')), {'size': 'low'}, raw=True)
        out.setdefault('images', []).append({'id': it.get('id'), 'status': code, 'bytes': len(b)})
except Exception as e:
    out['images_err'] = repr(e)

os.makedirs('vendor', exist_ok=True)
json.dump(out, open('vendor/sealed-probe.json', 'w'), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False)[:4000])
