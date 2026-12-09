"""Quota PokéWallet partagé entre jp_images.py et sealed_images.py.
Gratuit : 100 requêtes/heure, 1 000/jour. Pro : 5 000/heure, 50 000/jour (pokewallet.io/pricing, déc. 2026).
Chaque requête est notée (heure Unix) dans vendor/pokewallet-usage.txt, gardé sur 24 h et commité avec les images ;
1re ligne « plan pro|free ». Chaque passage prend tout ce qui reste sur l'heure et sur les 24 h glissantes.
Bascule automatique : un refus 429 en mode pro (fin de l'essai) repasse en gratuit ; en gratuit, une fois le quota
de l'heure pris, une requête d'essai est tentée : si elle passe, l'abonnement Pro est actif et on repasse en pro."""
import os, time

LOG = 'vendor/pokewallet-usage.txt'
PLANS = {'free': (96, 990), 'pro': (4900, 49000)}   # petite marge sous les limites officielles
DUREE_MAX = 50 * 60   # un passage s'arrête après 50 min pour commiter (le suivant reprend)

_log, plan, _debut, _essai, _essai_fait = [], 'pro', time.time(), False, False


def charger():
    global _log, plan
    t = time.time()
    try:
        lignes = open(LOG).read().split('\n')
    except FileNotFoundError:
        lignes = []
    if lignes and lignes[0].startswith('plan '):
        plan = lignes[0].split()[1] if lignes[0].split()[1] in PLANS else 'pro'
    _log = [int(x) for x in lignes if x.isdigit() and t - int(x) < 86400]
    print(f'PokéWallet : plan {plan}, {len(_log)} requêtes sur 24 h, {disponible()} disponibles')


def _libres(p):
    t = time.time()
    h, j = PLANS[p]
    return max(0, min(h - sum(t - x < 3600 for x in _log), j - len(_log)))


def disponible():
    """Requêtes encore permises maintenant (0 = s'arrêter)."""
    global _essai, _essai_fait
    if time.time() - _debut > DUREE_MAX:
        return 0
    n = _libres(plan)
    if n == 0 and plan == 'free' and not _essai_fait and _libres('pro'):
        _essai = _essai_fait = True   # une requête d'essai : Pro activé ?
        return 1
    return n


def reponse(status):
    """À appeler après chaque réponse PokéWallet : ajuste le plan."""
    global plan, _essai
    if status == 429:
        if plan != 'free':
            print('PokéWallet : quota refusé (429), retour au plan gratuit')
        plan = 'free'
    elif _essai and plan == 'free' and status < 400:
        print('PokéWallet : requête au-delà du quota gratuit acceptée, plan pro')
        plan = 'pro'
    _essai = False


def noter():
    _log.append(int(time.time()))


def sauver():
    os.makedirs(os.path.dirname(LOG), exist_ok=True)
    t = time.time()
    with open(LOG, 'w') as f:
        f.write(f'plan {plan}\n' + ''.join(f'{x}\n' for x in _log if t - x < 86400))
