"""Lecture sans exécution des fichiers .ts du dépôt open source tcgdex/cards-database.

Chaque fichier contient un objet littéral JavaScript (« const card: Card = { ... } »). On le lit avec un
petit analyseur (objets, tableaux, chaînes, nombres, booléens) : aucun code du dépôt n'est exécuté.
Les références à d'autres fichiers (set: Set, serie: serie) deviennent None.
"""
import re

_NUM = re.compile(r'-?(?:\d+\.?\d*|\.\d+)(?:[eE][+-]?\d+)?')
_ID = re.compile(r'[A-Za-z_$][\w$]*')


class _P:
    def __init__(self, s):
        self.s, self.i = s, 0

    def ws(self):
        s = self.s
        while self.i < len(s):
            c = s[self.i]
            if c in ' \t\r\n,':           # virgules finales ignorées (tolérant)
                self.i += 1
            elif s.startswith('//', self.i):
                j = s.find('\n', self.i); self.i = len(s) if j < 0 else j
            elif s.startswith('/*', self.i):
                j = s.find('*/', self.i); self.i = len(s) if j < 0 else j + 2
            else:
                break

    def val(self):
        self.ws()
        c = self.s[self.i]
        if c == '{':
            return self.obj()
        if c == '[':
            return self.arr()
        if c in '\'"`':
            t = self.string()
            while True:                                  # « "a" + "b" »
                j = self.i
                while j < len(self.s) and self.s[j] in ' \t\r\n':
                    j += 1
                if j < len(self.s) and self.s[j] == '+':
                    self.i = j + 1; self.ws(); t += self.string()
                else:
                    return t
        m = _NUM.match(self.s, self.i)
        if m and (c.isdigit() or c in '-.'):
            self.i = m.end(); t = m.group()
            return float(t) if any(x in t for x in '.eE') else int(t)
        m = _ID.match(self.s, self.i)
        if m:
            self.i = m.end(); w = m.group()
            while self.i < len(self.s) and self.s[self.i] == '.':   # Enum.Valeur
                m = _ID.match(self.s, self.i + 1)
                if not m:
                    break
                self.i = m.end()
            return {'true': True, 'false': False}.get(w)
        raise ValueError(f'caractère inattendu {c!r} à {self.i}')

    def string(self):
        q, s, out = self.s[self.i], self.s, []
        self.i += 1
        while s[self.i] != q:
            c = s[self.i]
            if c == '\\':
                n = s[self.i + 1]
                if n == 'u':
                    out.append(chr(int(s[self.i + 2:self.i + 6], 16))); self.i += 6; continue
                out.append({'n': '\n', 't': '\t', 'r': '', '0': ''}.get(n, n)); self.i += 2; continue
            out.append(c); self.i += 1
        self.i += 1
        return ''.join(out)

    def key(self):
        self.ws()
        c = self.s[self.i]
        if c in '\'"`':
            return self.string()
        m = _ID.match(self.s, self.i) or _NUM.match(self.s, self.i)
        if not m:
            raise ValueError(f'clé illisible à {self.i}')
        self.i = m.end()
        return m.group()

    def obj(self):
        self.i += 1; o = {}
        while True:
            self.ws()
            if self.s[self.i] == '}':
                self.i += 1; return o
            if self.s.startswith('...', self.i):          # « ...autre » : ignoré
                self.i += 3; self.val(); continue
            k = self.key(); self.ws()
            if self.s[self.i] == ':':
                self.i += 1; o[k] = self.val()
            else:
                o[k] = None                                 # raccourci { serie }

    def arr(self):
        self.i += 1; a = []
        while True:
            self.ws()
            if self.s[self.i] == ']':
                self.i += 1; return a
            a.append(self.val())


_START = re.compile(r'(?:const|let|var)\s+\w+\s*(?::\s*[\w.<>\[\]]+\s*)?=\s*\{')


def parse_ts(text):
    """Objet littéral principal du fichier (dict) ou None."""
    m = _START.search(text)
    if not m:
        return None
    p = _P(text); p.i = m.end() - 1
    return p.obj()


if __name__ == '__main__':
    import sys
    print(parse_ts(open(sys.argv[1], encoding='utf-8').read()))
