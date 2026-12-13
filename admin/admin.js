/* Admin view: the review in the browser and the runs (backend: scp-harvest/admin_server.py, under /admin/api/).
   Decisions are saved row by row as they are taken; « Apply and publish » starts a job that applies them, builds and
   publishes with the usual checks. Collected content (titles, summaries, reasons) is shown as is, never translated. */
'use strict';
const API='api';
const S={status:null, review:null, draft:{decide:{}, published:{}}, focus:-1, shown:{decide:200, published:200},
         list:{decide:[], published:[]}, tab:'decide', runs:[], logRun:'', poll:null, sites:null};
const WORDS={decide:['publish','borderline','reject'], published:['keep','remove']};
const JOB_ORDER=['daily','crawl','weekly','publish'];
const $=id=>document.getElementById(id);
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g, c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fold=s=>String(s||'').normalize('NFD').replace(/[̀-ͯ]/g,'').toLowerCase();
const when=iso=>{ if(!iso) return ''; try{ return new Intl.DateTimeFormat(I18N.lang,{dateStyle:'medium',timeStyle:'short'}).format(new Date(iso)); }catch{ return iso; } };

async function api(method, path, body, raw){
  const opt={method, headers:{'X-SCP-Admin':'1'}, cache:'no-store'};
  if(raw){ opt.body=raw; opt.headers['Content-Type']='application/octet-stream'; }
  else if(body!==undefined){ opt.body=JSON.stringify(body); opt.headers['Content-Type']='application/json'; }
  const r=await fetch(`${API}/${path}`, opt);
  const ct=r.headers.get('Content-Type')||'';
  const data=ct.includes('json') ? await r.json() : await r.text();
  if(!r.ok) throw new Error((data && data.error) || `${r.status}`);
  return data;
}
function banner(text, info){ const b=$('banner'); b.textContent=text||''; b.hidden=!text; b.classList.toggle('info', !!info); }
function fail(e){ banner(t('admin.error', {msg:e.message||String(e)})); }

/* ---------------------------------------------------------------------------------------------- texts and language */
function applyTexts(){
  document.documentElement.lang=I18N.lang;
  document.querySelectorAll('[data-i18n]').forEach(n=>{ n.textContent=t(n.dataset.i18n); });
  document.querySelectorAll('[data-i18n-placeholder]').forEach(n=>{ n.placeholder=t(n.dataset.i18nPlaceholder); });
  document.querySelectorAll('[data-i18n-aria]').forEach(n=>{ n.setAttribute('aria-label', t(n.dataset.i18nAria)); });
  document.title=`${t('admin.title')} · ${S.status ? S.status.instance.name : ''}`;
}
function langButtons(){
  const box=$('langs'); box.innerHTML='';
  if(I18N.offered.length<2){ box.hidden=true; return; }
  for(const l of I18N.offered){
    const b=document.createElement('button'); b.textContent=l.toUpperCase(); b.setAttribute('aria-pressed', l===I18N.lang);
    b.onclick=async()=>{ await i18nUse(l); i18nRemember(l); langButtons(); applyTexts(); renderAll(); };
    box.appendChild(b);
  }
  box.hidden=false;
}

/* ---------------------------------------------------------------------------------------------- status */
function renderStatus(){
  const s=S.status; if(!s) return;
  $('instName').textContent=s.instance.name;
  $('who').textContent=t('admin.user', {user:s.user});
  $('liveLine').textContent=t('admin.live', {n:s.live.cards, cards:fmtNum(s.live.cards), date:s.live.date||'—',
                                            queue:fmtNum(s.queue)});
  if(s.deploying) banner(t('admin.deploying'));
  $('alerts').textContent=s.alerts || t('admin.noAlerts');
}

/* ---------------------------------------------------------------------------------------------- review */
const rowId=(sheet, r)=>sheet==='decide' ? r.Key : r.Link;
function decisionOf(sheet, r){ return (S.draft[sheet]||{})[rowId(sheet, r)] || null; }

function fillSelect(sel, opts, keep){
  const v=sel.value; sel.innerHTML='';
  for(const [val, label] of opts){ const o=document.createElement('option'); o.value=val; o.textContent=label; sel.appendChild(o); }
  if(keep && [...sel.options].some(o=>o.value===v)) sel.value=v;
}
function filterOptions(){
  const rows=S.review ? S.review.decide : [];
  const uniq=k=>[...new Set(rows.map(r=>r[k]).filter(Boolean))].sort(collator().compare);
  fillSelect($('fType'), [['', t('admin.filter.allTypes')], ...uniq('Type').map(x=>[x, x])], true);
  fillSelect($('fVerdict'), [['', t('admin.filter.allVerdicts')], ...uniq('Verdict').map(x=>[x, x])], true);
  fillSelect($('fSource'), [['', t('admin.filter.allSources')], ...uniq('Source').map(x=>[x, x])], true);
  const states=sheet=>[['', t('admin.filter.allStates')], ['todo', t('admin.filter.undecided')], ['done', t('admin.filter.decided')],
                       ...WORDS[sheet].map(w=>[w, t(`admin.word.${w}`)])];
  fillSelect($('fState'), states('decide'), true);
  fillSelect($('fStateP'), states('published'), true);
  fillSelect($('bulkWord'), [['', t('admin.bulk.choose')], ...WORDS.decide.map(w=>[w, t(`admin.word.${w}`)]), ['clear', t('admin.word.clear')]], true);
}
function filtered(sheet){
  if(!S.review) return [];
  const rows=S.review[sheet];
  const q=fold($(sheet==='decide' ? 'q' : 'qp').value);
  const st=$(sheet==='decide' ? 'fState' : 'fStateP').value;
  return rows.filter(r=>{
    const d=decisionOf(sheet, r), w=d && d.decision;
    if(st==='todo' && w) return false;
    if(st==='done' && !w) return false;
    if(st && st!=='todo' && st!=='done' && w!==st) return false;
    if(sheet==='decide'){
      if($('fType').value && r.Type!==$('fType').value) return false;
      if($('fVerdict').value && r.Verdict!==$('fVerdict').value) return false;
      if($('fSource').value && r.Source!==$('fSource').value) return false;
      if($('fDup').checked && !r['Possible duplicate of']) return false;
    }
    if(q && !fold([r.Title, r.Link, r.Organisation, r.Summary, r.Source, d && d.note].join(' ')).includes(q)) return false;
    return true;
  });
}
function rowHtml(sheet, r, i){
  const d=decisionOf(sheet, r), w=d && d.decision || '';
  const btns=WORDS[sheet].map((x, k)=>`<button type="button" class="${x}" data-w="${x}" aria-pressed="${w===x}" title="${esc(t(`admin.word.${x}.hint`))} (${k+1})">${esc(t(`admin.word.${x}`))}</button>`).join('');
  const facts=sheet==='decide'
    ? [r.Type && `<span class="tag">${esc(r.Type)}</span>`, r.Verdict && esc(r.Verdict), r.Organisation && esc(r.Organisation),
       r.Source && esc(r.Source), r.Date && esc(r.Date), r['Possible duplicate of'] && `<span class="tag dup">${esc(t('admin.dupTag'))}</span>`,
       r['Other versions'] && esc(t('admin.versions', {n:r['Other versions'].split(/\s+/).filter(Boolean).length}))]
    : [r.Type && `<span class="tag">${esc(r.Type)}</span>`, r.Organisation && esc(r.Organisation), r.Published && esc(t('admin.publishedOn', {date:r.Published})),
       r['Possible duplicate of'] && `<span class="tag dup">${esc(t('admin.dupTag'))}</span>`];
  const why=sheet==='decide' ? r.Connection : r.Proof;
  const detail=[
    why && `<b>${esc(t(sheet==='decide' ? 'admin.col.connection' : 'admin.col.proof'))}</b>${esc(why)}`,
    r.Why && `<b>${esc(t('admin.col.why'))}</b>${esc(r.Why)}`,
    r.Summary && `<b>${esc(t('admin.col.summary'))}</b>${esc(r.Summary)}`,
    r['Other versions'] && `<b>${esc(t('admin.col.versions'))}</b>${esc(r['Other versions'])}`,
    r['Possible duplicate of'] && `<b>${esc(t('admin.col.duplicate'))}</b>${esc(r['Possible duplicate of'])}`,
  ].filter(Boolean).join('');
  const link=/^https?:\/\//i.test(r.Link||'') ? `<a href="${esc(r.Link)}" target="_blank" rel="noopener noreferrer">${esc(r.Title||r.Link)}</a>` : esc(r.Title||r.Link);   // scraped links: only http(s) becomes a link
  return `<div class="row${w ? ' d-'+w : ''}" data-i="${i}" data-sheet="${sheet}" tabindex="-1">
    <div class="dec" role="group" aria-label="${esc(t('admin.decision'))}">${btns}</div>
    <div class="main"><div class="title">${link}</div><div class="facts">${facts.filter(Boolean).join('<span aria-hidden="true">·</span>')}</div>
      ${d && d.user ? `<div class="by">${esc(t('admin.decidedBy', {user:d.user, when:when(d.at)}))}</div>` : ''}</div>
    <details><summary>${esc(t('admin.details'))}</summary><div class="detail">${detail}</div>
      <input class="note" type="text" maxlength="1000" value="${esc(d && d.note || '')}" placeholder="${esc(t('admin.note'))}" aria-label="${esc(t('admin.note'))}"></details>
  </div>`;
}
function renderRows(sheet){
  const list=filtered(sheet); S.list[sheet]=list;
  const box=$(sheet==='decide' ? 'rowsDecide' : 'rowsPublished');
  const n=Math.min(list.length, S.shown[sheet]);
  box.innerHTML=list.length ? list.slice(0, n).map((r, i)=>rowHtml(sheet, r, i)).join('')
                            : `<p class="muted">${esc(t(S.review && S.review.id ? 'admin.none' : 'admin.noReview'))}</p>`;
  $(sheet==='decide' ? 'moreDecide' : 'morePublished').hidden=n>=list.length;
  if(sheet==='decide') $('nShown').textContent=t('admin.shown', {n:list.length, count:fmtNum(list.length)});
  if(S.tab===sheet && S.focus>=0) focusRow(Math.min(S.focus, n-1), false);
}
function renderCounts(){
  const r=S.review;
  const nd=r ? r.decide.length : 0, np=r ? r.published.length : 0;
  const dd=Object.values(S.draft.decide||{}).filter(x=>x.decision).length, dp=Object.values(S.draft.published||{}).filter(x=>x.decision).length;
  $('nDecide').textContent=r ? `${fmtNum(dd)}/${fmtNum(nd)}` : '';
  $('nPublished').textContent=r ? `${fmtNum(dp)}/${fmtNum(np)}` : '';
  $('reviewTitle').textContent=r && r.id ? t('admin.review.title', {date:when(r.made)}) : t('admin.noReview');
  const by={}; for(const sh of ['decide','published']) for(const x of Object.values(S.draft[sh]||{})) if(x.decision) by[x.decision]=(by[x.decision]||0)+1;
  $('reviewCounts').textContent=Object.keys(by).length ? Object.entries(by).map(([w, n])=>`${t(`admin.word.${w}`)} ${fmtNum(n)}`).join(' · ') : '';
  const applied=!!(S.draft && S.draft.applied);
  if(applied) banner(t('admin.review.applied', {date:when(S.draft.applied)}), true);
  $('btnPreview').disabled=$('btnApply').disabled=!r || !r.id || applied || !(dd+dp);
  $('btnXlsx').hidden=!r || !r.id;
  if(r && r.id) $('btnXlsx').href=`${API}/review/${encodeURIComponent(r.id)}.xlsx`;
}
function renderAll(){
  renderStatus(); filterOptions(); renderCounts(); renderRows('decide'); renderRows('published'); renderJobs(); renderRuns(); renderSites();
}

let saveChain=Promise.resolve();
function save(sheet, r, patch){
  const id=rowId(sheet, r), cur=decisionOf(sheet, r) || {};
  const next={decision:cur.decision||'', note:cur.note||'', ...patch};
  const local=S.draft[sheet]=S.draft[sheet]||{};
  if(!next.decision && !next.note) delete local[id];
  else local[id]={...next, user:S.status.user, at:new Date().toISOString()};
  $('saved').textContent=t('admin.saving');
  saveChain=saveChain.then(()=>api('PUT', `review/${encodeURIComponent(S.review.id)}/decisions`,
      {changes:[{sheet, id, decision:next.decision, note:next.note}]}))
    .then(res=>{ S.draft=res.draft; $('saved').textContent=t('admin.saved'); })
    .catch(e=>{ $('saved').textContent=''; fail(e); });
  return saveChain;
}
function decide(sheet, i, w){
  const r=S.list[sheet][i]; if(!r || S.draft.applied) return;
  const cur=decisionOf(sheet, r);
  save(sheet, r, {decision: cur && cur.decision===w ? '' : w});
  const el=document.querySelector(`#${sheet==='decide' ? 'rowsDecide' : 'rowsPublished'} .row[data-i="${i}"]`);
  if(el){ el.outerHTML=rowHtml(sheet, r, i); }
  renderCounts();
  focusRow(i, false);
}
function focusRow(i, scroll=true){
  const sheet=S.tab; if(sheet==='runs' || sheet==='sites') return;
  const rows=document.querySelectorAll(`#${sheet==='decide' ? 'rowsDecide' : 'rowsPublished'} .row`);
  rows.forEach(x=>x.classList.remove('focus'));
  if(i<0 || i>=rows.length) return;
  S.focus=i; rows[i].classList.add('focus');
  if(scroll){ rows[i].focus({preventScroll:true}); rows[i].scrollIntoView({block:'nearest'}); }
}

function bindRows(sheet){
  const box=$(sheet==='decide' ? 'rowsDecide' : 'rowsPublished');
  box.addEventListener('click', e=>{
    const b=e.target.closest('.dec button'); if(!b) return;
    const row=b.closest('.row'); decide(sheet, +row.dataset.i, b.dataset.w);
  });
  box.addEventListener('change', e=>{
    if(!e.target.classList.contains('note')) return;
    const row=e.target.closest('.row'); const r=S.list[sheet][+row.dataset.i];
    if(r) save(sheet, r, {note:e.target.value.trim()});
  });
  box.addEventListener('focusin', e=>{ const row=e.target.closest('.row'); if(row){ S.focus=+row.dataset.i; focusRow(S.focus, false); } });
}

/* ---------------------------------------------------------------------------------------------- dialogs */
function ask(title, text, okLabel, pre, fields){
  return new Promise(res=>{
    const d=$('dlg');
    $('dlgFields').innerHTML=(fields||[]).map(f=>`<label>${esc(f.label)} <input id="dlg-${f.id}" maxlength="${f.max||500}" value="${esc(f.value||'')}"></label>`).join('');
    $('dlgTitle').textContent=title; $('dlgText').textContent=text||'';
    $('dlgPre').hidden=!pre; $('dlgPre').textContent=pre||'';
    $('dlgOk').textContent=okLabel||t('admin.ok'); $('dlgOk').hidden=okLabel===null;
    d.onclose=()=>res(d.returnValue==='ok'); d.returnValue=''; d.showModal();
  });
}

async function loadReview(){
  const r=await api('GET', 'review');
  S.review=r.id ? r : null; S.draft=r.draft && r.id ? r.draft : {decide:{}, published:{}};
}
async function newReview(){
  const has=Object.keys(S.draft.decide||{}).length+Object.keys(S.draft.published||{}).length;
  if(!await ask(t('admin.review.new'), t('admin.review.newText', {n:has}), t('admin.review.new'))) return;
  banner(t('admin.working'), true);
  try{
    const r=await api('POST', 'review', {});
    S.review=r; S.draft=r.draft; banner(t('admin.review.made', {n:r.kept}), true); S.focus=-1; renderAll();
  }catch(e){ fail(e); }
}
async function preview(){
  banner(t('admin.working'), true);
  try{
    await saveChain;
    const r=await api('POST', `review/${encodeURIComponent(S.review.id)}/preview`, {});
    banner('');
    await ask(t('admin.review.preview'), r.ok ? previewText(r) : r.message, null, r.output || '');
  }catch(e){ fail(e); }
}
function previewText(r){
  const c=r.counts||{};
  return t('admin.review.previewText', {docs:c.documents||0, projects:c.projets||0, people:c.personnes||0,
                                        published:c.revue_publie||0, undecided:r.undecided||0});
}
async function applyReview(){
  try{
    await saveChain;
    const r=await api('POST', `review/${encodeURIComponent(S.review.id)}/preview`, {});
    if(!r.ok){ await ask(t('admin.review.apply'), r.message, null); return; }
    if(!await ask(t('admin.review.apply'), previewText(r)+' '+t('admin.review.applyText'), t('admin.review.apply'), r.output)) return;
    const run=await api('POST', 'runs', {job:'apply', arg:S.review.id});
    showTab('runs'); await loadRuns(); openLog(run.id);
  }catch(e){ fail(e); }
}
async function uploadBook(file){
  if(!file) return;
  banner(t('admin.working'), true);
  try{
    const r=await api('POST', 'review/upload', undefined, await file.arrayBuffer());
    banner('');
    if(!r.ok){ await ask(t('admin.review.upload'), t('admin.upload.refused'), null, r.output); return; }
    if(!await ask(t('admin.review.upload'), t('admin.upload.checked'), t('admin.upload.apply'), r.output)) return;
    const run=await api('POST', 'runs', {job:'import', arg:r.upload});
    showTab('runs'); await loadRuns(); openLog(run.id);
  }catch(e){ fail(e); }
  finally{ $('upload').value=''; }
}

/* ---------------------------------------------------------------------------------------------- runs */
function renderJobs(){
  const box=$('jobs'); if(!S.status) return;
  const running=S.runs.find(r=>r.state==='running');
  box.innerHTML=JOB_ORDER.filter(j=>S.status.jobs[j]).map(j=>`<div class="job"><strong>${esc(t(`admin.job.${j}`))}</strong>
    <p>${esc(t(`admin.job.${j}.text`))}</p>
    <button type="button" data-job="${j}" ${running || S.status.lock || S.status.deploying ? 'disabled' : ''}>${esc(t('admin.runs.start'))}</button></div>`).join('');
  $('nRunning').textContent=running ? '●' : '';
  const sc=S.status.schedule||{};
  $('schedule').innerHTML=`<strong>${esc(t('admin.schedule.title'))}</strong>
    <p>${esc(sc.on ? t('admin.schedule.on', {since:when(sc.since), by:sc.by}) : t('admin.schedule.off'))}</p>
    <button type="button" data-on="${sc.on ? '' : '1'}">${esc(sc.on ? t('admin.schedule.switchOff') : t('admin.schedule.switchOn'))}</button>`;
}
async function switchSchedule(on){
  if(!await ask(t('admin.schedule.title'), on ? t('admin.schedule.confirmOn') : t('admin.schedule.confirmOff'),
                on ? t('admin.schedule.switchOn') : t('admin.schedule.switchOff'))) return;
  try{ S.status.schedule=await api('PUT', 'schedule', {on}); renderJobs(); }
  catch(e){ fail(e); }
}
const stateText=r=>r.state==='done' ? (r.code===0 ? t('admin.state.ok') : t('admin.state.failed', {code:r.code})) : t(`admin.state.${r.state}`);
const stateClass=r=>r.state==='running' ? 'st-running' : (r.state==='done' && r.code===0 ? 'st-ok' : 'st-fail');
function renderRuns(){
  $('runsBody').innerHTML=S.runs.slice(0, 20).map(r=>`<tr class="${r.id===S.logRun ? 'sel' : ''}">
    <td>${esc(t(`admin.job.${r.job}`))}${r.job==='crawl' && r.arg ? ` · ${esc(r.arg)}` : ''}</td><td>${esc(r.user)}</td><td>${esc(when(r.started))}</td>
    <td class="${stateClass(r)}">${esc(stateText(r))}</td>
    <td><button type="button" data-log="${esc(r.id)}">${esc(t('admin.runs.log'))}</button></td></tr>`).join('')
    || `<tr><td colspan="5" class="muted">${esc(t('admin.runs.none'))}</td></tr>`;
}
async function loadRuns(){ S.runs=(await api('GET', 'runs')).runs; renderJobs(); renderRuns(); }
async function startJob(job){
  if(!await ask(t(`admin.job.${job}`), t(`admin.job.${job}.text`)+' '+t('admin.runs.confirm'), t('admin.runs.start'))) return;
  try{ const run=await api('POST', 'runs', {job}); await loadRuns(); openLog(run.id); }
  catch(e){ fail(e); }
}
async function openLog(id){
  S.logRun=id; renderRuns();
  clearTimeout(S.poll);
  try{
    const r=await api('GET', `runs/${encodeURIComponent(id)}/log`);
    $('logBox').hidden=false;
    $('logTitle').textContent=`${t(`admin.job.${r.run.job}`)} — ${stateText(r.run)}`;
    const pre=$('logText'); const atEnd=pre.scrollTop+pre.clientHeight>=pre.scrollHeight-20;
    pre.textContent=r.log || '…'; if(atEnd) pre.scrollTop=pre.scrollHeight;
    $('ownLogText').hidden=!r.own_log; $('ownLogText').textContent=r.own_log||'';
    $('btnStop').hidden=r.run.state!=='running';
    if(r.run.state==='running') S.poll=setTimeout(()=>openLog(id), 3000);
    else{
      await loadRuns();
      if(r.run.job==='apply' || r.run.job==='import'){ S.status=await api('GET', 'status'); await loadReview(); renderAll(); }
    }
  }catch(e){ fail(e); }
}
async function stopRun(){
  if(!await ask(t('admin.runs.stop'), t('admin.runs.stopText'), t('admin.runs.stop'))) return;
  try{ await api('POST', `runs/${encodeURIComponent(S.logRun)}/stop`, {}); openLog(S.logRun); }catch(e){ fail(e); }
}


/* ---------------------------------------------------------------------------------------------- sites */
function crawlText(s){
  const c=s.last_crawl||{};
  const cands=Object.entries(c).filter(([k])=>/candidates$/.test(k)).reduce((a, [, v])=>a+(+v||0), 0);
  let out=Object.keys(c).length ? t('admin.sites.read', {pages:fmtNum(c.pages||0), n:cands, cands:fmtNum(cands)}) : t('admin.sites.never');
  const pr=Object.entries(s.problems||{});
  if(pr.length) out+=' — '+t('admin.sites.problems', {list:pr.map(([h, w])=>`${h}: ${w}`).join('; ')});
  return out;
}
function renderSites(){
  const d=S.sites; if(!d) return;
  const mine=d.sites.filter(s=>s.origin==='admin').length;
  $('nSites').textContent=fmtNum(d.sites.length);
  $('sitesCrawled').textContent=d.crawled_at ? t('admin.sites.lastCrawl', {when:when(d.crawled_at)}) : t('admin.sites.never');
  $('sitesSkipped').hidden=!d.skipped.length;
  $('sitesSkipped').textContent=d.skipped.length ? t('admin.sites.skipped', {list:d.skipped.join(' · ')}) : '';
  const running=S.runs.find(r=>r.state==='running');
  $('sitesBody').innerHTML=d.sites.map(s=>`<tr class="${s.origin==='admin' ? 'mine' : ''}" data-id="${esc(s.id)}">
    <td><strong>${esc(s.name)}</strong><div class="url"><a href="${esc(s.url)}" target="_blank" rel="noopener noreferrer">${esc(s.url)}</a>
      · ${esc(t(`admin.sites.scope.${s.scope}`))}</div>${s.comment ? `<div class="muted">${esc(s.comment)}</div>` : ''}</td>
    <td>${esc(s.origin==='admin' ? t('admin.sites.byAdmin', {user:s.added_by, when:when(s.added_at)}) : t('admin.sites.fromList', {where:s.where}))}</td>
    <td>${esc(crawlText(s))}</td>
    <td><div class="acts">
      <button type="button" data-act="crawl" ${running || !s.crawled ? 'disabled' : ''}>${esc(t('admin.sites.crawlNow'))}</button>
      ${s.origin==='admin' ? `<button type="button" data-act="edit">${esc(t('admin.sites.edit'))}</button>
      <button type="button" class="danger" data-act="remove">${esc(t('admin.sites.remove'))}</button>` : ''}</div></td></tr>`).join('')
    || `<tr><td colspan="4" class="muted">${esc(t('admin.sites.none'))}</td></tr>`;
  return mine;
}
async function loadSites(){ S.sites=await api('GET', 'sites'); renderSites(); }
async function addSite(e){
  e.preventDefault();
  const body={name:$('siteName').value.trim(), url:$('siteUrl').value.trim(), comment:$('siteComment').value.trim()};
  try{
    const r=await api('POST', 'sites', body);
    $('siteForm').reset();
    banner(t('admin.sites.added', {name:r.name}), true);
    await loadSites();
  }catch(err){ banner(t('admin.sites.refused', {msg:err.message})); }
}
async function siteAction(act, id){
  const s=S.sites.sites.find(x=>x.id===id); if(!s) return;
  try{
    if(act==='crawl'){
      if(!await ask(t('admin.sites.crawlNow'), t('admin.sites.crawlText', {name:s.name}), t('admin.runs.start'))) return;
      const run=await api('POST', 'runs', {job:'crawl', arg:id});
      showTab('runs'); await loadRuns(); openLog(run.id);
    }else if(act==='edit'){
      if(!await ask(t('admin.sites.edit'), s.url, t('admin.sites.save'), null,
                    [{id:'name', label:t('admin.sites.name'), value:s.name, max:120}, {id:'comment', label:t('admin.sites.comment'), value:s.comment}])) return;
      await api('PUT', `sites/${encodeURIComponent(id)}`, {name:$('dlg-name').value.trim(), comment:$('dlg-comment').value.trim()});
      banner(''); await loadSites();
    }else if(act==='remove'){
      if(!await ask(t('admin.sites.remove'), t('admin.sites.removeText', {name:s.name}), t('admin.sites.remove'))) return;
      await api('DELETE', `sites/${encodeURIComponent(id)}`);
      banner(''); await loadSites();
    }
  }catch(err){ fail(err); }
}
/* ---------------------------------------------------------------------------------------------- tabs and keys */
function showTab(tab){
  S.tab=tab; S.focus=-1;
  for(const x of ['decide','published','sites','runs']){
    $(`tab-${x}`).setAttribute('aria-selected', x===tab); $(`pane-${x}`).hidden=x!==tab;
  }
  $('reviewbar').hidden=tab==='runs' || tab==='sites';
  if(tab==='runs') loadRuns().catch(fail);
  if(tab==='sites') loadRuns().then(loadSites).catch(fail);
}
document.addEventListener('keydown', e=>{
  if(e.target.closest('input,select,textarea,dialog') || e.metaKey || e.ctrlKey || e.altKey || S.tab==='runs' || S.tab==='sites') return;
  const sheet=S.tab, n=document.querySelectorAll(`#${sheet==='decide' ? 'rowsDecide' : 'rowsPublished'} .row`).length;
  if(e.key==='j'){ focusRow(Math.min(S.focus+1, n-1)); e.preventDefault(); }
  else if(e.key==='k'){ focusRow(Math.max(S.focus-1, 0)); e.preventDefault(); }
  else if(S.focus>=0 && /^[0-3]$/.test(e.key)){
    const w=e.key==='0' ? null : WORDS[sheet][+e.key-1];
    if(e.key!=='0' && !w) return;
    const r=S.list[sheet][S.focus];
    if(w) decide(sheet, S.focus, w); else if(r){ save(sheet, r, {decision:''}); renderRows(sheet); renderCounts(); }
    e.preventDefault();
  }
  else if(e.key==='Enter' && S.focus>=0){
    const d=document.querySelectorAll(`#${sheet==='decide' ? 'rowsDecide' : 'rowsPublished'} .row`)[S.focus].querySelector('details');
    if(d){ d.open=!d.open; e.preventDefault(); }
  }
});

async function bulk(){
  const w=$('bulkWord').value; if(!w) return;
  const list=S.list.decide; if(!list.length) return;
  const label=w==='clear' ? t('admin.word.clear') : t(`admin.word.${w}`);
  if(!await ask(t('admin.bulk.go'), t('admin.bulk.text', {n:list.length, count:fmtNum(list.length), word:label}), label)) return;
  const decision=w==='clear' ? '' : w;
  try{
    for(let i=0; i<list.length; i+=200){
      const changes=list.slice(i, i+200).map(r=>({sheet:'decide', id:r.Key, decision, note:(decisionOf('decide', r)||{}).note||''}));
      const res=await api('PUT', `review/${encodeURIComponent(S.review.id)}/decisions`, {changes});
      S.draft=res.draft;
    }
    renderCounts(); renderRows('decide');
  }catch(e){ fail(e); }
}

async function start(){
  try{
    S.status=await api('GET', 'status');
  }catch(e){ banner(t('admin.unreachable', {msg:e.message})); }
  const inst=S.status ? S.status.instance : {languages:['fr'], default_language:'fr'};
  I18N.offered=i18nOffered(inst);
  await i18nUse(i18nChoose(I18N.offered, inst.default_language));
  if(S.status) I18N.vars.inst=S.status.instance.name;
  applyTexts(); langButtons();
  if(!S.status) return;
  try{ await loadReview(); await loadRuns(); }catch(e){ fail(e); }
  renderAll();
  document.querySelectorAll('.tabs button').forEach(b=>b.onclick=()=>showTab(b.dataset.tab));
  for(const id of ['q','fType','fVerdict','fSource','fState','fDup']) $(id).addEventListener('input', ()=>{ S.shown.decide=200; S.focus=-1; renderRows('decide'); });
  for(const id of ['qp','fStateP']) $(id).addEventListener('input', ()=>{ S.shown.published=200; S.focus=-1; renderRows('published'); });
  $('moreDecide').onclick=()=>{ S.shown.decide+=200; renderRows('decide'); };
  $('morePublished').onclick=()=>{ S.shown.published+=200; renderRows('published'); };
  bindRows('decide'); bindRows('published');
  $('btnNew').onclick=newReview; $('btnPreview').onclick=preview; $('btnApply').onclick=applyReview;
  $('upload').onchange=e=>uploadBook(e.target.files[0]);
  $('bulkGo').onclick=bulk;
  $('jobs').addEventListener('click', e=>{ const b=e.target.closest('button[data-job]'); if(b) startJob(b.dataset.job); });
  $('schedule').addEventListener('click', e=>{ const b=e.target.closest('button[data-on]'); if(b) switchSchedule(!!b.dataset.on); });
  $('runsBody').addEventListener('click', e=>{ const b=e.target.closest('button[data-log]'); if(b) openLog(b.dataset.log); });
  $('btnStop').onclick=stopRun;
  $('siteForm').addEventListener('submit', addSite);
  $('sitesBody').addEventListener('click', e=>{ const b=e.target.closest('button[data-act]'); if(b) siteAction(b.dataset.act, b.closest('tr').dataset.id); });
  loadSites().catch(()=>{});
  const running=S.runs.find(r=>r.state==='running');
  if(running){ $('nRunning').textContent='●'; }
}
start();
