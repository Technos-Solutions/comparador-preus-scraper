# debug_validar_ofertes.py — Validacio (nomes lectura) dels camps 'oferta' i 'preu_anterior' de
# scraper_main.py (INCIDENCIES item 25) abans de portar-los a master.
#
# Fa servir les classes de scraper_main.py de la branca sobre una mostra real de cada supermercat, NO
# escriu res a Google Sheets, i comprova:
#   - que el preu llegit es el mateix que hi ha a Preus (la cadena del dilluns) per als mateixos productes
#     (si difereix pot ser un canvi de preu real d'aquesta setmana: es mostren exemples);
#   - quants productes porten oferta, exemples, i que preu_anterior > preu.
# Us: python debug_validar_ofertes.py --sup=mercadona|bonpreu|carrefour|dia|bonarea
import sys
import time
from collections import Counter

import scraper_main as sm

SUP = next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--sup=')), 'mercadona')


def informe(nom_sup, productes, nom_full):
    print('\n' + '=' * 100 + f'\n{nom_sup}: {len(productes)} productes llegits amb el codi nou\n' + '=' * 100)
    if not productes:
        print('CAP PRODUCTE: el codi nou no llegeix res')
        return
    claus = Counter(k for p in productes for k in p)
    print('Camps:', dict(claus))
    preus = {}
    for f in sm.sheet.worksheet('Preus').get_all_records():
        if f.get('supermercat') == nom_full:
            preus.setdefault(str(f.get('producte', '')).strip(), f.get('preu'))
    iguals, diferents, nous, vists = 0, [], 0, set()
    for p in productes:
        vell = preus.get(p['producte'].strip())
        if p['producte'].strip() in vists:
            continue   # nom repetit: a Preus nomes hi ha el primer
        vists.add(p['producte'].strip())
        if vell in (None, ''):
            nous += 1
        elif abs(float(vell) - p['preu']) < 0.005:
            iguals += 1
        else:
            diferents.append((p['producte'], vell, p['preu'], p.get('oferta', '')))
    print(f"Preu vs full Preus (cadena del 30/11): iguals {iguals}, diferents {len(diferents)}, no hi son {nous}")
    for d in diferents[:12]:
        print(f"   {d[0][:60]:<60} full {d[1]} -> ara {d[2]} | oferta: {d[3][:60]}")
    # Noms repetits amb format diferent: desduplicar() de scraper_main nomes en deixa un
    per_nom = {}
    for p in productes:
        per_nom.setdefault(p['producte'].strip().lower(), set()).add((p['preu'], str(p.get('quantitat'))))
    repetits = {n: v for n, v in per_nom.items() if len(v) > 1}
    print(f"Noms repetits amb preu/format diferent: {len(repetits)} de {len(per_nom)} noms "
          f"({sum(len(v) - 1 for v in repetits.values())} productes que desduplicar() descarta)")
    for n, v in list(repetits.items())[:6]:
        print(f"   {n[:60]}: {sorted(v)}")
    amb = [p for p in productes if p.get('oferta')]
    amb_anterior = [p for p in productes if p.get('preu_anterior')]
    errors = [p for p in amb_anterior if not float(p['preu_anterior']) > p['preu']]
    print(f"Amb oferta: {len(amb)} ({len(amb) / len(productes):.0%}) | amb preu_anterior: {len(amb_anterior)} | "
          f"preu_anterior <= preu (error): {len(errors)}")
    print('Textos d\'oferta mes frequents:', Counter(p['oferta'] for p in amb).most_common(15))
    for p in amb[:25]:
        print(f"   {p['producte'][:55]:<55} {p['preu']:>7} € | abans {str(p.get('preu_anterior') or '-'):>6} | {p['oferta'][:70]}")


def driver_simple():
    return sm.SeleniumBaseDriver(uc=True, headed=True)


def mercadona():
    informe('MERCADONA', sm.MercadonaScraper().scrape_all(), 'Mercadona')


def bonarea():
    s = sm.BonAreaScraper()
    d = driver_simple()
    cats = s.descobrir_categories(d)
    for url in cats[:3]:
        s.scrape_categoria(d, url)
    d.quit()
    informe('BONÀREA', s.productes, 'Bon Àrea')


def dia():
    s = sm.DiaScraper()
    d = driver_simple()
    cats = s.descobrir_categories(d)
    fulles = []
    for nom, url in cats:
        if any(c in nom.lower() for c in ('aceites', 'café', 'agua', 'chocolates', 'cuidado', 'yogures')):
            slug = url.split('dia.es/')[1].split('/')[0]
            fulles += [x for x in s.descobrir_subcategories(d, url) if f'dia.es/{slug}/' in x[1]][:2]
    for nom, url in fulles[:10]:
        n = s.scrape_subcategoria(d, nom, url)
        print(f'   {nom}: {n} productes')
    d.quit()
    informe('DIA', s.productes, 'Dia')


def carrefour():
    s = sm.CarrefourScraper()
    s._crear_driver_nou()
    productes = []
    for url in ('https://www.carrefour.es/supermercado/bebidas/cerveza/cat20023/c',
                'https://www.carrefour.es/supermercado/la-despensa/alimentacion/cat20009/c',
                'https://www.carrefour.es/supermercado/bebidas/agua/cat20021/c',
                'https://www.carrefour.es/supermercado/cuidado-personal-e-higiene/bano-e-higiene-corporal/cat20028/c'):
        r = s.scrape_pagina(url)
        print(f'   {url}: {None if r is None else len(r)} productes')
        productes += [p for _, p in (r or [])]
    s.driver.quit()
    informe('CARREFOUR', productes, 'Carrefour')


def bonpreu():
    s = sm.BonPreuEsclatScraper()
    s._crear_driver_nou()
    inici = time.time()
    s.carregar_ofertes()
    print(f'   carregar_ofertes: {time.time() - inici:.0f} s')
    base = 'https://www.compraonline.bonpreuesclat.cat/categories/'
    for url in (base + 'alimentaci%C3%B3/olis-vinagres-sals-i-esp%C3%A8cies/olis/oli-d-oliva-verge-i-verge-extra/dc45f555-b1ed-439b-975b-19507728bc7b',
                base + 'begudes/aig%C3%BCes/aigua-amb-gas/c0ff3dca-e343-4cba-a674-b5c3d1e0b8f8',
                base + 'begudes/aig%C3%BCes/aigua-sense-gas/8571942c-b0c1-4399-a0b1-098846608c86',
                base + 'l%C3%A0ctics-i-ous/llet-i-begudes-vegetals/llet-sencera/7a425422-8ca4-45f1-8294-29fa0deafcef'):
        abans = len(s.productes)
        n = s.extreure_productes_pagina(url)
        if not n and 'human' in s.driver.get_title().lower():
            s._crear_driver_nou()
            n = s.extreure_productes_pagina(url)
        print(f'   {url.split("/")[-2]}: {n} productes, amb oferta {sum(1 for p in s.productes[abans:] if p["oferta"])}')
    s.driver.quit()
    informe('BON PREU', s.productes, 'Bon Preu / Esclat')


if __name__ == '__main__':
    {'mercadona': mercadona, 'bonpreu': bonpreu, 'carrefour': carrefour, 'dia': dia, 'bonarea': bonarea}[SUP]()
