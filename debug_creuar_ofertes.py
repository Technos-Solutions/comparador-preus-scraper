# debug_creuar_ofertes.py — Contrast de les ofertes amb dues fonts independents (INCIDENCIES item 25,
# proposta del David, 07/12). Nomes lectura: no escriu res a Google Sheets.
#
# Per a cada supermercat que te seccio d'ofertes a la web (Bon Preu, Carrefour, Dia):
#   1. llegeix la seccio d'ofertes (producte, preu, text de la promocio, preu ratllat si n'hi ha);
#   2. ho creua amb el full Preus (el que ha llegit la cadena setmanal recorrent les categories);
#   3. mira a l'historic si el preu ha baixat aquesta setmana.
# Classificacio:
#   A confirmada        -> surt a la seccio d'ofertes i el preu es el mateix que a Preus
#   B preu diferent     -> surt a la seccio pero amb un altre preu: REVISAR (preu mal llegit o error web)
#   C no trobat a Preus -> surt a la seccio pero no a Preus (nom diferent o no el vam llegir)
#   D baixada sense oferta -> a Preus ha baixat >= 10% respecte la fila anterior de l'historic i no surt
#                          a la seccio d'ofertes: REVISAR (baixada real o error)
# Al final imprimeix tots els casos (gzip + base64) per fer-ne una pagina de revisio.
# Us: python debug_creuar_ofertes.py --sup=bonpreu|carrefour|dia
import base64
import gzip
import json
import os
import sys
import time
from collections import Counter, defaultdict

import gspread
from oauth2client.service_account import ServiceAccountCredentials

import scraper_main as sm

SUP = next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--sup=')), 'bonpreu')
NOMS = {'bonpreu': 'Bon Preu / Esclat', 'carrefour': 'Carrefour', 'dia': 'Dia'}
BAIXADA = 0.10


def num(x):
    try:
        return round(float(str(x).replace(',', '.')), 2)
    except (TypeError, ValueError):
        return None


# ── 1. Seccions d'ofertes ─────────────────────────────────────────────────────
def ofertes_bonpreu():
    s = sm.BonPreuEsclatScraper()
    s._crear_driver_nou()
    d = s.driver
    d.get(s.base_url)
    time.sleep(4)
    links = d.execute_script("""return Array.from(document.querySelectorAll('a[href*="/categories/"]')).map(a => a.href.split('?')[0])""")
    arrel = next(h for h in links if '/categories/ofertes/' in h.lower() and h.lower().split('/categories/')[1].count('/') == 1)
    d.get(arrel)
    time.sleep(4)
    fulles = []
    for nom, url in s.get_subcategories(arrel):
        d.get(url)
        time.sleep(4)
        fills = s.get_subcategories(url)
        fulles += [(nom, u) for _, u in fills] if fills else [(nom, url)]
    sortida = []
    for nom, url in fulles:
        abans = len(s.productes)
        n = s.extreure_productes_pagina(url)
        if not n and 'human' in s.driver.get_title().lower():
            s._crear_driver_nou()
            n = s.extreure_productes_pagina(url)
        estat = s.driver.execute_script(s.JS_ESTAT)
        print(f"   {nom[:35]:<35} productes {n} | ids a la pagina {len(estat.get('ids') or [])} | total que diu la web {estat.get('total')}")
        for p in s.productes[abans:]:
            sortida.append({'nom': p['producte'], 'preu': p['preu'], 'text': p.get('oferta') or nom,
                            'anterior': p.get('preu_anterior') or '', 'seccio': nom})
    s.driver.quit()
    return sortida


def ofertes_carrefour():
    s = sm.CarrefourScraper()
    s._crear_driver_nou()
    d = s.driver
    promos = {f'{s.web}/supermercado/super-precio/8783403201/s': 'Super Precio'}
    for cami, codi in (('/supermercado/bebidas', 'cat20003'), ('/supermercado/la-despensa', 'cat20001'),
                       ('/supermercado/drogueria-y-limpieza', 'cat20005'), ('/supermercado/frescos', 'cat20002'),
                       ('/supermercado/cuidado-personal-e-higiene', 'cat20004')):
        url = f'{s.web}{cami}/{codi}/c'
        d.get(url)
        time.sleep(3)
        s._superar_cloudflare(url)
        s._carregar_tota_la_pagina()
        for href, text in d.execute_script("""return Array.from(document.querySelectorAll('.badge')).map(b => {
                const a = b.querySelector('a.badge__link'), n = b.querySelector('.badge__name');
                return [a ? a.href.split('?')[0] : '', n ? (n.getAttribute('title') || n.innerText).trim() : ''];
            })"""):
            if href.startswith(s.web + '/supermercado/') and href.endswith('/s'):
                promos.setdefault(href, text)
    print(f'   Pagines de promocio trobades: {len(promos)}: {list(promos.values())[:30]}')
    sortida = []
    for url, text in list(promos.items())[:25]:
        n_promo = 0
        for offset in range(0, 24 * 15, 24):
            r = s.scrape_pagina(url if not offset else f'{url}?offset={offset}')
            if not r:
                break
            for _, p in r:
                sortida.append({'nom': p['producte'], 'preu': p['preu'], 'text': p.get('oferta') or text,
                                'anterior': p.get('preu_anterior') or '', 'seccio': text})
            n_promo += len(r)
            if len(r) < 24:
                break
        print(f'   {text[:30]:<30} {n_promo} productes ({url[-60:]})')
    s.driver.quit()
    return sortida


def ofertes_dia():
    s = sm.DiaScraper()
    d = sm.SeleniumBaseDriver(uc=True, headed=True)
    d.get(f'{s.base_url}/ofertas')
    time.sleep(8)
    links = d.execute_script("""return Array.from(document.querySelectorAll('a[href]')).map(a => [a.innerText.trim().slice(0, 50), a.href.split('?')[0]])
        .filter(x => /\\/ofertas\\/|\\/promociones\\//.test(x[1]))""")
    vistos, pagines = set(), [('Ofertas', f'{s.base_url}/ofertas')]
    for text, href in links:
        if href not in vistos:
            vistos.add(href)
            pagines.append((text or href.split('/')[-1], href))
    print(f'   Pagines d\'ofertes: {len(pagines)}: {[p[0] for p in pagines[:30]]}')
    sortida = []
    for nom, url in pagines[:40]:
        abans = len(s.productes)
        s.scrape_subcategoria(d, nom, url)
        for p in s.productes[abans:]:
            sortida.append({'nom': p['producte'], 'preu': p['preu'], 'text': p.get('oferta') or nom,
                            'anterior': p.get('preu_anterior') or '', 'seccio': nom})
        print(f'   {nom[:35]:<35} {len(s.productes) - abans} productes')
    d.quit()
    return sortida


# ── 2 i 3. Preus i historic ───────────────────────────────────────────────────
def dades_fulls(nom_sup):
    creds = ServiceAccountCredentials.from_json_keyfile_dict(
        json.loads(os.environ['GOOGLE_CREDENTIALS']),
        ['https://spreadsheets.google.com/feeds', 'https://www.googleapis.com/auth/drive'])
    client = gspread.authorize(creds)
    preus = defaultdict(list)
    data_preus = ''
    for f in client.open('Comparador_Preus_DB').worksheet('Preus').get_all_records():
        if f.get('supermercat') == nom_sup:
            preus[str(f['producte']).strip()].append((num(f['preu']), str(f.get('quantitat', ''))))
            data_preus = max(data_preus, str(f.get('data', ''))[:10])
    files = client.open('Comparador_Preus_Historic').worksheet('Historic_Preus').get_all_values(
        value_render_option='UNFORMATTED_VALUE')
    hist = defaultdict(list)
    for f in files[1:]:
        if len(f) >= 6 and f[1] == nom_sup:
            hist[str(f[2]).strip()].append((str(f[0])[:10], num(f[3]), f'{f[4]} {f[5]}'.strip()))
    return preus, hist, data_preus


def main():
    nom_sup = NOMS[SUP]
    inici = time.time()
    ofertes = {'bonpreu': ofertes_bonpreu, 'carrefour': ofertes_carrefour, 'dia': ofertes_dia}[SUP]()
    print(f'Seccio d\'ofertes: {len(ofertes)} productes llegits en {(time.time() - inici) / 60:.0f} min')
    preus, hist, data_preus = dades_fulls(nom_sup)
    data_hist = max((r[-1][0] for r in hist.values() if r), default='')
    print(f'Preus: {len(preus)} noms (data {data_preus}) | historic: {len(hist)} productes (ultima data {data_hist})')

    casos, vistos = [], set()
    for o in ofertes:
        if o['nom'] in vistos:
            continue
        vistos.add(o['nom'])
        llista = preus.get(o['nom'].strip())
        files_h = hist.get(o['nom'].strip(), [])
        previ = files_h[-2][1] if len(files_h) >= 2 else None
        if not llista:
            tipus = 'C'
        elif any(p == num(o['preu']) for p, _ in llista):
            tipus = 'A'
        else:
            tipus = 'B'
        casos.append({'tipus': tipus, 'nom': o['nom'], 'preu_oferta': num(o['preu']),
                      'preu_preus': [p for p, _ in (llista or [])], 'text': o['text'], 'seccio': o['seccio'],
                      'anterior_web': o['anterior'], 'preu_historic_previ': previ})
    for nom, files_h in hist.items():
        if nom in vistos or len(files_h) < 2 or files_h[-1][0] != data_hist:
            continue
        ara, abans = files_h[-1], files_h[-2]
        if ara[2] == abans[2] and ara[1] and abans[1] and ara[1] <= abans[1] * (1 - BAIXADA):
            casos.append({'tipus': 'D', 'nom': nom, 'preu_oferta': None, 'preu_preus': [ara[1]], 'text': '',
                          'seccio': '', 'anterior_web': '', 'preu_historic_previ': abans[1]})

    compte = Counter(c['tipus'] for c in casos)
    seccio = [c for c in casos if c['tipus'] != 'D']
    print('\n' + '=' * 100)
    print(f"{nom_sup}: {len(seccio)} productes a la seccio d'ofertes")
    print(f"   A confirmades (mateix preu que Preus): {compte['A']} ({compte['A'] / max(len(seccio), 1):.0%})")
    print(f"   B preu diferent (REVISAR):             {compte['B']}")
    print(f"   C no trobats a Preus:                  {compte['C']}")
    print(f"   D baixades >= {BAIXADA:.0%} sense oferta (REVISAR): {compte['D']}")
    a = [c for c in casos if c['tipus'] == 'A']
    amb_baixada = sum(1 for c in a if c['preu_historic_previ'] and c['preu_oferta'] < c['preu_historic_previ'])
    print(f"   De les confirmades, han baixat respecte l'historic: {amb_baixada}; "
          f"porten preu anterior de la web: {sum(1 for c in a if c['anterior_web'])}")
    print('   Per seccio:', dict(Counter((c['seccio'], c['tipus']) for c in seccio).most_common(40)))
    for t in 'BCDA':
        print(f'\nExemples {t}:')
        for c in [c for c in casos if c['tipus'] == t][:15]:
            print(f"   {c['nom'][:55]:<55} oferta {c['preu_oferta']} | Preus {c['preu_preus'][:3]} | "
                  f"historic previ {c['preu_historic_previ']} | {c['text'][:50]}")
    dades = {'supermercat': nom_sup, 'data_preus': data_preus, 'data_historic': data_hist, 'casos': casos}
    comprimit = base64.b64encode(gzip.compress(json.dumps(dades, ensure_ascii=False).encode())).decode()
    print('###INICI_B64###')
    for i in range(0, len(comprimit), 20000):
        print(comprimit[i:i + 20000])
    print('###FI_B64###')


if __name__ == '__main__':
    main()
