/* Langue de l'interface : français, allemand, anglais.

   Les textes de l'interface sont dans i18n/<langue>.json (clé → texte). Un texte peut avoir des paramètres « {n} » et
   des formes du pluriel ({"one": …, "other": …}, choisies par Intl.PluralRules pour la langue). Le français est chargé
   en plus de la langue choisie : une clé absente d'une traduction s'affiche en français (tests/test_i18n.py vérifie
   qu'il n'en manque aucune). Le contenu collecté (titres, résumés, noms, motifs écrits par des personnes) n'est jamais
   traduit.

   Choix de la langue, dans l'ordre : paramètre ?lang= de l'adresse, choix enregistré dans ce navigateur, langue du
   navigateur, langue par défaut de l'instance (meta.instance.default_language). Seules les langues proposées par
   l'instance (meta.instance.languages) sont retenues. */
const I18N={lang:'fr', dict:{}, fr:{}, plural:new Intl.PluralRules('fr'), cache:{}, offered:['fr'], vars:{}};
/* I18N.vars : paramètres communs à tous les textes ({inst} = nom court de l'institution, {operator} = qui tient la
   cartographie) ; fixés par app.js depuis meta.instance. */
const I18N_ALL=['fr','de','en'];
const I18N_KEY='scp-lang';

async function i18nLoad(l){
  if(I18N.cache[l]) return I18N.cache[l];
  const r=await fetch(`i18n/${l}.json?v=${typeof APP_VERSION==='string'?APP_VERSION:''}`, {cache:'no-cache'});
  if(!r.ok) throw new Error(`i18n/${l}.json: ${r.status}`);
  const d=await r.json(); I18N.cache[l]=(d && typeof d==='object') ? d : {};
  return I18N.cache[l];
}
/* Langues proposées : celles de l'instance que l'interface connaît (repli : français seul). */
function i18nOffered(inst){
  const L=(Array.isArray(inst && inst.languages) ? inst.languages : []).map(x=>String(x).toLowerCase()).filter(x=>I18N_ALL.includes(x));
  return L.length ? [...new Set(L)] : ['fr'];
}
function i18nChoose(offered, def){
  const ok=l=>offered.includes(l);
  let q=''; try{ q=(new URLSearchParams(location.search).get('lang')||'').toLowerCase(); }catch{}
  if(ok(q)) return q;
  try{ const s=localStorage.getItem(I18N_KEY); if(ok(s)) return s; }catch{}
  for(const l of (navigator.languages && navigator.languages.length ? navigator.languages : [navigator.language||''])){
    const b=String(l||'').slice(0,2).toLowerCase(); if(ok(b)) return b; }
  def=String(def||'').toLowerCase();
  return ok(def) ? def : offered[0];
}
async function i18nUse(l){
  if(!I18N.fr || !Object.keys(I18N.fr).length) I18N.fr=await i18nLoad('fr');
  I18N.dict = l==='fr' ? I18N.fr : await i18nLoad(l).catch(()=>I18N.fr);
  I18N.lang=l;
  try{ I18N.plural=new Intl.PluralRules(l); }catch{ I18N.plural=new Intl.PluralRules('fr'); }
}
function i18nRemember(l){ try{ localStorage.setItem(I18N_KEY, l); }catch{} }

function _pick(v, p){
  if(v && typeof v==='object' && !Array.isArray(v)){
    const n=+(p && p.n!=null ? p.n : 0) || 0, c=I18N.plural.select(n);
    return v[c]!=null ? v[c] : (n===0 && v.zero!=null ? v.zero : v.other);
  }
  return v;
}
/* Texte brut (paramètres insérés tels quels). Clé inconnue partout → la clé elle-même (visible, et repérée par les tests). */
function t(k, p){
  let v=_pick(I18N.dict[k], p);
  if(v==null) v=_pick(I18N.fr[k], p);
  if(v==null) return k;
  const P=p ? Object.assign({}, I18N.vars, p) : I18N.vars;
  return String(v).replace(/\{(\w+)\}/g, (m, x)=>P[x]!=null ? String(P[x]) : m);
}
/* HTML : le texte de la traduction peut contenir des balises ; les paramètres sont échappés, sauf ceux dont le nom finit
   par « _html » (déjà du HTML sûr, construit par le code). */
function th(k, p){
  const q={}; for(const x in I18N.vars) q[x]=esc(I18N.vars[x]);
  if(p) for(const x in p) q[x]=x.endsWith('_html') ? p[x] : esc(p[x]);
  return t(k, q);
}
/* Une clé existe-t-elle (dans la langue ou en français) ? */
const hasKey=k=>I18N.dict[k]!=null || I18N.fr[k]!=null;
/* Texte d'une clé s'il existe, sinon le repli donné (texte du build en français, par exemple). */
const tOr=(k, fallback, p)=>hasKey(k) ? t(k, p) : fallback;

/* Nombres, pourcentages, dates, tri : conventions de la langue choisie. */
const fmtNum=n=>{ try{ return new Intl.NumberFormat(I18N.lang).format(n); }catch{ return String(n); } };
const collator=()=>new Intl.Collator(I18N.lang, {sensitivity:'base', numeric:true});
