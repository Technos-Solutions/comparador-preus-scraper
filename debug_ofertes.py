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
        time.sleep(8)
        if 'human' in d.get_title().lower():
            s._crear_driver_nou()
            d = s.driver
            d.get(url)
            time.sleep(8)
        estat = d.execute_script(s.JS_ESTAT)
        print(f'\nFulla {url[-70:]} | titol: {d.get_title()[:50]} | estat: {estat.get("hi_ha_estat")} | ids: {len(estat.get("ids", []))}')
        detalls = s._productes_de_resposta(estat.get('entitats') or {}, {})
        pendents = [i for i in estat.get('ids', []) if i not in detalls][:s.MIDA_LOT_API]
        if pendents and (s.capcaleres_api or s._capturar_capcaleres_api()):
            status, text = d.execute_async_script(s.JS_PUT, s.URL_API_PRODUCTES, json.dumps(pendents), s.capcaleres_api)
            print(f'   PUT API: {status}, {len(text)} car.')
            if status == 200:
                resposta = json.loads(text)
                if not getattr(s, '_vist_put', False):
                    s._vist_put = True
                    print('   Claus de la resposta:', list(resposta.keys()) if isinstance(resposta, dict) else type(resposta))
                    print('   Camins de la resposta:', sorted(set(re.sub(r'\[\]', '', c) for c in camins(resposta)))[:120])
                    print('   Text "promo/offer" a la resposta:', re.findall(r'.{80}(?:offer|promo|Abans).{120}', text)[:6])
                api = s._productes_de_resposta(resposta, {})
                print(f'   Productes del PUT: {len(api)}, amb offers: {sum(1 for o in api.values() if o.get("offers"))}')
                if api:
                    print('   EXEMPLE PUT:', json.dumps(next(iter(api.values())), ensure_ascii=False)[:2500])
                s._productes_de_resposta(resposta, detalls)
        totes.update(detalls)
    objectes = list(totes.values())
    titol(f'BON PREU: {len(objectes)} productes de l\'estat de la pagina + API')
    amb = resum_json(objectes, lambda o: o.get('name', ''))
    print('\nClaus de "price":', Counter(tuple(sorted((o.get('price') or {}).keys())) for o in objectes).most_common(8))
    promo = [o for o in objectes if any(PARAULES.search(c) and v not in (None, '', False, 0, '[]')
                                        for c, v in camins(o).items())]
    amb_oferta = [o for o in objectes if o.get('offers')]
    print(f'\nProductes amb offers: {len(amb_oferta)} de {len(objectes)}')
    print('Tipus de text (xifres -> #):', Counter(re.sub(r'[\d,.]+', '#', of.get('description', ''))
                                                  for o in amb_oferta for of in o['offers']).most_common(30))
    for o in amb_oferta[:25]:
        print(f"   {o.get('name', '')[:55]:<55} {((o.get('price') or {}).get('current') or {}).get('amount')} | "
              + ' / '.join(f"{of.get('description')} [{of.get('type')}, min {of.get('requiredProductQuantity')}]" for of in o['offers']))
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
    # Un exemple d'HTML per cada senyal que no surt a totes les targetes (els que surten a totes son
    # contenidors buits)
    vistos = set()
    for senyal, n in list(cls.most_common()) + list(ids.most_common()):
        if n >= len(targetes) * 0.9 or senyal in vistos or not (PARAULES.search(senyal) or senyal.startswith('LINE')):
            continue
        vistos.add(senyal)
        t = next(t for t in targetes if senyal in t['classes'] or senyal in t['ids'])
        print(f'\nHTML SENYAL {senyal} ({n}): {t["text"][:150]}\n{t["html"][:3500]}')
    # Textos de les etiquetes de promocio
    print('\nTextos de targetes amb senyal poc frequent:')
    rars = {k for k, n in list(cls.items()) + list(ids.items()) if n < len(targetes) * 0.9 and (PARAULES.search(k) or k.startswith('LINE'))}
    for t in [t for t in targetes if rars & (set(t['classes']) | set(t['ids']))][:40]:
        print('   ', t['text'][:220])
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
    fulles = fulles[:4] + [f'{s.web}/supermercado/super-precio/8783403201/s']
    d.get(f'{s.web}/supermercado/ofertas')
    time.sleep(4)
    s._superar_cloudflare(f'{s.web}/supermercado/ofertas')
    ofertes = d.execute_script("""return Array.from(document.querySelectorAll('a[href]')).map(a => a.href)
        .filter(h => /oferta|promo|precio|2x1|3x2/i.test(h))""")
    print('Links d\'ofertes:', sorted(set(ofertes))[:40])
    fulles += sorted(set(h for h in ofertes if h.endswith('/c') or h.endswith('/s')))[:3]
    targetes = []
    for url in fulles:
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
        if any(c in nom.lower() for c in ('aceites', 'café', 'yogures', 'agua', 'chocolates', 'cuidado')):
            slug = url.split('dia.es/')[1].split('/')[0]
            fulles += [x for x in s.descobrir_subcategories(d, url) if f'dia.es/{slug}/' in x[1]][:1]
    d.get(f'{s.base_url}/frutas/c/L105')
    time.sleep(6)
    ofertes = d.execute_script("""return Array.from(document.querySelectorAll('a[href]')).map(a => [a.innerText.trim(), a.href])
        .filter(x => /oferta|promo/i.test(x[1]))""")
    print('Links d\'ofertes:', ofertes[:30])
    vistos = set()
    fulles += [(n, h) for n, h in ofertes if h not in vistos and not vistos.add(h)][:3]
    targetes = []
    for nom, url in fulles[:9]:
        d.get(url)
        time.sleep(8)
        for _ in range(10):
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
    print('URL inicial:', d.current_url)
    ofertes = d.execute_script("""return Array.from(document.querySelectorAll('a[href]')).map(a => [a.innerText.trim().slice(0, 40), a.href])
        .filter(x => /oferta|promo|descompte|rebaix/i.test(x[0] + x[1]))""")
    print('Links d\'ofertes:', ofertes[:30])
    targetes = []
    for url in [c + '_010' for c in cats[:4]] + [c + '_020' for c in cats[10:13]] + list(dict.fromkeys(h for _, h in ofertes))[:3]:
        d.get(url)
        time.sleep(8)
        for _ in range(3):
            d.execute_script('window.scrollBy(0, 400);')
            time.sleep(1)
        t = d.execute_script(JS_TARGETES, 'div.block-product', PARAULES.pattern + '|tag-|ico-')
        print(f'Fulla {url} -> {d.current_url} | titol: {d.get_title()[:50]} | HTML: {len(d.get_page_source())} | '
              f'targetes: {len(t)} | {[x["text"][:30] for x in t[:4]]}')
        targetes += t
    analitza_targetes('BONÀREA', targetes)


def bonpreu_xarxa():
    """D'on treu la pagina les ofertes dels productes que no venen a l'estat inicial, i que hi ha a la
    seccio Ofertes de la web."""
    s = sm.BonPreuEsclatScraper()
    s._crear_driver_nou()
    d = s.driver
    # 1) Seccio Ofertes: subcategories i quants productes te cadascuna
    links = d.execute_script("""return Array.from(document.querySelectorAll('a[href*="/categories/"]'))
        .map(a => [a.innerText.trim(), a.href.split('?')[0]])""")
    ofertes = [(t, h) for t, h in links if '/categories/ofertes' in h.lower()]
    print('Links a Ofertes:', list(dict.fromkeys(ofertes))[:20])
    if ofertes:
        url = ofertes[0][1]
        d.get(url)
        time.sleep(8)
        subs = s.get_subcategories(url)
        print(f'Subcategories d\'Ofertes ({len(subs)}):', subs[:20])
        for nom, u in subs[:8]:
            d.get(u)
            time.sleep(8)
            if 'human' in d.get_title().lower():
                s._crear_driver_nou(); d = s.driver; d.get(u); time.sleep(8)
            estat = d.execute_script(s.JS_ESTAT)
            det = s._productes_de_resposta(estat.get('entitats') or {}, {})
            subs2 = s.get_subcategories(u)
            textos = Counter(re.sub(r'[\d,.]+', '#', of.get('description', '')) for o in det.values() for of in (o.get('offers') or []))
            print(f'   {nom[:40]:<40} ids {len(estat.get("ids", []))} total {estat.get("total")} | estat {len(det)} '
                  f'amb offers {sum(1 for o in det.values() if o.get("offers"))} | subcats {len(subs2)} | {textos.most_common(5)}')
    # 2) Fulla llarga: peticions de xarxa en fer scroll i etiquetes que es veuen
    url = 'https://www.compraonline.bonpreuesclat.cat/categories/alimentaci%C3%B3/olis-vinagres-sals-i-esp%C3%A8cies/olis/oli-d-oliva-verge-i-verge-extra/dc45f555-b1ed-439b-975b-19507728bc7b'
    d.get(url)
    time.sleep(8)
    try:
        d.get_log('performance')
    except Exception as e:
        print('log:', e)
    vistos = Counter()
    for _ in range(40):
        d.execute_script('window.scrollBy(0, 900);')
        time.sleep(0.7)
    time.sleep(3)
    peticions = []
    for entrada in d.get_log('performance'):
        m = json.loads(entrada['message'])['message']
        if m.get('method') == 'Network.requestWillBeSent':
            r = m['params']['request']
            peticions.append((r['method'], r['url']))
            vistos[(r['method'], r['url'].split('?')[0])] += 1
    print('\nPeticions en fer scroll (metode, url sense query):')
    for (met, u), n in vistos.most_common(60):
        if 'bonpreuesclat' in u and not re.search(r'\.(webp|jpg|png|svg|css|js|woff2?)$', u):
            print(f'   {n:3} {met} {u}')
    print('   Exemples amb query:', [u for met, u in peticions if 'api' in u][:15])
    textos = d.execute_script("""return Array.from(document.querySelectorAll('[data-test="fop-body"], [class*="product-card"], article'))
        .map(e => e.innerText.replace(/\s+/g, ' ').trim()).filter(t => /Abans|unitat|Lot/.test(t)).slice(0, 30)""")
    print('\nTargetes visibles amb text de promocio (despres de fer scroll):', len(textos))
    for t in textos[:30]:
        print('   ', t[:160])


if __name__ == '__main__':
    {'mercadona': mercadona, 'bonpreu': bonpreu, 'bonpreu_xarxa': bonpreu_xarxa, 'carrefour': carrefour, 'dia': dia, 'bonarea': bonarea}[SUP]()
