// Shared rendering for the DoubleRead showcase. Pages set <body data-page="..." data-root="../../">.
(() => {
const T=['#1c1b1a','#8c8a86','#f1efe9'];
const esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const $=id=>document.getElementById(id);
const ROOT=document.body.dataset.root||'./';
function svg(sc,drop){
  if(!sc)return '';const {w,h}=sc.canvas,d=new Set(drop||[]);
  return `<svg viewBox="0 0 ${w} ${h}" width="${w}" height="${h}" role="img" aria-label="canvas ${esc(sc.id)}"><rect width="${w}" height="${h}" fill="${T[sc.background??2]}"/>${sc.layers.filter(L=>!d.has(L.id)).map(L=>`<path d="${esc(L.d)}" fill="${T[L.v]??T[0]}" fill-rule="${L.rule==='evenodd'?'evenodd':'nonzero'}"/>`).join('')}</svg>`;
}
function nav(){
  const p=document.body.dataset.page;
  const L=[['home','index.html','Home'],['task','example/task/index.html','See one task'],['benchmark','benchmark/index.html','Model benchmark']];
  const cur=p==='evaluated'?'task':p;
  document.body.insertAdjacentHTML('afterbegin',`<nav class="top" aria-label="Site"><a class="logo" href="${ROOT}index.html">DoubleRead</a>${L.slice(1).map(([k,h,t])=>`<a class="l" href="${ROOT}${h}" ${k===cur?'aria-current="page"':''}>${t}</a>`).join('')}<a class="l" href="https://github.com/Leahie/eval-notebook">GitHub</a></nav>`);
}
function tabs(){
  const p=document.body.dataset.page;
  return `<div class="tabs" role="navigation" aria-label="Example"><a href="${ROOT}example/task/index.html" ${p==='task'?'aria-current="page"':''}>The task</a><a href="${ROOT}example/evaluated/index.html" ${p==='evaluated'?'aria-current="page"':''}>The eval and benchmark</a></div>`;
}
const STAGES=[['plan','Plan the idea','Reads the brief and brainstorms object pairs before touching a tool.'],['thumbnails','Thumbnails','4 to 6 tiny two-value sketches, each a different A/B pair or camera.'],['masses','Masses','Picks one thumbnail and blocks it in with three values.'],['develop','Develop','Builds the final poster, checks it with look, contrast and a pivot test.'],['submit','Submit','Declares A, B, the slot and which pieces are A.']];
function stepHTML(s){
  if(s.kind==='message'){
    const r=s.role==='reasoning',long=s.text.length>420;
    return `<div class="step ${r?'r':''}"><div class="who">${r?'Model thinking':s.role==='user'?'Task prompt':'Harness'} · step ${esc(s.i)}</div><div class="txt ${long?'clip':''}">${esc(s.text)}</div>${long?'<button class="more">Show all</button>':''}</div>`;
  }
  let piv=[];try{piv=JSON.parse(s.args).pivot||[]}catch{}
  const sc=s.scenes&&s.scenes.length?s.scenes.map(x=>svg(x)).join(''):s.tool==='pivot_test'&&s.scene?svg(s.scene)+svg(s.scene,piv):s.scene&&['look','contact_sheet','composition','submit'].includes(s.tool)?svg(s.scene):'';
  return `<div class="step t ${s.ok?'':'bad'}"><div class="who"><span class="tool ${s.class==='evaluate'?'e':''}">${esc(s.tool)}</span>${s.class==='evaluate'?'read-only check':'build'} · step ${esc(s.i)}${s.ok?'':' · <b style="color:var(--red)">rejected</b>'}</div><div class="mono">${esc(s.args)}</div>${s.result?`<div class="small" style="margin-top:4px">${esc(s.result.length>500?s.result.slice(0,500)+'…':s.result)}</div>`:''}${s.failed.length?`<div class="small" style="color:var(--red)">${esc(s.failed.join('; '))}</div>`:''}${sc?`<div class="render">${sc}</div>`:''}</div>`;
}
function pipeline(D){
  const by={};let cur='plan';
  for(const s of D.steps){ if(s.kind==='eval')continue; if(s.kind==='tool'){ if(s.tool==='submit')cur='submit'; else if(s.stage&&s.stage!=='start')cur=s.stage; } (by[cur]=by[cur]||[]).push(s); }
  const cv=Object.values(D.canvases);let h='';
  STAGES.forEach(([k,title,desc],n)=>{
    const ss=by[k]||[];if(!ss.length)return;
    const strip=cv.filter(c=>c.stage===k).map(c=>`<figure title="${esc(c.idea)}">${svg(c.scene)}</figure>`).join('')||(k==='submit'&&D.final?`<figure>${svg(D.final)}</figure>`:'');
    const nt=ss.filter(s=>s.kind==='tool').length,nr=ss.filter(s=>s.kind==='message').length;
    let body='',buf=[];const flush=()=>{if(!buf.length)return;if(buf.length<=3)body+=buf.map(stepHTML).join('');else body+=`<details class="group"><summary>${buf.length} build calls (${[...new Set(buf.map(b=>b.tool))].join(', ')})</summary>${buf.map(stepHTML).join('')}</details>`;buf=[];};
    ss.forEach(s=>{if(s.kind==='tool'&&s.class!=='evaluate'&&!s.scene&&!s.scenes&&s.ok)buf.push(s);else{flush();body+=stepHTML(s);}});flush();
    h+=`<details class="stage"><summary><span class="num">${n+1}</span><div><h2>${title}</h2><div class="small">${desc} ${nr} thoughts, ${nt} tool calls.</div></div><div class="strip">${strip}</div><span class="chev" aria-hidden="true">▸</span></summary><div class="body">${body}</div></details>`;
  });
  return h;
}
function briefBox(D){
  return `<div class="brief"><div class="small" style="color:#E8EDE6">Brief ${esc(D.brief_id)} · from the Pitt Image Ads dataset · ${esc(D.meta.difficulty)} · ${esc(D.meta.domain)}</div><q>“${esc(D.brief)}”</q><div class="small" style="color:#E8EDE6">Model: ${esc(D.model)} · ${D.meta.n_tool_calls} tool calls (${D.meta.build_calls} build, ${D.meta.evaluate_calls} checks) · ${D.meta.usage.in.toLocaleString()} input and ${D.meta.usage.out.toLocaleString()} output tokens</div></div>`;
}
function posterBlock(D,id){
  let abl=false;const o=D.output;
  const draw=()=>{const el=$(id);el.querySelector('.poster').innerHTML=svg(D.final,abl?o.pivot:[]);const b=el.querySelector('button');b.setAttribute('aria-pressed',abl);b.textContent=abl?'Put A back':'Remove A';el.querySelector('.cap').textContent=abl?'A removed. What does the empty slot say?':'Submitted poster';};
  setTimeout(()=>{$(id).querySelector('button').addEventListener('click',()=>{abl=!abl;draw();});draw();});
  return `<div id="${id}"><div class="poster"></div><div style="display:flex;justify-content:space-between;align-items:center;gap:10px;margin:8px 0"><span class="small cap"></span><button class="tg" aria-pressed="false">Remove A</button></div></div>`;
}
function evalPanel(D){
  const o=D.output,run=(D.score||{}).run||{},dec=o.decode||{},ab=o.ablate_decode||{},hm=D.human||{};
  const g=ok=>ok===true?`<span class="mark p" aria-label="pass">✓</span>`:ok===false?`<span class="mark f" aria-label="fail">✕</span>`:`<span class="mark w" aria-label="pending">…</span>`;
  const pill=ok=>ok===true?'<span class="pill p">Pass</span>':ok===false?'<span class="pill f">Fail</span>':'<span class="pill w">Pending</span>';
  const opts=[o.shown,o.absent,...(D.distractors||[]),'none of these'].filter(Boolean);
  const cls=x=>x===o.shown?'A':x===o.absent?'B':'';
  const Q={shown_read:'Sees A drawn',absent_not_drawn:'Does not see B drawn',absent_inferred:'Infers B from the slot',shown_gone:'A gone once removed',slot_kept:'Empty slot still says B'};
  const qa=ans=>Object.entries(ans||{}).map(([k,v])=>`<li><b style="color:${v?'var(--ok)':'var(--red)'}">${v?'✓':'✕'}</b>${esc(Q[k]||k)}</li>`).join('');
  const pass12=run.pass??run.pass_12??D.grader.pass,votes=(hm.consensus||{}).votes||{};
  return `
  <div style="display:flex;justify-content:space-between;align-items:baseline;gap:10px"><h2>DoubleRead score for this run</h2>${pass12?`<span class="pill p">${run.pass!=null?'Passes all 3 gates':'Passes gates 1 and 2'}</span>`:'<span class="pill f">Fails</span>'}</div>
  <p class="small">${esc((D.score||{}).metric||'')}</p>
  <div class="gate">${g(run.produced??true)}<div><h3>Gate 1 · Produced</h3><div class="small">${esc(run.produced_detail||'poster submitted with a declared replacement')}</div></div>${pill(run.produced??true)}</div>
  <div class="gate">${g(run.decode??pass12)}<div><h3>Gate 2 · Blind decode</h3><div class="small">${esc(dec.decoder||'')} sees only the image, never the brief. It picks from A, B, ${(D.distractors||[]).length} distractors and “none of these”:</div>
    <div class="opts">${opts.map(x=>`<span class="${cls(x)}">${esc(x)}</span>`).join('')}</div>
    <div class="small"><b>Full poster.</b> First look: “${esc(dec.first_look)}”</div><ul class="qa">${qa(dec.answers)}</ul>
    <div class="small" style="margin-top:8px"><b>A removed.</b> First look: “${esc(ab.first_look)}”</div><ul class="qa">${qa(ab.answers)}</ul></div>${pill(run.decode??pass12)}</div>
  <div class="gate">${g(run.judge)}<div><h3>Gate 3 · Judge</h3><div class="small">${run.judge==null?'An LLM judge checks that A is legible and the poster is on brief. Not run for this poster.':'Claude Sonnet 5.5 judges, from the image alone, whether A is legible and whether the poster is on brief:'}</div>${run.judge_detail&&typeof run.judge_detail==='object'?`<ul class="qa">${Object.entries(run.judge_detail).map(([k,v])=>`<li style="display:block"><b>${esc(k.replace(/_/g,' '))}:</b> ${esc(v)}</li>`).join('')}</ul>`:''}</div>${pill(run.judge??null)}</div>
  ${run.diagnostics?`<div class="gate"><span class="mark w" style="background:transparent;color:var(--ink);border:1.5px solid var(--line)">i</span><div><h3>Code diagnostics</h3><div class="small">Measured on the rendered pixels, not gating:</div><ul class="qa">${Object.entries(run.diagnostics).map(([k,v])=>`<li><b style="color:${v?'var(--ok)':'var(--red)'}">${v?'✓':'✕'}</b>${esc(k.replace(/_/g,' '))}</li>`).join('')}</ul></div><span></span></div>`:''}
  <div class="gate"><span class="mark ${hm.consensus&&hm.consensus.label==='pass'?'p':'f'}">${Object.keys(votes).length}</span><div><h3>Human labels</h3><div class="small">${Object.keys(votes).length} annotators, blind to the grader${hm.consensus&&hm.consensus.unanimous?', unanimous':''}:</div><ul class="qa">${Object.entries(votes).map(([a,v])=>`<li><b style="color:${v==='pass'?'var(--ok)':'var(--red)'}">${v==='pass'?'✓':'✕'}</b>${esc(a)}: ${esc(v)}</li>`).join('')}</ul>${hm.per_mode?`<div class="small" style="margin-top:4px">Per failure mode: ${Object.entries(hm.per_mode).map(([k,v])=>esc(k.replace(/_/g,' '))+' '+esc(v.label)).join(' · ')}</div>`:''}</div>${hm.consensus?pill(hm.consensus.label==='pass'):''}</div>
  ${D.reference?`<details class="gate" style="display:block"><summary style="cursor:pointer;min-height:32px"><h3 style="display:inline">The original ad (hidden from the agent)</h3></summary><p class="small" style="margin-top:6px">Shown: ${esc(D.reference.shown)} · absent: ${esc(D.reference.absent)}<br>Message: ${esc(D.reference.message)}</p><p class="small">The agent found its own pair instead, a different and valid replacement.</p></details>`:''}`;
}
function batchBox(D){
  const b=(D.score||{}).batch;if(!b)return '';
  return `<div class="gate" style="grid-template-columns:minmax(0,1fr)"><div><h3>This model on the 10-brief batch</h3><div style="display:flex;gap:18px;align-items:baseline;flex-wrap:wrap"><span class="big">${b.score.toFixed(2)}</span><span class="small">DoubleRead score, 95% CI ${b.ci95.join(' to ')}<br>failed gate 1: ${b.first_failed_gate.produced}, gate 2: ${b.first_failed_gate.decode}, gate 3: ${b.first_failed_gate.judge} · matches humans ${Math.round(b.vs_human.agree*b.vs_human.n)}/${b.vs_human.n}</span></div><p class="small" style="margin-top:8px"><a href="${ROOT}benchmark/index.html">See the full model benchmark →</a></p></div></div>`;
}
const load=f=>fetch(ROOT+'data/'+f).then(r=>{if(!r.ok)throw new Error(r.status);return r.json();});
document.addEventListener('click',e=>{const b=e.target.closest('.more');if(!b)return;const t=b.previousElementSibling;const c=t.classList.toggle('clip');b.textContent=c?'Show all':'Show less';});
window.DR={T,esc,$,svg,nav,tabs,pipeline,briefBox,posterBlock,evalPanel,batchBox,load,ROOT};
nav();
})();
