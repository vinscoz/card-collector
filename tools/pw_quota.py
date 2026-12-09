"""Quota PokéWallet partagé entre jp_images.py et sealed_images.py.
Gratuit : 100 requêtes/heure, 1 000/jour. Pro : 5 000/heure, 50 000/jour (pokewallet.io/pricing, déc. 2026).
Chaque requête est notée (heure Unix) dans vendor/pokewallet-usage.txt, gardé sur 24 h et commité avec les images ;
1re ligne « plan pro|free ». Chaque passage prend tout ce qui reste sur l'heure et sur les 24 h glissantes.
Les réponses portent X-RateLimit-Limit/Remaining-Hour/Day : dès la 1re réponse, ces chiffres font foi (plan compris).
Sans ces en-têtes, bascule automatique : un refus 429 en mode pro (fin de l'essai) repasse en gratuit ; en gratuit, une fois le quota
de l'heure pris, une requête d'essai est tentée : si elle passe, l'abonnement Pro est actif et on repasse en pro."""
import os, time

LOG = 'vendor/pokewallet-usage.txt'
PLANS = {'free': (96, 990), 'pro': (4900, 49000)}   # petite marge sous les limites officielles
DUREE_MAX = 50 * 60   # un passage s'arrête après 50 min pour commiter (le suivant reprend)

_log, plan, _debut, _essai, _essai_fait, _reste = [], 'pro', time.time(), False, False, None


def charger(bavard=True):
    global _log, plan
    t = time.time()
    try:
        lignes = open(LOG).read().split('\n')
    except FileNotFoundError:
        lignes = []
    if lignes and lignes[0].startswith('plan '):
        plan = lignes[0].split()[1] if lignes[0].split()[1] in PLANS else 'pro'
    _log = [int(x) for x in lignes if x.isdigit() and t - int(x) < 86400]
    bavard and print(f'PokéWallet : plan {plan}, {len(_log)} requêtes sur 24 h, {_libres(plan)} disponibles')


def _libres(p):
    t = time.time()
    h, j = PLANS[p]
    return max(0, min(h - sum(t - x < 3600 for x in _log), j - len(_log)))


def disponible():
    """Requêtes encore permises maintenant (0 = s'arrêter)."""
    if time.time() - _debut > DUREE_MAX:
        return 0
    if _reste is not None:
        return max(0, _reste - 2)   # 2 de marge
    n = _libres(plan)
    if n == 0 and plan == 'free' and not _essai_fait and _libres('pro'):
        return 1   # une requête d'essai (notée par noter) : Pro activé ?
    return n


def reponse(status, headers=None):
    """À appeler après chaque réponse PokéWallet : ajuste le plan et le reste disponible."""
    global plan, _essai, _reste
    h = {k.lower(): v for k, v in (headers or {}).items()}
    try:
        _reste = min(int(h['x-ratelimit-remaining-hour']), int(h['x-ratelimit-remaining-day']))
        p = 'pro' if int(h['x-ratelimit-limit-hour']) > 100 else 'free'
        if p != plan:
            print(f'PokéWallet : plan {p} (limite {h["x-ratelimit-limit-hour"]}/h, {h["x-ratelimit-limit-day"]}/jour)')
        plan = p
        if status == 429:
            _reste = 0
        return
    except (KeyError, ValueError):
        pass
    if status == 429:
        if plan != 'free':
            print('PokéWallet : quota refusé (429), retour au plan gratuit')
        plan = 'free'
    elif _essai and plan == 'free' and status < 400:
        print('PokéWallet : requête au-delà du quota gratuit acceptée, plan pro')
        plan = 'pro'
    _essai = False


def noter():
    global _essai, _essai_fait
    if _reste is None and plan == 'free' and not _libres(plan):
        _essai = _essai_fait = True
    _log.append(int(time.time()))


def sauver():
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    t = time.time()
    with open(LOG, 'w') as f:
        f.write(f'plan {plan}\n' + ''.join(f'{x}\n' for x in _log if t - x < 86400))


def attente():
    """Secondes à attendre avant que le quota (d'après le journal) libère des requêtes ; 1 h au plus."""
    charger(False)
    if _libres(plan):
        return 0
    t, (h, j) = time.time(), PLANS[plan]
    heure = sorted(x for x in _log if t - x < 3600)
    w = heure[-h] + 3600 - t if len(heure) >= h else 0
    if len(_log) >= j:
        w = max(w, sorted(_log)[-j] + 86400 - t)
    return int(min(max(w, 0) + 30, 3600))


if __name__ == '__main__':
    print(attente())
