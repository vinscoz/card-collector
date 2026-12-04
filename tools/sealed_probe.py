"""Test : images du scellé. PokéWallet (/images, variantes) et CDN TCGplayer (sans quota).
Lancé à la main (workflow « Test scellé PokéWallet »). Écrit vendor/sealed-probe.json (~5 requêtes PokéWallet)."""
import json, os, requests

KEY = os.environ.get('POKEWALLET_KEY', '').strip()
PW = 'https://api.pokewallet.io'
ID = 'pk_a60bbb484abc909686463e4f18ae62ddcc9c6109eeb9b7a95b04288d1210cc715a34d0594e422b7e'  # Rising Rivals Booster Box
out = {}
for p in [{'size': 'low'}, {}, {'size': 'high'}, {'size': 'low', 'language': 'en'}, {'language': 'en'}]:
    r = requests.get(PW + '/images/' + ID, params=p, headers={'X-API-Key': KEY}, timeout=60)
    out['pw ' + json.dumps(p)] = [r.status_code, r.headers.get('content-type'), len(r.content), r.text[:200] if r.status_code != 200 else '']
for u in ['https://tcgplayer-cdn.tcgplayer.com/product/98543_in_400x400.jpg', 'https://tcgplayer-cdn.tcgplayer.com/product/98543_200w.jpg',
          'https://product-images.tcgplayer.com/fit-in/437x437/98543.jpg']:
    r = requests.get(u, timeout=60, headers={'User-Agent': 'Mozilla/5.0'})
    out[u] = [r.status_code, r.headers.get('content-type'), len(r.content)]
json.dump(out, open('vendor/sealed-probe.json', 'w'), ensure_ascii=False, indent=1)
print(json.dumps(out, ensure_ascii=False))
