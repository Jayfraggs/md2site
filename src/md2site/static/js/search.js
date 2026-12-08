(function(){
"use strict";
const C=(typeof window!=="undefined"&&window.__MD2SITE_SEARCH_CORE__)||(typeof globalThis!=="undefined"&&globalThis.__MD2SITE_SEARCH_CORE__)||(typeof require==="function"?require("./search-core.js"):null);
const searchEntries=(e,q,o)=>C.searchEntries(e,q,o);
if(typeof module!=="undefined"&&module.exports)module.exports={tokenize:C.tokenize,parseQuery:C.parseQuery,searchEntries,searchWithMeta:C.searchWithMeta};
if(typeof document==="undefined")return;
const d=document,sa=(n,k,v)=>n.setAttribute(k,v),tn=t=>d.createTextNode(t);
const el=(t,c,a,x)=>{const n=d.createElement(t);if(c)n.className=c;if(a)for(const k in a)sa(n,k,a[k]);if(x!==undefined)n.textContent=x;return n;};
const rootPfx=()=>{const m=d.querySelector('meta[name="md2site-root"]');return(m&&m.getAttribute("content"))||"./";};
function hlFrag(txt,toks){
  const f=d.createDocumentFragment();if(!txt)return f;
  const s=String(txt),re=/[\p{L}\p{N}\p{M}]+/gu;let last=0,m;
  while((m=re.exec(s))!==null){
    if(m.index>last)f.appendChild(tn(s.slice(last,m.index)));
    const rw=m[0],nw=C.normalizeText(rw);let hit=0;
    for(const t of toks)if(t&&nw.startsWith(t)&&t.length>hit)hit=t.length;
    if(hit>0){f.appendChild(el("mark",0,0,rw.slice(0,Math.min(rw.length,hit))));if(hit<rw.length)f.appendChild(tn(rw.slice(hit)));}
    else f.appendChild(tn(rw));
    last=re.lastIndex;
  }
  if(last<s.length)f.appendChild(tn(s.slice(last)));
  return f;
}
function snippet(body,off){
  if(!body)return "";
  let st=off>40?off-40:0;
  if(st>0){const sp=body.indexOf(" ",st);if(sp!==-1&&sp-st<15)st=sp+1;}
  const end=st+120;return(st>0?"\u2026":"")+body.slice(st,end)+(end<body.length?"\u2026":"");
}
function initSearch(){
  const btn=d.getElementById("search-open");
  if(!btn||btn.getAttribute("data-search-enabled")!=="true")return;
  btn.disabled=false;btn.hidden=false;
  const rp=rootPfx(),sh=btn.getAttribute("data-search-sharded")==="true",oF=btn.getAttribute("data-search-fuzzy")!=="false",oS=btn.getAttribute("data-search-stemming")!=="false";
  let bd=null,dlg=null,inp=null,cls=null,stEl=null,ul=null,act=-1,resList=[],st="idle",lastFoc=null,shStarted=false,shErr=0,prep=false;
  const sched=idx=>{
    if(prep||!idx||typeof setTimeout!=="function")return;
    prep=true;
    const tick=()=>{const done=C.stepPrepare(idx,12);if(bd&&!bd.hidden&&inp&&inp.value.trim())render();if(!done)setTimeout(tick,0);else prep=false;};
    setTimeout(tick,0);
  };
  function modal(){
    if(bd)return;
    bd=el("div","search-backdrop");bd.hidden=true;
    dlg=el("div","search-modal",{role:"dialog","aria-modal":"true","aria-labelledby":"search-modal-title"});
    dlg.appendChild(el("h2","sr-only",{id:"search-modal-title"},"Search documentation"));
    const bar=el("div","search-input-row");
    bar.appendChild(el("label","sr-only",{for:"search-input"},"Search documentation"));
    inp=el("input","search-input",{id:"search-input",type:"search",placeholder:"Search documentation\u2026",role:"combobox","aria-expanded":"false","aria-controls":"search-results","aria-autocomplete":"list"});
    cls=el("button","search-close",{type:"button","aria-label":"Esc \u2014 close search"},"Esc");
    bar.appendChild(inp);bar.appendChild(cls);dlg.appendChild(bar);
    stEl=el("div","search-status",{id:"search-status","aria-live":"polite"});
    ul=el("ul","search-results",{id:"search-results",role:"listbox"});
    dlg.appendChild(stEl);dlg.appendChild(ul);bd.appendChild(dlg);d.body.appendChild(bd);
    bd.addEventListener("click",ev=>{if(ev.target===bd)close();});
    cls.addEventListener("click",close);
    inp.addEventListener("input",render);
    dlg.addEventListener("keydown",ev=>{
      if(ev.key==="Escape"){ev.preventDefault();close();}
      else if(ev.key==="ArrowDown"&&resList.length){ev.preventDefault();setAct((act+1)%resList.length);}
      else if(ev.key==="ArrowUp"&&resList.length){ev.preventDefault();setAct(act<=0?resList.length-1:act-1);}
      else if(ev.key==="Enter"&&act>=0&&resList[act]){ev.preventDefault();window.location.href=rp+resList[act].url;}
      else if(ev.key==="Tab"){
        const v=Array.from(dlg.querySelectorAll('input,button,a[href],[tabindex]:not([tabindex="-1"])')).filter(x=>!x.disabled&&x.offsetParent!==null);
        if(!v.length)return;
        if(ev.shiftKey&&d.activeElement===v[0]){ev.preventDefault();v[v.length-1].focus();}
        else if(!ev.shiftKey&&d.activeElement===v[v.length-1]){ev.preventDefault();v[0].focus();}
      }
    });
  }
  function setAct(n){
    act=n;const items=ul.querySelectorAll('[role="option"]');
    for(let i=0;i<items.length;i++){
      const s=i===act;items[i].classList.toggle("is-selected",s);sa(items[i],"aria-selected",s?"true":"false");
      if(s){sa(inp,"aria-activedescendant",items[i].id);if(typeof items[i].scrollIntoView==="function")items[i].scrollIntoView({block:"nearest"});}
    }
    if(act<0)inp.removeAttribute("aria-activedescendant");
  }
  function applyShard(idx,si){
    const p=window.__MD2SITE_SHARDS__&&window.__MD2SITE_SHARDS__[si];if(!p||!Array.isArray(p.b))return;
    const s0=p.s||0;for(let k=0;k<p.b.length;k++)if(idx[s0+k]){idx[s0+k].b=p.b[k];C.invalidateEntryBody(idx,s0+k);}
    sched(idx);if(bd&&!bd.hidden&&inp&&inp.value.trim())render();
  }
  function loadShards(idx,tot){
    if(shStarted||!tot)return;shStarted=true;
    const next=si=>{
      if(si>=tot)return;
      if(window.__MD2SITE_SHARDS__&&window.__MD2SITE_SHARDS__[si]){applyShard(idx,si);if(typeof setTimeout==="function")setTimeout(()=>next(si+1),0);else next(si+1);return;}
      const s=el("script");s.src=rp+"assets/search-body-"+si+".js";s.async=true;
      s.onload=()=>{applyShard(idx,si);next(si+1);};
      s.onerror=()=>{shErr++;if(s.parentNode)s.parentNode.removeChild(s);if(bd&&!bd.hidden&&stEl)render();next(si+1);};
      d.head.appendChild(s);
    };next(0);
  }
  function initMeta(meta){
    const idx=meta.entries.map(e=>({t:e.t,u:e.u,h:e.h||[],k:e.k||[],a:e.a||[],w:e.w||[],d:e.d||0,b:""}));
    window.__MD2SITE_INDEX__=idx;
    for(let j=0;j<(meta.shards||0);j++)if(window.__MD2SITE_SHARDS__&&window.__MD2SITE_SHARDS__[j])applyShard(idx,j);
    st="ready";sched(idx);render();loadShards(idx,meta.shards||0);
  }
  function loadIdx(){
    if(window.__MD2SITE_INDEX__){st="ready";render();if(sh&&window.__MD2SITE_META__)loadShards(window.__MD2SITE_INDEX__,window.__MD2SITE_META__.shards||0);return;}
    if(sh&&window.__MD2SITE_META__&&Array.isArray(window.__MD2SITE_META__.entries)){initMeta(window.__MD2SITE_META__);return;}
    if(st==="loading"){stEl.textContent="Loading\u2026";return;}
    st="loading";stEl.textContent="Loading\u2026";
    const s=el("script"),err=()=>{st="error";stEl.textContent="Failed to load search index.";};
    s.src=rp+(sh?"assets/search-index-meta.js":"assets/search-index.js");s.async=true;
    s.onload=()=>{if(sh){if(window.__MD2SITE_META__&&Array.isArray(window.__MD2SITE_META__.entries))initMeta(window.__MD2SITE_META__);else err();}else if(Array.isArray(window.__MD2SITE_INDEX__)){st="ready";sched(window.__MD2SITE_INDEX__);render();}else err();};
    s.onerror=()=>{err();if(s.parentNode)s.parentNode.removeChild(s);};
    d.head.appendChild(s);
  }
  function render(){
    while(ul.firstChild)ul.removeChild(ul.firstChild);
    resList=[];act=-1;inp.removeAttribute("aria-activedescendant");
    if(st==="loading"){stEl.textContent="Loading\u2026";sa(inp,"aria-expanded","false");return;}
    if(st==="error"){stEl.textContent="Failed to load search index.";sa(inp,"aria-expanded","false");return;}
    const sn=shErr>0?" (failed to load "+shErr+" body shard"+(shErr===1?"":"s")+")":"";
    sa(stEl,"data-shard-error",shErr>0?"true":"false");
    const q=inp.value.trim();
    if(!q){stEl.textContent=shErr>0?"Failed to load search body shard ("+shErr+"); searching titles and headings.":'Type to search ("phrase", -exclude, tag:, title:, in:).';sa(inp,"aria-expanded","false");return;}
    const out=C.searchWithMeta(window.__MD2SITE_INDEX__||[],q,{fuzzy:oF,stemming:oS});
    resList=out.results;const ht=out.truncated?" (using first 8 terms)":"";
    if(!resList.length){
      stEl.textContent="No matching pages found"+ht+sn+".";
      if(out.suggestion){
        const b=el("button","search-suggest-btn",{type:"button"},out.suggestion),w=el("span","search-suggest");
        b.addEventListener("click",()=>{inp.value=out.suggestion;render();inp.focus();});
        w.appendChild(tn(" Did you mean "));w.appendChild(b);w.appendChild(tn("?"));stEl.appendChild(w);
      }
      sa(inp,"aria-expanded","false");return;
    }
    stEl.textContent=resList.length+(resList.length===1?" result":" results")+ht+sn;
    sa(inp,"aria-expanded","true");
    for(let i=0;i<resList.length;i++){
      const r=resList[i],li=el("li","search-result-item",{role:"none"});
      const lk=el("a","search-result-link",{id:"search-opt-"+i,role:"option","aria-selected":"false",href:rp+r.url});
      const te=el("div","search-result-title");te.appendChild(hlFrag(r.entry.t||r.entry.u,r.tokens));lk.appendChild(te);
      lk.appendChild(el("div","search-result-path",0,r.headingPath?r.entry.u+" \u00b7 "+r.headingPath:r.entry.u));
      if(r.entry.b){const sp=snippet(r.entry.b,r.bodyOffset);if(sp){const se=el("div","search-result-snippet");se.appendChild(hlFrag(sp,r.tokens));lk.appendChild(se);}}
      if(r.entry.k&&r.entry.k.length){const tw=el("div","search-result-tags");for(let j=0;j<Math.min(r.entry.k.length,3);j++)tw.appendChild(el("span","search-result-tag",0,r.entry.k[j]));lk.appendChild(tw);}
      li.appendChild(lk);
      if(r.sectionHits&&r.sectionHits.length>1){const sr=el("div","search-result-sections");for(const sh of r.sectionHits)sr.appendChild(el("a","search-result-sec",{href:rp+sh.url},"\u00a7 "+sh.label));li.appendChild(sr);}
      ul.appendChild(li);
    }
    setAct(0);
  }
  const isEditableTarget=t=>!!t&&(t.isContentEditable||["INPUT","TEXTAREA","SELECT"].includes((t.tagName||"").toUpperCase()));
  const open=()=>{modal();lastFoc=d.activeElement;bd.hidden=false;d.body.classList.add("search-open");if(st==="error")st="idle";loadIdx();inp.focus();inp.select();};
  const close=()=>{if(!bd||bd.hidden)return;bd.hidden=true;d.body.classList.remove("search-open");if(lastFoc&&typeof lastFoc.focus==="function")lastFoc.focus();};
  btn.addEventListener("click",open);
  d.addEventListener("keydown",ev=>{
    if((ev.ctrlKey||ev.metaKey)&&ev.key.toLowerCase()==="k"){ev.preventDefault();if(bd&&!bd.hidden)close();else open();}
    else if(ev.key==="/"&&!ev.ctrlKey&&!ev.metaKey&&!ev.altKey&&(!bd||bd.hidden)&&!isEditableTarget(ev.target||d.activeElement)){ev.preventDefault();open();}
  });
}
if(d.readyState==="loading")d.addEventListener("DOMContentLoaded",initSearch);else initSearch();
})();
