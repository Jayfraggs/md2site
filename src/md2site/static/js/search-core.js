(function(R){
"use strict";
const KH=/([\u3040-\u30FF\u31F0-\u31FF\uAC00-\uD7AF\u1100-\u11FF\u3130-\u318F]+)/gu;
const SP=/[\p{L}\p{N}\p{M}]+/gu,SPL=/[\p{L}\p{N}]+/gu;
const CJK=/([\u3040-\u30FF\u31F0-\u31FF\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF\uAC00-\uD7AF\u1100-\u11FF\u3130-\u318F\u{20000}-\u{2CEAF}]+)/gu;
const W=typeof WeakMap!="undefined"?new WeakMap():null;
function normalizeText(s){
  if(!s)return "";
  const p=String(s).normalize("NFKC").split(KH);
  for(let i=0;i<p.length;i+=2)p[i]=p[i].normalize("NFKD").replace(/\p{M}+/gu,"");
  return p.join("").toLowerCase();
}
function tokenize(s){
  const n=normalizeText(s),m=n?n.match(SPL):null;
  if(!m)return [];
  const o=[];
  for(const c of m)for(const g of c.split(CJK))if(g)o.push(g);
  return o;
}
function wordsAt(s){
  const o=[];if(!s)return o;const t=String(s);SP.lastIndex=0;let m;
  while((m=SP.exec(t))!==null)for(const w of tokenize(m[0]))o.push({word:w,index:m.index});
  return o;
}
function parseQuery(rq){
  const rs=String(rq||"");let tr=rs.length>200;
  const raw=rs.slice(0,200),pos=[],neg=[],ph=[],nph=[],tags=[],titles=[],ins=[];
  let cnt=0,i=0;
  const add=(ts,d)=>{for(const t of ts){if(cnt>=8){tr=true;return;}d.push(t);cnt++;}};
  while(i<raw.length){
    while(i<raw.length&&/\s/.test(raw[i]))i++;
    if(i>=raw.length)break;
    let isN=false;if(raw[i]==="-"&&i+1<raw.length&&!/\s/.test(raw[i+1])){isN=true;i++;}
    let fld=null;const fm=!isN&&/^(tag|title|in):/i.exec(raw.slice(i));
    if(fm&&i+fm[0].length<raw.length&&!/\s/.test(raw[i+fm[0].length])){fld=fm[1].toLowerCase();i+=fm[0].length;}
    let qd=false,val="";
    if(raw[i]==='"'){const cl=raw.indexOf('"',i+1);if(cl!==-1){val=raw.slice(i+1,cl);qd=true;i=cl+1;}else{i++;continue;}}
    else{const st=i;while(i<raw.length&&!/\s/.test(raw[i]))i++;val=raw.slice(st,i);}
    if(fld==="in"){const p=normalizeText(val).replace(/^\/+|\/+$/g,"").replace(/\/+/g,"/");if(p){if(cnt>=8)tr=true;else{ins.push(p);cnt++;}}continue;}
    const ts=tokenize(val);if(!ts.length)continue;
    if(fld==="tag")add(ts,tags);
    else if(fld==="title")add(ts,titles);
    else if(qd&&ts.length>=2){
      if(cnt+ts.length>8){const f=8-cnt;tr=true;if(f>=2){(isN?nph:ph).push(ts.slice(0,f));cnt=8;}else if(f===1&&!isN){pos.push(ts[0]);cnt=8;}}
      else{(isN?nph:ph).push(ts);cnt+=ts.length;}
    }else add(ts,isN?neg:pos);
  }
  const hl=[...pos,...titles];for(const p of ph)hl.push(...p);
  return {posTerms:pos,negTerms:neg,phrases:ph,negPhrases:nph,tagFilters:tags,titleFilters:titles,inFilters:ins,highlightTokens:hl,truncated:tr};
}
function buildH(e){
  const st=[],out=[],t=e.t||"";
  for(const h of e.h||[]){
    const tx=h[0]||"",id=h[1]||"",lv=h[2]!==undefined?h[2]:2;
    while(st.length&&st[st.length-1].lv>=lv)st.pop();
    st.push({lv,tx});
    const cr=t&&st[0].tx!==t?[t]:[];
    for(const x of st)cr.push(x.tx);
    out.push({text:tx,id,pathLabel:cr.join(" \u203a "),words:wordsAt(tx)});
  }
  return out;
}
function pHit(ws,tok){
  let b=null;
  for(let i=0;i<ws.length;i++){
    const w=ws[i].word;
    if(w.startsWith(tok)){const ex=w===tok;if(!b||(ex&&!b.ex)||(ex===b.ex&&i===0&&b.wi>0))b={ex,wi:i,ci:ws[i].index};}
  }
  return b;
}
function phOff(ws,ph){
  const pl=ph.length;if(!pl||ws.length<pl)return -1;
  for(let i=0;i<=ws.length-pl;i++){
    let ok=true;for(let j=0;j<pl;j++)if(ws[i+j].word!==ph[j]){ok=false;break;}
    if(ok)return ws[i].index;
  }
  return -1;
}
const addP=(pm,ws,i)=>{for(const x of ws){const a=pm.get(x.word);if(!a)pm.set(x.word,[i]);else if(a[a.length-1]!==i)a.push(i);}};
function prepM(st,i){
  if(st.m[i])return st.m[i];
  const e=st.e[i],m={tw:wordsAt(e.t||""),hs:buildH(e),kw:(e.k||[]).map(wordsAt),aw:(e.a||[]).map(wordsAt),ww:(e.w||[]).map(wordsAt),u:String(e.u||"").toLowerCase()};
  addP(st.p,m.tw,i);for(const h of m.hs)addP(st.p,h.words,i);
  for(const g of [m.kw,m.aw,m.ww])for(const ws of g)addP(st.p,ws,i);
  st.m[i]=m;st.kd=true;return m;
}
function prepB(st,i){
  const b=st.e[i].b||"";if(st.b[i]&&st.bl[i]===b.length)return st.b[i];
  const bw=b?wordsAt(b):[];st.b[i]=bw;st.bl[i]=b.length;
  if(bw.length){addP(st.p,bw,i);st.kd=true;}
  return bw;
}
function getSt(es,sync){
  let st=W?W.get(es):null;
  if(!st||st.n!==es.length){st={e:es,n:es.length,m:new Array(es.length),b:new Array(es.length),bl:new Array(es.length),md:0,bd:0,dq:[],p:new Map(),sk:null,kd:true};if(W)W.set(es,st);}
  if(sync){while(st.md<es.length)prepM(st,st.md++);while(st.bd<es.length)prepB(st,st.bd++);while(st.dq.length)prepB(st,st.dq.pop());}
  return st;
}
function stepPrepare(es,ms){
  const st=getSt(es,false),t0=Date.now(),n=es.length;
  while(st.md<n){prepM(st,st.md++);if((st.md&31)===0&&Date.now()-t0>=ms)return false;}
  while(st.bd<n){prepB(st,st.bd++);if((st.bd&15)===0&&Date.now()-t0>=ms)return false;}
  while(st.dq.length){prepB(st,st.dq.pop());if((st.dq.length&15)===0&&Date.now()-t0>=ms)return false;}
  return true;
}
function invalidateEntryBody(es,i){const st=W?W.get(es):null;if(!st||i>=st.n)return;st.b[i]=null;st.bl[i]=-1;st.dq.push(i);}
function candIds(st,tok){
  if(st.kd||!st.sk){st.sk=Array.from(st.p.keys()).sort();st.kd=false;}
  const ks=st.sk,out=new Set();let lo=0,hi=ks.length;
  while(lo<hi){const mid=(lo+hi)>>>1;if(ks[mid]<tok)lo=mid+1;else hi=mid;}
  while(lo<ks.length&&ks[lo].startsWith(tok)){for(const id of st.p.get(ks[lo]))out.add(id);lo++;}
  return out;
}
const gHit=(gs,t)=>{let b=null;for(const g of gs){const h=pHit(g,t);if(h&&(!b||(h.ex&&!b.ex)))b=h;}return b;};
const hasPh=(m,bw,ph)=>phOff(m.tw,ph)!==-1||m.hs.some(h=>phOff(h.words,ph)!==-1)||m.aw.some(w=>phOff(w,ph)!==-1)||m.ww.some(w=>phOff(w,ph)!==-1)||phOff(bw,ph)!==-1;
const inOk=(u,p)=>u.startsWith(p)&&(p.endsWith("/")||["",".html",".htm"].includes(u.slice(p.length))||u[p.length]==="/");
function score(e,m,bw,q){
  for(const p of q.inFilters)if(!inOk(m.u,p))return null;
  for(const t of q.tagFilters)if(!gHit(m.kw,t))return null;
  for(const t of q.titleFilters)if(!pHit(m.tw,t))return null;
  for(const nt of q.negTerms)if(pHit(m.tw,nt)||pHit(bw,nt)||gHit(m.kw,nt)||gHit(m.aw,nt)||gHit(m.ww,nt)||m.hs.some(h=>pHit(h.words,nt)))return null;
  for(const np of q.negPhrases)if(hasPh(m,bw,np))return null;
  let sc=0,ts=0,fb=-1;const hSc=new Map();
  for(const ph of q.phrases){
    let ok=false;
    if(phOff(m.tw,ph)!==-1){ok=true;sc+=120;ts+=120;}
    for(let j=0;j<m.hs.length;j++)if(phOff(m.hs[j].words,ph)!==-1){ok=true;sc+=65;hSc.set(j,(hSc.get(j)||0)+65);}
    if(m.aw.some(w=>phOff(w,ph)!==-1)){ok=true;sc+=45;}
    const bo=phOff(bw,ph);if(bo!==-1){ok=true;sc+=35;if(fb===-1||bo<fb)fb=bo;}
    if(!ok)return null;
  }
  for(const tok of q.posTerms){
    let ok=false;const th=pHit(m.tw,tok);
    if(th){ok=true;const pts=th.ex?200+(th.wi===0?20:0):140+(th.wi===0?15:0);sc+=pts;ts+=pts;}
    let bh0=0;
    for(let j=0;j<m.hs.length;j++){const hh=pHit(m.hs[j].words,tok);if(hh){ok=true;const pts=hh.ex?90+(hh.wi===0?10:0):65+(hh.wi===0?8:0);hSc.set(j,(hSc.get(j)||0)+pts);if(pts>bh0)bh0=pts;}}
    sc+=bh0;
    for(const [g,ep,pp] of [[m.kw,50,38],[m.aw,48,36],[m.ww,42,32]]){const h=gHit(g,tok);if(h){ok=true;sc+=h.ex?ep:pp;}}
    const bh=pHit(bw,tok);if(bh){ok=true;sc+=bh.ex?8:5;if(fb===-1||bh.ci<fb)fb=bh.ci;}
    if(!ok)return null;
  }
  if(!sc)sc+=q.titleFilters.length?140:q.tagFilters.length?50:10;
  if(e.d>0)sc*=1+e.d*0.005;
  const rH=Array.from(hSc.entries()).sort((a,b)=>b[1]!==a[1]?b[1]-a[1]:a[0]-b[0]),url=e.u||"";
  let tu=url,hl=null,hp=null;
  if(rH.length&&ts===0){const th=m.hs[rH[0][0]];if(th.id){tu=url+"#"+th.id;hl=th.text;hp=th.pathLabel;}}
  const sh=[];
  for(let i=0;i<Math.min(rH.length,3);i++){const hs=m.hs[rH[i][0]];if(hs.id)sh.push({label:hs.text,pathLabel:hs.pathLabel,id:hs.id,url:url+"#"+hs.id});}
  return {entry:e,url:tu,headingLabel:hl,headingPath:hp,sectionHits:sh,bodyOffset:fb,score:sc,tokens:q.highlightTokens};
}
function searchWithMeta(es,query,opts){
  const lim=(opts&&opts.limit)||10,q=parseQuery(query);
  if(!es||!es.length||(!q.posTerms.length&&!q.phrases.length&&!q.tagFilters.length&&!q.titleFilters.length&&!q.inFilters.length))return {results:[],truncated:q.truncated,suggestion:null,highlightTokens:q.highlightTokens};
  const st=getSt(es,true),req=[...q.posTerms,...q.tagFilters,...q.titleFilters];
  for(const p of q.phrases)req.push(...p);
  let cs=null;
  if(req.length){
    const sets=[];
    for(const t of req){const s=candIds(st,t);if(!s.size)return {results:[],truncated:q.truncated,suggestion:null,highlightTokens:q.highlightTokens};sets.push(s);}
    sets.sort((a,b)=>a.size-b.size);cs=new Set(sets[0]);
    for(let i=1;i<sets.length;i++){for(const id of cs)if(!sets[i].has(id))cs.delete(id);if(!cs.size)break;}
  }
  const res=[];for(const idx of cs||es.keys()){const h=score(es[idx],st.m[idx],st.b[idx],q);if(h)res.push(h);}
  res.sort((a,b)=>b.score!==a.score?b.score-a.score:(a.entry.u.length!==b.entry.u.length?a.entry.u.length-b.entry.u.length:(a.entry.u<b.entry.u?-1:a.entry.u>b.entry.u?1:0)));
  return {results:res.slice(0,lim),truncated:q.truncated,suggestion:null,highlightTokens:q.highlightTokens};
}
const api={normalizeText,tokenize,parseQuery,buildHeadingSets:buildH,stepPrepare,invalidateEntryBody,searchWithMeta,searchEntries:(e,q,o)=>searchWithMeta(e,q,o).results};
if(typeof module!=="undefined"&&module.exports)module.exports=api;
R.__MD2SITE_SEARCH_CORE__=api;
})(typeof window!=="undefined"?window:globalThis);
