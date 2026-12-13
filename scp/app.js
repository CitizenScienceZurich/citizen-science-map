/* Cartographie SC&P — outil utilitaire (filtres natifs + vues denses). Vanilla, sans build.
   Historique (instance d'origine) : v2 (2026-06-16) indicateur de fiabilité à 3 niveaux, vues Cartes/Liste/Analyse,
   lien profond, export Excel ; v3 (2026-09-23) 6 types d'affichage et sous-types, pôles en implication, filtre Statut,
   tiroir au gabarit unique, panneau « Méthode & aide » ; v3.1–v3.2 périodes des projets, anciens liens #id= ; v4
   (2026-09-24) définitions des sous-types, « Ressources retirées », « Proposer une correction » ; v5 recherche
   tolérante (apostrophes, autres noms), aucune URL brute visible, « Ce qui a changé », « Médiation » ; v6 filtre de
   sous-type, inventaire de la médiation, résumé de la règle des thèmes généré depuis les données. Les commentaires
   « V… §… » plus bas renvoient à ces décisions.
   v11 (2026-12, instance générique) : interface en français, allemand et anglais (i18n.js, i18n/<langue>.json, bouton
   FR | DE | EN) ; nom, logo, contact et unités de l'institution lus dans meta.instance (instance.toml, publié par le
   build) ; pôles désignés par leur CLÉ (liens partageables dans toutes les langues ; anciens libellés acceptés).
   Les textes du build (référentiels, règles, motifs) sont en français : affichés tels quels en français, traduits
   par clé dans les autres langues (repli : le texte du build). Front TOLÉRANT : chaque champ nouveau a un repli. */

/* ---- Référentiels de REPLI : utilisés tant que le build ne fournit pas meta.types / meta.poles / meta.themes /
   meta.fiabilite (les valeurs du build, quand elles existent, l'emportent). Les libellés sont dans i18n/<langue>.json
   (clés type.<clé>.*, theme.<clé>.*, fiab.*, statut.*). */
const DEFAULT_TYPES=[
  {key:'projet', subtypes:['subside FNS','projet européen']},
  {key:'structure', subtypes:['unité','infrastructure / plateforme','dispositif','réseau','événement / rencontre','organisation partenaire']},
  {key:'personne', subtypes:[]},
  {key:'publication', subtypes:['article','jeu de données','code','préprint','rapport','thèse','mémoire','ressource']},
  {key:'média', subtypes:['presse','radio','télévision','podcast','vidéo','magazine']},
  {key:'formation', subtypes:[]},
];
/* Anciennes catégories (build antérieur, anciens liens #type=…) → [type d'affichage, sous-type de repli] */
const OLD_TYPE={financement:['projet','subside / financement'],'unité':['structure','unité'],infrastructure:['structure','infrastructure / plateforme'],
  dispositif:['structure','dispositif'],initiative:['structure','initiative'],'réseau':['structure','réseau'],production:['publication',null],'chercheur·e':['personne',null]};
/* Couleur = TYPE d'article. Palette claire (AA), reprise des anciennes couleurs de type. */
const TYPE_STYLE={
  projet:      {solid:'#2f64a0', badgeBg:'#e4edf8', badgeText:'#1f4e7e'},
  structure:   {solid:'#1f8a5e', badgeBg:'#dcf1e6', badgeText:'#1a5a3c'},
  personne:    {solid:'#a85e1e', badgeBg:'#f5e7d2', badgeText:'#6e3c10'},
  publication: {solid:'#5750a0', badgeBg:'#e9e7f6', badgeText:'#3a3370'},
  'média':     {solid:'#0e7c86', badgeBg:'#d4eef1', badgeText:'#0a4f56'},
  formation:   {solid:'#8a6f12', badgeBg:'#f3e9c2', badgeText:'#564607'},
};
/* Pôles de repli si le build ne publie pas meta.poles : seulement les deux pôles que toute instance a (partenaires
   externes, repli « non identifié ») ; les unités de l'institution viennent de meta.poles / meta.instance.units. */
const DEFAULT_POLES=[{key:'external'}, {key:'unidentified'}];
const NI_KEY='unidentified', EXT_KEY='external';
/* Anciens libellés de pôle (liens partagés, build antérieur) → clé du pôle. L'instance n'en a pas (ceux de l'instance
   d'origine ne s'appliquent pas) ; le mécanisme et ses notices restent. */
const POLE_ALIAS={};
/* Nature du changement d'un ancien libellé de pôle (V5 §F5.4 : notice « ce pôle a été renommé ») ; absent = simple
   renommage. */
const POLE_ALIAS_KIND={};
const DEFAULT_THEMES=['formes','sante','enviro','democratie','humanites','sts','autres'].map(key=>({key}));
/* Anciens libellés de thème (liens #theme=<libellé> d'avant V1) → clé */
const OLD_THEME_LABELS={'Formes de recherche participative':'formes','Santé communautaire, coproduction & PPI':'sante',
  'Humanités numériques, mémoire & patrimoine':'humanites','STS, science-société & médiation':'sts'};
/* Repli si le build ne publie pas meta.fiabilite : seuils seuls (les textes sont dans i18n, clés fiab.*). */
const DEFAULT_FIAB={seuils:{haute:0.85, moyenne:0.72}};
const FIAB_LEVELS=['haute','moyenne','faible'];
/* « à venir » (DECISIONS_V3 §B3.2) : début attesté postérieur à la date du build ; bascule seule « en cours ».
   Les valeurs sont des identifiants (celles du build) ; libellés et définitions : clés statut.<id>.* ;
   meta.statuts [{valeur, libelle, description}] du build l'emporte en français. */
const STATUTS=[{v:'en cours'},{v:'à venir'},{v:'terminé'},{v:'nd'}];
const STATUT_KEY={'en cours':'ongoing','à venir':'upcoming','terminé':'ended','nd':'nd'};
/* Périmètre de la vue Analyse (« Ressources analysées ») ; un chip de type actif l'emporte. */
const ANA_SCOPES=[
  {k:'acteurs', types:['projet','structure','personne','formation']},
  {k:'publications', types:['publication']},
  {k:'medias', types:['média']},
  {k:'toutes', types:null},
];
const anaLabel=k=>t('ana.'+k);

let TYPES=DEFAULT_TYPES, POLES=DEFAULT_POLES.map(p=>({...p})), THEMES=DEFAULT_THEMES, FIAB=DEFAULT_FIAB;
/* Instance (meta.instance) : nom court, noms par langue, contact, logo, langues, unités. */
let INST={};
/* relMin : seuil HÉRITÉ d'un ancien lien #rel=… (curseur « Fiabilité ≥ » de V0), sémantique INCLUSIVE
   conservée tant que l'utilisateur ne choisit pas un niveau exact (0 = inactif). */
const state = {q:'', view:'cartes', theme:'', type:'', sous:'', pole:'', inst:'', statut:'', fiab:'', relMin:0, sort:'recent', ana:'acteurs', portee:''};  // tri par défaut = plus récent ; sous = sous-type (V6)
let DATA=null, ENTS=[], byPerson=new Map(), byId=new Map(), lastFocus=null, applyingHash=false, openId=null, aideOpen=false, aideSec='';
/* aideRef : identifiant de la fiche à citer dans « Proposer une correction » (#aide=correction&ref=<id>). */
let aideRef='';

const $=(s,e=document)=>e.querySelector(s), $$=(s,e=document)=>[...e.querySelectorAll(s)];
const norm=s=>(s||'').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g,'');
const esc=s=>(s==null?'':String(s)).replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
/* Clé ASCII d'un libellé (sous-types, périmètres) : « subside FNS » → « subside-fns ». Sert aux clés de traduction. */
const slug=s=>norm(String(s==null?'':s)).replace(/[^a-z0-9]+/g,'-').replace(/^-|-$/g,'');
/* href sûr : n'accepte que http(s)/mailto (durcissement, les liens viennent d'un pipeline de scraping). */
const safeUrl=u=>{ u=(u==null?'':String(u)).trim(); return /^(https?:|mailto:)/i.test(u) ? u : ''; };
/* éclaircit une couleur hex vers le blanc (p=0..1) — mi-teinte des pastilles de type. */
const mix=(hex,p)=>{const h=String(hex).replace('#','');const c=i=>parseInt(h.slice(i,i+2),16);
  const m=v=>Math.round(v+(255-v)*p).toString(16).padStart(2,'0');return '#'+m(c(0))+m(c(2))+m(c(4));};
const tc=e=>(TYPE_STYLE[e.type]||{}).solid||'#828981';
const cssVars = e => {const s=TYPE_STYLE[e.type]||{}; const c=s.solid||'#828981';
  return `--tc:${c};--badge-bg:${s.badgeBg||c};--badge-text:${s.badgeText||'#fff'}`;};
const host=u=>{try{return new URL(u).hostname.replace(/^www\./,'')}catch{return''}};
/* Collation de la langue choisie (accents, casse ignorés) — recréée au changement de langue. */
let COLL=new Intl.Collator('fr',{sensitivity:'base', numeric:true});
/* Objet « simple » ou {} : les sections meta nouvelles (redirections, retraits, perimetres…) sont optionnelles. */
const objOf=v=>(v && typeof v==='object' && !Array.isArray(v)) ? v : {};
/* Texte d'un référentiel du build (en français) : tel quel en français ; dans une autre langue, sa traduction (clé
   k), à défaut le texte du build. Sans texte du build : la clé (français compris). */
const bt=(k, fr)=>(I18N.lang==='fr' && fr) ? String(fr) : tOr(k, fr==null ? '' : String(fr));
/* Texte d'une instance par langue ({en, de, fr} ou chaîne) : langue choisie, sinon défaut de l'instance, sinon le premier. */
const byLang=v=>{ if(v==null) return ''; if(typeof v!=='object') return String(v);
  return String(v[I18N.lang] ?? v[INST.default_language] ?? Object.values(v).find(x=>x) ?? ''); };

/* ---- Recherche (V5 §F5.1 et §F5.6) : l'apostrophe typographique ’ (U+2019), l'apostrophe droite ' et
   l'absence d'apostrophe sont équivalentes (« Capt’AIR » = « Capt'AIR » = « CaptAIR », « L’éprouvette » =
   « L'éprouvette » = « Leprouvette ») ; espaces insécables et multiples = une espace. Même normalisation pour
   la requête ET l'index. 2e passe « compacte » (sans espaces ni tirets) : « Capt AIR » = « Capt-AIR » = « CaptAIR »
   (requêtes de 4 caractères et plus, pour ne pas élargir les recherches très courtes). ---- */
const APOS_RX=/['’‘ʼʻ`´′]/g;
const normS=s=>norm(s).replace(APOS_RX,'').replace(/[\s  ]+/g,' ').trim();
const compactS=s=>normS(s).replace(/[\s\-‐‑–—_]+/g,'');
// V8 : la forme compacte (sans espaces ni tirets) ne vaut qu'à partir d'un DÉBUT DE MOT — sinon « HESAV » était trouvé
// à cheval sur « recherc|he sav|ante » (csp-012), ce qui faussait le test « rechercher, puis filtrer par pôle »
// V10i : ... et finir à une FIN de mot (« FORS » trouvait « … for s… » à cheval sur deux mots : 10 faux résultats sur 14)
const hayOf=parts=>{ const words=normS(parts.join(' ')).split(' '); let pos=0; const st=[], en=[];
  const hc=words.map(w=>{ const c=w.replace(/[\-‐‑–—_]+/g,''); st.push(pos); pos+=c.length; en.push(pos); return c; }).join('');
  return {hay:words.join(' '), hayC:hc, hayS:new Set(st), hayE:new Set(en)}; };
// (frontière = début/fin d'un mot de l'index OU caractère qui n'est ni lettre ni chiffre : « captair, », « captair/captographies »)
const ALNUM_RX=/[\p{L}\p{N}]/u;
function compactAtWordStart(o, qc){ const h=o._hayC||''; let i=h.indexOf(qc);
  while(i>=0){ const j=i+qc.length;
    const okS = i===0 || (o._hayS && o._hayS.has(i)) || !ALNUM_RX.test(h[i-1]);
    const okE = j>=h.length || (o._hayE && o._hayE.has(j)) || !ALNUM_RX.test(h[j]);
    if(okS && okE) return true;
    i=h.indexOf(qc,i+1); } return false; }
function hayMatch(o, qs, qc){ return !qs || (o._hay||'').includes(qs) || (qc.length>=4 && compactAtWordStart(o, qc)); }
/* Liste de chaînes (tolérance : chaîne isolée, valeurs vides ou non textuelles écartées). */
const strList=v=>(Array.isArray(v)?v:(v==null?[]:[v])).filter(x=>x!=null && typeof x!=='object' && String(x).trim()).map(x=>String(x).trim());

/* ---- Textes affichés (V5 §F5.2) : aucune URL brute visible. Une adresse web dans un texte devient un lien
   court « domaine ↗ » (archive : « domaine (archive) ↗ ») ; les champs d'URL dédiés (theme_source_url,
   pole_source_url, evidence_url) donnent un lien « source ↗ ». Les identifiants de fiches publiées cités dans
   un texte (« fiche csp-080 ») deviennent des liens vers la fiche. Les codes internes de passe de collecte
   (« (lance-2026-08-08) », « (repechage-…) », « — D4 2026-09-24 », « ; DECISIONS_V3 §… ») sont retirés à
   l'affichage (le build V5 les retire aussi ; ceci couvre un build antérieur). ---- */
// adresses avec schéma, ou « www.domaine.tld/… » sans schéma (csp-081) ; « … » (motif tronqué) jamais dans l'URL
const URL_RX=/(?:https?:\/\/|\bwww\.(?=[a-z0-9-]+\.[a-z]{2,}))(?:(?!&quot;|&lt;|&gt;)[^\s<>"«»…])+/gi;
const withScheme=u=>/^www\./i.test(u) ? 'https://'+u : u;
const ID_RX=/\b(csp-\d{3,}|corp-pub-\d+|med-[0-9a-f]{10}|fns_[0-9a-z_]+|eu_g\d+|scp_(?:pers|chercheur)_[0-9a-z]+)\b/g;
const stripCodes=s=>String(s==null?'':s)
  .replace(/\s*\((?:lance|rep[eê]chage|quotidien)[-\w]*\)/gi,'')
  .replace(/\s*[—–]\s*D\d\s+\d{4}-\d{2}-\d{2}\b/g,'')
  .replace(/\s*;\s*DECISIONS_V\d[^;)]*/g,'');
/* Libellé court d'une URL (déjà échappée) : domaine ; web.archive.org → domaine archivé + « (archive) ». */
function urlLabel(u){
  const raw=withScheme(String(u).replace(/&amp;/g,'&'));
  const a=/^https?:\/\/web\.archive\.org\/web\/[^/]+\/(https?:\/\/.+)$/i.exec(raw);
  if(a){ const h=host(a[1]); return (h||'web.archive.org')+t('url.archive'); }
  return host(raw)||t('url.source');
}
function urlLink(u){
  let tail=(/[).,;:!?]+$/.exec(u)||[''])[0], url=tail?u.slice(0,-tail.length):u;
  if(tail[0]===')' && url.includes('(') && !url.includes(')')){ url+=')'; tail=tail.slice(1); }
  const lab=urlLabel(url);
  return `<a class="sl" href="${withScheme(url)}" target="_blank" rel="noopener" title="${esc(t('url.openTitle',{site:lab}))}">${esc(lab)} ↗</a>${tail}`;
}
function idLinks(seg){
  if(!byId.size) return seg;
  return seg.replace(ID_RX, id=>{ const e=byId.get(id); return e ? `<a class="idl" href="#id=${encodeURIComponent(id)}" data-open="${esc(id)}" title="${esc(t('url.openCard',{name:e.name||id}))}">${esc(id)}</a>` : id; });
}
/* Texte → HTML sûr : échappé, codes internes retirés, URL → liens courts, identifiants → liens. */
function richText(s){
  const h=esc(stripCodes(s)).trim(); if(!h) return '';
  let out='', last=0, m; URL_RX.lastIndex=0;
  while((m=URL_RX.exec(h))){ out+=idLinks(h.slice(last,m.index))+urlLink(m[0]); last=m.index+m[0].length; }
  return out+idLinks(h.slice(last));
}
/* Texte BRUT sans URL (cartes, infobulles) : adresse → domaine. */
const plainNoUrl=s=>stripCodes(s).replace(/(?:https?:\/\/|\bwww\.(?=[a-z0-9-]+\.[a-z]{2,}))[^\s<>"«»…]+/gi, u=>urlLabel(u.replace(/[).,;:!?]+$/,'')));
/* Domaine affiché (V6, ECARTS_V5_EXTRAS n° 2) : la formule de requête interne de la veille « construction « participator* /
   participatif » + processus de recherche » (domaine de 55 publications, seul contenu pour 19 d'entre elles) est rendue en
   clair ; le build peut la retirer, ceci couvre les données actuelles (le champ exporté reste celui des données). */
const QRY_RX=/construction\s*«\s*participator\*\s*\/\s*participatif\s*»\s*\+\s*processus de recherche/gi;
const cleanDomain=s=>String(s==null?'':s).replace(QRY_RX,()=>t('domain.participatoryQuery'));
/* Lien « source ↗ » d'un champ d'URL dédié (http(s) seulement). */
function srcLink(u){ u=safeUrl(withScheme(String(u==null?'':u).trim())); if(!/^https?:/i.test(u)) return '';
  return ` <a class="sl" href="${esc(u)}" target="_blank" rel="noopener" title="${esc(t('url.openTitle',{site:urlLabel(esc(u))}))}">${esc(t('url.sourceLink'))} ↗</a>`; }
/* Texte écrit par le build en français, sans code de traduction : marqué comme français dans une autre langue (lecteurs
   d'écran, infobulle). `html` est déjà sûr. */
const frText=html=>(I18N.lang==='fr' || !html) ? html : `<span lang="fr" title="${esc(t('ui.inFrench'))}">${html}</span>`;

/* ---- Types ---- */
const typeInfo=k=>TYPES.find(t=>t.key===k)||{key:k,label:'',plural:'',description:'',subtypes:[]};
const typeLabelK=k=>bt(`type.${k}.label`, typeInfo(k).label)||k;
const typePlural=k=>bt(`type.${k}.plural`, typeInfo(k).plural)||typeLabelK(k);
const typeDesc=k=>bt(`type.${k}.description`, typeInfo(k).description);
const typeLabel=e=>typeLabelK(e.type);
/* Sous-types (V4, §B7/§F1) : meta.types[].subtypes = [{valeur, description}] ; un build antérieur publie
   des chaînes (sans définition). Les deux formes sont lues ; jamais « [object Object] ». La valeur (française) est
   l'identifiant ; son libellé et sa définition sont traduits par clé (subtype.<slug>, subtype.<slug>.def). */
const subOf=s=>{ if(s && typeof s==='object'){ const v=[s.valeur,s.value,s.label].find(x=>x!=null && String(x).trim()!=='');
    return {v:v==null?'':String(v).trim(), d:String(s.description||s.definition||'').trim()}; }
  return {v:s==null?'':String(s).trim(), d:''}; };
const subList=t=>(Array.isArray(t&&t.subtypes)?t.subtypes:[]).map(subOf).filter(x=>x.v);
const subLabel=v=>v===NO_SUB ? t('sub.none') : bt('subtype.'+slug(v), v);
const subDescOf=(v, d)=>v===NO_SUB ? t('sub.none.def') : bt('subtype.'+slug(v)+'.def', d);
const subDesc=(k, st)=>{ if(!st) return ''; const x=subList(typeInfo(k)).find(y=>y.v===st); return x?subDescOf(x.v, x.d):''; };
// V8 : sous-type identique au type (« FORMATION · formation ») → non répété sur le badge
const subShown=e=> e.subtype && norm(e.subtype)!==norm(typeInfo(e.type).label||typeLabel(e)) && norm(subLabel(e.subtype))!==norm(typeLabel(e)) ? subLabel(e.subtype) : '';
const badgeText=e=>typeLabel(e)+(subShown(e)?' · '+subShown(e):'');
/* Badge : type en capitales + sous-type en casse normale (« STRUCTURE · réseau ») = plus court et lisible. */
const badgeHtml=e=>`<span class="badge" title="${esc(badgeText(e))}">${esc(typeLabel(e))}${subShown(e)?`<span class="sub"> · ${esc(subShown(e))}</span>`:''}</span>`;
function typeKeyOf(v){
  v=String(v||'').trim(); if(!v) return '';
  if(TYPES.some(t=>t.key===v)) return v;
  if(OLD_TYPE[v]) return OLD_TYPE[v][0];                         // #type=financement → projet, etc.
  const n=norm(v);
  // « media » sans accent, pluriel, libellé dans l'une des langues de l'interface
  const t=TYPES.find(t=>norm(t.key)===n||norm(t.plural||'')===n||norm(t.label||'')===n||norm(typePlural(t.key))===n||norm(typeLabelK(t.key))===n); if(t) return t.key;
  const o=Object.keys(OLD_TYPE).find(k=>norm(k)===n); return o?OLD_TYPE[o][0]:'';
}
/* ---- Filtre de sous-type (V6 §F6.1) ----
   Valeurs = sous-types portés par les fiches du type (ordre des définitions de meta.types, puis sous-types non définis
   par effectif décroissant) ; les fiches SANS sous-type forment la valeur « sans sous-type » (projets hors subside FNS /
   projet européen…), placée en dernier. La rangée n'apparaît que si le type a au moins deux valeurs. */
const NO_SUB='sans sous-type';
const subKeyOf=e=>(e.subtype!=null && String(e.subtype).trim()) ? String(e.subtype).trim() : NO_SUB;
function subOptions(type){
  if(!type) return [];
  const cnt={}; ENTS.forEach(e=>{ if(e.type===type){ const k=subKeyOf(e); cnt[k]=(cnt[k]||0)+1; } });
  const out=[];
  subList(typeInfo(type)).forEach(x=>{ if(cnt[x.v] && x.v!==NO_SUB && !out.some(o=>o.v===x.v)) out.push({v:x.v, d:subDescOf(x.v, x.d), n:cnt[x.v]}); });
  Object.keys(cnt).filter(k=>k!==NO_SUB && !out.some(o=>o.v===k)).sort((a,b)=>(cnt[b]-cnt[a])||COLL.compare(a,b)).forEach(k=>out.push({v:k, d:'', n:cnt[k]}));
  if(cnt[NO_SUB]) out.push({v:NO_SUB, d:t('sub.none.cardsDef'), n:cnt[NO_SUB]});
  return out.length>1 ? out : [];
}
/* Valeur d'un lien #sous=… pour un type : exacte, sa clé (« subside-fns »), sans accents / casse / apostrophes
   (« reseau » → « réseau »), ou son libellé dans une langue de l'interface ; '' sinon. */
function subMatch(type, v){
  v=String(v==null?'':v).trim(); if(!v || !type) return '';
  const opts=subOptions(type);
  const x=opts.find(o=>o.v===v) || opts.find(o=>slug(o.v)===slug(v)) || opts.find(o=>normS(o.v)===normS(v)) || opts.find(o=>normS(subLabel(o.v))===normS(v));
  return x ? x.v : '';
}

/* ---- Pôles : désignés par leur CLÉ (meta.poles[].key, unités de l'instance) ; libellés par langue ----
   Libellé, libellé court, description : unité de l'instance (meta.instance.units, instance.toml) dans la langue
   choisie ; sinon traduction par clé (pole.<clé>.*) ; sinon texte du build (français). */
const poleInfo=k=>POLES.find(x=>x.key===k)||null;
const unitOf=k=>(Array.isArray(INST.units)?INST.units:[]).find(u=>u && u.id===k)||null;
function poleField(k, f){
  const u=unitOf(k), i=poleInfo(k)||{};
  const fromUnit=u ? byLang(u[f==='description'?'description':f]) : '';
  if(fromUnit) return fromUnit;
  if(f==='short' && u && !u.short) return byLang(u.label);
  return bt(`pole.${k}.${f}`, i[f]) || (f==='label' ? String(i.label||k||'') : '');
}
const poleLabel=k=>k ? poleField(k,'label') : '';
const shortPole=k=>{ if(!k) return ''; return poleField(k,'short') || poleLabel(k); };
const poleDesc=k=>k ? poleField(k,'description') : '';
/* Clé d'un pôle désigné par sa clé, son libellé (build, ancien lien) ou son libellé court, dans une langue de
   l'interface ; ancien libellé (POLE_ALIAS) → clé actuelle ; inconnu → la valeur telle quelle (notice). */
function canonPole(v){
  v=String(v||'').trim(); if(!v) return '';
  if(poleInfo(v)) return v;
  if(POLE_ALIAS[v]) return POLE_ALIAS[v];
  const dash=s=>norm(s).replace(/\s*[-‐‑‒–—―]\s*/g,' – ');                        // V10f : « X - rattachement… »
  const n=norm(v);
  const i=POLES.find(x=>[x.label, x.short, poleLabel(x.key), shortPole(x.key)].some(l=>l && (norm(l)===n || dash(l)===dash(v))));   // #pole=SCMS accepté
  if(i) return i.key;
  const a=Object.keys(POLE_ALIAS).find(k=>norm(k)===n);                            // ancien libellé, casse/accents libres
  return a ? POLE_ALIAS[a] : v;
}
/* Pôle doté d'une rubrique d'aide propre (V6 §F6.2) : le pôle de la médiation scientifique (clé « scms » ou libellé
   de la médiation) renvoie à « Médiation » (#aide=mediation). */
/* Unité de la médiation scientifique : celle qu'instance.toml marque « help = "mediation" » (meta.instance.units). */
const isScms=k=>(Array.isArray(INST.units)?INST.units:[]).some(u=>u && u.id===k && u.help==='mediation');
/* La rubrique « Médiation » n'existe que si l'institution publie un texte (corrections, « textes ») ou marque une unité. */
const hasMediation=M=>{ const md=objOf(M).mediation;
  return (typeof md==='string' && !!md.trim()) || (md && typeof md==='object') || POLES.some(p=>isScms(p.key)); };
const poleAide=k=>isScms(k) ? 'mediation' : '';
const medTip=()=>t('med.tip');
/* Infobulle d'un pôle (filtre, matrice, aide) : description publiée + renvoi à sa rubrique d'aide, s'il y en a une. */
const poleTitle=k=>{ const d=poleDesc(k); return [d, poleAide(k)==='mediation'?medTip():''].filter(Boolean).join(' — '); };
const poleHelpBtn=(k, cls)=>poleAide(k) ? `<button type="button" class="${cls||'linkbtn'}" data-aide="${poleAide(k)}" title="${esc(medTip())}" aria-label="${esc(t('med.btnLabel'))}">?</button>` : '';
const partnersOf=e=>e._poles.filter(p=>p!==e.pole);
/* Rôle du pôle principal : une PERSONNE n'est pas « portée » par un pôle, elle y est rattachée.
   `pole_role` du build (V2) l'emporte ; repli selon le type. */
const isPers=e=>e.type==='personne';
const roleOf=e=>(typeof e.pole_role==='string' && e.pole_role.trim()) ? e.pole_role.trim() : (isPers(e)?'rattachement':'porteur');
const isRatt=e=>norm(roleOf(e))==='rattachement';
const roleLabel=e=>bt('pole.role.'+slug(roleOf(e)), roleOf(e));
const partWord=(e,n)=>t(isRatt(e)?'pole.otherAttachments':'pole.partners', {n});
const poleShortList=e=>{ const pa=partnersOf(e); return shortPole(e.pole)+(pa.length?' + '+pa.map(shortPole).join(', '):''); };
const poleTip=e=>{ const pa=partnersOf(e), r=isRatt(e);
  return (e.pole?t(r?'pole.tip.attachment':'pole.tip.lead',{pole:poleLabel(e.pole)}):t(r?'pole.tip.noAttachment':'pole.tip.noLead'))
    +(pa.length?t('pole.tip.partners',{word:partWord(e,pa.length), list:pa.map(poleLabel).join(', ')}):''); };

/* ---- Thèmes ---- */
const themeOf=k=>THEMES.find(t=>t.key===k)||{};
const tlabel=k=>bt(`theme.${k}.label`, themeOf(k).label)||k||'';
const themeDesc=k=>bt(`theme.${k}.description`, themeOf(k).description);
/* Libellé COURT d'un thème (carte, V5 §F5.7) : `short`/`court` du build s'il existe (français), sinon clé
   theme.<clé>.short, sinon la partie avant la virgule (comme les en-têtes de la matrice), sans « (non classés) » ni
   « de la recherche participative ». */
function themeShort(k){
  const x=themeOf(k); const s=[x.short,x.court].find(v=>typeof v==='string' && v.trim());
  if(I18N.lang==='fr' && s) return s.trim();
  if(hasKey(`theme.${k}.short`)) return t(`theme.${k}.short`);
  return String(tlabel(k)).split(',')[0].replace(/\s*\([^)]*\)\s*$/,'').replace(/\s+de la recherche participative$/i,'').trim();
}
function themeKeyOf(v){
  v=String(v||'').trim(); if(!v) return '';
  if(THEMES.some(t=>t.key===v)) return v;
  const n=norm(v); const x=THEMES.find(t=>norm(t.label||'')===n||norm(tlabel(t.key))===n); if(x) return x.key;
  const o=Object.keys(OLD_THEME_LABELS).find(k=>norm(k)===n); return o?OLD_THEME_LABELS[o]:'';
}

/* ---- Fiabilité : 3 niveaux EXACTS (seuils de meta.fiabilite) ---- */
const confTier=c=>{ if(c==null||c==='') return ''; c=+c||0; const s=FIAB.seuils||DEFAULT_FIAB.seuils;
  return c>=s.haute?'haute':c>=s.moyenne?'moyenne':'faible'; };
const fiabOf=v=>FIAB_LEVELS.includes(v)?v:'';
const tierLabel=k=>t('fiab.level.'+k);
const fiabText=k=>bt('fiab.'+k, FIAB[k]);
/* Ancien curseur « Fiabilité ≥ » (#rel=0.85|0.72) : sémantique INCLUSIVE conservée (décision V2) —
   rel ≥ seuil haute = niveau « haute » (niveau le plus élevé : exact et inclusif coïncident) ;
   en dessous → seuil numérique `relMin` (« ≥ moyenne » garde aussi les « haute », comme en V0). */
function applyRel(r){
  r=parseFloat(r); if(!(r>0)) return;
  const s=FIAB.seuils||DEFAULT_FIAB.seuils;
  if(r>=s.haute) state.fiab='haute'; else state.relMin=r;
}
const relMinLabel=r=>{ const s=FIAB.seuils||DEFAULT_FIAB.seuils; return t('fiab.min',{level:r>=s.moyenne?tierLabel('moyenne'):fmtNum(r)}); };
const relChip=e=>{ if(!e._tier) return ''; const lab=t('fiab.chip',{level:tierLabel(e._tier)});
  return `<span class="rel rel-${e._tier}" role="img" aria-label="${esc(lab)}" title="${esc(lab+(e.confidence_reason?' — '+cardText(e,'confidence_reason'):''))}"><i></i>${esc(tierLabel(e._tier))}</span>`; };

/* ---- Statut (projets uniquement) ---- */
const statutKeyOf=v=>{ v=norm(String(v||'').replace(/[-_+]/g,' ')).replace(/\s+/g,' ').trim();
  return v==='en cours'||v==='ongoing'?'en cours':v==='termine'||v==='ended'?'terminé':(v==='a venir'||v==='avenir'||v==='upcoming')?'à venir':(v==='nd'||v==='non determine')?'nd':''; };
/* Statut d'un projet : valeur du build (« à venir » depuis V3) ; repli pour un build antérieur, qui
   publiait statut=null avec une source « À venir : début le … » (affichait « Non déterminé » juste
   au-dessus de « Source : À venir… »). */
const statutOf=e=>{ if(e.type!=='projet') return '';
  const k=statutKeyOf(e.statut); if(k && k!=='nd') return k;
  if(e.statut==null && /^\s*à venir\b/i.test(String(e.statut_source||''))) return 'à venir';
  return 'nd'; };
const statutLabel=v=>v ? t(`statut.${STATUT_KEY[v]||v}.label`) : '';
const statutDesc=v=>{ const s=STATUTS.find(y=>y.v===v)||{}; return bt(`statut.${STATUT_KEY[v]||v}.desc`, s.d); };
/* Le statut n'a de sens que si des PROJETS sont dans la sélection : pas avec un chip de type ≠ Projets,
   ni avec un périmètre d'analyse (ou une portée) sans projets (ex. Analyse › Publications). Sinon un
   statut resté actif vidait silencieusement la sélection (« 0 / 987 »). */
const scopeHasProjet=k=>{ const s=ANA_SCOPES.find(x=>x.k===k)||ANA_SCOPES[0]; return !s.types || s.types.includes('projet'); };
function statutAllowed(){
  if(state.type) return state.type==='projet';
  if(state.view==='analyse') return scopeHasProjet(state.ana);
  if(state.portee) return scopeHasProjet(state.portee);
  return true;
}
function normState(){ if(state.statut && !statutAllowed()) state.statut='';
  // sous-type (V6) : n'a de sens qu'avec son type ; retiré si le type change ou disparaît
  if(state.sous && !subMatch(state.type, state.sous)) state.sous=''; }

/* ---- Dates : personnes JAMAIS datées ; structures = année seule ; projets = période si connue.
   Mois abrégés dans la langue choisie (Intl ; en français : « janv. », « févr. »…). ---- */
function fmtDate(s){ if(!s) return ''; const p=String(s).split('-'); const y=p[0], m=+p[1]||0, dd=+p[2]||0;
  if(!m) return y;
  try{
    const d=new Date(Date.UTC(+y, m-1, dd||1));
    return new Intl.DateTimeFormat(I18N.lang, dd ? {day:'numeric', month:'short', year:'numeric', timeZone:'UTC'}
                                                   : {month:'short', year:'numeric', timeZone:'UTC'}).format(d);
  }catch{ return dd ? `${dd}.${m}.${y}` : `${m}.${y}`; } }
/* 1re année (4 chiffres) d'une période : « 2023–2026 » → 2023, « depuis 1990 » → 1990, « 2024 » → 2024. */
const firstYear=s=>{ const m=/(\d{4})/.exec(String(s||'')); return m?m[1]:''; };
/* Projets (et structures à durée définie, ex. csp-238 « 2021–2030 ») : c'est la PÉRIODE qui est affichée → l'année de la frise ET la clé de tri en dérivent
   (1re année), sinon csp-024 « depuis 1990 » était trié et compté en 2020 (date de la page source).
   Repli `year`/`date` seulement pour un projet sans période exploitable. */
const yearOf=e=>{ if(e.type==='personne') return '';
  if(e.periode && e.type!=='personne'){ const y=firstYear(e.periode); if(y) return y; }
  // même priorité que la date AFFICHÉE (dateLabel) : date précise d'abord, sauf structures (année seule)
  // — sinon csp-157 (date 2024-06-27, year 2023) était affiché/trié en 2024 mais compté en 2023.
  if(e.date && e.type!=='structure') return String(e.date).slice(0,4);
  if(e.year) return String(e.year).slice(0,4);
  if(e.date) return String(e.date).slice(0,4); return firstYear(e.periode); };
/* Période d'un projet (« 2023–2026 », « depuis 1990 ») : les mots du build (français) sont traduits. */
const periodText=p=>{ const s=String(p||''); if(I18N.lang==='fr') return s;
  return s.replace(/^\s*depuis\s+(\d{4})/i,(m,y)=>t('date.since',{y})).replace(/^\s*jusqu'en\s+(\d{4})/i,(m,y)=>t('date.until',{y})); };
const dateLabel=e=> e.type==='personne' ? '' : e.periode ? periodText(e.periode)
  : (e.date && e.type!=='structure') ? fmtDate(e.date) : yearOf(e);
// clé de tri ALIGNÉE sur la date AFFICHÉE ('' = non daté → toujours en fin de liste)
function dateKey(e){
  if(e.type==='personne') return '';
  if(e.periode && e.type!=='personne'){ const y=firstYear(e.periode);
    // la date précise ne sert qu'à départager, et seulement si elle tombe la 1re année de la période
    if(y) return (e.date && String(e.date).slice(0,4)===y) ? String(e.date) : y+'-00'; }
  return (e.date && e.type!=='structure') ? String(e.date) : (yearOf(e) ? yearOf(e)+'-00' : '');
}

/* Nom « de base » d'une personne : on retire l'annotation entre parenthèses
   (affiliation/rôle ajoutée de façon INÉGALE par les sources) → affichage + regroupement
   homogènes. Ex. « Anna Muster (Laboratoire citoyen) » → « Anna Muster ». */
const baseName=p=>{const b=(p||'').replace(/\s*\(.*$/,'').trim()||p; const m=b.match(/^([^,]+),\s*(.+)$/); return m?`${m[2].trim()} ${m[1].trim()}`:b;};
// Clé personne order-insensible : « Nom, Prénom » == « Prénom Nom » (tokens triés)
// V10 : titres ignorés comme dans le build (« Prof. Caroline Roberts (Lab) » = « Roberts, Caroline », csp-328)
const personKey=p=>norm((p||'').replace(/\s*\(.*$/,'').replace(/(^|\s)(?:Prof|Pr|Dr|Dre|PD|Pd)\.?(?=\s)/g,' ').replace(/,/g,' ')).split(/\s+/).filter(Boolean).sort().join(' ');
/* Clé de tri « Nom Prénom » : `sort_name` du build (particules et noms composés gérés) ;
   repli = tout ce qui suit le 1er prénom (« Crettaz von Roten », « Santiago Delefosse » → 1re lettre du nom). */
function sortNameOf(e){
  if(e.sort_name) return String(e.sort_name);
  const t=baseName(e.name||'').split(/\s+/).filter(Boolean);
  return t.length>1 ? t.slice(1).join(' ')+' '+t[0] : (t[0]||'');
}

/* ---- Garde « cache périmé » (DECISIONS_V2 B2.6) ----
   Le serveur n'envoie pas de Cache-Control et ignore la query-string : un index.html V0 resté en
   cache (~9 jours de fraîcheur heuristique) peut charger CE app.js. Sans les éléments V1, l'ancien
   code plantait (#fStatut absent → 0 carte). Parade : (1) une seule fois par session, recharger
   l'index HORS cache puis la page, si la version fraîche est bien la nouvelle ; (2) sinon (ou si le
   rechargement n'a pas suffi), MODE DÉGRADÉ : les éléments manquants sont créés, sans exception. */
const APP_VERSION='2026-12-04a';
const V1_IDS=['fStatut','fFiab','fiabInfo','fiabPop','anaScope','anaTypeNote','tlTitle','aide','langs'];
const RELOAD_KEY='scp-front-rechargement';
async function staleDomGuard(){
  const missing=V1_IDS.filter(id=>!document.getElementById(id));
  if(!missing.length){ try{ sessionStorage.removeItem(RELOAD_KEY); }catch{} return 'ok'; }
  let tried=true;                                   // sessionStorage indisponible → pas de garde anti-boucle → pas de rechargement
  try{ tried=sessionStorage.getItem(RELOAD_KEY)===APP_VERSION; }catch{}
  if(!tried){
    try{
      sessionStorage.setItem(RELOAD_KEY, APP_VERSION);
      // l'URL du document (sans #) ET './' : c'est la clé de cache qu'utilisera le rechargement
      const urls=[...new Set([location.href.split('#')[0], new URL('./', location.href).href])];
      const txt=await Promise.all(urls.map(u=>fetch(u,{cache:'reload'}).then(r=>r.ok?r.text():'').catch(()=>'')));
      if(txt.some(t=>t.includes('id="fStatut"') && t.includes('id="fFiab"') && t.includes('id="langs"'))){ location.reload(); return 'reload'; }
    }catch{}
  }
  return 'degraded';
}
/* Crée les éléments absents d'un DOM ancien (et le conteneur de notice, nouveau en v3.1), à des emplacements proches
   de ceux de index.html. Chaque bloc est indépendant et ne lève jamais. Appelée APRÈS le chargement des textes (les
   éléments créés sont dans la langue choisie). */
function ensureDom(){
  const has=id=>!!document.getElementById(id);
  const make=html=>{ const t=document.createElement('template'); t.innerHTML=html.trim(); return t.content.firstElementChild; };
  const put=(el, anchor, where)=>{ try{ if(anchor) anchor.insertAdjacentElement(where, el); else document.body.appendChild(el); }catch{ document.body.appendChild(el); } };
  const main=$('main')||document.body;
  ensureCss();                                   // feuille de style courante (l'index en cache pointe vers l'ancienne)
  if(!has('fStatut')) put(make(`<select id="fStatut" class="efilter" data-i18n-aria="filter.statut.aria"><option value="" data-i18n="filter.statut.all">${esc(t('filter.statut.all'))}</option></select>`),
    $('#fInst')||$('.tg-filters'), $('#fInst')?'afterend':'beforeend');
  if(!has('fFiab')){
    const w=make(`<div class="fiabwrap" id="relfilter"><span class="plbl" id="fiabLbl" data-i18n="fiab.label">${esc(t('fiab.label'))}</span>`
      +`<button type="button" class="info" id="fiabInfo" aria-expanded="false" aria-controls="fiabPop" data-i18n-title="fiab.what"><span aria-hidden="true">i</span><span class="sr" data-i18n="fiab.what">${esc(t('fiab.what'))}</span></button>`
      +`<div class="seg fiabseg" id="fFiab" role="radiogroup" aria-labelledby="fiabLbl">`
      +['',...FIAB_LEVELS].map(v=>`<label><input type="radio" name="fiab" value="${v}"${v?'':' checked'}><span>${v?`<i class="lv lv-${v}" aria-hidden="true"></i>`:''}<span data-i18n="${v?'fiab.option.'+v:'fiab.option.all'}">${esc(t(v?'fiab.option.'+v:'fiab.option.all'))}</span></span></label>`).join('')
      +`</div></div>`);
    const old=$('#relfilter');                                  // V0 : curseur « Fiabilité ≥ » (range)
    if(old && old.parentNode) old.replaceWith(w); else put(w, $('.paramrow')||main, 'afterbegin');
  }
  if(!has('fiabInfo')) put(make(`<button type="button" class="info" id="fiabInfo" aria-expanded="false" aria-controls="fiabPop"><span aria-hidden="true">i</span></button>`), $('#fFiab'), 'beforebegin');
  if(!has('fiabPop')) put(make(`<div class="fiabpop" id="fiabPop" role="region" data-i18n-aria="fiab.what" hidden></div>`), $('#relfilter')||$('#fFiab'), 'afterend');
  if(!has('anaScope')){
    const an=$('#view-analyse .anote');
    const html=`<div class="anscope"><span class="plbl" id="anaLbl" data-i18n="ana.scopeLabel">${esc(t('ana.scopeLabel'))}</span><div class="seg" id="anaScope" role="group" aria-labelledby="anaLbl">`
      +ANA_SCOPES.map((s,i)=>`<button type="button" data-ana="${s.k}" aria-pressed="${i?'false':'true'}"${i?'':' class="on"'} data-i18n="ana.${s.k}">${esc(anaLabel(s.k))}</button>`).join('')
      +`</div></div><p class="antxt" data-i18n-html="ana.introShort">${th('ana.introShort')}</p>`;
    if(an) an.innerHTML=html; else put(make(`<div class="anote">${html}</div>`), $('#view-analyse'), 'afterbegin');
  }
  if(!has('anaTypeNote')) put(make(`<p class="antxt anty" id="anaTypeNote" hidden></p>`), $('#view-analyse .anote')||$('#view-analyse'), 'beforeend');
  if(!has('tlTitle')){
    const tl=$('#timeline'), h=tl && tl.closest('.ansec') && tl.closest('.ansec').querySelector('h2');
    if(h) h.innerHTML=`<span id="tlTitle">${esc(t('tl.title.acteurs'))}</span> <span class="hint" data-i18n="tl.hint">${esc(t('tl.hint'))}</span>`;
    else put(make(`<span id="tlTitle" hidden></span>`), null);
  }
  if(!has('aide')) put(make(`<aside class="drawer aide" id="aide" aria-hidden="true" aria-labelledby="aideTitle" inert></aside>`), null);
  if(!has('helpLink')){
    const meta=$('#meta');
    const link=make(`<a class="helplink" id="helpLink" href="#aide" data-aide="" data-i18n-title="help.linkTitle"><span class="qm" aria-hidden="true">?</span><span data-i18n="help.link">${esc(t('help.link'))}</span></a>`);
    if(meta && meta.parentNode && !meta.closest('.hright')){ const hr=make(`<div class="hright"></div>`); meta.replaceWith(hr); hr.append(meta, link); }
    else put(link, meta, 'afterend');
  }
  if(!has('langs')){ const hl=$('#helpLink');                  // index.html d'avant l'interface trilingue
    put(make(`<div class="langs" id="langs" role="group"></div>`), hl, hl?'beforebegin':'afterbegin'); }
  if(!has('notice')){ const pr=$('.paramrow');   // zone de notice (live region) juste au-dessus des paramètres
    put(make(`<div id="notice" role="status" aria-live="polite"></div>`), pr||main, pr?'beforebegin':'afterbegin'); }
  const dr=$('#drawer'); if(dr && !dr.classList.contains('on')) dr.setAttribute('inert','');
}
/* Feuille de style de CETTE version : un index V3 en cache (éléments V1 tous présents, donc pas de
   rechargement) chargeait l'ancienne feuille, sans les styles des rubriques V4 de l'aide. On ajoute la
   feuille courante APRÈS l'ancienne (mêmes sélecteurs : la nouvelle l'emporte) ; jamais d'exception. */
function ensureCss(){
  try{
    if($(`link[href*="style.css?v=${APP_VERSION}"]`)) return;
    const l=document.createElement('link'); l.rel='stylesheet'; l.href='style.css?v='+APP_VERSION; document.head.appendChild(l);
  }catch{}
}
/* Messages affichés avant que les textes soient chargés (ou quand ils ne peuvent pas l'être) : dans la langue du
   navigateur si elle est l'une des trois, sinon en anglais. */
const EARLY={
  fr:{fail:"L'affichage de la cartographie a échoué. Rechargez la page en vidant le cache (Ctrl+F5, ou Cmd+Maj+R sur Mac).",
      data:'Impossible de charger les données. Servez le dossier en HTTP (python3 -m http.server).'},
  de:{fail:'Die Karte konnte nicht angezeigt werden. Laden Sie die Seite ohne Cache neu (Strg+F5, auf dem Mac Cmd+Umschalt+R).',
      data:'Die Daten konnten nicht geladen werden. Stellen Sie den Ordner über HTTP bereit (python3 -m http.server).'},
  en:{fail:'The map could not be displayed. Reload the page without the cache (Ctrl+F5, or Cmd+Shift+R on a Mac).',
      data:'The data could not be loaded. Serve the folder over HTTP (python3 -m http.server).'}};
const early=k=>{ const l=(typeof I18N!=='undefined' && I18N.lang && I18N.dict && Object.keys(I18N.dict).length) ? I18N.lang
  : String((navigator.languages||[navigator.language||''])[0]||'').slice(0,2).toLowerCase();
  return (EARLY[l]||EARLY.en)[k]; };
/* Échec inattendu : jamais de page vide — message lisible, et l'erreur reste remontée (console). */
function fatal(err){
  const txt=early('fail');
  try{ const l=$('#loading')||(()=>{ const d=document.createElement('div'); d.className='loading'; ($('main')||document.body).appendChild(d); return d; })(); l.textContent=txt; }catch{}
  setTimeout(()=>{ throw err; },0);
}

init();
async function init(){
  await null;                                                   // tout le script est évalué avant la suite (let/const plus bas)
  // index.html d'avant l'interface trilingue resté en cache : il ne charge pas i18n.js → chargé ici
  if(typeof I18N==='undefined'){
    try{ await new Promise((ok,ko)=>{ const sc=document.createElement('script'); sc.src='i18n.js?v='+APP_VERSION;
      sc.onload=ok; sc.onerror=ko; document.head.appendChild(sc); }); }
    catch(err){ fatal(err); return; }
  }
  const st=await staleDomGuard(); if(st==='reload') return;   // rechargement hors cache en cours
  try{
    const r = await fetch('data/cartographie.json', {cache:'no-cache'});
    if(!r.ok) throw new Error(r.status);
    DATA = await r.json();
    if(!DATA || typeof DATA!=='object') throw new Error('JSON invalide');
  }catch{
    const l=$('#loading'); if(l) l.textContent=early('data');
    return;
  }
  try{
    INST=objOf(objOf(DATA.meta).instance);
    I18N.offered=i18nOffered(INST);
    await i18nUse(i18nChoose(I18N.offered, INST.default_language));
  }catch(err){ fatal(err); return; }
  ensureDom();                                                  // éléments absents d'un index ancien (mode dégradé)
  ensureCss();                                                  // index V3 en cache : styles des rubriques V4
  try{ start(); }catch(err){ fatal(err); }
}
function start(){
  loadMeta(objOf(DATA.meta));
  // tolérance : `entities` qui n'est pas une liste, ou cartes sans id → ignorées (plus d'écran « Chargement… » figé)
  ENTS=(Array.isArray(DATA.entities)?DATA.entities:[]).filter(e=>e && typeof e==='object' && e.id!=null);
  ENTS.forEach(normEntity);
  // Pôle inattendu (hors liste canonique) : on l'ajoute en fin de liste plutôt que de le perdre.
  ENTS.forEach(e=>e._poles.forEach(p=>{ if(!poleInfo(p)) POLES.push({key:p, label:p, short:p, description:''}); }));
  ENTS.forEach(e=>{
    byId.set(e.id,e);
    (e.people||[]).forEach(p=>{   // index personnes sur TOUTES les cartes (les pub/média ne portent que des personnes recensées)
      const k=personKey(p); if(!k) return;
      if(!byPerson.has(k)) byPerson.set(k,{name:baseName(p),ents:[]});
      byPerson.get(k).ents.push(e);
    });
  });
  indexSearch();
  const l=$('#loading'); if(l) l.remove();
  applyLang();                                                  // textes de la page, en-tête de l'instance, bouton de langue
  renderKpis(); fillSelects(); bind();
  readHash(true);
  render();
  // Garde « anti-retour » : on empile une entrée tampon → le bouton « Précédent » du
  // navigateur reste dans l'app (géré par le listener popstate de bind()).
  pushGuard();
}
/* Index de recherche : texte de la fiche (+ pôles porteur/partenaires, libellés dans TOUTES les langues de l'interface
   pour qu'un lien partagé avec une recherche fonctionne partout) ; pas les libellés de type/thème, sinon « santé » ou
   « projet » ramèneraient des catégories entières au lieu des mentions réelles. V5 (§F5.1) : + autres noms (fiches
   fusionnées, variantes : « Captographies » → Capt'Air) + sous-type ; apostrophes et espaces normalisés. */
function indexSearch(){
  const units=Array.isArray(INST.units)?INST.units:[];
  const allLang=k=>{ const u=units.find(x=>x && x.id===k), i=poleInfo(k)||{};
    const L=[i.label, i.short]; if(u) [u.label, u.short].forEach(v=>{ if(v && typeof v==='object') L.push(...Object.values(v)); else if(v) L.push(v); });
    return L.filter(Boolean).join(' '); };
  ENTS.forEach(e=>{
    const h=hayOf([e.name, e._alias.join(' '), e.subtype||'', e.domain, e.description, e.affiliation, e.faculty,
      e._poles.map(allLang).join(' '), (e.people||[]).join(' ')].map(x=>x==null?'':String(x)));
    e._hay=h.hay; e._hayC=h.hayC; e._hayS=h.hayS; e._hayE=h.hayE;
  });
}
/* Entrées d'historique POSÉES PAR L'APP (marquées) : l'entrée « de base » (sous la garde) et l'entrée
   tampon. Un popstate qui arrive sur l'une d'elles = bouton « Précédent » ; sur une entrée NON marquée
   = navigation vers un NOUVEAU fragment (lien #id=… collé dans la barre d'adresse, lien vers la même
   page) : le navigateur crée alors une entrée sans état (DECISIONS_V3 §B3.1). writeHash conserve la
   marque (replaceState avec history.state). */
const ownEntry=s=>!!(s && typeof s==='object' && (s.scp==='base' || s.scpGuard));
function pushGuard(){
  try{ history.replaceState({scp:'base'}, '', location.href); history.pushState({scpGuard:1}, ''); }catch{}
}

/* Variables des textes : {inst}, {operator}, et celles des règles publiées (meta.instance.vars : noms tirés de la
   configuration, les mêmes dans toutes les langues) ; {home} = faculté de rattachement des hôpitaux dans la langue choisie,
   {fbm} = règle faculté – hôpital (vide sans hôpital universitaire). */
function ruleVars(){
  const V=objOf(INST.vars), u=(Array.isArray(INST.units)?INST.units:[]).find(x=>x && x.id===V.home_id);
  const v=Object.assign({}, V, {inst:String(INST.short_name||''), operator:String(INST.operator||INST.short_name||''),
    home:u ? byLang(u.label) : ''});
  for(const k in v) v[k]=v[k]==null ? '' : String(v[k]);
  I18N.vars=v;
  const M=objOf(DATA && DATA.meta);
  v.fbm=(typeof M.poles_regle_fbm==='string' && M.poles_regle_fbm.trim()) ? bt('rule.poles_fbm', M.poles_regle_fbm) : '';
  return v;
}
/* ---- Langue : textes de la page (attributs data-i18n*), en-tête de l'instance, bouton FR | DE | EN ----
   data-i18n="clé" → texte ; data-i18n-html="clé" → HTML de la traduction ; data-i18n-title / -aria / -placeholder →
   attribut. Un changement de langue ne recharge pas la page : filtres, vue, fiche ou aide ouverte sont conservés. */
function applyLang(){
  const L=I18N.lang;
  document.documentElement.lang=L;
  I18N.vars=ruleVars();
  COLL=collator();
  $$('[data-i18n]').forEach(el=>{ el.textContent=t(el.dataset.i18n); });
  $$('[data-i18n-html]').forEach(el=>{ el.innerHTML=th(el.dataset.i18nHtml); });
  $$('[data-i18n-title]').forEach(el=>{ el.title=t(el.dataset.i18nTitle); });
  $$('[data-i18n-aria]').forEach(el=>{ el.setAttribute('aria-label', t(el.dataset.i18nAria)); });
  $$('[data-i18n-placeholder]').forEach(el=>{ el.placeholder=t(el.dataset.i18nPlaceholder); });
  // En-tête de l'instance : nom, sous-titre, logo, titre et description de la page
  const tagline=byLang(INST.tagline)||byLang(INST.name);
  document.title=t('app.docTitle');
  const md=$('meta[name="description"]'); if(md) md.setAttribute('content', tagline||t('app.title'));
  const sub=$('#brandSub'); if(sub) sub.textContent=tagline;
  const logo=$('#brandLogo');
  if(logo){ if(INST.logo){ logo.src=String(INST.logo); logo.alt=INST.operator||INST.short_name||''; logo.hidden=false; } else logo.hidden=true; }
  renderLangs();
}
function renderLangs(){
  const box=$('#langs'); if(!box) return;
  const offered=I18N.offered||['fr'];
  box.hidden=offered.length<2;
  box.setAttribute('aria-label', t('lang.choose'));
  box.innerHTML=offered.map(l=>`<button type="button" class="lbtn${l===I18N.lang?' on':''}" data-lang="${l}" lang="${l}" aria-pressed="${l===I18N.lang}" title="${esc(t('lang.name.'+l))}">${l.toUpperCase()}</button>`).join('');
  box.onclick=ev=>{ const b=ev.target.closest('button[data-lang]'); if(b && b.dataset.lang!==I18N.lang) setLang(b.dataset.lang); };
}
/* Changer de langue : textes rechargés, tout redessiné ; la fiche ou l'aide ouverte est rouverte au même endroit. */
async function setLang(l){
  if(!(I18N.offered||[]).includes(l)) return;
  try{ await i18nUse(l); }catch{ return; }
  i18nRemember(l);
  try{ const u=new URL(location.href); if(u.searchParams.has('lang')){ u.searchParams.set('lang', l); history.replaceState(history.state,'',u.href); } }catch{}
  const reopenId=$('#drawer').classList.contains('on') ? openId : null, help=aideOpen, sec=aideSec, ref=aideRef;
  const focusLang=document.activeElement && document.activeElement.closest && document.activeElement.closest('#langs');
  applyLang();
  renderKpis(); fillSelects();
  const a=$('#aide'); if(a){ delete a.dataset.built; RX={state:'', rows:[], src:''}; }
  render();
  if(reopenId){ openDrawer(reopenId, true); }
  else if(help){ a.innerHTML=''; openHelp(sec, true, ref); }
  const fiab=$('#fiabPop'); if(fiab && !fiab.hidden) showFiabPop();
  if(focusLang){ const b=$(`#langs button[data-lang="${l}"]`); if(b) b.focus(); }
}

/* Référentiels du build (fusion par clé avec les replis : un champ absent ne vide rien). */
function loadMeta(M){
  if(Array.isArray(M.types)&&M.types.length){
    TYPES=M.types.map(t=>({...(DEFAULT_TYPES.find(d=>d.key===t.key)||{}), ...t}));
    DEFAULT_TYPES.forEach(d=>{ if(!TYPES.some(t=>t.key===d.key)) TYPES.push(d); });
  }
  // Pôles : clé du build (meta.poles[].key) ; build antérieur sans clé → le libellé sert de clé.
  if(Array.isArray(M.poles)&&M.poles.length){
    POLES=M.poles.map(p=>typeof p==='string'?{label:p}:p).filter(p=>p&&(p.label||p.key))
      .map(p=>({...p, key:String(p.key||p.label)}));
    DEFAULT_POLES.forEach(d=>{ if(!POLES.some(p=>p.key===d.key)) POLES.push({...d}); });
  } else POLES=DEFAULT_POLES.map(p=>({...p}));
  if(Array.isArray(M.themes)&&M.themes.length){
    // build antérieur (sans `terms`) : ses libellés sont périmés (« médiation », « numériques »…) → libellés des textes.
    const v1=M.themes.some(t=>Array.isArray(t.terms));
    THEMES=M.themes.map(t=>v1 ? {...t} : {...t, label:''});
    DEFAULT_THEMES.forEach(d=>{ if(!THEMES.some(t=>t.key===d.key)) THEMES.push({...d}); });
  }
  // Statuts (build V3) : description de chaque valeur (valeur null = « non déterminé ») → infobulles du filtre
  if(Array.isArray(M.statuts)) M.statuts.forEach(x=>{ if(!x || typeof x!=='object') return;
    const k=x.valeur==null ? 'nd' : statutKeyOf(x.valeur), s=STATUTS.find(y=>y.v===k);
    if(s && typeof x.description==='string' && x.description.trim()) s.d=x.description.trim(); });
  if(M.fiabilite && typeof M.fiabilite==='object'){
    FIAB={...DEFAULT_FIAB, ...M.fiabilite, seuils:{...DEFAULT_FIAB.seuils, ...(M.fiabilite.seuils||{})}};
  }
  // Périmètre : meta.perimetres = [{valeur, description}] (build V2) ; forme {valeur: description} tolérée.
  PERIM=new Map();
  const P=M.perimetres;
  if(Array.isArray(P)) P.forEach(x=>{ if(x && typeof x==='object'){ const v=[x.valeur,x.value,x.label].find(y=>y!=null&&y!==''); if(v!=null) PERIM.set(String(v), String(x.description||'')); } });
  else Object.entries(objOf(P)).forEach(([v,d])=>PERIM.set(v, typeof d==='string'?d:String(objOf(d).description||'')));
}
/* Périmètre (champ `institution`) : la valeur du build est un identifiant (le nom court de l'institution, « Hôpital
   universitaire », « Partenaire externe », « X+partenaire ») ; libellé et description traduits. */
let PERIM=new Map();
const PERIM_KIND=v=>{ v=String(v||''); if(v===INST.short_name) return 'inst';
  if(/^h[oô]pital universitaire$/i.test(v)) return 'hospital'; if(/^partenaire externe$/i.test(v)) return 'external'; return ''; };
function perimLabel(v){
  v=String(v||''); if(!v) return '';
  const m=/^(.+)\+partenaire$/.exec(v);
  if(m) return t('perim.partner.label',{base:perimLabel(m[1])});
  const k=PERIM_KIND(v);
  return (k==='hospital'||k==='external') ? t(`perim.${k}.label`) : v;
}
/* Description d'une valeur de périmètre : build (français) ou texte traduit ; « X+partenaire » générique. */
function perimDesc(v){
  v=String(v||''); if(!v) return '';
  const m=/^(.+)\+partenaire$/.exec(v), k=PERIM_KIND(m?m[1]:v);
  const key=m ? `perim.partner.${k||'other'}` : (k ? (k==='inst' ? 'perim.inst' : `perim.${k}`) : '');
  if(I18N.lang==='fr' && PERIM.get(v)) return PERIM.get(v);
  if(key) return t(key, m?{base:m[1]}:undefined);
  return PERIM.get(v)||'';
}
/* Normalisation d'une carte : repli sur les anciens champs quand le build ne fournit pas les nouveaux. Les pôles de la
   carte (libellés du build) deviennent des CLÉS. */
const poleKeyOfLabel=l=>{ l=String(l||'').trim(); if(!l) return ''; const p=POLES.find(x=>x.label===l||x.key===l); return p ? p.key : canonPole(l); };
function normEntity(e){
  const o=OLD_TYPE[e.type];
  if(o){ if(!e.type_orig) e.type_orig=e.type; if(e.subtype===undefined) e.subtype=o[1]; e.type=o[0]; }
  if(!e.subtype) e.subtype=null;
  if(!Array.isArray(e.people)) e.people = e.people ? [String(e.people)] : [];   // tolérance : chaîne isolée
  e.pole_label=e.pole;
  e.pole=poleKeyOfLabel(e.pole);
  const ps=(Array.isArray(e.poles)&&e.poles.length?e.poles:[e.pole_label]).map(poleKeyOfLabel).filter(Boolean);
  if(e.pole && !ps.includes(e.pole)) ps.unshift(e.pole);
  e._poles=[...new Set(ps)];
  if(!THEMES.some(t=>t.key===e.theme)){ const k=themeKeyOf(e.theme_label); if(k) e.theme=k; }
  e._tier=confTier(e.confidence);
  e._sn=e.type==='personne' ? sortNameOf(e) : (e.name||'');
  // Autres noms (V5, B5.4) : noms des fiches fusionnées dans celle-ci et variantes connues ; le nom lui-même exclu.
  const nn=normS(e.name);
  e._alias=[...new Set(strList(e.autres_noms))].filter(a=>normS(a)!==nn);
}

/* ---- en-tête : compteur + MAJ ---- */
function renderMeta(){
  const maj=(DATA.meta&&DATA.meta.date)||'';
  $('#meta').textContent=t('meta.count',{n:ENTS.length, n_fmt:fmtNum(ENTS.length), themes:THEMES.length})+(maj?t('meta.updated',{date:maj}):'');
}

/* ---- chips KPI cliquables (légende + filtre par type) : les 6 types, dans l'ordre du contrat ---- */
function renderKpis(){
  renderMeta();
  const n=k=>ENTS.filter(e=>e.type===k).length;
  const keys=TYPES.map(x=>x.key);
  ENTS.forEach(e=>{ if(!keys.includes(e.type)) keys.push(e.type); });   // type inattendu : affiché en fin
  const chips=[{label:t('kpi.total'), val:ENTS.length, type:'', solid:'', desc:t('kpi.allTypes')}].concat(
    // Pastille = MI-TEINTE de la couleur du type (fond clair mais franc + contour net).
    keys.map(k=>({label:typePlural(k), val:n(k), type:k, solid:(TYPE_STYLE[k]||{}).solid||'#828981', desc:typeDesc(k)}))
  );
  $('#kpis').innerHTML=`<span class="kpilbl">${esc(t('kpi.label'))}</span>`+chips.map(c=>
    `<button class="kpi" type="button" data-type="${esc(c.type)}" title="${esc(c.type?c.label+' — '+(c.desc||''):c.desc)}" aria-label="${esc(c.type?t('kpi.aria',{label:c.label, n:c.val}):t('kpi.ariaAll',{n:c.val}))}">`
    +(c.solid?`<span class="dot" style="background:${mix(c.solid,0.4)};border:1px solid ${c.solid}"></span>`:'')
    +`<b class="num">${c.val}</b><span>${esc(c.label)}</span></button>`
  ).join('');
  $('#kpis').onclick=ev=>{
    const b=ev.target.closest('.kpi'); if(!b) return;
    const k=b.dataset.type;
    state.type=(state.type===k)?'':k;            // re-cliquer le même = retirer ; « Total » (k==='') = tous
    state.sous='';                                // V6 : le sous-type appartient au type précédent
    state.portee='';                              // un chip de type remplace la portée venue de l'Analyse
    if(state.type && state.type!=='projet') state.statut='';   // le statut ne concerne que les projets
    render();
  };
  syncKpis();
}
function syncKpis(){
  $$('#kpis .kpi').forEach(b=>{
    const k=b.dataset.type;
    const on = k!=='' ? state.type===k : state.type==='';
    b.classList.toggle('on', on); b.setAttribute('aria-pressed', String(on));
  });
}
/* ---- Rangée des sous-types (V6 §F6.1) : sous les chips, seulement quand un type à plusieurs sous-types est choisi.
   Effectif = fiches de la sélection ACTUELLE (tous les autres filtres appliqués) ; un sous-type absent de la sélection
   reste listé, grisé. Clic = n'afficher que ce sous-type ; re-clic ou « Tous » = retirer. Conteneur créé au besoin
   (index.html plus ancien en cache). ---- */
function subbarEl(){
  let bar=$('#subbar');
  if(!bar){ try{ const k=$('#kpibar'); bar=document.createElement('div'); bar.className='subbar'; bar.id='subbar'; bar.hidden=true;
      bar.innerHTML='<div class="wrap subs" id="subs" role="group" aria-labelledby="subsLbl"></div>';
      if(k) k.insertAdjacentElement('afterend', bar); else return null; }catch{ return null; } }
  if(!$('#subs')){ bar.innerHTML='<div class="wrap subs" id="subs" role="group" aria-labelledby="subsLbl"></div>'; }
  return bar;
}
function renderSubs(base){
  const bar=subbarEl(); if(!bar) return;
  const opts=state.type ? subOptions(state.type) : [];
  if(!opts.length){ bar.hidden=true; $('#subs').innerHTML=''; return; }
  const cnt={}; base.forEach(e=>{ const k=subKeyOf(e); cnt[k]=(cnt[k]||0)+1; });
  const st=TYPE_STYLE[state.type]||{};
  bar.style.setProperty('--tc', st.solid||'#828981'); bar.style.setProperty('--tc-soft', st.badgeBg||'#eef1ef'); bar.style.setProperty('--tc-ink', st.badgeText||'#15291f');
  const btn=(v, lab, n, d, on)=>`<button type="button" class="subb${on?' on':''}" data-sous="${esc(v)}" aria-pressed="${on}"${(!n && !on)?' disabled':''}`
    +` title="${esc((d?lab+' — '+d:lab)+t('sub.inSelection',{n}))}">${esc(lab)} <b class="num">${n}</b></button>`;
  $('#subs').innerHTML=`<span class="kpilbl" id="subsLbl">${esc(t('sub.rowLabel',{types:typePlural(state.type).toLowerCase()}))}</span>`
    +btn('', t('sub.all'), base.length, '', !state.sous)
    +opts.map(o=>btn(o.v, subLabel(o.v), cnt[o.v]||0, o.d, state.sous===o.v)).join('')
    +`<button type="button" class="linkbtn subdef" data-aide="types">${esc(t('sub.definitions'))}</button>`;
  bar.hidden=false;
  $('#subs').onclick=ev=>{
    const b=ev.target.closest('button[data-sous]'); if(!b || b.disabled) return;
    const v=b.dataset.sous; state.sous=(v && state.sous!==v) ? v : '';
    render();
    const nb=[...$$('#subs button[data-sous]')].find(x=>x.dataset.sous===(state.sous||'')) ; if(nb) nb.focus();   // le focus reste sur la rangée
  };
}

/* ---- peuplement des <select> natifs (décomptes calculés côté client = toujours cohérents) ; rappelé au changement
   de langue (les options sont réécrites, la valeur choisie est remise par syncControls). ---- */
function fillSelects(){
  const cT={}, cP={}, cI={}, cS={};
  ENTS.forEach(e=>{ cT[e.theme]=(cT[e.theme]||0)+1; e._poles.forEach(p=>cP[p]=(cP[p]||0)+1);
    if(e.institution) cI[e.institution]=(cI[e.institution]||0)+1; const s=statutOf(e); if(s) cS[s]=(cS[s]||0)+1; });
  const first=k=>`<option value="">${esc(t(k))}</option>`;
  $('#fTheme').innerHTML=first('filter.theme.all')+THEMES.map(x=>{ const d=themeDesc(x.key);
    return `<option value="${esc(x.key)}"${d?` title="${esc(d)}"`:''}${cT[x.key]?'':' disabled'}>${esc(tlabel(x.key))} (${cT[x.key]||0})</option>`; }).join('');
  // Liste FERMÉE des pôles, dans l'ordre canonique ; le décompte = implication (porteur OU partenaire).
  // V6 (§F6.2) : infobulle = description + renvoi à la rubrique d'aide du pôle (médiation)
  $('#fPole').innerHTML=first('filter.pole.all')+POLES.map(p=>{ const d=poleTitle(p.key);
    return `<option value="${esc(p.key)}"${d?` title="${esc(d)}"`:''}${cP[p.key]?'':' disabled'}>${esc(poleLabel(p.key))} (${cP[p.key]||0})</option>`; }).join('');
  $('#fInst').innerHTML=first('filter.inst.all')+Object.entries(cI).sort((a,b)=>b[1]-a[1]).map(([v,ct])=>{ const d=perimDesc(v);
    return `<option value="${esc(v)}"${d?` title="${esc(d)}"`:''}>${esc(perimLabel(v))} (${ct})</option>`; }).join('');
  $('#fStatut').innerHTML=first('filter.statut.all')+STATUTS.map(s=>{ const d=statutDesc(s.v);
    return `<option value="${esc(s.v)}"${d?` title="${esc(d)}"`:''}>${esc(statutLabel(s.v))} (${cS[s.v]||0})</option>`; }).join('');
  fitSelects();
}
/* Statut et Périmètre (V4, §F2) : options COURTES mais tronquées par la largeur figée de 128 px
   (« Terminé (10… », « Périmètre : t… » à 1360 px). Largeur NATURELLE mesurée (clone hors flux :
   option la plus longue + marges + flèche), exposée en --fitw ; le CSS ne l'applique qu'à partir de
   1320 px (en dessous, la barre ne tiendrait plus sur une ligne à 1280 px). Largeur fixe après mesure :
   pas de décalage de la barre quand la sélection change. */
function fitSelects(){
  ['#fInst','#fStatut'].forEach(sel=>{
    const s=$(sel); if(!s || !s.parentNode) return;
    try{
      const c=s.cloneNode(true); c.removeAttribute('id'); c.removeAttribute('aria-label'); c.setAttribute('aria-hidden','true'); c.tabIndex=-1;
      c.style.cssText='position:absolute;visibility:hidden;pointer-events:none;left:0;top:0;width:auto;min-width:0;max-width:none;flex:none';
      s.parentNode.appendChild(c); const w=Math.ceil(c.getBoundingClientRect().width); c.remove();
      if(w>0){ s.style.setProperty('--fitw', Math.min(w+2, 240)+'px'); s.classList.add('fit'); }
    }catch{}
  });
}

/* ---- liaisons d'événements ---- */
let _qt=null;
function bind(){
  $('#q').addEventListener('input',e=>{ const v=e.target.value.trim();   // debounce ~150 ms (~1 100 cartes en innerHTML)
    clearTimeout(_qt); _qt=setTimeout(()=>{ state.q=v; render(); },150); });
  $('#fTheme').addEventListener('change',e=>{state.theme=e.target.value; render();});
  $('#fPole').addEventListener('change',e=>{state.pole=e.target.value; render();});
  $('#fInst').addEventListener('change',e=>{state.inst=e.target.value; render();});
  $('#fStatut').addEventListener('change',e=>{state.statut=e.target.value;
    if(state.statut && state.type && state.type!=='projet') state.type='';   // un statut = des projets
    render();});
  // choisir un niveau (même « Toutes ») remplace le seuil inclusif hérité d'un ancien lien #rel=
  $$('#fFiab input').forEach(r=>r.addEventListener('change',e=>{ if(e.target.checked){ state.fiab=e.target.value; state.relMin=0; render(); } }));
  $('#fiabInfo').addEventListener('click',e=>{ e.stopPropagation(); toggleFiabPop(); });
  $('#fSort').addEventListener('change',e=>{state.sort=e.target.value; render();});
  $('#anaScope').addEventListener('click',e=>{
    const b=e.target.closest('button[data-ana]'); if(!b) return;
    state.ana=b.dataset.ana; state.type=''; state.portee='';     // choisir un périmètre d'analyse retire le chip de type
    render();
  });

  $('#views').addEventListener('click',e=>{
    const b=e.target.closest('.vbtn'); if(!b) return;
    // V10f (critique V10) : quitter l'Analyse en portée Publications ou Médias garde cette portée (52 → 52, et non 77)
    if(state.view==='analyse' && b.dataset.view!=='analyse' && !state.type && (state.ana==='publications'||state.ana==='medias'))
      state.portee=state.ana;
    setView(b.dataset.view); render();
  });
  $('#reset').addEventListener('click',resetAll);
  // Lien « Aller au contenu » : focus direct sur <main>, SANS écrire #main dans l'URL
  // (le hash porte l'état des filtres : readHash l'aurait remis à zéro).
  const sk=$('.skip'); if(sk) sk.addEventListener('click',e=>{ e.preventDefault(); focusMain(); });
  // Logo = recharger la page propre (reset complet) : on nettoie l'URL (hash ; la langue choisie est gardée) puis reload.
  const bh=$('#brandHome'); if(bh) bh.addEventListener('click',e=>{ e.preventDefault();
    if(location.search||location.hash) history.replaceState(null,'',location.pathname); location.reload(); });
  $('#export').addEventListener('click',exportXLSX);
  $('#scrim').addEventListener('click',()=>{ closeHelp(); closeDrawer(); });
  // notice fermée : focus sur le 1er contrôle VISIBLE des paramètres (tri / fiabilité), sinon la recherche
  $('#notice').addEventListener('click',e=>{
    const o=e.target.closest('[data-open]');                 // V5 : « Voir la fiche … » / identifiant cité dans le motif
    if(o){ e.preventDefault(); openDrawer(o.dataset.open); return; }
    const sb=e.target.closest('[data-sous]');                // V6 : ancien lien #type=réseau → « Afficher seulement le sous-type »
    if(sb){ const v=subMatch(state.type, sb.dataset.sous); if(v){ state.sous=v; clearNotice(); render();
      const nb=[...$$('#subs button[data-sous]')].find(x=>x.dataset.sous===v); if(nb) nb.focus(); } return; }
    if(!e.target.closest('.nclose')) return;
    clearNotice();
    const x=$$('.paramrow select, .paramrow input:checked, .paramrow button').find(y=>y.offsetParent!==null && !y.disabled) || $('#q');
    if(x) x.focus(); });
  // Tout élément [data-aide] (lien d'en-tête, ⓘ, renvois du tiroir) ouvre « Méthode & aide »
  // SANS passer par le hash brut (#aide seul effacerait les filtres courants).
  document.addEventListener('click',ev=>{
    const h=ev.target.closest('[data-aide]');
    if(h){ ev.preventDefault(); openHelp(h.dataset.aide||'', false, h.dataset.ref||'', !!h.dataset.contest);
      if(h.dataset.rxq){ RX_Q0=h.dataset.rxq; const r=$('#rxQ'); if(r){ r.value=RX_Q0; RX_Q0=''; filterRetraits(); } }   // V10i : recherche reprise dans la liste des retraits (chargée après coup : voir renderRetraits)
      return; }
    const pop=$('#fiabPop'); if(pop && !pop.hidden && !ev.target.closest('#fiabPop,#fiabInfo')) hideFiabPop();
  });
  // hashchange : ignoré si l'URL reflète DÉJÀ l'état (fragment traité par le popstate qui le précède,
  // ou réécrit par writeHash) ; sinon (navigateur qui n'émet pas popstate) il est lu ici.
  window.addEventListener('hashchange',()=>{ if(applyingHash || !hashDiffers()) return; readHash(false); render(); });
  // Garde « anti-retour » : le bouton « Précédent » NE quitte PAS l'app / ne revient pas à la
  // page HTML précédente. Il ferme le panneau ouvert ; sinon, s'il y a un état non par
  // défaut (filtres, vue, tri, fiabilité), il revient à l'accueil ; sinon il reste sur place.
  // On ré-empile ensuite l'entrée tampon → le « back » suivant restera également dans l'app.
  // V3 (§B3.1) : un NOUVEAU fragment (entrée non marquée par l'app) n'est plus effacé par la garde —
  // avant, resetAll()/closeDrawer() réécrivaient l'URL avant le hashchange : #id=… collé depuis
  // #type=personne ou depuis une fiche ouverte n'ouvrait rien (ni fiche, ni redirection, ni notice).
  window.addEventListener('popstate',ev=>{
    if(!ownEntry(ev.state)){
      const nf=hashDiffers() || /(?:^|&)id=/.test(location.hash.replace(/^#/,''));   // #id= toujours (re)traité
      pushGuard();                                  // l'entrée collée garde son URL ; l'état courant vit dans la garde
      if(nf){ readHash(false); render(); }          // ouverture / redirection / notice, comme au chargement
      return;
    }
    if(aideOpen) closeHelp();
    else if($('#drawer').classList.contains('on')) closeDrawer();
    else if(state.view!=='cartes' || hasFilters() || state.sort!=='recent' || state.ana!=='acteurs'){ setView('cartes'); resetAll(); }
    history.pushState({scpGuard:1}, '');
  });
  document.addEventListener('keydown',e=>{
    if(e.key==='Escape'){
      const pop=$('#fiabPop'); if(pop && !pop.hidden){ hideFiabPop(); $('#fiabInfo').focus(); return; }
      if(aideOpen){ closeHelp(); return; }
      closeDrawer(); return;
    }
    if((e.key==='Enter'||e.key===' ') && document.activeElement && document.activeElement.matches('.card,.lrow,#poles li[data-id],#bridges li[data-p]')){
      e.preventDefault(); document.activeElement.click();
    }
  });
}
/* Une frappe en attente (debounce 150 ms) ne doit pas se réappliquer APRÈS une action qui
   fixe la recherche elle-même (Réinitialiser, pastille, clic sur une personne). */
function cancelPendingSearch(){ clearTimeout(_qt); _qt=null; }
function setQuery(v){ cancelPendingSearch(); state.q=v; $('#q').value=v; }
function resetAll(){
  cancelPendingSearch();
  Object.assign(state,{q:'',theme:'',type:'',sous:'',pole:'',inst:'',statut:'',fiab:'',relMin:0,sort:'recent',ana:'acteurs',portee:''});
  $('#q').value='';
  clearNotice();
  mtxSort=null;   // réinitialise aussi le tri de la matrice (vue Analyse) — sinon « Réinitialiser » laisse la matrice triée
  render();
}
function setView(v){
  state.view=v;
  $$('#views .vbtn').forEach(x=>{const on=x.dataset.view===v; x.classList.toggle('on',on); x.setAttribute('aria-pressed',String(on));});
}
function hasFilters(){ return !!(state.q||state.theme||state.type||state.sous||state.pole||state.inst||state.statut||state.fiab||state.relMin||state.portee); }

/* ---- deep-link : état encodé dans l'URL (#…) ; thème, pôle et sous-type y sont stockés par CLÉ (le même lien
   fonctionne dans toutes les langues) ---- */
function hashStr(){
  const p=new URLSearchParams();
  if(state.view!=='cartes') p.set('vue',state.view);
  if(state.q) p.set('q',state.q);
  if(state.theme) p.set('theme',state.theme);
  if(state.type) p.set('type',state.type);
  if(state.type && state.sous) p.set('sous',slug(state.sous));       // V6 : sous-type (#type=structure&sous=reseau)
  if(state.pole) p.set('pole',state.pole);
  if(state.inst) p.set('inst',state.inst);
  if(state.statut) p.set('statut',state.statut);
  if(state.fiab) p.set('fiab',state.fiab);
  else if(state.relMin) p.set('rel',String(state.relMin));   // seuil inclusif hérité : le lien partagé le conserve
  if(state.portee) p.set('portee',state.portee);
  if(state.sort && state.sort!=='recent') p.set('tri',state.sort);   // 'recent' = défaut → pas dans l'URL
  if(state.view==='analyse' && state.ana!=='acteurs') p.set('ana',state.ana);
  if(openId) p.set('id',openId);
  if(aideOpen) p.set('aide',aideSec||'');
  if(aideOpen && aideRef) p.set('ref',aideRef);                  // fiche à citer (« Signaler une correction »)
  return p.toString().replace(/(^|&)aide=(?=&|$)/,'$1aide');   // « #aide » nu plutôt que « #aide= »
}
function writeHash(){
  const h=hashStr();
  applyingHash=true;
  // history.state conservé : la marque de l'entrée (base / garde) distingue « Précédent » d'un fragment collé
  history.replaceState(history.state,'', h?('#'+h):location.pathname+location.search);
  applyingHash=false;
}
/* Le fragment de l'URL diffère-t-il de l'état courant ? (navigation vers un nouveau fragment) */
const hashDiffers=()=>location.hash.replace(/^#/,'')!==hashStr();
/* Valeur brute d'un paramètre dont le libellé contient un « & » non encodé (lien saisi à la main) :
   on lit jusqu'au prochain paramètre CONNU. */
const HASH_KEYS='vue|q|theme|type|sous|pole|inst|statut|fiab|rel|tri|ana|portee|id|aide|ref';
function rawParam(k){
  let raw=location.hash.replace(/^#/,''); try{ raw=decodeURIComponent(raw.replace(/\+/g,' ')); }catch{ return ''; }
  const m=new RegExp('(?:^|&)'+k+'=(.*?)(?=&(?:'+HASH_KEYS+')(?:=|&|$)|$)').exec(raw); return m?m[1].trim():'';
}
/* Ancien lien vers une catégorie fondue (#type=réseau, financement, production…) : il s'ouvre sur le
   type ENTIER (101 structures, et non les seuls anciens réseaux) — la précision d'origine est perdue,
   donc on le signale (VERIF 24.09, « choix de conception à connaître »). '' si ce n'est pas le cas. */
function oldTypeNotice(v){
  v=String(v||'').trim(); if(!v || TYPES.some(x=>x.key===v)) return '';
  const n=norm(v), o=Object.keys(OLD_TYPE).find(k=>norm(k)===n); if(!o) return '';
  const k=OLD_TYPE[o][0], ti=typeInfo(k);
  // V7 : sous-type homonyme, ou dont la 1re partie est l'ancienne catégorie (« infrastructure » → « infrastructure / plateforme »)
  const tete=s=>norm(String(s).split(/\s*\/\s*/)[0]);
  const isSub=subList(ti).some(s=>norm(s.v)===n || tete(s.v)===n);
  // V6 (§F6.1) : le sous-type homonyme existe → on propose de n'afficher que lui (filtre de sous-type)
  const sm=subMatch(k, o) || ((subOptions(k).find(x=>tete(x.v)===n)||{}).v||''), so=sm ? subOptions(k).find(x=>x.v===sm) : null;
  const exSub=sm||o;
  // V10f (critique V10) : les anciennes fiches de cette catégorie rangées AILLEURS (2 initiatives devenues des projets) sont dites
  const ailleurs=ENTS.filter(e=>norm(e.type_orig||'')===n && e.type!==k), tAil=[...new Set(ailleurs.map(e=>typePlural(e.type)))];
  return th('old.type',{cat:o, type:typePlural(k)})
    +(ailleurs.length?th('old.type.elsewhere',{n:ailleurs.length, list_html:tAil.map(x=>'« '+esc(x)+' »').join(', ')}):'')
    +(isSub?th('old.type.badge',{sub:subLabel(exSub)}):'')
    +`.`+(so?` <button type="button" class="linkbtn" data-sous="${esc(so.v)}">${esc(t('old.type.onlySub',{sub:subLabel(so.v), n:so.n}))}</button>`:'')
    +` <button type="button" class="linkbtn" data-aide="types">${esc(t('help.typesAndSubtypes'))}</button>`;
}
/* Ancien lien vers un pôle RENOMMÉ (V5 §F5.4) : le filtre est appliqué au pôle actuel ET on le dit (avant :
   réécriture silencieuse d'anciens libellés de pôle).
   Rien si le lien emploie le libellé actuel, sa clé ou son abréviation. '' sinon. */
const chgBtn=()=>`<button type="button" class="linkbtn" data-aide="changements">${esc(t('help.sec.changements'))}</button>`;
function poleRenameNotice(raw, canon){
  raw=String(raw||'').trim(); if(!raw || !canon || !poleInfo(canon) || raw===canon) return '';
  const n=norm(raw), i=poleInfo(canon);
  if([i.label, i.short, poleLabel(canon), shortPole(canon)].some(l=>l && n===norm(l))) return '';
  const k=Object.keys(POLE_ALIAS).find(a=>norm(a)===n); if(!k) return '';
  const kind=POLE_ALIAS_KIND[k]||'renomme';
  return th('old.pole.'+kind,{old:raw, pole:poleLabel(canon)})+th('old.pole.applied')+' '+chgBtn();
}
/* Ancien lien vers un thème RENOMMÉ (libellés d'avant V1 : « Santé communautaire, coproduction & PPI »…). */
function themeRenameNotice(raw, key){
  raw=String(raw||'').trim(); if(!raw || !key || raw===key) return '';
  const n=norm(raw); if(n===norm(tlabel(key))) return '';
  const o=Object.keys(OLD_THEME_LABELS).find(k=>norm(k)===n); if(!o) return '';
  return th(key==='formes'?'old.theme.formes':'old.theme',{old:o, theme:tlabel(key)})
    +`<button type="button" class="linkbtn" data-aide="themes">${esc(t('help.sec.themes'))}</button> · ${chgBtn()}`;
}
function readHash(initial){
  const p=new URLSearchParams(location.hash.replace(/^#/,''));
  clearNotice();                                  // nouvelle navigation : l'ancienne notice n'a plus d'objet
  const VIEWS=['cartes','liste','analyse'];
  const v=p.get('vue')||'cartes'; state.view=VIEWS.includes(v)?v:'cartes';   // vue inconnue → cartes
  state.q=p.get('q')||'';
  const _tv=p.get('theme'), _tk=themeKeyOf(_tv), _tr=_tk?'':rawParam('theme');
  state.theme=_tk||themeKeyOf(_tr);               // clé, ou ANCIEN libellé (« …coproduction & PPI ») → clé
  state.type=typeKeyOf(p.get('type'));           // financement → projet ; unité|réseau… → structure ; production → publication
  const oldT=oldTypeNotice(p.get('type'));        // ancien lien #type=réseau… : le type ENTIER est affiché → on le dit
  const _pv=p.get('pole'); state.pole=canonPole(_pv);   // clé, libellé (toute langue) ou ancien libellé → clé
  const notes=oldT?[oldT]:[];
  // V6 (§F6.1) : sous-type (#sous=réseau, accents libres, ou sa clé) ; sans type, le type est déduit s'il est unique ; inconnu → ignoré, et on le dit
  const _sv=(p.get('sous')||'').trim(); state.sous='';
  if(_sv){
    if(!state.type){ const ks=TYPES.map(x=>x.key).filter(k=>subMatch(k,_sv)); if(ks.length===1) state.type=ks[0]; }
    const sm=subMatch(state.type, _sv);
    if(sm) state.sous=sm;
    else notes.push(th(state.type?'old.sub.unknownFor':'old.sub.unknown',{sub:_sv, types:state.type?typePlural(state.type).toLowerCase():''})
      +` <button type="button" class="linkbtn" data-aide="types">${esc(t('help.typesAndSubtypes'))}</button>`);
  }
  const pRen=poleRenameNotice(_pv, state.pole); if(pRen) notes.push(pRen);            // V5 §F5.4
  const tRen=themeRenameNotice(_tk?_tv:_tr, state.theme); if(tRen) notes.push(tRen);
  if(state.pole && !poleInfo(state.pole)){        // ancien pôle réparti entre plusieurs pôles V1 : filtre ignoré, et on le dit
    notes.push(th('old.pole.gone',{pole:_pv}));
    state.pole='';
  }
  if(notes.length) notice(notes.join('<br>'));
  state.inst=p.get('inst')||'';
  state.statut=statutKeyOf(p.get('statut'));
  state.fiab=fiabOf(p.get('fiab')); state.relMin=0;
  if(!state.fiab) applyRel(p.get('rel'));        // ancien curseur « Fiabilité ≥ » : sémantique inclusive
  const _tri=p.get('tri'); state.sort=['recent','fiab','nom','ancien'].includes(_tri)?_tri:'recent';   // tri inconnu → 'recent'
  // (V7) #type=personne&tri=ancien : les personnes ne sont pas datées → tri par date ignoré (sinon l'URL gardait « tri=ancien »
  //  et un clic sur Projets appliquait « plus ancien d'abord » sans que l'écran l'ait montré)
  if(state.type==='personne' && (state.sort==='ancien'||state.sort==='recent')) state.sort='recent';
  const _ana=p.get('ana'); state.ana=ANA_SCOPES.some(s=>s.k===_ana)?_ana:'acteurs';
  const _po=ANA_SCOPES.find(s=>s.k===p.get('portee')); state.portee=(_po&&_po.types&&_po.types.length>1)?_po.k:'';   // portée = périmètre multi-types seulement
  normState();                                    // ex. #type=personne&statut=en+cours → statut retiré (sinon « 0 résultat »)
  $('#q').value=state.q;
  setView(state.view);
  const id=p.get('id');                       // ouverture de fiche au chargement ET sur navigation hash
  if(p.has('aide')){ const s=p.get('aide')||'', r=p.get('ref')||''; setTimeout(()=>openHelp(s,true,r),0); }
  else if(id){ setTimeout(()=>openDrawer(id,true),0); }
  else if(!initial){ closeHelp(); closeDrawer(); }
}

/* ---- filtrage ---- */
function filtered(noSous){                         // noSous (V6) : sans le filtre de sous-type → effectifs de la rangée des sous-types
  const qs=normS(state.q), qc=compactS(state.q);   // V5 : apostrophes / espaces normalisés (voir normS)
  const sous=noSous ? '' : state.sous;
  // La portée ne s'applique qu'aux Cartes/Liste : en Analyse, c'est le sélecteur « Ressources analysées » qui décide.
  const pt=(state.portee && state.view!=='analyse') ? (ANA_SCOPES.find(s=>s.k===state.portee)||{}).types : null;
  return ENTS.filter(e=>{
    if(state.theme && e.theme!==state.theme) return false;
    if(state.type && e.type!==state.type) return false;
    if(sous && subKeyOf(e)!==sous) return false;                      // V6 : un seul sous-type du type choisi
    if(state.pole && !e._poles.includes(state.pole)) return false;   // IMPLICATION : porteur OU partenaire
    if(state.inst && e.institution!==state.inst) return false;
    if(state.statut && statutOf(e)!==state.statut) return false;     // statut ⇒ projets seulement
    if(state.fiab && e._tier!==state.fiab) return false;             // niveau EXACT (on peut n'avoir que les faibles)
    if(state.relMin && !((+e.confidence||0)>=state.relMin)) return false;   // ancien #rel= : seuil INCLUSIF (comme V0)
    if(pt && !pt.includes(e.type)) return false;                     // portée venue de l'Analyse (ex. acteurs, projets & structures)
    if(qs && !hayMatch(e, qs, qc)) return false;
    return true;
  });
}
/* Périmètre analysé : chip de type actif, sinon le sélecteur « Ressources analysées ». */
function anaTypes(){ return state.type ? [state.type] : ((ANA_SCOPES.find(s=>s.k===state.ana)||ANA_SCOPES[0]).types); }
function anaList(list){ const ts=anaTypes(); return ts ? list.filter(e=>ts.includes(e.type)) : list; }

/* ---- tri (libellés explicites) ---- */
// Personnes : pas de date (sans objet) → un tri « Date » demandé sur les Personnes devient « Nom ».
const effSort=()=> (state.type==='personne' && (state.sort==='recent'||state.sort==='ancien')) ? 'nom' : state.sort;
function sortEnts(list){
  const s=effSort(), byName=(a,b)=>COLL.compare(a._sn,b._sn);
  // non datés ('') TOUJOURS en fin, quel que soit le sens chronologique
  const chrono=dir=>(a,b)=>{ const ka=dateKey(a), kb=dateKey(b);
    if(!ka!==!kb) return ka?-1:1; return (dir*ka.localeCompare(kb))||byName(a,b); };
  // « plus récent » : d'abord ce qui a déjà commencé ou paru ; les ressources datées dans le FUTUR (projets à venir) suivent,
  // avant les non datées — sinon un projet 2027–2032 peu documenté ouvrait la page d'accueil.
  if(s==='recent'){ const auj=new Date().toISOString().slice(0,10);
    // futur = statut « à venir » (PartiCIVIS, début le 01.10.2026 : sa période « 2026–2030 » ne le disait pas), ou date
    // postérieure à aujourd'hui à la précision connue (jour, mois ou année seule)
    const futur=k=> (/^\d{4}$/.test(k) || /^\d{4}-00/.test(k)) ? k.slice(0,4)>auj.slice(0,4)   // année seule
      : /^\d{4}-\d{2}$/.test(k) ? k>auj.slice(0,7) : k.slice(0,10)>auj;                          // mois, sinon jour
    const rang=e=>{ const k=String(dateKey(e)||''); return !k ? 2 : (e.statut==='à venir' || futur(k)) ? 1 : 0; };   // 0 commencé/paru · 1 à venir · 2 non daté
    return [...list].sort((a,b)=>(rang(a)-rang(b))||chrono(-1)(a,b)); }
  if(s==='ancien') return [...list].sort(chrono(1));
  if(s==='nom')    return [...list].sort(byName);
  if(s==='fiab')   return [...list].sort((a,b)=>(+b.confidence||0)-(+a.confidence||0)||byName(a,b));
  return list;
}

/* ---- rendu principal ---- */
function render(){
  clearNotice('export');                          // message « rien à exporter » : sans objet dès que la sélection change
  normState();                                    // statut incompatible avec le type / périmètre choisi → retiré
  syncKpis(); syncControls(); writeHash();
  ['cartes','liste','analyse'].forEach(v=>{
    const sec=$('#view-'+v); if(sec) sec.hidden=(v!==state.view);
  });
  const emp=$('#empty');
  const list=filtered();
  renderSubs(state.sous ? filtered(true) : list);   // V6 : rangée des sous-types (effectifs de la sélection hors sous-type)
  const shown = state.view==='analyse' ? anaList(list) : list;
  $('#count').innerHTML=th('count.html',{n:shown.length, total:ENTS.length});
  renderPills();
  // V10i : une ressource cherchée par son nom a peut-être été retirée de la carte → lien vers la liste des retraits, recherche reprise
  emp.innerHTML=esc(t('empty.none'))+(state.q?th('empty.removed',{q:state.q, btn_html:`<button type="button" class="linkbtn" data-aide="retraits" data-rxq="${esc(state.q)}">${esc(t('empty.searchRemoved',{q:state.q}))}</button>`}):'');
  emp.hidden=list.length>0 || state.view==='analyse';
  if(state.view==='cartes') renderCartes(sortEnts(list));
  else if(state.view==='liste') renderListe(sortEnts(list));
  else if(state.view==='analyse') renderAnalyse(list);
  a11y();
}
/* Contrôles alignés sur l'état (source unique : `state`). */
function syncControls(){
  $('#fTheme').value=state.theme; $('#fPole').value=state.pole; $('#fInst').value=state.inst; $('#fStatut').value=state.statut;
  $('#fPole').title=state.pole ? (poleLabel(state.pole)+(poleTitle(state.pole)?' — '+poleTitle(state.pole):'')) : t('filter.pole.aria');
  $('#fTheme').title=state.theme ? tlabel(state.theme) : t('filter.theme.aria');
  // texte COMPLET de l'option choisie au survol (utile sous 1320 px, où la largeur reste figée)
  $('#fInst').title=state.inst ? (perimLabel(state.inst)+(perimDesc(state.inst)?' — '+perimDesc(state.inst):'')) : t('filter.inst.aria');
  // Statut : ne concerne que les projets → grisé si la sélection (type, périmètre d'analyse) n'en contient pas
  const stOff=!statutAllowed();
  $('#fStatut').disabled=stOff; $('#fStatut').classList.toggle('off',stOff);
  $('#fStatut').title=stOff ? t('filter.statut.off') : t('filter.statut.aria');
  // seuil hérité (#rel=) : aucun niveau exact coché, la pastille « Fiabilité ≥ moyenne » le signale
  $$('#fFiab input').forEach(r=>{ r.checked = !state.relMin && r.value===state.fiab; });
  // Tri : les Personnes n'ont pas de date → options « Date » masquées, « Nom » = nom de famille
  const pers=state.type==='personne';
  $$('#fSort option').forEach(o=>{ if(o.value==='recent'||o.value==='ancien'){ o.hidden=pers; o.disabled=pers; } });
  const on=$('#fSort option[value="nom"]'); if(on) on.textContent=t(pers?'sort.surname':'sort.name');
  $('#fSort').value=effSort();
  const sh=$('#sorthint'); if(sh) sh.hidden=!pers;   // (V7) visible, pas seulement dans l'infobulle
  $('#sortwrap').hidden=(state.view==='analyse');   // le tri ne s'applique qu'aux cartes/liste, pas à l'Analyse
}
function a11y(){
  $$('.card,.lrow,#poles li[data-id],#bridges li[data-p]').forEach(el=>{el.tabIndex=0; el.setAttribute('role','button');});
}

/* ---- pastilles de filtres actifs ---- */
function renderPills(){
  const pills=[];
  if(state.q) pills.push({k:'q', t:`« ${state.q} »`});
  if(state.theme) pills.push({k:'theme', t:tlabel(state.theme)});
  if(state.type) pills.push({k:'type', t:typePlural(state.type)});
  if(state.sous) pills.push({k:'sous', t:t('pill.sub',{sub:subLabel(state.sous)})});
  if(state.pole) pills.push({k:'pole', t:t('pill.pole',{pole:shortPole(state.pole)})});
  if(state.inst) pills.push({k:'inst', t:perimLabel(state.inst)});
  if(state.statut) pills.push({k:'statut', t:t('pill.statut',{statut:statutLabel(state.statut).toLowerCase()})});
  if(state.fiab) pills.push({k:'fiab', t:t('fiab.chip',{level:tierLabel(state.fiab)})});
  if(state.relMin) pills.push({k:'relMin', t:relMinLabel(state.relMin)});
  if(state.portee && state.view!=='analyse') pills.push({k:'portee', t:anaLabel(state.portee)});
  // V6 (§F6.2) : pôle doté d'une rubrique d'aide (médiation) → renvoi juste après sa pastille
  const pAide=state.pole ? poleAide(state.pole) : '';
  $('#pills').innerHTML=pills.map(p=>
    `<button class="pill" type="button" data-k="${p.k}" aria-label="${esc(t('pill.remove',{label:p.t}))}">${esc(p.t)} <span class="x" aria-hidden="true">✕</span></button>`
    +(p.k==='pole' && pAide==='mediation' ? `<button type="button" class="linkbtn pillhelp" data-aide="mediation" title="${esc(medTip())}">${esc(t('med.pillHelp'))}</button>` : '')
  ).join('');
  $('#pills').setAttribute('aria-label', t('pill.aria'));
  $('#pills').onclick=ev=>{
    const b=ev.target.closest('.pill'); if(!b) return;
    const k=b.dataset.k;
    const i=[...$$('#pills .pill')].indexOf(b);
    if(k==='q') setQuery(''); else state[k]=(k==='relMin')?0:'';
    render();
    const ps=$$('#pills .pill'); (ps[Math.min(i,ps.length-1)]||$('#q')).focus();   // focus : pastille voisine, sinon la recherche
  };
}

/* ---- personnes cliquables (affordance visible) ---- */
function peopleHtml(arr,cls){
  // Affiche le nom SEUL (homogène) ; data-p = nom de base → cliquer retrouve toutes les fiches
  // de la personne ; l'annotation complète (affiliation/rôle) reste au survol (title).
  return (arr||[]).map(p=>{const bn=baseName(p);
    // V10g (validation V10f) : la recherche lancée par la puce ignore les titres (« Prof. », « Dr »), comme personKey
    const qn=bn.replace(/(^|\s)(?:Prof|Pr|Dr|Dre|PD|Pd)\.?(?=\s)/g,' ').replace(/\s+/g,' ').trim()||bn;
    return `<button type="button" class="${cls}" data-p="${esc(qn)}"${bn!==p?` title="${esc(p)}"`:''}>${esc(bn)}</button>`;}).join('');
}
function wirePeople(scope){
  $$('.pchip,.ppl-link',scope).forEach(s=>{ s.onclick=ev=>{
    ev.stopPropagation(); closeDrawer();
    setQuery(s.dataset.p); setView('cartes'); render();
    $('#q').focus({preventScroll:true});
  };});
}

/* ---- VUE Cartes : badge type · sous-type, fiabilité, statut (projets), pôle porteur + partenaires ---- */
const STT_CLS={'en cours':'on','à venir':'next','terminé':'off'};
const statutTag=e=>{ const s=statutOf(e); if(!s || s==='nd') return ''; const l=statutLabel(s).toLowerCase();
  return `<span class="stt stt-${STT_CLS[s]||'off'}" title="${esc(t('statut.tagTitle',{statut:l}))}">${esc(l)}</span>`; };
/* Ligne compacte « classification » de la carte (V5 §F5.7, RETOURS l.50 : retrouver thème, pôles, périmètre dans
   l'étiquette) : pastille + libellé COURT du thème, périmètre ; libellés complets au survol. Les pôles sont déjà
   sur la 1re ligne (complets au survol). */
function cardClsHtml(e){
  const tk=/^[a-z0-9_-]+$/i.test(String(e.theme||'')) ? e.theme : 'x';          // clé sûre dans l'attribut style
  const th_=e.theme ? `<span class="cth" title="${esc(t('card.themeTitle',{theme:tlabel(e.theme)}))}"><i class="tdot" style="background:var(--t-${tk},#8a9690)" aria-hidden="true"></i><span class="sr">${esc(t('card.themeSr'))}</span>${esc(themeShort(e.theme))}</span>` : '';
  const pd=perimDesc(e.institution), pl=perimLabel(e.institution);
  const pe=e.institution ? `<span class="cin" title="${esc(t('card.perimTitle',{perim:pl})+(pd?' — '+pd:''))}"><span class="sr">${esc(t('card.perimSr'))}</span>${esc(pl)}</span>` : '';
  return (th_||pe) ? `<p class="ccls">${th_}${th_&&pe?'<span class="csep" aria-hidden="true">·</span>':''}${pe}</p>` : '';
}
function renderCartes(list){
  $('#grid').innerHTML=list.map(e=>{
    const ppl=(e.type==='personne'?[]:(e.people||[])).slice(0,2); const dl=dateLabel(e);
    const dom=plainNoUrl(cleanDomain(e.domain)||e.affiliation||(e.description||'').split('. ')[0]||'');
    return `<article class="card" data-id="${esc(e.id)}" style="${cssVars(e)}">`
      // date · pôle + lien ↗ groupés (.cmeta) : s'il manque de place, ils passent ENSEMBLE à la ligne
      // (le badge type · sous-type n'est jamais tronqué).
      +`<div class="crow">${badgeHtml(e)}${relChip(e)}${statutTag(e)}<span class="cmeta"><span class="pole" title="${esc(poleTip(e))}">${dl?`<span class="yr">${esc(dl)}</span> · `:''}${esc(poleShortList(e))}</span>${safeUrl(e.url)?`<a class="csrc" href="${esc(safeUrl(e.url))}" target="_blank" rel="noopener" title="${esc(t('card.openSourceTitle'))}" aria-label="${esc(t('card.openSource'))}"><span aria-hidden="true">↗</span></a>`:''}</span></div>`
      +`<h3 title="${esc(e.name)}">${esc(e.name)}</h3>`
      +(dom?`<p class="dom">${esc(dom)}</p>`:'')
      +(ppl.length?`<div class="cfoot"><span class="ppl">${peopleHtml(ppl,'ppl-link')}</span></div>`:'')
      +cardClsHtml(e)
      +`</article>`;
  }).join('');
  $('#grid').onclick=e=>{ if(e.target.closest('.ppl-link')||e.target.closest('.csrc')) return; const c=e.target.closest('.card'); if(c)openDrawer(c.dataset.id);};
  wirePeople($('#grid'));
}

/* ---- VUE Liste (avec puce de fiabilité) ---- */
function renderListe(list){
  $('#list').innerHTML=list.map(e=>{
    const meta=[e.subtype?subLabel(e.subtype):'', poleShortList(e), tlabel(e.theme)].filter(Boolean).join(' · ');
    return `<a class="lrow" data-id="${esc(e.id)}" style="${cssVars(e)}">`
      +`<span class="badge" title="${esc(badgeText(e))}">${esc(typeLabel(e))}</span>`
      +`<span class="ltitle">${esc(e.name)}</span>`
      +`<span class="lmeta">${esc(meta)}</span>`
      +statutTag(e)+relChip(e)
      +`</a>`;
  }).join('');
  $('#list').onclick=e=>{const r=e.target.closest('.lrow'); if(r){e.preventDefault(); openDrawer(r.dataset.id);}};
}

/* ---- VUE Analyse : périmètre choisi (acteurs / publications / médias / toutes) ; pôles en IMPLICATION ---- */
function renderAnalyse(list){
  const nSel=list.length;
  list=anaList(list);
  renderAnaScope(nSel, list.length);
  renderMatrice(list);
  renderTimeline(list);
  renderBridges(list);
  renderPoles(list);
}
/* V10d (audit V10, P18) : une recherche ou un filtre actif dont une partie des résultats sort du périmètre analysé est
   signalée (ressources trouvées par la recherche hors de la portée choisie) avec l'accès à « Toutes ». */
function renderAnaScope(nSel, nAna){
  $$('#anaScope button[data-ana]').forEach(b=>{ const on=!state.type && b.dataset.ana===state.ana;
    b.classList.toggle('on',on); b.setAttribute('aria-pressed',String(on)); });
  const hors=(!state.type && hasFilters() && typeof nSel==='number' && nAna<nSel) ? nSel-nAna : 0;
  const sc=ANA_SCOPES.find(s=>s.k===state.ana)||ANA_SCOPES[0];
  $('#anaTypeNote').innerHTML = state.type
    ? th(state.sous?'ana.typeNoteSub':'ana.typeNote',{types:typePlural(state.type), sub:state.sous?subLabel(state.sous):''})
    : hors ? th('ana.horsNote',{n:nSel, nAna, scope:anaLabel(sc.k), hors})+` <button type="button" class="linkbtn" data-ana-go="toutes">${esc(t('ana.analyseAll',{n:nSel}))}</button>`
    : '';
  $('#anaTypeNote').hidden=!(state.type||hors);
  $('#anaTypeNote').onclick=e=>{ const b=e.target.closest('[data-ana-go]'); if(!b) return;
    state.ana=b.dataset.anaGo; state.type=''; state.portee=''; render(); };
}

/* Répartition par pôle (implication) : porteur d'abord, puis partenaires ; colonnes plafonnées. */
const POLE_COL_MAX=25;
function renderPoles(list){
  const g={}; list.forEach(e=>e._poles.forEach(p=>(g[p]=g[p]||[]).push(e)));
  const ents=Object.entries(g).sort((a,b)=>b[1].length-a[1].length);
  if(!ents.length){ $('#poles').innerHTML=`<p class="hint">${esc(t('ana.noneInSelection'))}</p>`; return; }
  $('#poles').innerHTML=ents.map(([p,items])=>{
    const sorted=[...items].sort((a,b)=>((a.pole===p?0:1)-(b.pole===p?0:1))||COLL.compare(a._sn,b._sn));
    const nPort=items.filter(e=>e.pole===p).length;
    return `<div class="pcol"><h3 title="${esc(poleLabel(p)+(poleTitle(p)?' — '+poleTitle(p):''))}">${esc(shortPole(p))}${poleHelpBtn(p,'linkbtn phelp')} <span class="n num" title="${esc(t('ana.poleCountTitle',{lead:nPort, other:items.length-nPort}))}">${items.length}</span></h3><ul>`
    +sorted.slice(0,POLE_COL_MAX).map(e=>
      `<li data-id="${esc(e.id)}"><span class="sw" style="--tc:${tc(e)}"></span><span><span class="nm">${esc(e.name)}</span><span class="mt">${esc(badgeText(e))} · ${esc(tlabel(e.theme))}${e.pole!==p?` · <em>${esc(partWord(e,1))}</em>`:''}</span></span></li>`
    ).join('')
    +(items.length>POLE_COL_MAX?`<li class="more"><button type="button" class="linkbtn" data-seepole="${esc(p)}">${esc(t('ana.seeAll',{n:items.length}))}</button></li>`:'')
    +`</ul></div>`;
  }).join('');
  $('#poles').onclick=e=>{
    const sp=e.target.closest('[data-seepole]'); if(sp){ goCards({pole:sp.dataset.seepole}); return; }
    const li=e.target.closest('li[data-id]'); if(li)openDrawer(li.dataset.id);
  };
}
/* Depuis l'Analyse vers les Cartes : on reporte le périmètre analysé (UN type → chip de type ;
   plusieurs types → « portée », visible en pastille) pour que la case « 12 » ouvre exactement 12 cartes. */
function goCards(f){
  const ts=anaTypes();
  if(!state.type && ts){ if(ts.length===1) state.type=ts[0]; else state.portee=state.ana; }
  Object.assign(state,f); setView('cartes'); render();
  focusResults();
}
/* Après un passage Analyse → Cartes : focus sur la 1re carte (sinon sur <main>), jamais perdu sur <body>. */
function focusResults(){ const c=$('#grid .card'); if(c) c.focus({preventScroll:true}); else focusMain(); }

/* Répartition par année — respecte les filtres ET le périmètre analysé (personnes non datées exclues).
   V3 (§B3.3) : bornes = années EXTRÊMES de la sélection (plus de plage fixe 2000–2030, qui excluait
   csp-024 « depuis 1990 », csp-334, csp-336). Seul garde-fou : une année invraisemblable (avant 1800
   ou plus de 11 ans après l'année courante) est comptée « date invalide », pour ne pas étirer la frise. */
const TL_MIN=1800, TL_MAX=new Date().getFullYear()+11;
function renderTimeline(list){
  $('#tlTitle').textContent=state.type ? t('tl.title.type',{types:typePlural(state.type)})
    : t('tl.title.'+((ANA_SCOPES.find(s=>s.k===state.ana)||ANA_SCOPES[0]).k));
  const by={}; let dated=0, nd=0, bad=0, pers=0;
  list.forEach(e=>{ if(e.type==='personne'){pers++; return;} const y=parseInt(yearOf(e),10);
    if(!(y>0)) nd++; else if(y<TL_MIN || y>TL_MAX) bad++; else { by[y]=(by[y]||0)+1; dated++; } });
  const tail=(nd?' · '+t('tl.undated',{n:nd}):'')+(bad?' · '+t('tl.invalid',{n:bad}):'')
    +(pers?' · '+t('tl.persons',{n:pers}):'');
  const years=Object.keys(by).map(Number).sort((a,b)=>a-b);
  if(!years.length){ $('#timeline').innerHTML=`<p class="hint">${esc(t('tl.none'))}${tail?' ('+esc(tail.slice(3))+')':''}.</p>`; return; }
  const y0=years[0], y1=years[years.length-1], max=Math.max(...Object.values(by));
  // frise à cheval sur deux siècles (ex. 1990–2027) : année complète sur la 1re barre et au changement de siècle
  const cross=Math.floor(y0/100)!==Math.floor(y1/100);
  let bars='';
  for(let y=y0;y<=y1;y++){ const v=by[y]||0; const h=Math.round(6+90*v/max);
    const lab=(cross && (y===y0 || y%100===0)) ? String(y) : String(y).slice(2);
    bars+=`<span class="tlb" title="${esc(t('tl.barTitle',{y, n:v}))}"><i style="height:${v?h:2}px"></i><b>${v||''}</b><em>${lab}</em></span>`; }
  $('#timeline').innerHTML=`<div class="tlbars">${bars}</div><div class="hint">${esc(t('tl.dated',{n:dated}))} · ${y0===y1?y0:y0+'–'+y1}${esc(tail)}</div>`;
}

/* Personnes-clés (ponts & pivots) */
function renderBridges(list){
  const inList=new Set(list);
  const all=[...byPerson.entries()].map(([k,o])=>{
    const self=o.ents.find(e=>e.type==='personne'&&personKey(e.name)===k);
    const es=o.ents.filter(e=>inList.has(e)&&e!==self);   // ressources reliées (hors sa propre fiche)
    const thm=[...new Set(es.map(e=>e.theme))];
    return {name:o.name, n:es.length, themes:thm, id:self?self.id:null};
  }).filter(o=>o.n>=2).sort((a,b)=>(b.n-a.n)||(b.themes.length-a.themes.length));
  const piv=all.filter(o=>o.n>=3).slice(0,15);
  const rest=all.length-piv.length;
  $('#bridges').innerHTML=(piv.length ? piv.map((o,i)=>
    `<li data-p="${esc(o.name)}"${o.id?` data-id="${esc(o.id)}"`:''}><span class="rk num">${String(i+1).padStart(2,'0')}</span><span class="nm">${esc(o.name)}</span>`
    +`<span class="sp">${o.themes.map(k=>`<i style="background:#9aa8a2" title="${esc(tlabel(k))}"></i>`).join('')}</span>`
    +`<span class="c num">${esc(t('bridges.count',{n:o.n, themes:o.themes.length}))}</span></li>`
  ).join('') : `<li style="cursor:default">${esc(t('bridges.none'))}</li>`)
  +(rest>0 ? `<li class="more" style="cursor:default">${esc(t('bridges.more',{n:rest}))}</li>` : '');
  $('#bridges').onclick=ev=>{
    const li=ev.target.closest('li[data-p]'); if(!li) return;
    if(li.dataset.id) openDrawer(li.dataset.id);          // ouvre directement la fiche personne (liens riches)
    else { setQuery(li.dataset.p); setView('cartes'); render(); focusResults(); }   // sans fiche : ses ressources, focus sur la 1re
  };
}

/* Note sous la matrice (DECISIONS_V3 §B3.4) : part des publications / médias de la sélection classés
   « rattachement non identifié », affichée seulement quand cette ligne existe dans la matrice
   (Analyse › Publications, Médias, Toutes, ou chip Publications/Médias). Sans elle, la 1re ligne
   « Non identifié » restait inexpliquée. */
const pctOf=(n,d)=>{ if(!d) return t('pct',{x:fmtNum(0)}); const x=100*n/d; return (x>0 && x<1) ? t('pct.lessThanOne') : t('pct',{x:fmtNum(Math.round(x))}); };
function niNoteHtml(list, cnt){
  const ni=NI_KEY; if(!cnt[ni]) return '';
  // x % = part parmi les publications (resp. médias) de la sélection, pas parmi toutes les ressources
  let nPub=0, nMed=0;
  const parts=[['publication','ni.pubs'],['média','ni.media']].map(([ty,k])=>{
    const all=list.filter(e=>e.type===ty), n=all.filter(e=>e._poles.includes(ni)).length;
    if(ty==='publication') nPub=n; else nMed=n;
    return n ? th(k,{n, pct:pctOf(n,all.length)}) : '';
  }).filter(Boolean);
  // V10f (critique V10) : les autres fiches de la ligne (csp-112, projet dont ce repli est partenaire) sont aussi dites
  const autres=list.filter(e=>e.type!=='publication' && e.type!=='média' && e._poles.includes(ni));
  if(!parts.length && !autres.length) return '';
  const na=autres.length;
  const aut=na ? (parts.length?' ; ':'')+th(autres.some(e=>e.pole!==ni)?'ni.othersPartner':'ni.others',{n:na, list:autres.map(e=>typeLabel(e).toLowerCase()).join(', ')}) : '';
  const row=shortPole(ni);
  // accord du participe : publication(s) = féminin, dès qu'un média est compté = masculin (français ; clés .f / .m)
  return (parts.length ? th(nMed?'ni.lead.m':'ni.lead.f',{parts_html:parts.join(esc(t('ni.and'))), row, n:nPub+nMed})
                       : th('ni.leadRow',{row}))+aut+`. <button type="button" class="linkbtn" data-aide="poles">${esc(t('ni.helpBtn'))}</button>`;
}
/* Zone de la note : #mtxNote de index.html ; créée juste après la matrice si un index plus ancien est servi. */
function setMtxNote(html){
  let n=$('#mtxNote');
  if(!n){ const m=$('#matrix'); if(!m || !html) return;
    n=document.createElement('p'); n.id='mtxNote'; n.className='mtxnote'; m.insertAdjacentElement('afterend', n); }
  n.innerHTML=html; n.hidden=!html;
}
/* Matrice (heatmap pôle × thème) en IMPLICATION : une ressource à 2 pôles compte sur 2 lignes ;
   la ligne « Ressources distinctes » ne double-compte pas. */
let mtxSort=null;
function renderMatrice(list){
  const cnt={};
  list.forEach(e=>e._poles.forEach(p=>{ const c=cnt[p]||(cnt[p]={total:0}); c[e.theme]=(c[e.theme]||0)+1; c.total++; }));
  const poles=Object.keys(cnt);
  if(!poles.length){ $('#matrix').innerHTML=`<p class="hint mtxempty">${esc(t('ana.noneInSelection'))}</p>`; setMtxNote(''); return; }
  const colTot={total:list.length}; THEMES.forEach(x=>colTot[x.key]=list.filter(e=>e.theme===x.key).length);
  let max=1; poles.forEach(p=>THEMES.forEach(x=>max=Math.max(max,cnt[p][x.key]||0)));
  poles.sort((a,b)=> mtxSort ? (((cnt[b][mtxSort]||0)-(cnt[a][mtxSort]||0))||(cnt[b].total-cnt[a].total)) : (cnt[b].total-cnt[a].total));

  // Vrais <button> DANS les cellules : le tableau garde sa sémantique (en-têtes, aria-sort) pour les
  // lecteurs d'écran, et l'activation clavier est native (plus de role="button" sur th/td).
  const head=`<tr><th class="corner" scope="col"><button type="button" class="mbtn" data-sort="" title="${esc(t('mtx.sortTotal'))}">${esc(t('mtx.corner'))}</button></th>`
    +THEMES.map(x=>`<th class="thm" scope="col"${mtxSort===x.key?' aria-sort="descending"':''}><button type="button" class="mbtn" data-sort="${esc(x.key)}" title="${esc(t('mtx.sortBy',{theme:tlabel(x.key)}))}">${esc(tlabel(x.key).split(',')[0])}</button></th>`).join('')
    +`<th class="tot" scope="col" title="${esc(t('mtx.totalTitle'))}"${!mtxSort?' aria-sort="descending"':''}>${esc(t('mtx.total'))}</th></tr>`;
  // V6 (§F6.2) : la ligne de la médiation renvoie aussi à sa rubrique (bouton « ? » à côté du libellé)
  const rows=poles.map(p=>`<tr><th scope="row"${poleAide(p)?' class="hasaide"':''}><button type="button" class="mbtn" data-pole="${esc(p)}" title="${esc(t('mtx.rowTitle',{pole:poleLabel(p)+(poleDesc(p)?' — '+poleDesc(p):'')}))}">${esc(shortPole(p))}</button>${poleHelpBtn(p,'mbtn mhelp')}</th>`
    +THEMES.map(x=>{
      const v=cnt[p][x.key]||0, a=v?(0.14+0.66*v/max):0;
      const bg=v?'#15708e'+Math.round(a*255).toString(16).padStart(2,'0'):'transparent';
      return v ? `<td class="cell" style="background:${bg}"><button type="button" class="mbtn cbtn" data-pole="${esc(p)}" data-theme="${esc(x.key)}" title="${esc(shortPole(p))} × ${esc(tlabel(x.key))} : ${v}" aria-label="${esc(t('mtx.cellAria',{pole:shortPole(p), theme:tlabel(x.key), n:v}))}">${v}</button></td>`
               : `<td class="cell zero"><span class="v" aria-label="0">·</span></td>`;
    }).join('')
    +`<td class="tot num">${cnt[p].total}</td></tr>`).join('');
  const foot=`<tr><th class="tot" scope="row" style="text-align:right;padding-right:12px" title="${esc(t('mtx.distinctTitle'))}">${esc(t('mtx.distinct'))}</th>`
    +THEMES.map(x=>`<td class="tot num">${colTot[x.key]}</td>`).join('')
    +`<td class="tot num">${colTot.total}</td></tr>`;
  $('#matrix').innerHTML=`<table class="matrix"><caption class="sr">${esc(t('mtx.caption'))}</caption><thead>${head}</thead><tbody>${rows}</tbody><tfoot>${foot}</tfoot></table>`;
  setMtxNote(niNoteHtml(list, cnt));

  $('#matrix').onclick=ev=>{
    const h=ev.target.closest('button[data-sort]');
    if(h){ const k=h.dataset.sort; mtxSort=k||null; renderMatrice(list);
      const nb=$(`#matrix button[data-sort="${CSS.escape(k)}"]`); if(nb) nb.focus();   // le focus clavier reste sur l'en-tête trié
      return; }
    const c=ev.target.closest('button[data-theme]'); if(c){ goCards({pole:c.dataset.pole, theme:c.dataset.theme}); return; }
    const ph=ev.target.closest('button[data-pole]'); if(ph){ goCards({pole:ph.dataset.pole}); return; }
  };
}

/* ---- Export Excel (.xlsx) de la sélection visible ---- */
function cellVal(v){ return v==null ? '' : (Array.isArray(v) ? v.join('; ') : v); }
function download(name, blob){
  const u=URL.createObjectURL(blob);
  const a=document.createElement('a'); a.href=u; a.download=name; document.body.appendChild(a); a.click(); a.remove();
  setTimeout(()=>URL.revokeObjectURL(u),1000);   // révocation différée : certains navigateurs lisent l'URL après le clic
}
/* Colonnes de l'export : champ → en-tête lisible dans la langue choisie (clé xlsx.col.<champ>) — le fichier circule
   hors de l'équipe (retour des premiers relecteurs : plus de noms de champs techniques). Les valeurs codées (type,
   pôles, thème, périmètre, statut, fiabilité, sous-type) sont écrites en toutes lettres dans la même langue. */
const XLSX_COLS=['id','type','subtype','type_orig','name','autres_noms','institution','faculty','pole','poles','pole_basis',
  'pole_source_url','theme_label','theme_terms','theme_source','theme_source_url','domain','affiliation','affiliation_source',
  'people','statut','periode','statut_source','date','evidence','evidence_url','fiabilite','confidence','confidence_reason','url'];
function exportXLSX(){
  const val=(e,c)=>{
    if(c==='type') return typeLabel(e);
    if(c==='subtype') return e.subtype ? subLabel(e.subtype) : '';
    if(c==='pole') return poleLabel(e.pole);
    if(c==='poles') return cellVal(e._poles.map(poleLabel));
    if(c==='institution') return perimLabel(e.institution);
    if(c==='theme_label') return tlabel(e.theme);
    if(c==='fiabilite') return e._tier ? tierLabel(e._tier) : '';
    if(c==='statut') return e.type==='projet' ? statutLabel(statutOf(e)).toLowerCase() : '';
    if(c==='periode') return e.periode ? periodText(e.periode) : '';
    if(c==='date') return dateLabel(e);
    if(c==='type_orig') return e.type_orig||e.type;
    if(c==='confidence'){ const n=parseFloat(e.confidence); return isFinite(n) ? n : ''; }   // nombre (tri/filtre dans Excel)
    if(CARD_TEXTS.includes(c)) return cardText(e, c);
    return cellVal(e[c]);
  };
  let list=sortEnts(filtered()); if(state.view==='analyse') list=anaList(list);   // = la sélection VISIBLE
  // sélection vide : plus de fichier vide (en-têtes seuls) téléchargé sans explication (VERIF 24.09)
  if(!list.length){ notice(th('export.nothing'), 'export'); return; }
  const rows=list.map(e=>XLSX_COLS.map(c=>val(e,c)));
  download(t('xlsx.file'), xlsxBlob([XLSX_COLS.map(c=>t('xlsx.col.'+c)), ...rows], t('xlsx.sheet')));
}
/* --- mini-écrivain .xlsx (OOXML) : ZIP « stored » + parties XML minimales, chaînes inline.
   Pur JS, AUCUNE dépendance (le dossier web/ reste auto-suffisant). --- */
function xlsxBlob(aoa, sheetName){
  const enc=new TextEncoder();
  const xe=s=>String(s).replace(/[\x00-\x08\x0B\x0C\x0E-\x1F]/g,'').replace(/[&<>"]/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;'}[c]));
  const colRef=i=>{let s='',n=i+1;while(n>0){const m=(n-1)%26;s=String.fromCharCode(65+m)+s;n=(n-m-1)/26;}return s;};
  let body='';
  aoa.forEach((row,r)=>{
    let cs='';
    row.forEach((v,c)=>{
      if(v===''||v==null) return;
      const ref=colRef(c)+(r+1);
      cs += (typeof v==='number' && isFinite(v))
        ? `<c r="${ref}"><v>${v}</v></c>`
        : `<c r="${ref}" t="inlineStr"><is><t xml:space="preserve">${xe(v)}</t></is></c>`;
    });
    body+=`<row r="${r+1}">${cs}</row>`;
  });
  const sn=String(sheetName||'Données').slice(0,31).replace(/[\\/*?:[\]]/g,' ');
  const sheet=`<?xml version="1.0" encoding="UTF-8" standalone="yes"?><worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>${body}</sheetData></worksheet>`;
  const ct=`<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types"><Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/><Default Extension="xml" ContentType="application/xml"/><Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/><Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/></Types>`;
  const rels=`<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/></Relationships>`;
  const wb=`<?xml version="1.0" encoding="UTF-8" standalone="yes"?><workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="${xe(sn)}" sheetId="1" r:id="rId1"/></sheets></workbook>`;
  const wbr=`<?xml version="1.0" encoding="UTF-8" standalone="yes"?><Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/></Relationships>`;
  return zipStore([
    {name:'[Content_Types].xml', data:enc.encode(ct)},
    {name:'_rels/.rels', data:enc.encode(rels)},
    {name:'xl/workbook.xml', data:enc.encode(wb)},
    {name:'xl/_rels/workbook.xml.rels', data:enc.encode(wbr)},
    {name:'xl/worksheets/sheet1.xml', data:enc.encode(sheet)},
  ]);
}
function _crc32(b){let crc=0xFFFFFFFF;for(let i=0;i<b.length;i++){let c=(crc^b[i])&0xFF;for(let k=0;k<8;k++)c=(c&1)?(0xEDB88320^(c>>>1)):(c>>>1);crc=(crc>>>8)^c;}return (crc^0xFFFFFFFF)>>>0;}
function zipStore(files){
  const enc=new TextEncoder();
  const u16=n=>[n&255,(n>>8)&255], u32=n=>[n&255,(n>>8)&255,(n>>16)&255,(n>>24)&255];
  const parts=[], central=[]; let off=0;
  for(const f of files){
    const nm=enc.encode(f.name), crc=_crc32(f.data), sz=f.data.length;
    const lh=new Uint8Array([0x50,0x4b,3,4, ...u16(20),...u16(0),...u16(0),...u16(0),...u16(0),
      ...u32(crc),...u32(sz),...u32(sz),...u16(nm.length),...u16(0)]);
    parts.push(lh, nm, f.data);
    central.push({nm,crc,sz,off});
    off += lh.length + nm.length + sz;
  }
  const cdStart=off; let cdSize=0; const cd=[];
  for(const c of central){
    const ch=new Uint8Array([0x50,0x4b,1,2, ...u16(20),...u16(20),...u16(0),...u16(0),...u16(0),...u16(0),
      ...u32(c.crc),...u32(c.sz),...u32(c.sz),...u16(c.nm.length),...u16(0),...u16(0),...u16(0),...u16(0),
      ...u32(0),...u32(c.off)]);
    cd.push(ch, c.nm); cdSize += ch.length + c.nm.length;
  }
  const eocd=new Uint8Array([0x50,0x4b,5,6, ...u16(0),...u16(0),...u16(files.length),...u16(files.length),
    ...u32(cdSize),...u32(cdStart),...u16(0)]);
  return new Blob([...parts, ...cd, eocd], {type:'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'});
}

/* ---- Tiroir détail : GABARIT UNIQUE (mêmes rubriques, même ordre, pour tous les types) ---- */
/* Nettoie la provenance affichée du jargon interne (suffixes de lanes) */
function cleanSource(s){
  if(!s) return '';
  // V5 (B5.10, repli front) : plus de codes de passe (« (lance-2026-08-08) », « (repêchage-…) », « (quotidien-auto) »)
  // ni de profondeur de collecte (« (citation n2) », « (référence n2) »).
  let out=stripCodes(String(s)).replace(/\s*\((?:toutes-sources|auteurs|citation|sujet participatif)\)/gi,'')
    .replace(/\s*\((?:citation|r[ée]f[ée]rence)\s+n\d+\)/gi,'').trim();
  if(/^d[ée]couverte\b/i.test(out)) return '';
  return out;
}
/* ---- Textes d'une fiche écrits par le build (en français : pourquoi ce pôle, ce thème, ce niveau, ce statut, pourquoi
   recensé). Le build donne leur CODE et leurs paramètres (e.i18n[champ] = {code, p}) : dans une autre langue, le texte
   est recomposé depuis la clé ct.<champ>.<code> ; sans code (texte écrit par une personne, cas rare), il reste en
   français, marqué comme tel. Valeurs d'un petit vocabulaire fermé (theme_basis) : traduites par clé du texte. ---- */
const CARD_TEXTS=['pole_basis','theme_source','theme_basis','statut_source','confidence_reason','evidence','affiliation_source'];
/* Paramètres d'un code : valeurs neutres traduites (niveau, pôle, thème, périmètre, statut, champ de la fiche, nombre) ;
   listes → « a », « b » ; texte cité (val, term, org…) tel quel. */
const cardParams=p=>{ const o={}; Object.entries(objOf(p)).forEach(([k,v])=>{
  if(k==='poles' && Array.isArray(v)){ o[k]=v.map(x=>poleLabel(poleKeyOfLabel(x))).join(', '); return; }
  if(Array.isArray(v)) v=v.map(x=>`« ${x} »`).join(', ');
  o[k]= k==='level' ? tierLabel(v) : k==='pole' ? poleLabel(poleKeyOfLabel(v)) : k==='theme' ? tlabel(v)
      : k==='perim' ? perimLabel(v) : k==='statut' ? statutLabel(statutKeyOf(v)).toLowerCase()
      : k==='field' ? tOr('field.'+v, v) : k==='num' ? fmtNum(v) : k==='motif' ? motifText(v) : v; });
  if(p && Array.isArray(p.terms)) o.n=p.terms.length;
  return o; };
/* Motif du tri de pertinence (scp_pertinence.py, en français) : formulations connues traduites, sinon tel quel. */
const MOTIF_RX=[[/^terme c(?:œ|oe)ur : (.+)$/i,'motif.core'],[/^terme cœur dans le titre, résumé absent$/i,'motif.coreTitle'],
  [/^terme cœur présent, mais aucune organisation de l'institution n'est nommée$/i,'motif.coreNoOrg'],
  [/^terme cœur unique hors titre, concurrencé par : (.+)$/i,'motif.coreSingle']];
function motifText(v){ v=String(v==null?'':v).trim(); if(I18N.lang==='fr') return v;
  for(const [rx,k] of MOTIF_RX){ const m=rx.exec(v); if(m && hasKey(k)) return t(k,{term:m[1]||''}); } return v; }
/* Code(s) d'un champ : [{code, p}, …] (texte français du build) ou {lang, parts} (texte publié dans une autre langue,
   ex. preuve de rattachement en anglais). Valeurs d'un petit vocabulaire fermé (theme_basis) : clé tirée du texte.
   null si une partie n'a pas de traduction (le texte publié est alors affiché). */
function cardCode(e, f){
  let c=objOf(e.i18n)[f], lang='fr';
  if(c && !Array.isArray(c) && Array.isArray(c.parts)){ lang=String(c.lang||'fr'); c=c.parts; }
  if(Array.isArray(c) && c.length && c.every(x=>x && x.code && hasKey(`ct.${f}.${x.code}`))) return {lang, parts:c};
  const s=slug(e[f]); return (f==='theme_basis' && s && hasKey(`ct.theme_basis.${s}`)) ? {lang:'fr', parts:[{code:s}]} : null;
}
const codeText=(f, c)=>c.parts.map(x=>t(`ct.${f}.${x.code}`, cardParams(x.p))).join('');
/* Texte d'un champ dans la langue choisie : le texte publié s'il est déjà dans cette langue, sinon sa traduction. */
function cardText(e, f){
  const raw=e[f]==null ? '' : String(e[f]); if(!raw) return raw;
  const c=cardCode(e, f);
  if(!c) return raw;
  return I18N.lang===c.lang ? raw : codeText(f, c);
}
function cardHtml(e, f){
  const raw=e[f]==null ? '' : String(e[f]); if(!raw) return '';
  const c=cardCode(e, f);
  if(!c) return I18N.lang==='fr' ? richText(raw) : frText(richText(raw));
  return richText(I18N.lang===c.lang ? raw : codeText(f, c));
}
function relatedEntities(e){
  const seen=new Set([e.id]), out=[];
  // fiche personne : ses liens = toutes les cartes qui la recensent (recherche par son nom).
  // autre carte : liens via les personnes qu'elle partage.
  const keys=(e.type==='personne'&&e.name)?[e.name]:(e.people||[]);
  keys.forEach(p=>{ const o=byPerson.get(personKey(p)); if(o) o.ents.forEach(x=>{ if(!seen.has(x.id)){seen.add(x.id); out.push({e:x,via:o.name});} }); });
  // liens supplémentaires précalculés (même subside FNS, acronyme de projet, unité)
  (e.xlinks||[]).forEach(l=>{ const x=byId.get(l.id); if(x&&!seen.has(x.id)){seen.add(x.id); out.push({e:x,via:l.via});} });
  out.sort((a,b)=>dateKey(b.e).localeCompare(dateKey(a.e))||COLL.compare(a.e._sn,b.e._sn));
  return out;
}
const NIL='<p class="nil">—</p>';
/* Rubrique du gabarit : TOUJOURS rendue (vide → « — »), pour que chaque fiche ait la même structure. */
function sec(label, html, key){ return `<section class="fld" data-rub="${esc(key||label)}"><h3 class="l">${esc(label)}</h3>${html||NIL}</section>`; }
const why=s=>s?`<span class="why">${s}</span>`:'';
function classifHtml(e){
  const ow=e.type_orig && e.type_orig!==e.type && !norm(e.subtype||'').startsWith(norm(e.type_orig));
  const terms=(Array.isArray(e.theme_terms)?e.theme_terms:[]).filter(Boolean);
  // « via » : base de décision (manuelle, vérification…) ET mots-clés détectés quand il y en a
  const tl=terms.length ? terms.slice(0,8).map(x=>'« '+esc(x)+' »').join(', ')+(terms.length>8?' …':'') : '';
  const kw = tl ? esc(t('card.keywords'))+' '+tl : '';
  // theme_source (build) : la fiche n'a AUCUN mot-clé propre → thème dominant des ressources liées ; on le dit,
  // sinon « via : mots-clés … » laissait croire que ces mots figuraient sur la fiche de la personne.
  // V5 (§F5.2) : motif d'une attribution vérifiée (« Attribution vérifiée : … ») + lien court « source ↗ »
  // (theme_source_url) ; une URL restée dans le texte devient un lien « domaine ↗ ».
  const basis = e.theme_source ? cardHtml(e,'theme_source')+srcLink(e.theme_source_url)
    : (e.theme_basis && norm(e.theme_basis)!=='mots-cles') ? esc(cardText(e,'theme_basis'))+srcLink(e.theme_source_url) : '';
  // le texte du build cite déjà les mots-clés (« mots-clés présents : … ») → pas de seconde liste ;
  // s'il se termine par « mots-clés de ces ressources », la liste le complète (« … : « a », « b » ») au lieu de répéter « mots-clés ».
  const ts=String(e.theme_source||''), via=esc(t('card.via'))+' ';
  const thWhy = /mots-clés présents/i.test(ts) ? (basis ? via+basis : '')
    : (/mots-clés de ce(s|tte) ressources?\s*$/i.test(ts) && tl) ? via+basis+' : '+tl
    : (basis||kw) ? via+[basis,kw].filter(Boolean).join(' — ') : '';
  const pa=partnersOf(e);
  // Personne : « rattachement » (et « autres rattachements »), pas « porteur » / « partenaires » (décision V2).
  const pw=partWord(e,pa.length);
  // V6 (§F6.2) : fiche impliquant la médiation → renvoi « Médiation » (ce que la cartographie recense de la médiation)
  const medRef = e._poles.some(isScms) ? why(`<button type="button" class="linkbtn" data-aide="mediation" title="${esc(medTip())}">${esc(t('med.drawerRef'))}</button>`) : '';
  const pole = e.pole ? `<span title="${esc(poleTitle(e.pole))}">${esc(poleLabel(e.pole))}</span> <span class="tagp">${esc(e.pole===NI_KEY?t('pole.role.repli'):roleLabel(e))}</span>`
      +(pa.length?why(`${esc(pw.charAt(0).toUpperCase()+pw.slice(1))} : ${pa.map(p=>`<span title="${esc(poleTitle(p))}">${esc(poleLabel(p))}</span>`).join(', ')}`):'')
      +((e.pole_basis||e.pole_source_url)?why(esc(t('card.whyPole'))+' '+cardHtml(e,'pole_basis')+srcLink(e.pole_source_url)):'')+medRef : '';
  const per = e.type==='personne' ? '' : esc(dateLabel(e));
  const st = e.type==='projet' ? esc(statutLabel(statutOf(e)))+(e.statut_source?why(esc(t('card.source'))+' '+cardHtml(e,'statut_source')):'') : '';
  const pd = perimDesc(e.institution);
  // Définition du sous-type (V4) : repliée, pour ne pas alourdir le bloc ; renvoi vers l'aide « Types »
  const sd = subDesc(e.type, e.subtype);
  const sdef = sd ? `<details class="sdef"><summary>${esc(t('card.subDef',{sub:subLabel(e.subtype)}))}</summary><p>${esc(sd)}</p></details>` : '';
  // catégorie d'origine : ancienne catégorie de la carte, expliquée dans l'aide (rubrique Types)
  const oc = ow ? why(th('card.origCat',{cat:e.type_orig})+` — <button type="button" class="linkbtn" data-aide="types">${esc(t('card.origCatBtn'))}</button>`) : '';
  const rows=[
    [t('card.f.type'), esc(badgeText(e))+sdef+oc],
    [t('card.f.theme'), e.theme ? esc(tlabel(e.theme))+why(thWhy) : ''],
    [t('card.f.pole'), pole],
    [t('card.f.perim'), e.institution ? esc(perimLabel(e.institution))+(pd?why(esc(pd)):'') : ''],
    [t('card.f.date'), per],
    [t('card.f.statut'), st],
  ];
  return `<dl class="clsf">${rows.map(([k,v])=>`<dt>${esc(k)}</dt><dd>${v||'<span class="nil">—</span>'}</dd>`).join('')}</dl>`
    +`<p class="helprefs">${esc(t('card.method'))} <button type="button" class="linkbtn" data-aide="themes">${esc(t('card.method.themes'))}</button> · <button type="button" class="linkbtn" data-aide="poles">${esc(t('card.method.poles'))}</button> · <button type="button" class="linkbtn" data-aide="perimetre">${esc(t('card.method.perim'))}</button> · <button type="button" class="linkbtn" data-aide="statut">${esc(t('card.method.statut'))}</button></p>`
    +corrLink(e,'helprefs');
}
/* Lien « Signaler une correction » (V4, §F1) : ouvre l'aide « Proposer une correction » avec l'identifiant
   de la fiche à citer (#aide=correction&ref=<id>). */
const corrLink=(e,cls)=>`<p class="${cls}">${esc(t('corr.inexact'))} <button type="button" class="linkbtn" data-aide="correction" data-ref="${esc(e.id)}">${esc(t('corr.report'))}</button></p>`;
function fiabHtml(e){
  if(!e._tier) return '';
  const reason=e.confidence_reason ? cardHtml(e,'confidence_reason') : richText(fiabText(e._tier)||'');
  return `<div class="relrow"><span class="rel rel-${e._tier}"><i></i>${esc(tierLabel(e._tier))}</span></div>`
    +(reason?`<p class="whyp"><span class="wl">${esc(t('card.whyLevel'))}</span> ${reason}</p>`:'')
    +`<p class="helprefs"><button type="button" class="linkbtn" data-aide="fiabilite">${esc(t('fiab.what'))}</button></p>`;
}
function oaProfile(e){
  // Profil de recherche : seulement les LIENS (ORCID, OpenAlex) — PAS de dump de topics/
  // concepts bruts OpenAlex (anglais, illisibles). On évite de répéter le lien déjà en Source.
  const oaUrl=e.oa_id?`https://openalex.org/${e.oa_id}`:'', orUrl=e.orcid?`https://orcid.org/${e.orcid}`:'';
  const L=[];
  if(orUrl && e.url!==orUrl) L.push(`<a href="${esc(orUrl)}" target="_blank" rel="noopener">ORCID ↗</a>`);
  if(oaUrl && e.url!==oaUrl) L.push(`<a href="${esc(oaUrl)}" target="_blank" rel="noopener">OpenAlex ↗</a>`);
  const affOA = affFromOA(e);
  const viaOA = !!oaUrl || /openalex\.org/i.test(e.url||'') || affOA;
  if(!L.length && !viaOA) return '';
  const wc=e.works_count?`<span class="why">${esc(t('oa.works',{n:e.works_count}))}</span>`:'';
  // Retour de l'Unité SCP : OpenAlex prêtait à une personne des affiliations fantaisistes → avertissement systématique.
  // Audit V1 : « l'affiliation affichée est l'institutionnelle » était FAUX quand elle venait d'OpenAlex
  // (16 fiches : « Film Independent », « Musée d'Art et d'Histoire »…) → phrase conditionnelle.
  const aff = !e.affiliation ? '' : ' '+t(affOA ? 'oa.affFromOA' : 'oa.affInstitutional');
  const warn=viaOA?`<p class="warn">${th('oa.warn')}${esc(aff)}</p>`:'';
  return (L.length?`<div class="oalinks">${L.join(' &middot; ')}</div>`:'')+wc+warn;
}
/* Affiliation dont la source est OpenAlex (agrégat automatique, non vérifié) ? */
const affFromOA=e=>/openalex/i.test(String(e.affiliation_source||''));
function affHtml(e){
  if(!e.affiliation) return '';
  return `<p>${richText(e.affiliation)}</p>`+(e.affiliation_source?why(esc(t('card.source'))+' '+cardHtml(e,'affiliation_source')):'');
}
function sourceHtml(e){
  const u=safeUrl(e.url); const col=cleanSource(e.source);
  if(!u && !e.doi && !col) return '';
  return (u?`<a class="src" href="${esc(u)}" target="_blank" rel="noopener">${esc(t('card.sourceLink'))} ↗ <span class="hostn">${esc(host(e.url_original||e.url))}${/web\.archive\.org/.test(e.url)?' · archive':''}</span></a>`:'')
    +(e.doi?why('DOI : '+richText(e.doi)):'')+(col?why(esc(t('card.collect'))+' '+richText(col)):'');
}
/* ---- Liens #id= vers une fiche absente (DECISIONS_V2 B2.5) : fusionnée → fiche gardée ;
   retirée → notice avec le motif ; sinon « introuvable ». Jamais d'échec silencieux. ---- */
function redirectOf(id){
  const R=objOf(objOf(DATA&&DATA.meta).redirections); let cur=String(id); const seen=new Set();
  while(Object.prototype.hasOwnProperty.call(R,cur) && !seen.has(cur)){   // chaîne a → b → c tolérée, sans boucle
    seen.add(cur); cur=String(R[cur]); if(byId.has(cur)) return cur;
  }
  return '';
}
/* Motif du retrait d'une fiche (meta.retraits) : texte du build (français) ; traduit quand le build en donne le code
   (meta.retraits_codes[id] = {code, p}, clé rx.code.<code>). */
function retraitOf(id){
  const T=objOf(objOf(DATA&&DATA.meta).retraits);
  if(!Object.prototype.hasOwnProperty.call(T,id)) return null;
  const v=T[id]; return typeof v==='string' ? v : String(objOf(v).motif||objOf(v).raison||'');
}
function retraitText(id, raw){
  if(I18N.lang==='fr' || raw==null) return raw;
  const c=objOf(objOf(objOf(DATA&&DATA.meta).retraits_codes)[id]);
  return (c.code && hasKey('rx.code.'+c.code)) ? t('rx.code.'+c.code, cardParams(c.p)) : raw;
}
const retraitIsFr=(id, raw)=>I18N.lang!=='fr' && raw && retraitText(id, raw)===raw;
/* Ponctuation finale d'un motif (V4, §F2) : 140 motifs sur 227 finissaient déjà par « . » → « part.. ».
   Le build V4 publie des motifs SANS point final (mais une valeur peut finir par « … » ou « ) ») : on
   n'ajoute le point que s'il manque, et on réduit une suite de points à un seul (jamais « … » touché). */
function endDot(s){
  s=String(s||'').trim();
  // « .. » → « . » et « …. » → « … » (« ... » laissé tel quel) ; sans lookbehind (Safari < 16.4)
  while(/(\.\.|…\.)$/.test(s) && !/\.\.\.$/.test(s)) s=s.slice(0,-1);
  return !s ? '' : /[.!?…]$/.test(s) ? s : s+'.';
}
/* Fiche publiée à laquelle renvoie une fiche retirée (V5, B5.11 : média institutionnel qui documente une activité
   d'un projet recensé) : meta.retraits[id] = {motif, voir}, ou meta.retraits_voir[id], ou `voir` de la ligne
   de data/exclusions.json si la liste a été chargée. '' si aucune (ou fiche absente de la carte). */
function voirOf(id){
  const M=objOf(DATA&&DATA.meta);
  const r=RX.rows.find(x=>x.id===id);
  const v=[objOf(objOf(M.retraits)[id]).voir, objOf(M.retraits_voir)[id], r&&r.voir].find(x=>x!=null && String(x).trim());
  if(v==null) return '';
  const k=String(v).trim(); return byId.has(k) ? k : (redirectOf(k)||'');
}
/* Fin de motif « — voir la fiche « Nom » » (build V5, B5.11) : retirée du texte quand le lien est proposé à part. */
const VOIR_TAIL=/\s*[—–-]\s*voir la fiche\s*«[^»]*»\s*\.?\s*$/i;
function missingNotice(id){
  let m=retraitOf(id);
  if(m!==null){
    const v=voirOf(id), ve=v?byId.get(v):null;
    if(ve) m=m.replace(VOIR_TAIL,'');
    // motif coupé par le build au milieu de « (sources : https://… » : parenthèse de sources incomplète retirée (sinon
    // lien vers une adresse tronquée) — la liste des retraits donne le motif complet et la source.
    m=m.replace(/\s*\(sources?\s*:[^)]*$/i,'');
    const mt=retraitText(id, m), mh=mt.trim() ? richText(endDot(mt)) : '';
    notice(`<strong>${esc(t('rx.notice.removed'))}</strong>${mh?' : '+(retraitIsFr(id,m)?frText(mh):mh):'.'} <span class="nid">${esc(t('rx.notice.id',{id}))}</span>`
      +(ve?` <a href="#id=${encodeURIComponent(v)}" class="linkbtn" data-open="${esc(v)}">${esc(t('rx.seeCard',{name:ve.name||v}))}</a>`:'')
      +` <button type="button" class="linkbtn" data-aide="retraits">${esc(t('rx.allRemoved'))}</button>`
      // V5 (§F5.3) : une fiche retirée peut être contestée (Proposer une correction, identifiant repris)
      +` <button type="button" class="linkbtn" data-aide="correction" data-ref="${esc(id)}">${esc(t('rx.contest'))}</button>`, 'id');
  }
  else notice(th('rx.notice.notFound',{id}), 'id');
}
/* Notice NON bloquante au-dessus des résultats (zone role=status : annoncée par les lecteurs d'écran). */
let noticeKind='';
function notice(html, kind){
  const n=$('#notice'); if(!n) return;
  noticeKind=kind||'';
  n.innerHTML=`<div class="notice"><p>${html}</p><button type="button" class="nclose" aria-label="${esc(t('notice.close'))}">✕</button></div>`;
}
function clearNotice(kind){
  const n=$('#notice'); if(!n || (kind && kind!==noticeKind)) return;
  n.innerHTML=''; noticeKind='';
}
function openDrawer(id, fromHash){
  let e=byId.get(id), via='';
  if(!e){ const r=redirectOf(id); if(r){ e=byId.get(r); via=String(id); } }
  if(!e){   // lien collé dans un onglet où un panneau est ouvert : on le ferme, sinon la notice resterait sous le voile
    if(fromHash){ closeDrawer(); closeHelp(); }
    missingNotice(String(id)); return;
  }
  clearNotice('id');
  if(aideOpen) closeHelp();                                  // un seul panneau à la fois
  const d=$('#drawer'); const _st=TYPE_STYLE[e.type]||{};
  d.style.setProperty('--tc', _st.solid||'#828981');
  d.style.setProperty('--badge-bg', _st.badgeBg||_st.solid||'#828981');
  d.style.setProperty('--badge-text', _st.badgeText||'#fff');
  const rel=relatedEntities(e), isP=e.type==='personne';
  const relH=rel.length?`<div class="related">${(isP?rel:rel.slice(0,12)).map(r=>`<button type="button" data-id="${esc(r.e.id)}"${isP?'':` title="${esc(t('rel.via',{via:r.via}))}"`}><span class="sw" style="--tc:${tc(r.e)}"></span><span class="rt"><b>${esc(badgeText(r.e))}</b> · ${esc(r.e.name)}</span>${isP?'':`<span class="rvia">${esc(t('rel.via',{via:r.via}))}</span>`}</button>`).join('')}${(!isP&&rel.length>12)?`<span class="rmore">${esc(t('rel.more',{n:rel.length-12}))}</span>`:''}</div>`:'';
  const ev=(e.evidence||e.evidence_url)?`<div class="quote">${cardHtml(e,'evidence')}${srcLink(e.evidence_url)}</div>`:'';
  d.innerHTML=`<div class="dh"><button class="close" aria-label="${esc(t('drawer.close'))}" type="button">✕</button>`
    // V4 : plus de numéro interne nu (« 057 ») en tête : l'IDENTIFIANT complet est donné en pied de fiche,
    // là où il sert (le citer pour signaler une correction).
    +`<div class="crow">${badgeHtml(e)}${relChip(e)}${statutTag(e)}</div>`
    +`<h2 id="dtitle">${esc(e.name)}</h2>`
    // V5 (B5.4) : autres noms sous lesquels la ressource est connue (fiches fusionnées, variantes) — la recherche les trouve
    +(e._alias.length?`<p class="alias"><span class="wl">${esc(t('drawer.alias',{n:e._alias.length}))}</span> ${e._alias.map(a=>`« ${esc(a)} »`).join(', ')}</p>`:'')
    +(via?`<p class="redir">${esc(t('drawer.redirect',{via}))} <button type="button" class="linkbtn" data-aide="correction" data-ref="${esc(via)}" data-contest="1">${esc(t('drawer.contestMerge'))}</button></p>`:'')
    +`</div>`
    +`<div class="body">`
    +sec(t('drawer.s.classification'), classifHtml(e), 'classification')
    +sec(t('drawer.s.domaine'), e.domain?`<p>${richText(cleanDomain(e.domain))}</p>`:'', 'domaine')
    +sec(t('drawer.s.affiliation'), affHtml(e), 'affiliation')
    +sec(t('drawer.s.description'), e.description?`<p>${richText(e.description)}</p>`:'', 'description')
    +sec(t('drawer.s.personnes'), (!isP&&e.people&&e.people.length)?`<div class="people">${peopleHtml(e.people,'pchip')}</div>`:auteursInst(e), 'personnes')
    // V5 (§F5.2) : URL du texte → lien court ; evidence_url → « source ↗ »
    +sec(t('drawer.s.recense'), ev, 'recense')
    +sec(t('drawer.s.fiabilite'), fiabHtml(e), 'fiabilite')
    +sec(t('drawer.s.profil'), oaProfile(e), 'profil')
    +sec(t('drawer.s.lien',{n:rel.length}), relH, 'lien')
    +sec(t('drawer.s.source'), sourceHtml(e), 'source')
    +`<div class="dfoot"><p class="did">${esc(t('drawer.id'))} <code>${esc(e.id)}</code></p>${corrLink(e,'dcorr')}</div>`
    +`</div>`;
  d.setAttribute('aria-labelledby','dtitle');
  d.querySelector('.close').onclick=closeDrawer;
  wirePeople(d);
  $$('.related>button',d).forEach(b=>{ b.onclick=()=>openDrawer(b.dataset.id); });
  $$('a[data-open]',d).forEach(a=>{ a.onclick=ev2=>{ ev2.preventDefault(); openDrawer(a.dataset.open); }; });   // fiche citée dans un texte
  // On ne (re)capture le focus de retour qu'à la PREMIÈRE ouverture : sur une navigation
  // tiroir→entité liée, le tiroir est déjà « on » et innerHTML a détaché le bouton cliqué.
  if(!fromHash && !d.classList.contains('on')){ lastFocus=document.activeElement; }
  d.scrollTop=0;   // nouvelle fiche : on repart en haut
  showPanel(d);
  // L'#id est inscrit dans l'URL (fiche partageable) par simple remplacement ; la fermeture
  // au bouton « Précédent » est gérée par la garde popstate (voir bind()).
  openId=e.id; writeHash();                                  // fiche fusionnée : le hash désigne désormais la fiche gardée
  const cb=d.querySelector('.close'); if(cb) cb.focus({preventScroll:true});
}
function closeDrawer(){
  const d=$('#drawer'); if(!d.classList.contains('on')) return;
  hidePanel(d);
  restoreFocus();
  openId=null; writeHash();   // retire l'#id de l'URL ; le bouton « Précédent » est géré par la garde popstate
}
/* Panneaux latéraux (fiche, aide) : dialogue modal ; fermés = `inert` (plus atteignables au clavier). */
function showPanel(p){
  p.removeAttribute('inert'); bgInert(true);
  p.setAttribute('role','dialog'); p.setAttribute('aria-modal','true');
  p.classList.add('on'); p.setAttribute('aria-hidden','false'); $('#scrim').classList.add('on');
  p.onkeydown=trapTab;
}
function hidePanel(p){
  p.classList.remove('on'); p.setAttribute('aria-hidden','true');
  p.removeAttribute('role'); p.removeAttribute('aria-modal'); p.onkeydown=null; p.setAttribute('inert','');
  if(!$('#drawer').classList.contains('on') && !$('#aide').classList.contains('on')){ $('#scrim').classList.remove('on'); bgInert(false); }
}
/* Retour du focus à la fermeture d'un panneau : élément d'origine s'il existe encore et est visible,
   sinon <main> (cas d'une fiche ou de l'aide ouverte directement par URL). */
function restoreFocus(){
  const x=lastFocus; lastFocus=null;
  if(x && x.focus && x.isConnected && x.offsetParent!==null && !x.closest('[inert]')) x.focus(); else focusMain();
}
function focusMain(){ const m=$('#main'); if(!m) return; m.tabIndex=-1; m.focus({preventScroll:true}); m.scrollIntoView({block:'start'}); }
function bgInert(on){['.skip','.topbar','.kpibar','.subbar','.toolbar','main','footer'].forEach(s=>{const el=document.querySelector(s); if(el){on?el.setAttribute('inert',''):el.removeAttribute('inert');}});}
function trapTab(e){
  if(e.key!=='Tab')return; const d=e.currentTarget;
  const f=[...d.querySelectorAll('button,a[href],input,select,summary,[tabindex="0"]')].filter(x=>x.offsetParent!==null&&!x.disabled); if(!f.length)return;
  const a=document.activeElement, first=f[0], last=f[f.length-1];
  if(!f.includes(a)){   // focus sur un élément hors liste (titre de section focalisé par le sommaire) : on reste dans le panneau
    const after=f.find(x=>a.compareDocumentPosition(x)&Node.DOCUMENT_POSITION_FOLLOWING), before=[...f].reverse().find(x=>a.compareDocumentPosition(x)&Node.DOCUMENT_POSITION_PRECEDING);
    e.preventDefault(); (e.shiftKey?(before||last):(after||first)).focus(); return;
  }
  if(e.shiftKey&&a===first){e.preventDefault();last.focus();} else if(!e.shiftKey&&a===last){e.preventDefault();first.focus();}
}

/* ---- Fiabilité : bulle explicative (ⓘ) ---- */
/* Texte « … : (1) a ; (2) b ; … » publié par le build → {intro, items}. Sans numérotation reconnue
   (au moins 2 repères), items est vide et le texte est rendu tel quel : rien n'est perdu. */
function splitNumbered(txt){
  txt=String(txt||'').trim();
  const rx=/\((\d{1,2}[a-z]?)\)\s/g, marks=[]; let m;
  while((m=rx.exec(txt))) marks.push({i:m.index, end:rx.lastIndex});
  if(marks.length<2) return {intro:txt, items:[]};
  const intro=txt.slice(0,marks[0].i).trim();
  const items=marks.map((k,j)=>txt.slice(k.end, j+1<marks.length?marks[j+1].i:txt.length).trim().replace(/\s*;$/,'')).filter(Boolean);
  return {intro, items};
}
/* (V4 `linkify` remplacé en V5 par richText : les adresses des motifs deviennent des liens COURTS « domaine ↗ ».) */
/* Usage de la fiabilité : intro + liste des ORIGINES du score (V4 : quatre origines, dont le signal automatique). */
function fiabUsageHtml(cls){
  const u=splitNumbered(fiabText('usage')||'');
  return (u.intro?`<p>${esc(u.intro)}</p>`:'')
    +(u.items.length?`<ol class="${cls||'forig'}">${u.items.map(x=>`<li>${esc(x)}</li>`).join('')}</ol>`:'');
}
function toggleFiabPop(){ const p=$('#fiabPop'); if(p.hidden) showFiabPop(); else hideFiabPop(); }
function showFiabPop(){
  const p=$('#fiabPop'), s=FIAB.seuils||DEFAULT_FIAB.seuils;
  p.innerHTML=`<p class="fptitle">${esc(t('fiab.what'))}</p>${fiabUsageHtml('forig')}<ul class="fplist">`
    +FIAB_LEVELS.map(k=>`<li><span class="rel rel-${k}"><i></i>${esc(tierLabel(k))}</span> ${esc(fiabText(k)||'')}</li>`).join('')
    +`</ul><p class="fpfoot">${th('fiab.thresholds',{high:fmtNum(s.haute), mid:fmtNum(s.moyenne)})} ${th('fiab.exact')} <button type="button" class="linkbtn" data-aide="fiabilite">${esc(t('fiab.more'))}</button></p>`;
  p.hidden=false; $('#fiabInfo').setAttribute('aria-expanded','true');
}
function hideFiabPop(){ const p=$('#fiabPop'); if(!p||p.hidden) return; p.hidden=true; $('#fiabInfo').setAttribute('aria-expanded','false'); }

/* ---- Panneau « Méthode & aide » (#aide) : alimenté par meta.types / poles / themes / fiabilite ---- */
/* V4 (§F1) : + « Ressources retirées » (data/exclusions.json) et « Proposer une correction ». */
/* V5 (§F5.3) : + « Ce qui a changé » (en tête : c'est ce que cherche un lecteur de la version précédente) et
   « Médiation scientifique » (après « Limites », dont il précise la couverture). Titres : clés help.sec.<rubrique>. */
const AIDE_SECS=['changements','types','poles','perimetre','themes','fiabilite','statut','recense','tri','limites','mediation','retraits','correction'];
/* Destinataire des corrections : l'équipe qui tient la cartographie (meta.instance : contact_email, home_url). */
const corrMail=()=>String(INST.contact_email||'');
const corrSite=()=>String(INST.home_url||'');
/* Libellé d'une catégorie de retrait : build (meta.exclusions_libelles, chaîne ou {libelle}) en français, sinon
   traduction (excl.<catégorie>). */
function exclLabel(M, k){
  const L=objOf(M.exclusions_libelles), v=L[k];
  const fr=(typeof v==='string' && v.trim()) ? v.trim() : String(objOf(v).libelle||objOf(v).label||'').trim();
  return bt('excl.'+k, fr) || String(k||'').replace(/_/g,' ');
}
/* Retraits (meta.exclusions) : libellés du build (meta.exclusions_libelles, chaîne ou {libelle, groupe}) sinon repli
   local ; deux groupes : retirés par cette version / écartés auparavant par le tri de pertinence. Tolère aussi des
   sous-objets {clé: n} (groupes déjà formés par le build). */
function exclusionGroups(M){
  const L=objOf(M.exclusions_libelles);
  const lab=k=>exclLabel(M,k);
  const isTri=g=>/tri|avant|anter|preced|ecart/.test(norm(g));
  // meta.exclusions_groupes (build V2) : {"retires_par_cette_version": [clés], "ecartes_auparavant_par_le_tri": [clés]}
  const G={}; Object.entries(objOf(M.exclusions_groupes)).forEach(([g,ks])=>{ if(Array.isArray(ks)) ks.forEach(k=>{ G[k]=isTri(g)?'tri':'version'; }); });
  const grp=k=>{ if(G[k]) return G[k]; const o=objOf(L[k]); const g=String(o.groupe||o.group||'');
    return g ? (isTri(g)?'tri':'version') : (/^ecart/.test(norm(k))?'tri':'version'); };
  const out={version:[], tri:[]};
  Object.entries(objOf(M.exclusions)).forEach(([k,v])=>{
    const n=typeof v==='number' ? v : parseFloat(v);
    if(isFinite(n) && n>0) out[grp(k)].push([lab(k), n, k]);
    else if(v && typeof v==='object') Object.entries(v).forEach(([k2,v2])=>{ const n2=+v2; if(isFinite(n2)&&n2>0) out[/tri|avant|ecart/.test(norm(k))?'tri':grp(k2)].push([lab(k2), n2, k2]); });
  });
  return out;
}
/* Libellés des deux groupes de retraits (meta.exclusions_groupes_libelles du build V4, sinon textes de l'interface). */
function exclGroupLabels(M){
  const GL=objOf(M.exclusions_groupes_libelles); let v='', tr='';
  Object.entries(GL).forEach(([g,l])=>{ if(typeof l!=='string' || !l.trim()) return; if(/tri|avant|anter|preced|ecart/.test(norm(g))) tr=l.trim(); else v=l.trim(); });
  return {version:bt('rx.group.version', v), tri:bt('rx.group.tri', tr)};
}
/* Découpe un texte de règle en phrases : « . » suivi d'une espace et d'une majuscule (ou « « »), hors parenthèses. */
function sentencesOf(s){
  s=String(s||''); const out=[]; let depth=0, start=0;
  for(let i=0;i<s.length;i++){ const c=s[i];
    if(c==='(') depth++; else if(c===')') depth=Math.max(0,depth-1);
    else if(c==='.' && !depth && s[i+1]===' ' && /[A-ZÀ-ÖØ-Þ«(]/.test(s[i+2]||'')){ out.push(s.slice(start,i+1).trim()); start=i+2; } }
  if(start<s.length && s.slice(start).trim()) out.push(s.slice(start).trim());
  return out;
}
/* Règle des thèmes (V6 §F6.3) : le résumé de l'aide est GÉNÉRÉ à partir de meta.themes_regle — plus de paraphrase écrite
   à la main (celle de V5 disait « Attribution manuelle » et « dans le domaine seulement pour une personne ou une
   formation », contre la règle publiée). Découpage sur les repères de la règle elle-même : « (a) », « (a2) », « (b) »…
   (lettre + chiffre facultatif, en tête du texte ou après « . », « ; » ou « : », dans l'ordre alphabétique). Texte avant
   le 1er repère = préambule. Sans repères : {pre: texte entier, steps: []}. */
function ruleSteps(txt){
  txt=String(txt==null?'':txt).replace(/\s+/g,' ').trim(); if(!txt) return null;
  const rx=/(^|[.;:]\s)\(([a-z])(\d?)\)\s/g, marks=[]; let m, last='';
  while((m=rx.exec(txt))){ const k=m[2]+m[3]; if(last && k<=last) continue; marks.push({k, i:m.index+m[1].length, end:rx.lastIndex}); last=k; }
  if(marks.length<2) return {pre:txt, steps:[]};
  return {pre:txt.slice(0,marks[0].i).trim(),
    steps:marks.map((x,j)=>({k:x.k, text:txt.slice(x.end, j+1<marks.length?marks[j+1].i:txt.length).trim().replace(/\s*;$/,'')})).filter(x=>x.text)};
}
/* Phrase « Intitulé : suite » → intitulé en gras (s'il est court, sans guillemets ni « ; ») ; texte cité tel quel. */
function leadHtml(sn, max){
  const i=sn.indexOf(' : '), lead=(i>0 && i<=(max||100) && !/[;«»]/.test(sn.slice(0,i))) ? sn.slice(0,i) : '';
  return lead ? `<strong>${richText(lead)}</strong> : ${richText(sn.slice(i+3))}` : richText(sn);
}
/* Étapes → liste : 1re phrase de chaque étape = la règle, phrases suivantes = précisions (sous-liste). */
function ruleStepsHtml(R){
  if(!R) return '';
  const pre=R.pre ? sentencesOf(R.pre) : [];
  const preH=pre.length ? (R.steps.length ? `<p>${pre.map(x=>leadHtml(x,60)).join(' ')}</p>` : `<ul class="arul rulesteps-flat">${pre.map(x=>`<li>${leadHtml(x,60)}</li>`).join('')}</ul>`) : '';
  if(!R.steps.length) return preH;
  return preH+`<ol class="aord rulesteps">${R.steps.map(st=>{ const ss=sentencesOf(st.text), first=ss.shift()||'';
    return `<li data-step="${esc(st.k)}"><span class="rk">(${esc(st.k)})</span> ${leadHtml(first,100)}`
      +(ss.length?`<ul class="rsub">${ss.map(x=>`<li>${leadHtml(x,60)}</li>`).join('')}</ul>`:'')+`</li>`; }).join('')}</ol>`;
}
/* Textes de règle publiés par le build (français) : tels quels en français, traduits par clé (rule.<nom>) ailleurs.
   `lang="fr"` quand la traduction manque. */
const ruleText=(k, fr)=>bt('rule.'+k, fr);
const ruleIsFr=(k, fr)=>I18N.lang!=='fr' && !!fr && !hasKey('rule.'+k);
/* Règle faculté de médecine – hôpital universitaire (règle « FBM » de l'instance d'origine, V5 §F5.3, B5.1) : citée
   TEXTUELLEMENT depuis les données (meta.poles_regle_fbm, sinon la ou les phrases de meta.poles_regle qui parlent de
   la faculté de médecine) — l'aide V4 la paraphrasait. Exemples CALCULÉS sur les fiches (jamais écrits à la main). */
function fbmRuleHtml(M, PR){
  const ownFr=typeof M.poles_regle_fbm==='string' && M.poles_regle_fbm.trim() ? M.poles_regle_fbm.trim() : '';
  const own=ownFr ? [ruleText('poles_fbm', ownFr)] : [];
  const ss=own;
  if(!ss.length) return '';
  // faculté de rattachement et hôpitaux : instance.toml ([[units]] academic_home), publiés dans meta.instance.units
  const U=Array.isArray(INST.units)?INST.units:[];
  const fl=String(objOf(INST.vars).home_id||'');
  const hosp=U.filter(u=>u && u.academic_home===fl && fl).map(u=>u.id);
  const isH=e=>hosp.includes(e.pole);
  const part=fl?ENTS.filter(e=>e.type!=='personne' && isH(e) && e._poles.includes(fl)):[];
  const port=fl?ENTS.filter(e=>e.type!=='personne' && e.pole===fl && e._poles.some(p=>hosp.includes(p))):[];
  const ex=(arr,k)=>{ if(!arr.length) return '';
    return th(k,{n:arr.length, ids_html:arr.slice(0,3).map(e=>`<a href="#id=${encodeURIComponent(e.id)}" class="idl" data-open="${esc(e.id)}" title="${esc(e.name)}">${esc(e.id)}</a>`).join(', ')}); };
  const cnt=[ex(part,'help.fbm.hospLead'), ex(port,'help.fbm.medLead')].filter(Boolean);
  // Texte cité tel quel ; titre en gras = son début « … : » s'il est court, sinon un intitulé neutre.
  const i0=ss[0].indexOf(' : ');
  const body=(i0>0 && i0<90) ? `<strong>${esc(ss[0].slice(0,i0))}</strong> : ${esc(ss[0].slice(i0+3))}${ss.length>1?' '+ss.slice(1).map(esc).join(' '):''}`
    : `<strong>${esc(t('help.fbm.title'))}</strong> : ${ss.map(esc).join(' ')}`;
  return `<li${ruleIsFr('poles_fbm', ownFr)?' lang="fr"':''}>${body}${cnt.length?`<span class="why">${th('help.fbm.inData',{list_html:cnt.join(' ; ')})}</span>`:''}</li>`;
}
/* « Ce qui a changé » (V5 §F5.3, B5.7) : meta.changements = liste de chaînes, ou d'objets {texte} / {quoi|categorie,
   avant, apres, detail}, ou objet {rubrique: [éléments]} ; sinon repli tiré des correspondances d'anciens liens
   que le site applique lui-même (pôles, thèmes, catégories) — rien d'autre n'est affirmé. Textes écrits par
   l'équipe : jamais traduits (marqués comme français dans une autre langue). */
function chgItem(x){
  if(x==null) return '';
  if(typeof x!=='object') return String(x).trim() ? richText(String(x)) : '';
  const s=[x.texte,x.text,x.libelle,x.description].find(v=>typeof v==='string' && v.trim());
  if(s) return richText(s);
  const q=[x.quoi,x.categorie,x.rubrique,x.type].find(v=>typeof v==='string' && v.trim());
  const av=x.avant!=null?String(x.avant):'', ap=x.apres!=null?String(x.apres):(x['après']!=null?String(x['après']):'');
  if(!av && !ap && !q) return '';
  return (q?`<strong>${esc(q)}</strong> : `:'')+(av||ap?`« ${esc(av)} » → « ${esc(ap)} »`:'')+(x.detail?` — ${richText(x.detail)}`:'');
}
function changementsHtml(M){
  const C=M.changements; let body='';
  if(typeof C==='string' && C.trim()) body=`<p>${richText(C)}</p>`;
  else if(Array.isArray(C) && C.length){
    // build V5 : [{quoi, avant?, apres?, texte}] → une liste par « quoi » (pôles, types, thèmes…), dans l'ordre d'apparition
    const grpKey=x=>(x && typeof x==='object' && typeof x.quoi==='string' && x.quoi.trim()) ? x.quoi.trim() : '';
    const G=new Map(); C.forEach(x=>{ const k=grpKey(x), h=chgItem(x); if(!h) return; if(!G.has(k)) G.set(k,[]); G.get(k).push(h); });
    const cap=k=>k.charAt(0).toUpperCase()+k.slice(1);
    body=[...G.entries()].map(([k,li])=>(k&&G.size>1?`<p class="ah4">${esc(cap(k))}</p>`:'')+`<ul class="chgl">${li.map(x=>`<li>${x}</li>`).join('')}</ul>`).join('');
  }
  else if(C && typeof C==='object'){
    body=Object.entries(C).map(([k,v])=>{ const li=(Array.isArray(v)?v:[v]).map(chgItem).filter(Boolean);
      return li.length?`<p class="ah4">${esc(k)}</p><ul class="chgl">${li.map(x=>`<li>${x}</li>`).join('')}</ul>`:''; }).join('');
  }
  const intro=`<p>${th('help.chg.intro')}</p>`;
  if(body) return intro+frText(body);
  // Repli (build sans meta.changements) : correspondances appliquées par le site aux anciens liens.
  const byT={}; Object.entries(POLE_ALIAS).forEach(([a,c])=>{ if(POLE_ALIAS_KIND[a]==='adhoc' || !poleInfo(c)) return; (byT[c]=byT[c]||[]).push(a); });
  const pl=Object.entries(byT).map(([c,as])=>`<li>${as.map(a=>`« ${esc(a)} »`).join(', ')} → « ${esc(poleLabel(c))} »</li>`).join('');
  const tl=Object.entries(OLD_THEME_LABELS).map(([o,k])=>`<li>« ${esc(o)} » → « ${esc(tlabel(k))} »</li>`).join('');
  const nOrig=ENTS.filter(e=>e.type_orig && norm(e.type_orig)!==norm(e.type)).length;
  return intro+`<p class="warnp">${th('help.chg.none')}</p>`
    +(pl?`<p class="ah4">${esc(t('help.chg.poles'))}</p><ul class="chgl">${pl}</ul>`:'')
    +(tl?`<p class="ah4">${esc(t('help.chg.themes'))}</p><ul class="chgl">${tl}</ul>`:'')
    +(nOrig?`<p class="ah4">${esc(t('help.chg.types'))}</p><ul class="chgl"><li>${th('help.chg.typesItem',{n:nOrig, btn_html:`<button type="button" class="linkbtn" data-goto="types">${esc(t('help.chg.typesBtn'))}</button>`})}</li></ul>`:'')
    +`<p class="ah4">${esc(t('help.chg.removals'))}</p><ul class="chgl"><li>${th('help.chg.removalsItem',{btn_html:`<button type="button" class="linkbtn" data-goto="retraits">${esc(t('help.sec.retraits'))}</button>`})}</li></ul>`;
}
/* « Médiation » (V5 §F5.3, B5.8/D6.7) : texte publié avec les données (meta.mediation = chaîne ou
   {texte, motif?, sources?|url?}) + chiffres CALCULÉS sur les fiches (pôle de la médiation). */
function mediationHtml(M){
  const md=M.mediation; let txt='', srcs=[];
  if(typeof md==='string') txt=md.trim();
  else if(md && typeof md==='object'){ txt=String([md.texte,md.text].find(v=>typeof v==='string')||'').trim();
    srcs=strList(md.sources).concat(strList(md.url)).map(safeUrl).filter(u=>/^https?:/i.test(u)); }
  const sc=POLES.find(p=>isScms(p.key)); const sk=sc?sc.key:'';
  const inv=sk?ENTS.filter(e=>e._poles.includes(sk)):[], por=inv.filter(e=>e.pole===sk);
  const np=inv.filter(e=>e.type==='projet').length;
  const fig=sk?`<p>${th('help.med.count',{n:inv.length, pole:poleLabel(sk), lead:por.length})}${np?th('help.med.projects',{n:np}):''}. `
    +`<button type="button" class="linkbtn" data-seepole="${esc(sk)}">${esc(t('help.med.show'))}</button></p>`:'';
  const body=txt?frText(`<p>${richText(txt)}</p>`)+srcListHtml(srcs)
    :`<p class="warnp">${th('help.med.noText')}</p>`;
  return body+fig+inventaireHtml(md)+(sc&&poleDesc(sk)?`<p class="whyp">${th('help.med.pole',{pole:poleLabel(sk), desc:poleDesc(sk)})}</p>`:'')
    +`<p class="helprefs">${esc(t('help.seeAlso'))} <button type="button" class="linkbtn" data-goto="retraits">${esc(t('help.sec.retraits'))}</button> ${esc(t('help.med.seeAlsoTail'))} · <button type="button" class="linkbtn" data-goto="limites">${esc(t('help.sec.limites'))}</button></p>`;
}
/* Sources d'un texte de l'aide (V6, ECARTS_V5_EXTRAS n° 6 : quatre liens « source ↗ » identiques) : une ligne « Sources : »
   avec le NOM DU SITE de chaque lien (« exemple.ch ↗ ») ; même site cité deux fois → 1er segment du chemin ajouté. */
function srcListHtml(urls){
  const L=(urls||[]).map(u=>safeUrl(withScheme(String(u||'').trim()))).filter(u=>/^https?:/i.test(u));
  if(!L.length) return '';
  const lab=L.map(u=>urlLabel(esc(u))), dup=l=>lab.filter(x=>x===l).length>1;
  const seg=u=>{ try{ return decodeURIComponent(new URL(u).pathname.split('/').filter(Boolean)[0]||''); }catch{ return ''; } };
  return `<p class="whyp srcs"><span class="wl">${esc(t('help.sources',{n:L.length}))}</span> `+L.map((u,i)=>{ const l=lab[i]+(dup(lab[i]) && seg(u) ? ' › '+seg(u) : '');
    return `<a class="sl" href="${esc(u)}" target="_blank" rel="noopener" title="${esc(t('url.openTitle',{site:l}))}">${esc(l)} ↗</a>`; }).join(' · ')+`</p>`;
}
/* Inventaire des activités examinées (V6 §F6.2, B6/D7) : meta.mediation.inventaire = [{nom, decision, raison, url, voir?,
   voir_titre?}] → liste VISIBLE (pas repliée) : nom, lien vers la page consultée, décision, raison, et renvoi vers la fiche
   recensée quand `voir` désigne une carte publiée (doublon suivi). Décompte par décision quand elles sont peu nombreuses.
   Tolérant : chaîne isolée = nom seul ; champs vides omis ; rien si la liste est absente ou vide. */
function invRows(md){
  const L=(md && typeof md==='object' && Array.isArray(md.inventaire)) ? md.inventaire : [];
  const txt=v=>(v==null || typeof v==='object') ? '' : String(v).replace(/\s+/g,' ').trim();
  return L.map(x=>{
    if(x==null) return null;
    if(typeof x!=='object') return txt(x) ? {nom:txt(x), decision:'', raison:'', url:'', voir:'', vt:''} : null;
    const nom=txt([x.nom,x.titre,x.name].find(v=>txt(v)));
    if(!nom) return null;
    const url=safeUrl(withScheme(txt(x.url||x.source))); const vid=txt(x.voir||x.id_fiche);
    const vk=vid ? (byId.has(vid) ? vid : redirectOf(vid)) : '';
    return {nom, decision:txt([x.decision,x['décision'],x.statut].find(v=>txt(v))), raison:txt([x.raison,x.motif].find(v=>txt(v))),
      url:/^https?:/i.test(url)?url:'', voir:vk, vt:vk?(txt(x.voir_titre)||(byId.get(vk)||{}).name||vk):''};
  }).filter(Boolean);
}
function inventaireHtml(md){
  const rows=invRows(md); if(!rows.length) return '';
  const byD=new Map(); rows.forEach(r=>{ const k=r.decision||t('help.inv.noDecision'); byD.set(k,(byD.get(k)||0)+1); });
  // pluriel des décisions (textes de l'équipe, en français) : « retenue » → « retenues »
  const plD=(d,n)=>(n>1 && I18N.lang==='fr') ? d.replace(/^((?:non |déjà )?\S+?é)e?(?=\s|$)/,'$1es') : d;
  const sum=(byD.size>1 && byD.size<=8) ? `<p class="invsum">${[...byD.entries()].map(([d,n])=>`<span><b class="num">${n}</b> ${esc(plD(d,n))}</span>`).join(' · ')}</p>` : '';
  const lk=u=>{ const lab=urlLabel(esc(u)); return ` <a class="sl" href="${esc(u)}" target="_blank" rel="noopener" title="${esc(t('help.inv.openPage',{site:lab}))}">${esc(lab)} ↗</a>`; };
  return `<p class="ah4" id="medInv">${esc(t('help.inv.title',{n:rows.length}))}</p>`
    +`<p class="whyp">${esc(t('help.inv.intro'))}</p>`+sum
    +`<ul class="invl"${I18N.lang!=='fr'?' lang="fr"':''}>${rows.map(r=>`<li class="invi"><p class="invn">${esc(r.nom)}${r.url?lk(r.url):''}</p>`
      +(r.decision?`<p class="invd"><span class="invdl">${esc(t('help.inv.decision'))}</span> ${esc(r.decision)}</p>`:'')
      +(r.raison?`<p class="invr">${richText(r.raison)}</p>`:'')
      +(r.voir?`<p class="invr">${esc(t('help.inv.see'))} <a href="#id=${encodeURIComponent(r.voir)}" class="idv" data-open="${esc(r.voir)}">${esc(r.vt)}</a></p>`:'')
      +`</li>`).join('')}</ul>`;
}
/* V10d (audit V10) : publication sans personne recensée mais dont l'auteur·e de l'institution est connu·e (« Pourquoi ce
   pôle ») — on le dit plutôt qu'afficher « — » (corp-pub-516 : Federico Amato). */
function auteursInst(e){
  if(e.type!=='publication') return '';
  const sn=String(INST.short_name||'').replace(/[.*+?^${}()|[\]\\]/g,'\\$&');
  const m=sn && new RegExp(`auteur·e\\(s\\) ${sn} : (.+?)(?: — |$)`).exec(e.pole_basis||''); if(!m) return '';
  return `<p>${esc(m[1])} <span class="mt">${esc(t('card.authorDeclared'))}</span></p>`;
}
/* Lien mailto prérempli (V5 §F5.3) : objet « Cartographie SCP — correction <id> » ; corps = identifiant, champ,
   correction proposée, source. Fiche retirée : motif du retrait rappelé (contestation). Dans la langue choisie. */
function corrMailto(id){
  const e=id?byId.get(id):null, k=(id && !e && isMerged(id)) ? redirectOf(id) : '';
  const m=(id && !e) ? (retraitOf(id)!==null ? retraitOf(id) : (k ? t('corr.mail.merged',{id:k}) : '')) : null;
  const url=location.href.split('#')[0]+(id?'#id='+encodeURIComponent(id):'');
  const L=[];
  if(e){ L.push(t('corr.mail.id')+' '+id, t('corr.mail.title')+' '+(e.name||''), t('corr.mail.link')+' '+url); }
  else if(id){ L.push(t('corr.mail.removedId')+' '+id, t('corr.mail.reason')+' '+String(m||'').slice(0,300), t('corr.mail.link')+' '+url); }
  else L.push(t('corr.mail.idBlank')+' ');
  L.push('', t('corr.mail.field')+' '+(id && !e?t('corr.mail.contest'):''),
    t('corr.mail.proposed')+' ', t('corr.mail.sourceLine')+' ', '');
  const subj=t('corr.mail.subject')+(id?' '+id:'');
  return 'mailto:'+corrMail()+'?subject='+encodeURIComponent(subj)+'&body='+encodeURIComponent(L.join('\n'));
}
/* « Proposer une correction » (V5 §F5.3) : destinataire, qui vérifie et applique, et quand ; fiche retirée contestable. */
function correctionHtml(){
  // La fiche corrigée l'indique : préfixe RÉELLEMENT employé par les données (« Attribution vérifiée » en V5), et
  // la ligne Thème n'est citée que si les attributions manuelles de thème publient bien leur motif.
  const vb=ENTS.some(e=>/^Attribution v[ée]rifi[ée]e/i.test(String(e.pole_basis||''))||/^Attribution v[ée]rifi[ée]e/i.test(String(e.theme_source||'')));
  const lab=t(vb?'corr.labVerified':'corr.labManual');
  const manTh=ENTS.filter(e=>norm(e.theme_basis||'')==='attribution manuelle');
  const thMot=manTh.length>0 && manTh.every(e=>String(e.theme_source||'').trim());
  const site=corrSite() ? ` (<a href="${esc(corrSite())}" target="_blank" rel="noopener">${esc(t('corr.site'))} ↗</a>)` : '';
  return `<div class="corrref" id="corrRef" hidden></div>`
    +`<p>${th('corr.intro')}</p><ol class="aord">`
    +`<li>${th('corr.step1',{mail_html:`<a class="corrmail" id="corrMail" href="${esc(corrMailto(''))}">${esc(corrMail())}</a>`, site_html:site})}</li>`
    +`<li>${th('corr.step2')}</li>`
    +`<li>${th('corr.step3')}</li>`
    +`<li>${th(thMot?'corr.step4Theme':'corr.step4',{lab, btn_html:`<button type="button" class="linkbtn" data-goto="retraits">${esc(t('help.sec.retraits'))}</button>`})}</li></ol>`;
}
/* Périmètre (V5, P33) : le mot « partenaire » désigne trois notions — pôle, périmètre, sous-type — juxtaposées ici
   avec leurs définitions PUBLIÉES et leurs effectifs (rien de réécrit). */
function partnerNotionsHtml(nP, nI, nST){
  const pl=POLES.find(p=>p.key===EXT_KEY);
  const pv=Object.keys(nI).find(v=>/^partenaire externe$/i.test(v)) || '';
  const st=Object.keys(objOf(nST.structure)).find(v=>/partenaire/i.test(v)) || '';
  const it=[];
  if(pl) it.push(`<li><strong>${esc(t('help.partner.pole',{pole:poleLabel(pl.key)}))}</strong> <span class="n num">${nP[pl.key]||0}</span>${poleDesc(pl.key)?` — ${esc(poleDesc(pl.key))}`:''}</li>`);
  if(pv) it.push(`<li><strong>${esc(t('help.partner.perim',{perim:perimLabel(pv)}))}</strong> <span class="n num">${nI[pv]||0}</span>${perimDesc(pv)?` — ${esc(perimDesc(pv))}`:''}</li>`);
  if(st) it.push(`<li><strong>${esc(t('help.partner.sub',{sub:subLabel(st)}))}</strong> <span class="n num">${nST.structure[st]}</span>${subDesc('structure',st)?` — ${esc(subDesc('structure',st))}`:''}</li>`);
  if(it.length<2) return '';
  return `<p class="ah4">${esc(t('help.partner.title'))}</p><p>${th('help.partner.intro')}</p><ul class="arul">${it.join('')}</ul>`;
}
function helpHtml(){
  const M=objOf(DATA.meta);
  const nT={}, nP={}, nTh={}, nS={}, nI={}, nST={}, nNoST={}; ENTS.forEach(e=>{ nT[e.type]=(nT[e.type]||0)+1; e._poles.forEach(p=>nP[p]=(nP[p]||0)+1);
    nTh[e.theme]=(nTh[e.theme]||0)+1; const s=statutOf(e); if(s) nS[s]=(nS[s]||0)+1; if(e.institution) nI[e.institution]=(nI[e.institution]||0)+1;
    if(e.subtype){ const o=nST[e.type]||(nST[e.type]={}); o[e.subtype]=(o[e.subtype]||0)+1; } else nNoST[e.type]=(nNoST[e.type]||0)+1; });
  const nPort={}; ENTS.forEach(e=>{ if(e.pole) nPort[e.pole]=(nPort[e.pole]||0)+1; });
  const s=FIAB.seuils||DEFAULT_FIAB.seuils;
  const exG=exclusionGroups(M);
  const exTxt=a=>a.map(([l,n])=>`${esc(l)} : ${n}`).join(' ; ');
  // Périmètre : valeurs décrites par le build (ordre de meta.perimetres), puis valeurs présentes non décrites.
  const perVals=[...PERIM.keys()].concat(Object.keys(nI).sort((a,b)=>nI[b]-nI[a]).filter(v=>!PERIM.has(v)));
  const dRef=M.date_statut ? fmtDate(M.date_statut) : '—';
  const h=(id,body)=>`<section class="asec" id="aide-${id}"><h3>${esc(t('help.sec.'+id+'.title'))}</h3>${body}</section>`;
  const PRfr=typeof M.poles_regle==='string' ? M.poles_regle : '', TRfr=typeof M.themes_regle==='string' ? M.themes_regle : '';
  const PR=ruleText('poles', PRfr), TR=ruleText('themes', TRfr);
  // Règle complète telle que publiée avec les données (repliée) : la version lisible ci-dessus la résume.
  const fullRule=(txt, k, lab)=>txt?`<details class="rulefull"><summary>${esc(lab||t('help.fullRule'))}</summary><p${ruleIsFr(k, k==='poles'?PRfr:TRfr)?' lang="fr"':''}>${esc(txt)}</p></details>`:'';

  /* Types : sous-types DÉFINIS et comptés (V4) ; ceux portés par des cartes mais absents de la liste du build
     sont ajoutés (rien de masqué) ; « sans sous-type » compté quand le type en a. */
  const subsHtml=x=>{
    const subs=subList(x), cnt=nST[x.key]||{};
    Object.keys(cnt).forEach(v=>{ if(!subs.some(y=>y.v===v)) subs.push({v, d:''}); });
    if(!subs.length) return '';
    return `<ul class="stl">${subs.map(y=>{ const d=subDescOf(y.v, y.d); return `<li><span class="stv">${esc(subLabel(y.v))}</span> <span class="n num">${cnt[y.v]||0}</span>${d?` — ${esc(d)}`:''}</li>`; }).join('')}`
      +(nNoST[x.key]?`<li class="stnone"><span class="stv">${esc(t('sub.none'))}</span> <span class="n num">${nNoST[x.key]}</span></li>`:'')+`</ul>`;
  };
  // Anciennes catégories (versions précédentes) : correspondance CALCULÉE sur les cartes (type d'origine → type
  // actuel, avec les sous-types qu'elles portent) — c'est ce que désigne « Catégorie d'origine » dans une fiche.
  const orig={}; ENTS.forEach(e=>{ const o=e.type_orig; if(!o || norm(o)===norm(e.type)) return;
    const x=orig[o]||(orig[o]={n:0, to:{}}); x.n++; const y=x.to[e.type]||(x.to[e.type]={n:0, st:{}}); y.n++; if(e.subtype) y.st[e.subtype]=(y.st[e.subtype]||0)+1; });
  const origHtml=Object.keys(orig).length ? `<p class="ah4">${esc(t('help.types.origTitle'))}</p>`
    +`<p>${th('help.types.origIntro')}</p>`
    +`<ul class="orl">${Object.entries(orig).sort((a,b)=>b[1].n-a[1].n).map(([o,x])=>`<li><strong>${esc(o)}</strong> <span class="n num">${x.n}</span> → `
      +Object.entries(x.to).sort((a,b)=>b[1].n-a[1].n).map(([k,y])=>{ const st=Object.entries(y.st).sort((a,b)=>b[1]-a[1]);
        return `${esc(typePlural(k))} (${y.n}${st.length?` : ${st.map(([v,n])=>`${esc(subLabel(v))} ${n}`).join(', ')}`:''})`; }).join(' ; ')+`</li>`).join('')}</ul>` : '';

  /* Pôles : règles particulières (V4) — affichées quand la règle publiée par le build les contient (ou sans
     règle publiée, build antérieur) ; « ancien libellé » seulement si des fiches le citent. */
  const has=re=>!PRfr || re.test(PRfr);
  const oldLab=ENTS.some(e=>/ancien libell/i.test(String(e.pole_basis||'')));
  const polesRules=[
    // V5 (§F5.3) : la règle faculté de médecine – hôpital est citée TELLE QUE PUBLIÉE avec les données, avec des exemples calculés
    fbmRuleHtml(M, PR),
    has(/institutions d[ée]tect/i) ? `<li>${th('help.poles.grants')}</li>` : '',
    oldLab ? `<li>${th('help.poles.oldLabel')}</li>` : '',
  ].filter(Boolean);

  /* Thèmes (V4) : règle lisible + exceptions et départage, affichés quand la règle publiée les contient. */
  const hasT=re=>!!TRfr && re.test(TRfr);
  const thR=ruleSteps(TR);                                   // V6 (§F6.3) : null si la règle n'est pas publiée
  const anyTS=THEMES.some(x=>Array.isArray(x.terms_titre_seulement) && x.terms_titre_seulement.length);
  const themeExc=[
    hasT(/noms de facult/i) ? `<li>${th('help.themes.exc.faculties')}</li>` : '',
    anyTS ? `<li>${th('help.themes.exc.titleOnly')}</li>` : '',
    hasT(/power/i) ? `<li>${th('help.themes.exc.power')}</li>` : '',
    hasT(/L[ée]man/) ? `<li>${th('help.themes.exc.leman')}</li>` : '',
    hasT(/surcharge/i) ? `<li>${th('help.themes.exc.corrections',{btn_html:`<button type="button" class="linkbtn" data-goto="correction">${esc(t('help.sec.correction'))}</button>`})}</li>` : '',
  ].filter(Boolean);
  const tieV4=hasT(/galit/) && hasT(/passe avant « Formes/);   // règle de départage V4 (§B6), pas le « à égalité, l'ordre de la liste » de V3
  const persRule=`<p>${th(tieV4?'help.themes.persTie':'help.themes.pers')}</p>`;
  const kwList=(arr, ts)=>`<div class="kw">${arr.map(k=>{ const x=ts.has(norm(k)); return `<span class="kwt${x?' kwts':''}"${x?` title="${esc(t('help.themes.titleOnlyTitle'))}"`:''}>${esc(k)}${x?`<span class="sr"> ${esc(t('help.themes.titleOnlySr'))}</span>`:''}</span>`; }).join('')}</div>`;
  const lexHtml=x=>{ const L=(Array.isArray(x.lexique_surcharges)?x.lexique_surcharges:[]).filter(y=>y && typeof y==='object' && y.terme);
    if(!L.length) return '';
    return `<p class="kwl">${esc(t('help.themes.lexCorr',{n:L.length}))}</p><ul class="lexl">${L.map(y=>{ const out=/retr|moins|-/.test(norm(String(y.sens||'')));
      return `<li><span class="lexs">${esc(t(out?'help.themes.lexRemoved':'help.themes.lexAdded'))}</span> « ${esc(y.terme)} »${y.titre_seulement?' '+esc(t('help.themes.titleOnlySr')):''}${y.motif?` — ${frText(richText(y.motif))}`:''}</li>`; }).join('')}</ul>`; };
  const btn=(k,lab)=>`<button type="button" class="linkbtn" data-goto="${k}">${esc(lab||t('help.sec.'+k))}</button>`;

  return `<div class="dh"><button class="close" aria-label="${esc(t('help.close'))}" type="button">✕</button>`
    +`<h2 id="aideTitle">${esc(t('help.link'))}</h2><p class="dsub">${esc(t('help.sub'))}</p></div>`
    +`<div class="body">`
    +`<nav class="aidetoc" aria-label="${esc(t('help.toc'))}">${AIDE_SECS.filter(k=>k!=='mediation' || hasMediation(M)).map(k=>`<button type="button" data-goto="${k}">${esc(t('help.sec.'+k))}</button>`).join('')}</nav>`
    +h('changements', changementsHtml(M))
    +h('types',
      `<p>${th('help.types.intro',{none:subLabel(NO_SUB)})}</p>`
      // V6 (§F6.1) : le filtre de sous-type est annoncé dans l'aide (REVERIF V5 : « elle n'indique nulle part qu'on peut chercher un sous-type »)
      +`<p>${th('help.types.filter',{none:subLabel(NO_SUB)})}</p>`
      +`<dl class="adl">${TYPES.map(x=>`<dt>${esc(typePlural(x.key))} <span class="n num">${nT[x.key]||0}</span></dt><dd>${esc(typeDesc(x.key)||'')}${subsHtml(x)}</dd>`).join('')}</dl>`
      +(exG.version.length?`<p class="whyp">${esc(t('help.types.removedVersion'))} ${exTxt(exG.version)}.</p>`:'')
      // préfixe omis si le libellé du build le dit déjà (« … écartés auparavant par le tri de pertinence ») ;
      // V3 (§A3.12) : le groupe contient aussi les personnes sans lien (jamais publiées) → préfixe générique.
      +(exG.tri.length?`<p class="whyp">${exG.tri.every(([l])=>/\btri\b/i.test(l))?'':esc(t('help.types.removedBefore'))+' '}${exTxt(exG.tri)}.</p>`:'')
      +((exG.version.length||exG.tri.length)?`<p class="helprefs">${btn('retraits', t('help.types.removedList'))}</p>`:'')
      +origHtml)
    +h('poles',
      `<p>${th(POLES.some(x=>x.key===NI_KEY)?'help.poles.introNi':'help.poles.intro',{n:POLES.length, nPoles:POLES.length-(POLES.some(x=>x.key===NI_KEY)?1:0), ni:poleLabel(NI_KEY)})}</p>`
      // Ordre à jour (DECISIONS_V2 §A2.2–A2.3, V3 §A3.4–A3.5 et §A3.13) — l'ancien texte ignorait l'exception
      // « organisation externe », la non-utilisation des affiliations OpenAlex et l'affiliation déclarée.
      +`<p>${esc(t('help.poles.order'))}</p><ol class="aord">`
      +['manual','unit','external','openalex','declared','persons','fallback'].map(k=>`<li>${th('help.poles.step.'+k,{ni:poleLabel(NI_KEY), ext:poleLabel(EXT_KEY)})}</li>`).join('')+`</ol>`
      +`<p>${th('help.poles.firstMention')}</p>`
      +(polesRules.length?`<p class="ah4">${esc(t('help.poles.special'))}</p><ul class="arul">${polesRules.join('')}</ul>`:'')
      +`<p>${th('help.poles.involvement')}</p>`
      +fullRule(PR, 'poles')
      // V6 (§F6.2) : le pôle de la médiation renvoie à sa rubrique (2e <dd>, sous la description publiée, laissée intacte)
      +`<dl class="adl">${POLES.map(p=>`<dt>${esc(poleLabel(p.key))} <span class="n num" title="${esc(t('help.poles.leadTitle',{n:nPort[p.key]||0}))}">${nP[p.key]||0}</span></dt><dd>${esc(poleDesc(p.key)||'—')}`
        +`</dd>`+(poleAide(p.key)==='mediation'?`<dd class="ddref"><button type="button" class="linkbtn" data-goto="mediation">${esc(t('help.poles.medRef'))}</button></dd>`:'')).join('')}</dl>`
      +`<p class="whyp">${esc(t('help.poles.countNote'))}</p>`)
    +h('perimetre',
      `<p>${th('help.perim.intro')}</p>`
      +(perVals.length?`<dl class="adl">${perVals.map(v=>`<dt>${esc(perimLabel(v))} <span class="n num">${nI[v]||0}</span></dt><dd>${esc(perimDesc(v)||'—')}</dd>`).join('')}</dl>`:'')
      +partnerNotionsHtml(nP, nI, nST))
    +h('themes',
      // V6 (§F6.3) : résumé GÉNÉRÉ depuis meta.themes_regle (étapes citées telles que publiées) ; texte écrit à la main
      // seulement pour un build qui ne publie pas la règle (repli V4/V5 inchangé).
      (thR ? `<p>${th('help.themes.ruleIntro')}</p>`
          +`<div${ruleIsFr('themes',TRfr)?' lang="fr"':''}>${ruleStepsHtml(thR)}</div>`
          +`<p class="whyp">${th('help.themes.reading')}${anyTS?th('help.themes.readingTitleOnly'):''}${THEMES.some(x=>Array.isArray(x.lexique_surcharges)&&x.lexique_surcharges.length)?th('help.themes.readingLex'):''}. ${esc(t('help.themes.readingCorr'))} ${btn('correction')}.</p>`
          +fullRule(TR, 'themes', t('help.fullRuleOneBlock'))
       : `<p>${th('help.themes.fbIntro')}</p><ol class="aord">`
      +['manual','titleForms','domain','forms','other'].map(k=>`<li>${th('help.themes.fb.'+k)}</li>`).join('')
      +`</ol>`+persRule
      +(themeExc.length?`<p class="ah4">${esc(t('help.themes.exceptions'))}</p><ul class="arul">${themeExc.join('')}</ul>`:'')
      +`<p class="whyp">${th('help.themes.fbReading')}</p>`
      +fullRule(TR, 'themes'))
      +THEMES.map(x=>{ const terms=Array.isArray(x.terms)?x.terms.filter(Boolean):[];
        const ts=new Set((Array.isArray(x.terms_titre_seulement)?x.terms_titre_seulement:[]).map(norm));
        const co=Array.isArray(x.terms_coeur)?x.terms_coeur.filter(Boolean):[], me=Array.isArray(x.terms_methode)?x.terms_methode.filter(Boolean):[];
        // « Formes » : termes CENTRAUX et termes de MÉTHODE/ENJEUX séparés (la règle les combine), s'ils couvrent la liste
        const split=co.length && me.length && terms.every(k=>co.includes(k)||me.includes(k));
        const d=themeDesc(x.key);
        return `<div class="athm" data-theme="${esc(x.key)}"><h4>${esc(tlabel(x.key))} <span class="n num">${nTh[x.key]||0}</span></h4>${d?`<p>${esc(d)}</p>`:''}`
          +(!terms.length ? `<p class="whyp">${esc(t(x.key==='autres'?'help.themes.fallbackCat':'help.themes.noList'))}</p>`
            : split ? `<p class="kwl">${esc(t('help.themes.core',{n:co.length}))}</p>${kwList(co,ts)}<p class="kwl">${esc(t('help.themes.method',{n:me.length}))}</p>${kwList(me,ts)}`
            : `<p class="kwl">${esc(t(ts.size?'help.themes.kwTs':'help.themes.kw',{n:terms.length, ts:ts.size}))}</p>${kwList(terms,ts)}`)
          +lexHtml(x)
          +`</div>`; }).join(''))
    +h('fiabilite',
      fiabUsageHtml('aord forig')+`<ul class="fplist">${FIAB_LEVELS.map(k=>`<li><span class="rel rel-${k}"><i></i>${esc(tierLabel(k))}</span> ${esc(fiabText(k)||'')}</li>`).join('')}</ul>`
      +`<p class="whyp">${th('fiab.thresholds',{high:fmtNum(s.haute), mid:fmtNum(s.moyenne)})} ${th('help.fiab.exact')}</p>`)
    +h('statut',
      `<p>${th('help.statut.intro',{ongoing:nS['en cours']||0, upcoming:nS['à venir']||0, ended:nS['terminé']||0, nd:nS.nd||0, date:dRef})}</p>`
      +`<p>${th('help.statut.upcoming')}</p>`)
    +h('recense',
      `<p>${esc(t('help.recense.intro'))}</p><ul class="arul">`
      +['cards','persons','pubs','none'].map(k=>`<li>${th('help.recense.'+k)}</li>`).join('')+`</ul>`)
    +h('tri', `<p>${th('help.tri')}</p>`)
    +h('limites',
      `<p>${th('help.limits.openalex')}</p>`
      +`<p>${th('help.limits.coverage',{btn_html:btn('correction')})}</p>`
      +(hasMediation(M) ? `<p>${th('help.limits.mediation',{btn_html:btn('mediation')})}</p>` : ''))
    +(hasMediation(M) ? h('mediation', mediationHtml(M)) : '')
    +h('retraits', retraitsIntroHtml(M, exG))
    +h('correction', correctionHtml())
    +`</div>`;
}

/* ---- « Ressources retirées » (V4, §F1 et §B9) : liste lisible data/exclusions.json, chargée À LA DEMANDE
   (sommaire, lien #aide=retraits, bouton) — jamais au chargement de la page ni à l'ouverture de l'aide :
   un build sans ce fichier ne produit alors aucune requête en échec. Repli : meta.retraits + meta.redirections. */
let RX={state:'', rows:[], src:''};
let RX_Q0='';   // V10i : recherche à reprendre dans la liste des retraits quand elle a fini de se charger
function retraitsIntroHtml(M, exG){
  const GL=exclGroupLabels(M);
  const tot=[...exG.version, ...exG.tri].reduce((a,x)=>a+x[1],0);
  const grp=(arr, lab)=>arr.length?`<div class="rxg"><p class="rxgl">${esc(lab)}</p><ul class="rxc">${arr.map(([l,n])=>`<li><span>${esc(l)}</span> <b class="num">${n}</b></li>`).join('')}</ul></div>`:'';
  return `<p>${th('rx.intro')}</p>`
    // V5 (§F5.3) : un retrait peut être contesté comme toute autre information
    +`<p>${th('rx.contestIntro',{btn_html:`<button type="button" class="linkbtn" data-goto="correction">${esc(t('help.sec.correction'))}</button>`})}</p>`
    +grp(exG.version, GL.version)+grp(exG.tri, GL.tri)
    +`<div id="rxBody"><p><button type="button" class="rxload" data-rx="load">${esc(t(tot?'rx.showN':'rx.show',{n:tot}))}</button></p></div>`;
}
function loadRetraits(){
  if(RX.state==='loading' || RX.state==='done') return;
  RX.state='loading';
  const b=$('#rxBody'); if(b) b.innerHTML=`<p class="whyp" role="status">${esc(t('rx.loading'))}</p>`;
  const done=(rows, src)=>{ RX={state:'done', rows, src}; renderRetraits(); };
  fetch('data/exclusions.json', {cache:'no-cache'})
    .then(r=>r.ok ? r.json() : Promise.reject(new Error(String(r.status))))
    .then(x=>{ const L=x && Array.isArray(x.exclusions) ? x.exclusions.filter(r=>r && typeof r==='object' && r.id!=null) : null;
      if(!L) throw new Error('format'); done(L.map(r=>normRx(r, x)), 'fichier'); })
    .catch(()=>{ try{ done(retraitsFromMeta(), 'meta'); }catch{ RX.state=''; } });
}
/* Ligne de exclusions.json → forme d'affichage (tolérante : champs manquants → vides). Catégorie, groupe, type et
   origine traduits ; le motif (texte du build ou d'une personne) traduit seulement s'il a un code. */
const ORIGINE_KEY={'tri de pertinence':'tri', 'décision manuelle (surcharge motivée)':'manual', 'règle automatique':'auto'};
function normRx(r, x){
  const M=objOf(DATA.meta), L=objOf(x&&x.libelles), GL=objOf(x&&x.groupes_libelles), cat=String(r.categorie||'');
  const clFr=String(r.categorie_libelle||L[cat]||'').trim();
  const cl=cat ? bt('excl.'+cat, clFr||exclLabel(M,cat)) : (clFr||t('rx.removal'));
  const g=String(r.groupe||''), gl=String(GL[g]||'');
  const o=String(r.origine||''), ok=ORIGINE_KEY[o];
  const tk=String(r.type||'');
  return {id:String(r.id), titre:String(r.titre||r.title||'').trim(), type:tk, tl:tk ? typeLabelK(tk) : String(r.type_libelle||''),
    cat, cl, grp:/tri|avant|anter|preced|ecart/.test(norm(g))?'tri':'version', gl, motif:String(r.motif||'').trim(), code:r.motif_code||null,
    garder:String(r.redirige_vers||r.garder||''), url:safeUrl(r.url), origine:ok ? t('rx.origin.'+ok) : o, voir:String(r.voir||'')};
}
/* Repli sans data/exclusions.json : identifiants et motifs de meta.retraits, doublons de meta.redirections. */
function retraitsFromMeta(){
  const M=objOf(DATA.meta), T=objOf(M.retraits), R=objOf(M.redirections), out=[];
  Object.keys(R).forEach(id=>{ out.push({id, titre:'', type:'', tl:'', cat:'doublons', cl:exclLabel(M,'doublons'), grp:'version', gl:'', motif:t('rx.duplicateMotif'), garder:redirectOf(id)||String(R[id]), url:'', origine:''}); });
  Object.entries(T).forEach(([id,v])=>{ if(R[id]!==undefined) return;
    const m=typeof v==='string'?v:String(objOf(v).motif||objOf(v).raison||'');
    out.push({id, titre:'', type:'', tl:'', cat:'', cl:t('rx.removal'), grp:'version', gl:'', motif:m, garder:'', url:'', origine:''}); });
  return out;
}
/* Motif d'une ligne de la liste : traduit si la ligne (ou meta.retraits_codes) en donne le code, sinon tel quel
   (marqué comme français dans une autre langue). HTML sûr. */
function rxMotifHtml(r, vk){
  const raw=vk ? r.motif.replace(VOIR_TAIL,'') : r.motif;
  if(I18N.lang==='fr') return richText(raw);
  const c=objOf(r.code);
  if(c.code && hasKey('rx.code.'+c.code)) return richText(endDot(t('rx.code.'+c.code, cardParams(c.p))));
  const tr=retraitText(r.id, raw);
  return tr!==raw ? richText(endDot(tr)) : frText(richText(raw));
}
function renderRetraits(){
  const b=$('#rxBody'); if(!b) return;
  const rows=RX.rows;
  // catégories (ordre : cette version puis écartés auparavant, puis effectif décroissant)
  const cats={}; rows.forEach(r=>{ const k=r.cat||'_'; const c=cats[k]||(cats[k]={k, l:r.cl, g:r.grp, n:0}); c.n++; });
  const cl=Object.values(cats).sort((a,b)=>(a.g===b.g?0:a.g==='version'?-1:1)||(b.n-a.n));
  const tl=id=>{ const e=byId.get(id); return e?e.name:''; };
  const item=r=>{ const tt=r.titre||tl(r.id)||r.id, gk=r.garder, gn=gk?(tl(gk)||gk):'';
    const vk=r.voir && byId.has(r.voir) ? r.voir : '', vn=vk?tl(vk):'';
    const hay=normS([r.id, r.titre, r.motif, r.cl, r.tl, r.origine, gk, gn, vn].join(' '));
    return `<li class="rxi" data-cat="${esc(r.cat||'_')}" data-hay="${esc(hay)}">`
      +`<p class="rxt"><a href="#id=${encodeURIComponent(r.id)}" data-rid="${esc(r.id)}" title="${esc(t('rx.openNotice'))}">${esc(tt)}</a></p>`
      // origine du retrait (règle automatique, décision manuelle motivée, tri de pertinence) : distingue ce qui a été décidé à la main
      +`<p class="rxm">${r.tl?`<span>${esc(r.tl)}</span> · `:''}<span>${esc(r.cl)}</span> · <code>${esc(r.id)}</code>${r.origine?` · <span class="rxo">${esc(r.origine)}</span>`:''}${r.url?` · <a href="${esc(r.url)}" target="_blank" rel="noopener">${esc(t('url.sourceLink'))} ↗</a>`:''}</p>`
      +(r.motif?`<p class="rxmo">${rxMotifHtml(r, vk)}</p>`:'')
      +(gk?`<p class="rxmo">${esc(t('rx.kept'))} <a href="#id=${encodeURIComponent(gk)}" data-rid="${esc(gk)}">${esc(gn)}</a></p>`:'')
      +(vk?`<p class="rxmo">${esc(t('help.inv.see'))} <a href="#id=${encodeURIComponent(vk)}" data-rid="${esc(vk)}">${esc(vn)}</a></p>`:'')
      +`<p class="rxmo rxct"><button type="button" class="linkbtn" data-contest="${esc(r.id)}">${esc(t('rx.contest'))}</button></p>`
      +`</li>`; };
  b.innerHTML=(RX.src==='meta'?`<p class="warnp">${esc(t('rx.metaFallback'))}</p>`:'')
    +`<div class="rxtools"><label class="sr" for="rxQ">${esc(t('rx.searchLabel'))}</label>`
    +`<input type="search" id="rxQ" placeholder="${esc(t('rx.searchPlaceholder'))}" autocomplete="off">`
    +`<label class="sr" for="rxCat">${esc(t('rx.catLabel'))}</label><select id="rxCat"><option value="">${esc(t('rx.allCats',{n:rows.length}))}</option>`
    +cl.map(c=>`<option value="${esc(c.k)}">${esc(c.l)} (${c.n})</option>`).join('')+`</select></div>`
    +`<p class="rxcount" id="rxCount" role="status" aria-live="polite"></p>`
    +`<ul class="rxl" id="rxList">${rows.map(item).join('')}</ul>`
    +(RX.src==='fichier'?`<p class="helprefs"><a href="data/exclusions.json" download="exclusions.json">${esc(t('rx.download'))}</a></p>`:'');
  if(RX_Q0){ const r=$('#rxQ'); if(r) r.value=RX_Q0; RX_Q0=''; }   // V10i : recherche reprise depuis « Aucune ressource ne correspond… »
  filterRetraits();
}
function filterRetraits(){
  const q=normS(($('#rxQ')||{}).value||''), c=($('#rxCat')||{}).value||'';
  let n=0; $$('#rxList .rxi').forEach(li=>{ const ok=(!c || li.dataset.cat===c) && (!q || li.dataset.hay.includes(q)); li.hidden=!ok; if(ok) n++; });
  const cnt=$('#rxCount'); if(cnt) cnt.textContent=t('rx.count',{shown:n, n:RX.rows.length})+(n?'':t('rx.countNone'));
}

/* ---- « Proposer une correction » : encart de la fiche à citer (#aide=correction&ref=<id>) ---- */
/* Identifiant citable : fiche publiée, fiche gardée d'un doublon, ou (V5 §F5.3) fiche RETIRÉE (meta.retraits) —
   pour contester son retrait ; sinon aucun. */
const refId=id=>{ id=String(id||'').trim(); if(!id) return ''; if(byId.has(id)) return id;
  const r=redirectOf(id); if(r) return r; return retraitOf(id)!==null ? id : ''; };
/* « Contester ce retrait » : la fiche RETIRÉE elle-même, y compris un doublon regroupé (on conteste le regroupement). */
const isMerged=id=>Object.prototype.hasOwnProperty.call(objOf(objOf(DATA&&DATA.meta).redirections), id) && !byId.has(id);
const contestId=id=>{ id=String(id||'').trim(); return (id && !byId.has(id) && (retraitOf(id)!==null || isMerged(id))) ? id : refId(id); };
function renderCorrRef(){
  const box=$('#corrRef'); if(!box) return;
  const ml=$('#corrMail'); if(ml) ml.href=corrMailto(aideRef);      // message prérempli avec l'identifiant (ou sans)
  const e=aideRef ? byId.get(aideRef) : null, kept=(aideRef && !e && isMerged(aideRef)) ? redirectOf(aideRef) : '';
  const ke=kept?byId.get(kept):null;
  let m=(aideRef && !e) ? retraitOf(aideRef) : null;
  if(m!==null) m=retraitText(aideRef, m);
  if(m===null && ke) m=t('corr.mergedWith',{name:ke.name||kept, id:kept});
  if(!e && m===null){ box.hidden=true; box.innerHTML=''; return; }
  const id=e?e.id:aideRef, url=location.href.split('#')[0]+'#id='+encodeURIComponent(id);
  const txt=e ? `${e.id} — ${e.name||''} — ${url}` : `${id} ${t('corr.removedTag')} — ${url}`;
  box.innerHTML=(e ? `<p class="crt">${esc(t('corr.cite'))}</p><p class="crn"><code>${esc(e.id)}</code> — ${esc(e.name||'')}</p>`
      : `<p class="crt">${esc(t('corr.citeRemoved'))}</p><p class="crn"><code>${esc(id)}</code>${m.trim()?` — <span class="crm">${esc(t('corr.mail.reason'))} ${richText(endDot(m))}</span>`:''}</p>`)
    +`<div class="crrow"><label class="sr" for="corrTxt">${esc(t('corr.refLabel'))}</label><input id="corrTxt" class="corrtxt" type="text" readonly value="${esc(txt)}">`
    +`<button type="button" class="corrbtn" data-corr="copy">${esc(t('corr.copy'))}</button></div>`
    +`<p class="crmail"><a class="corrbtn corrbtn-mail" href="${esc(corrMailto(id))}">${esc(t('corr.write'))}</a> <span class="crmh">${esc(t('corr.prefilled',{mail:corrMail(), subject:t('corr.mail.subject')+' '+id}))}</span></p>`
    +`<p class="crfoot"><button type="button" class="linkbtn" data-corr="back">${esc(t(e?'corr.backCard':ke?'corr.backKept':'corr.backNotice'))}</button> <span class="corrok" role="status" aria-live="polite"></span></p>`;
  box.hidden=false;
}
function copyRef(){
  const i=$('#corrTxt'), ok=$('#corrRef .corrok'); if(!i) return;
  const say=s=>{ if(ok) ok.textContent=s; };
  const manual=()=>{ try{ i.focus(); i.select(); }catch{} say(t('corr.selected')); };
  try{
    if(navigator.clipboard && window.isSecureContext) navigator.clipboard.writeText(i.value).then(()=>say(t('corr.copied')), manual);
    else manual();
  }catch{ manual(); }
}
function aideClick(ev){
  const g=ev.target.closest('[data-goto]'); if(g){ scrollHelp(g.dataset.goto,true); return; }
  const rl=ev.target.closest('[data-rx="load"]'); if(rl){ loadRetraits(); return; }
  const r=ev.target.closest('a[data-rid]');
  if(r){ ev.preventDefault(); const id=r.dataset.rid; closeHelp(); openDrawer(id);
    if(!$('#drawer').classList.contains('on')){ const n=$('#notice'); if(n && n.scrollIntoView) n.scrollIntoView({block:'nearest'}); }
    return; }
  const c=ev.target.closest('[data-corr]');
  if(c){ if(c.dataset.corr==='copy') copyRef();
    else if(c.dataset.corr==='back'){ const id=aideRef; closeHelp(); if(id) openDrawer(id); }
    return; }
  // V5 : « Contester ce retrait » (liste des retraits) → encart de la fiche retirée dans « Proposer une correction »
  const ct=ev.target.closest('[data-contest]');
  if(ct){ aideRef=contestId(ct.dataset.contest); renderCorrRef(); scrollHelp('correction', true); return; }
  // V5 : « Afficher ces ressources » (Médiation) → cartes filtrées sur le pôle
  const sp=ev.target.closest('[data-seepole]');
  if(sp){ const pole=sp.dataset.seepole; closeHelp(); Object.assign(state,{pole, type:'', portee:''}); setView('cartes'); render(); focusResults(); return; }
  // V5 : identifiant de fiche cité dans un texte de l'aide (règle faculté de médecine, motifs)
  const op=ev.target.closest('a[data-open]');
  if(op){ ev.preventDefault(); const id=op.dataset.open; closeHelp(); openDrawer(id); return; }
}
let _aideBound=false;
function openHelp(secKey, fromHash, ref, contest){
  const a=$('#aide');
  const from=document.activeElement, fromPop=!!(from && from.closest && from.closest('#fiabPop'));
  hideFiabPop();
  if(fromPop) $('#fiabInfo').focus({preventScroll:true});   // le bouton « En savoir plus » disparaît avec la bulle
  if($('#drawer').classList.contains('on')) closeDrawer();   // la fiche rend le focus à sa carte, qui devient le retour de l'aide
  if(!a.dataset.built){
    a.innerHTML=helpHtml(); a.dataset.built='1';
    a.querySelector('.close').onclick=()=>closeHelp();
    if(!_aideBound){                                          // une seule fois : l'aide est reconstruite au changement de langue
      _aideBound=true;
      a.addEventListener('click',aideClick);
      a.addEventListener('input',ev=>{ if(ev.target && (ev.target.id==='rxQ' || ev.target.id==='rxCat')) filterRetraits(); });
      a.addEventListener('change',ev=>{ if(ev.target && ev.target.id==='rxCat') filterRetraits(); });
    }
  }
  if(!fromHash && !a.classList.contains('on')) lastFocus=document.activeElement;
  aideOpen=true; aideSec=AIDE_SECS.includes(secKey)?secKey:'';
  aideRef=contest ? contestId(ref) : refId(ref); renderCorrRef();   // contestation : la fiche retirée ou regroupée elle-même
  showPanel(a); writeHash();
  a.querySelector('.close').focus({preventScroll:true});
  scrollHelp(aideSec,false);
}
function scrollHelp(k, focus){
  const a=$('#aide'), x=k&&a.querySelector('#aide-'+k);
  if(!x){ a.scrollTop=0; return; }
  if(k==='retraits') loadRetraits();                         // liste détaillée chargée à la demande
  a.scrollTop=Math.max(0, x.offsetTop-a.querySelector('.dh').offsetHeight-8);
  if(focus){ const hd=x.querySelector('h3'); if(hd){ hd.tabIndex=-1; hd.focus({preventScroll:true}); } }
  aideSec=k; writeHash();
}
function closeHelp(){
  const a=$('#aide'); if(!a || !a.classList.contains('on')) return;
  hidePanel(a); aideOpen=false; aideSec=''; aideRef='';
  restoreFocus();
  writeHash();
}
