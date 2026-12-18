# Converteix l'exportacio (dades_*.json) al format del prototip (data.json)
import json, re, sys
from collections import Counter, defaultdict
import os
S = os.path.dirname(os.path.abspath(sys.argv[0]))
d = json.load(open(sys.argv[1]))
SUPS = ["Mercadona", "Bon Àrea", "Dia", "Bon Preu / Esclat", "Carrefour"]
si = {s: i for i, s in enumerate(SUPS)}
G = [[g[0], g[1], g[2], g[3], g[4], g[5]] for g in d['grups']]
# Categoria del grup: la mes frequent dels seus productes (com normalitzador_v3.comparar)
cats = defaultdict(Counter)
for p in d['productes']:
    if p[7] is not None and p[7] >= 0 and p[4]:
        cats[p[7]][p[4]] += 1
for gid, c in cats.items():
    G[gid][1] = c.most_common(1)[0][0]
P = [[si[p[0]], p[1], p[2], str(p[3] or ''), p[7], p[6]] for p in d['productes'] if p[0] in si]
def num(x):
    try: return float(str(x).replace(',', '.'))
    except: return None
UN = {'g': ('g', 1), 'gr': ('g', 1), 'kg': ('g', 1000), 'ml': ('ml', 1), 'cl': ('ml', 10), 'l': ('ml', 1000), 'u': ('u', 1), 'ud': ('u', 1), 'uds': ('u', 1)}
def qty(q, env):
    s = str(q).strip().lower().replace(',', '.')
    m = re.match(r'^(\d+)\s*x\s*([\d.]+)\s*([a-z]+)', s)
    if m and m.group(3) in UN:
        u, f = UN[m.group(3)]; return float(m.group(1)) * float(m.group(2)) * f, u
    m = re.match(r'^([\d.]+)\s*([a-z]+)?', s)
    if not m: return None
    try: n = float(m.group(1))
    except: return None
    unit = m.group(2) or str(env).strip().lower()
    if unit in UN: u, f = UN[unit]; return n * f, u
    return None
VAR = ('pieza', 'granel', 'aprox', 'peça', 'unidad')
baix, puj, redu = [], [], []; stats = defaultdict(lambda: [0, 0, 0]); dates = Counter()
for a, b in d['canvis']:
    dates[(a[0], b[0])] += 1
fi = max(k[1] for k in dates)
# Data anterior: la cadena previa (la data de canvi mes recent abans de l'ultima). Un producte que
# canvia ara i tenia la fila anterior mes antiga vol dir que la setmana passada tenia el mateix preu.
latest = (max(k[1] for k in dates if k[1] < fi), fi)
for a, b in d['canvis']:
    if b[0] != latest[1]: continue
    pa, pb = num(a[3]), num(b[3])
    if not pa or not pb: continue
    s = b[1]
    if (str(a[4]), str(a[5])) == (str(b[4]), str(b[5])):
        r = pb / pa - 1; (puj if r > 0 else baix).append([s, b[2], pa, pb, round(r * 100, 1)]); stats[s][0 if r > 0 else 1] += 1
    else:
        stats[s][2] += 1
        env = (str(a[5]) + ' ' + str(b[5]) + ' ' + b[2]).lower()
        if any(v in env for v in VAR): continue
        qa, qb = qty(a[4], a[5]), qty(b[4], b[5])
        if not qa or not qb or qa[1] != qb[1]: continue
        if qb[0] < qa[0] * 0.97 and pb >= pa * 0.98:
            redu.append([s, b[2], pa, pb, str(a[4]), str(b[4]), round(((pb / qb[0]) / (pa / qa[0]) - 1) * 100, 1)])
baix.sort(key=lambda x: x[4]); puj.sort(key=lambda x: -x[4]); redu.sort(key=lambda x: -x[6])
of = {'baixades': baix[:80], 'pujades': puj[:40], 'reduflacio': redu, 'stats': dict(stats), 'dates': [str(latest[0])[:10], str(latest[1])[:10]]}
marques = {}
for m, s in d['marques']: marques.setdefault(s, []).append(m)
out = {'G': G, 'P': P, 'marques': marques, 'data': of['dates'][1], 'ofertes': of}
open(S + '/data.json', 'w').write(json.dumps(out, ensure_ascii=False, separators=(',', ':')))
print('dates', of['dates'], '| baixades', len(baix), 'pujades', len(puj), 'reduflacio', len(redu), dict(stats))
