"""Ouvre TOUTES les fiches du site servi et vérifie : un seul gabarit de rubriques (10 rubriques, même ordre),
« Pourquoi recensé ? » renseigné partout, classification (type, thème, pôle, périmètre) jamais vide, statut affiché pour
les projets et seulement pour eux, date affichée dès que la fiche en porte une, niveau de fiabilité affiché, titre.

Origine : scan_fiches.py (V10g). Ce script imprimait des décomptes sans rien conclure ; ses constats de la V10j
(0 fiche sans « Pourquoi recensé ? », 0 classification vide, 0 fiche sans fiabilité, un seul gabarit) deviennent des
contrôles. Les décomptes « Date / période vide » et « Statut vide » (283 et 760 à la V10j) ne sont plus des nombres : on
vérifie qu'une date est affichée si et seulement si la fiche en porte une (hors personnes, jamais datées), et que le
statut n'apparaît que pour les projets, tous renseignés.
Usage : SCP_BASE=… [SCP_JSON=…] python3 test_toutes_les_fiches.py [sortie.json]"""
import collections
import json
import sys

from playwright.sync_api import sync_playwright

from commun import DONNEES, Bilan, charger, ecouter, verifier_donnees_servies

S = Bilan('toutes les fiches')
GABARIT = ('classification', 'domaine', 'affiliation', 'description', 'personnes', 'recense', 'fiabilite', 'profil', 'lien', 'source')
NIL = '—'
JS = r'''
() => {
  const out = [];
  for (const [id, e] of byId) {
    openDrawer(id, false);
    const d = document.querySelector('#drawer');
    const rubs = [...d.querySelectorAll('section.fld')].map(s => s.dataset.rub);
    const get = k => { const s = d.querySelector(`section.fld[data-rub="${k}"]`); return s ? s.innerText.replace(/\s+/g,' ').trim() : null; };
    const cls = {}; d.querySelectorAll('dl.clsf > dt').forEach(dt => { cls[dt.textContent.trim()] = dt.nextElementSibling.innerText.replace(/\s+/g,' ').trim(); });
    out.push({id, type: e.type, sub: e.subtype||'', rubs, recense: get('recense'), fiab: get('fiabilite'), cls,
              title: d.querySelector('h2') ? d.querySelector('h2').textContent.trim() : '',
              donnee_date: !!(e.periode || e.date || e.year)});
  }
  closeDrawer();
  return out;
}
'''

with sync_playwright() as p:
    b = p.chromium.launch(); pg = ecouter(b.new_page(viewport={'width': 1360, 'height': 900}), S)
    charger(pg)
    verifier_donnees_servies(S, pg)
    res = pg.evaluate(JS)
    b.close()
if len(sys.argv) > 1:
    json.dump(res, open(sys.argv[1], 'w', encoding='utf-8'), ensure_ascii=False)


def vide(v):
    return v in (None, '', NIL)


S.ok('toutes les fiches ont été ouvertes', len(res) == len(DONNEES['entities']), f'{len(res)} / {len(DONNEES["entities"])}')
tmpl = collections.Counter(tuple(r['rubs']) for r in res)
S.ok('P22 un seul gabarit de rubriques, les 10 rubriques dans l\'ordre', list(tmpl) == [GABARIT], {' > '.join(k): n for k, n in tmpl.most_common(3)})
vr = [r['id'] for r in res if not r['recense'] or r['recense'].split('Pourquoi recensé ?', 1)[-1].strip() in ('', NIL)]
S.ok('P21 « Pourquoi recensé ? » renseigné sur toutes les fiches', not vr, vr[:10])
for k in ['Type', 'Thème', 'Pôle', 'Périmètre']:
    v = [r['id'] for r in res if vide(r['cls'].get(k))]
    S.ok(f'P22 classification « {k} » jamais vide', not v, f'{len(v)} : {v[:8]}')
st_proj = [r['id'] for r in res if r['type'] == 'projet' and vide(r['cls'].get('Statut'))]
st_hors = [r['id'] for r in res if r['type'] != 'projet' and not vide(r['cls'].get('Statut'))]
S.ok('Statut affiché pour tous les projets, et seulement pour eux', not st_proj and not st_hors, f'projets sans statut {st_proj[:6]} ; autres avec statut {st_hors[:6]}')
d_pers = [r['id'] for r in res if r['type'] == 'personne' and not vide(r['cls'].get('Date / période'))]
d_manq = [r['id'] for r in res if r['type'] != 'personne' and r['donnee_date'] and vide(r['cls'].get('Date / période'))]
d_trop = [r['id'] for r in res if r['type'] != 'personne' and not r['donnee_date'] and not vide(r['cls'].get('Date / période'))]
n_nd = collections.Counter(r['type'] for r in res if vide(r['cls'].get('Date / période')))
S.ok('Date / période : affichée si et seulement si la fiche porte une date (personnes : jamais)', not d_pers and not d_manq and not d_trop,
     f'non datées par type {dict(n_nd)} ; écarts {(d_pers + d_manq + d_trop)[:6]}')
vf = [r['id'] for r in res if not r['fiab'] or r['fiab'].split('Fiabilité', 1)[-1].strip() in ('', NIL)]
S.ok('niveau de fiabilité affiché sur toutes les fiches', not vf, vf[:10])
vt = [r['id'] for r in res if not r['title']]
S.ok('titre affiché sur toutes les fiches', not vt, vt[:10])
S.console('aucune erreur JS ni avertissement de console pendant l\'ouverture des fiches')
sys.exit(S.fin())
