# debug_ofertes.py — Diagnostic (nomes lectura) per a la INCIDENCIA 25: quina marca d'oferta
# dona cada supermercat (preu ratllat, preu anterior, etiqueta de promocio).
#
# No escriu res a Google Sheets ni toca scraper_main.py: n'importa les classes per obrir les pagines
# exactament com ho fa el scraper i, de cada pagina, mostra el contingut real (titol, mida de l'HTML,
# exemples) i tot el que sembli una promocio. Us: python debug_ofertes.py --sup=mercadona|bonpreu|
# carrefour|dia|bonarea
import json
import re
import sys
import time
from collections import Counter

import scraper_main as sm

PARAULES = re.compile(r'promo|offer|oferta|was|discount|descuento|saving|previous|original|strike|tachad|'
                      r'before|antes|anterior|badge|label|sticker|old|crossed|reduc', re.I)
SUP = next((a.split('=', 1)[1] for a in sys.argv[1:] if a.startswith('--sup=')), 'mercadona')
MAX_FULLES = 4


def titol(t):
    print('\n' + '=' * 100 + f'\n{t}\n' + '=' * 100)


def camins(o, prefix='', sortida=None):
    """Tots els camins de claus d'un JSON (p. ex. price.was.amount) amb el seu valor."""
    sortida = {} if sortida is None else sortida
    if isinstance(o, dict):
        for k, v in o.items():
            camins(v, f'{prefix}.{k}' if prefix else k, sortida)
    elif isinstance(o, list):
        if not o:
            sortida[prefix + '[]'] = '[]'
        for v in o[:3]:
            camins(v, prefix + '[]', sortida)
    else:
        sortida[prefix] = o
    return sortida


def resum_json(objectes, nom_fn):
    """Claus que sembla que parlen de promocions, i exemples amb valor."""
    freq, amb_valor, exemples = Counter(), Counter(), {}
    for o in objectes:
        for cami, valor in camins(o).items():
            freq[cami] += 1
            if PARAULES.search(cami) and valor not in (None, '', False, 0, '[]'):
                amb_valor[cami] += 1
                exemples.setdefault(cami, []).append((nom_fn(o), valor))
    print(f'\nObjectes: {len(objectes)}. Camins de claus (freq):')
    for cami, n in sorted(freq.items()):
        print(f'   {n:5} {cami}')
    print('\nCamins "de promocio" amb valor:')
    for cami, n in amb_valor.most_common():
        print(f'   {n:5} {cami}: ' + ' | '.join(f'{nom[:40]} = {str(v)[:60]}' for nom, v in exemples[cami][:4]))
    return amb_valor


def mercadona():
    import requests
    s = sm.MercadonaScraper()
    cats = requests.get(f'{s.base_url}/categories/?lang=es&wh=mad1', headers=s.headers).json()
    prods = []
    for cat in cats.get('results', []):
        for sub in cat.get('categories', []):
            d = requests.get(f"{s.base_url}/categories/{sub['id']}/?lang=es&wh=mad1", headers=s.headers).json()
            for sub2 in d.get('categories', []):
                prods.extend(sub2.get('products', []))
            time.sleep(0.2)
    titol(f'MERCADONA: {len(prods)} productes de l\'API')
    resum_json([p.get('price_instructions', {}) for p in prods], lambda o: '')
    print('\nValors de price_instructions que poden indicar oferta:')
    for clau in ('price_decreased', 'previous_unit_price', 'is_new', 'is_pack', 'unit_selector'):
        print(f'   {clau}: {Counter(str(p.get("price_instructions", {}).get(clau)) for p in prods).most_common(6)}')
    for p in [p for p in prods if p.get('price_instructions', {}).get('price_decreased')
              or p.get('price_instructions', {}).get('previous_unit_price')][:12]:
        pi = p['price_instructions']
        print(f"   {p['display_name'][:60]:<60} ara {pi.get('unit_price')} abans {pi.get('previous_unit_price')} "
              f"baixat={pi.get('price_decreased')}")
    print('\nExemple complet:', json.dumps(prods[0], ensure_ascii=False)[:2500])


def fulles_bonpreu(s, url, sortida, nivell=0):
    if len(sortida) >= MAX_FULLES or nivell > 4:
        return
    s.driver.get(url)
    time.sleep(3)
    subs = s.get_subcategories(url)
    if not subs:
        sortida.append(url)
        return
    for _, u in subs[:2]:
        fulles_bonpreu(s, u, sortida, nivell + 1)


def bonpreu():
    s = sm.BonPreuEsclatScraper()
    s._crear_driver_nou()
    d = s.driver
    print('Titol:', d.get_title(), '| HTML:', len(d.get_page_source()))
    cats = s.descobrir_categories()
    fulles = []
    for nom, url in cats:
        if any(c in nom.lower() for c in ('begudes', 'ctics', 'alimentaci', 'cura')):
            parcial = []
            fulles_bonpreu(s, url, parcial)
            fulles += parcial[:2]
    totes = {}
    for url in fulles[:8]:
        d.get(url)
        time.sleep(4)
        estat = d.execute_script(s.JS_ESTAT)
        print(f'\nFulla {url[-70:]} | titol: {d.get_title()[:50]} | estat: {estat.get("hi_ha_estat")} | ids: {len(estat.get("ids", []))}')
        detalls = s._productes_de_resposta(estat.get('entitats') or {}, {})
        pendents = [i for i in estat.get('ids', []) if i not in detalls][:s.MIDA_LOT_API]
        if pendents and (s.capcaleres_api or s._capturar_capcaleres_api()):
            status, text = d.execute_async_script(s.JS_PUT, s.URL_API_PRODUCTES, json.dumps(pendents), s.capcaleres_api)
            print(f'   PUT API: {status}, {len(text)} car.')
            if status == 200:
                s._productes_de_resposta(json.loads(text), detalls)
        totes.update(detalls)
    objectes = list(totes.values())
    titol(f'BON PREU: {len(objectes)} productes de l\'estat de la pagina + API')
    amb = resum_json(objectes, lambda o: o.get('name', ''))
    print('\nClaus de "price":', Counter(tuple(sorted((o.get('price') or {}).keys())) for o in objectes).most_common(8))
    promo = [o for o in objectes if any(PARAULES.search(c) and v not in (None, '', False, 0, '[]')
                                        for c, v in camins(o).items())]
    print(f'\nProductes amb alguna clau de promocio amb valor: {len(promo)} de {len(objectes)}')
    for o in promo[:5]:
        print('\nEXEMPLE PROMO:', json.dumps(o, ensure_ascii=False)[:3000])
    normals = [o for o in objectes if o not in promo]
    if normals:
        print('\nEXEMPLE NORMAL:', json.dumps(normals[0], ensure_ascii=False)[:2000])


JS_TARGETES = """
    const [sel, re] = [arguments[0], new RegExp(arguments[1], 'i')];
    return Array.from(document.querySelectorAll(sel)).map(c => {
        const classes = [], ids = [];
        c.querySelectorAll('*').forEach(e => {
            (e.getAttribute('class') || '').split(/\\s+/).forEach(k => { if (k && re.test(k)) classes.push(k); });
            const t = e.getAttribute('data-test-id') || e.getAttribute('data-testid') || e.getAttribute('data-test');
            if (t) ids.push(t);
            if (getComputedStyle(e).textDecorationLine.includes('line-through') && e.innerText.trim())
                classes.push('LINE-THROUGH:' + e.innerText.trim().slice(0, 20));
        });
        const atributs = {};
        for (const a of c.attributes) atributs[a.name] = a.value.slice(0, 80);
        return {text: c.innerText.trim().replace(/\\s+/g, ' ').slice(0, 300), classes, ids, atributs,
                html: c.outerHTML.slice(0, 4000)};
    });
"""


def analitza_targetes(nom, targetes):
    titol(f'{nom}: {len(targetes)} targetes')
    cls, ids, atr = Counter(), Counter(), Counter()
    for t in targetes:
        cls.update(set(t['classes']))
        ids.update(set(t['ids']))
        atr.update(t['atributs'].keys())
    print('Atributs de la targeta:', atr.most_common(30))
    print('data-test-id:', ids.most_common(40))
    print('Classes/elements de preu o promocio:', cls.most_common(40))
    amb = [t for t in targetes if any(PARAULES.search(k) or k.startswith('LINE-THROUGH') for k in t['classes'])
           or any(PARAULES.search(i) for i in t['ids'])]
    print(f'\nTargetes amb indicis de promocio: {len(amb)} de {len(targetes)}')
    for t in amb[:12]:
        print('   ', t['text'][:200], '|', [k for k in t['classes'] if PARAULES.search(k) or k.startswith('LINE')][:6],
              '|', {k: v for k, v in t['atributs'].items() if 'price' in k or 'promo' in k})
    for t in amb[:3]:
        print('\nHTML PROMO:', t['html'])
    normals = [t for t in targetes if t not in amb]
    if normals:
        print('\nHTML NORMAL:', normals[0]['html'][:2500])


def carrefour():
    s = sm.CarrefourScraper()
    s._crear_driver_nou()
    d = s.driver
    fulles = []
    for cami, codi in (('/supermercado/bebidas', 'cat20003'), ('/supermercado/la-despensa', 'cat20001'),
                       ('/supermercado/cuidado-personal-e-higiene', 'cat20004')):
        url = f'{s.web}{cami}/{codi}/c'
        d.get(url)
        time.sleep(3)
        s._superar_cloudflare(url)
        fulles += [f'{s.web}{c}/{codi_sub}/c' for codi_sub, (c, _) in list(s._subcategories(cami).items())[:2]]
    targetes = []
    for url in fulles[:6]:
        d.get(url)
        time.sleep(3)
        if not s._superar_cloudflare(url):
            print('Cloudflare:', url)
            continue
        n = s._carregar_tota_la_pagina()
        print(f'Fulla {url} | titol: {d.get_title()[:50]} | HTML: {len(d.get_page_source())} | targetes: {n}')
        targetes += d.execute_script(JS_TARGETES, 'ul.product-card-list__list div[data-origin="list"]', PARAULES.pattern)
    analitza_targetes('CARREFOUR', targetes)


def driver_simple():
    return sm.SeleniumBaseDriver(uc=True, headed=True)


def dia():
    s = sm.DiaScraper()
    d = driver_simple()
    cats = s.descobrir_categories(d)
    print('Categories:', [c[0] for c in cats][:20])
    fulles = []
    for nom, url in cats:
        if any(c in nom.lower() for c in ('bebidas', 'despensa', 'lácteos', 'cuidado')):
            fulles += s.descobrir_subcategories(d, url)[:2]
    targetes = []
    for nom, url in fulles[:6]:
        d.get(url)
        time.sleep(8)
        for _ in range(5):
            d.execute_script('window.scrollTo(0, document.body.scrollHeight)')
            time.sleep(2)
        t = d.execute_script(JS_TARGETES, '.search-product-card', PARAULES.pattern)
        print(f'Fulla {nom} {url} | titol: {d.get_title()[:50]} | HTML: {len(d.get_page_source())} | targetes: {len(t)}')
        targetes += t
    analitza_targetes('DIA', targetes)


def bonarea():
    s = sm.BonAreaScraper()
    d = driver_simple()
    cats = s.descobrir_categories(d)
    print('Categories:', len(cats), cats[:5])
    targetes = []
    for url in cats[:6]:
        d.get(url + '_001')
        time.sleep(8)
        for _ in range(3):
            d.execute_script('window.scrollBy(0, 400);')
            time.sleep(1)
        t = d.execute_script(JS_TARGETES, 'div.block-product', PARAULES.pattern)
        print(f'Fulla {url} | titol: {d.get_title()[:50]} | HTML: {len(d.get_page_source())} | targetes: {len(t)}')
        targetes += t
    analitza_targetes('BONÀREA', targetes)


if __name__ == '__main__':
    {'mercadona': mercadona, 'bonpreu': bonpreu, 'carrefour': carrefour, 'dia': dia, 'bonarea': bonarea}[SUP]()
