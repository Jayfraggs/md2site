(function(R){
"use strict";
const KH=/([\u3040-\u30FF\u31F0-\u31FF\uAC00-\uD7AF\u1100-\u11FF\u3130-\u318F]+)/gu;
const SP=/[\p{L}\p{N}\p{M}]+/gu,SPL=/[\p{L}\p{N}]+/gu,ASC=/^[\x00-\x7f]*$/,ARE=/[a-z0-9]+/g;
const CJK=/([\u3040-\u30FF\u31F0-\u31FF\u3400-\u4DBF\u4E00-\u9FFF\uF900-\uFAFF\uAC00-\uD7AF\u1100-\u11FF\u3130-\u318F\u{20000}-\u{2CEAF}]+)/gu;
const W=typeof WeakMap!="undefined"?new WeakMap():null;
function normalizeText(s){
  if(!s)return "";
  const x=String(s);if(ASC.test(x))return x.toLowerCase();
  const p=x.normalize("NFKC").split(KH);
  for(let i=0;i<p.length;i+=2)p[i]=p[i].normalize("NFKD").replace(/\p{M}+/gu,"");
  return p.join("").toLowerCase();
}
function tokenize(s){
  if(!s)return [];
  const x=String(s);if(ASC.test(x))return x.toLowerCase().match(ARE)||[];
  const n=normalizeText(x),m=n?n.match(SPL):null;
  if(!m)return [];
  const o=[];
  for(const c of m){const p=c.split(CJK);for(let i=0;i<p.length;i++){const g=p[i];if(!g)continue;if(i%2===0){o.push(g);continue;}const a=Array.from(g);if(a.length<2)o.push(g);else for(let j=0;j<a.length-1;j++)o.push(a[j]+a[j+1]);}}
  return o;
}
function wordsAt(s){
  const o=[];if(!s)return o;const t=String(s);
  if(ASC.test(t)){const l=t.toLowerCase();ARE.lastIndex=0;let m;while((m=ARE.exec(l))!==null)o.push({word:m[0],index:m.index});return o;}
  SP.lastIndex=0;let m;
  while((m=SP.exec(t))!==null)for(const w of tokenize(m[0]))o.push({word:w,index:m.index});
  return o;
}
const AZ=/^[a-z]+$/,SKIP=new Set(["series","species","always"]),SC=new Map();
const ERX=new Set("server header footer filter number letter member order render center matter master border folder browser parser scanner worker anchor layer router buffer error author".split(" "));
function stem(w){
  if(w.length<4||w.length>40||!AZ.test(w)||SKIP.has(w))return w;
  let r=SC.get(w);if(r!==undefined)return r;
  r=w;
  if(r.length>=6&&r.endsWith("ies"))r=r.slice(0,-3)+"y";
  else if(/(ss|sh|ch|x|z)es$/.test(r))r=r.slice(0,-2);
  else if(r.endsWith("s")&&!/(ss|us|is)$/.test(r))r=r.slice(0,-1);
  if(r.endsWith("ing")&&r.length>=7)r=r.slice(0,-3);
  else if(r.endsWith("ed")&&r.length>=6)r=r.slice(0,-2);
  else if(r.endsWith("er")&&r.length>=6&&!ERX.has(r))r=r.slice(0,-2);
  SC.set(w,r);return r;
}
function sm(w,t){const sw=stem(w),st=stem(t);return sw===st||sw===t||w===st||sw+"e"===t||st+"e"===w||sw+"e"===st||st+"e"===sw;}
function dl(a,b,m){
  const n=a.length,k=b.length;if(Math.abs(n-k)>m)return m+1;
  let p2=null,p1=[];for(let j=0;j<=k;j++)p1.push(j);
  for(let i=1;i<=n;i++){
    const c=[i];let mn=i;
    for(let j=1;j<=k;j++){
      let v=Math.min(p1[j]+1,c[j-1]+1,p1[j-1]+(a[i-1]===b[j-1]?0:1));
      if(i>1&&j>1&&a[i-1]===b[j-2]&&a[i-2]===b[j-1])v=Math.min(v,p2[j-2]+1);
      c.push(v);if(v<mn)mn=v;
    }
    if(mn>m)return m+1;
    p2=p1;p1=c;
  }
  return Math.min(p1[k],m+1);
}
function near(st,t,m,lim){
  if(t.length<4||t.length>40||!AZ.test(t))return [];
  if(st.vd){st.vs=Array.from(st.v).sort();st.vd=false;}
  const o=[];
  for(const v of st.vs){if(v===t)continue;const d=dl(v,t,m);if(d<=m)o.push([d,v]);}
  o.sort((a,b)=>a[0]-b[0]||(a[1]<b[1]?-1:1));
  return o.slice(0,lim).map(x=>x[1]);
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
function pHit(ws,tok,o){
  let b=null;
  for(let i=0;i<ws.length;i++){
    const w=ws[i].word;
    if(w.startsWith(tok)){const ex=w===tok;if(!b||(ex&&!b.ex)||(ex===b.ex&&i===0&&b.wi>0))b={ex,wi:i,ci:ws[i].index,q:1};}
  }
  if(b||!o)return b;
  if(o.st&&AZ.test(tok))for(let i=0;i<ws.length;i++)if(sm(ws[i].word,tok))return {ex:false,wi:i,ci:ws[i].index,q:0.9};
  const f=o.fz&&o.fz.get(tok);
  if(f)for(let i=0;i<ws.length;i++)if(f.has(ws[i].word))return {ex:false,wi:i,ci:ws[i].index,q:0.5};
  return null;
}
function phOff(ws,ph){
  const pl=ph.length;if(!pl||ws.length<pl)return -1;
  for(let i=0;i<=ws.length-pl;i++){
    let ok=true;for(let j=0;j<pl;j++)if(ws[i+j].word!==ph[j]){ok=false;break;}
    if(ok)return ws[i].index;
  }
  return -1;
}
const put=(pm,k,i)=>{const a=pm.get(k);if(!a)pm.set(k,[i]);else if(a[a.length-1]!==i)a.push(i);};
const addP=(st,ws,i,v)=>{for(const x of ws){put(st.p,x.word,i);put(st.s,stem(x.word),i);if(v&&AZ.test(x.word))st.v.add(x.word),st.vd=true;}};
function prepM(st,i){
  if(st.m[i])return st.m[i];
  const e=st.e[i],m={tw:wordsAt(e.t||""),hs:buildH(e),kw:(e.k||[]).map(wordsAt),aw:(e.a||[]).map(wordsAt),ww:(e.w||[]).map(wordsAt),u:String(e.u||"").toLowerCase()};
  addP(st,m.tw,i,1);for(const h of m.hs)addP(st,h.words,i,1);
  for(const g of [m.kw,m.aw,m.ww])for(const ws of g)addP(st,ws,i,1);
  st.m[i]=m;st.kd=true;return m;
}
function prepB(st,i){
  const b=st.e[i].b||"";if(st.b[i]&&st.bl[i]===b.length)return st.b[i];
  const bw=b?wordsAt(b):[];st.b[i]=bw;st.bl[i]=b.length;
  if(bw.length){addP(st,bw,i);st.kd=true;}
  return bw;
}
function getSt(es,sync){
  let st=W?W.get(es):null;
  if(!st||st.n!==es.length){st={e:es,n:es.length,m:new Array(es.length),b:new Array(es.length),bl:new Array(es.length),md:0,bd:0,dq:[],p:new Map(),s:new Map(),v:new Set(),vs:[],vd:false,sk:null,kd:true};if(W)W.set(es,st);}
  if(sync){while(st.md<es.length)prepM(st,st.md++);while(st.bd<es.length)prepB(st,st.bd++);while(st.dq.length)prepB(st,st.dq.pop());}
  return st;
}
function stepPrepare(es,ms){
  const st=getSt(es,false),t0=Date.now(),n=es.length;
  while(st.md<n){prepM(st,st.md++);if((st.md&15)===0&&Date.now()-t0>=ms)return false;}
  while(st.bd<n){prepB(st,st.bd++);if((st.bd&7)===0&&Date.now()-t0>=ms)return false;}
  while(st.dq.length){prepB(st,st.dq.pop());if((st.dq.length&7)===0&&Date.now()-t0>=ms)return false;}
  if(st.kd||!st.sk){st.sk=Array.from(st.p.keys()).sort();st.kd=false;}
  return true;
}
function invalidateEntryBody(es,i){const st=W?W.get(es):null;if(!st||i>=st.n)return;st.b[i]=null;st.bl[i]=-1;st.dq.push(i);}
function candIds(st,tok,o){
  if(st.kd||!st.sk){st.sk=Array.from(st.p.keys()).sort();st.kd=false;}
  const ks=st.sk,out=new Set(),ad=a=>{if(a)for(const id of a)out.add(id);};let lo=0,hi=ks.length;
  while(lo<hi){const mid=(lo+hi)>>>1;if(ks[mid]<tok)lo=mid+1;else hi=mid;}
  while(lo<ks.length&&ks[lo].startsWith(tok)){ad(st.p.get(ks[lo]));lo++;}
  if(o&&o.st&&AZ.test(tok)){const k=stem(tok);ad(st.s.get(k));ad(st.s.get(tok));ad(st.p.get(k));ad(st.p.get(k+"e"));ad(st.s.get(k+"e"));if(k.endsWith("e"))ad(st.s.get(k.slice(0,-1)));if(tok.endsWith("e"))ad(st.s.get(tok.slice(0,-1)));}
  if(o&&o.fz&&o.fz.get(tok))for(const v of o.fz.get(tok))ad(st.p.get(v));
  return out;
}
const gHit=(gs,t,o)=>{let b=null;for(const g of gs){const h=pHit(g,t,o);if(h&&(!b||(h.ex&&!b.ex)))b=h;}return b;};
const hasPh=(m,bw,ph)=>phOff(m.tw,ph)!==-1||m.hs.some(h=>phOff(h.words,ph)!==-1)||m.aw.some(w=>phOff(w,ph)!==-1)||m.ww.some(w=>phOff(w,ph)!==-1)||phOff(bw,ph)!==-1;
const inOk=(u,p)=>u.startsWith(p)&&(p.endsWith("/")||["",".html",".htm"].includes(u.slice(p.length))||u[p.length]==="/");
function score(e,m,bw,q,o){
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
    let ok=false;const th=pHit(m.tw,tok,o);
    if(th){ok=true;const pts=(th.ex?200+(th.wi===0?20:0):140+(th.wi===0?15:0))*th.q;sc+=pts;ts+=pts;}
    let bh0=0;
    for(let j=0;j<m.hs.length;j++){const hh=pHit(m.hs[j].words,tok,o);if(hh){ok=true;const pts=(hh.ex?90+(hh.wi===0?10:0):65+(hh.wi===0?8:0))*hh.q;hSc.set(j,(hSc.get(j)||0)+pts);if(pts>bh0)bh0=pts;}}
    sc+=bh0;
    for(const [g,ep,pp] of [[m.kw,50,38],[m.aw,48,36],[m.ww,42,32]]){const h=gHit(g,tok,o);if(h){ok=true;sc+=(h.ex?ep:pp)*h.q;}}
    const bh=pHit(bw,tok,o);if(bh){ok=true;sc+=(bh.ex?8:5)*bh.q;if(fb===-1||bh.ci<fb)fb=bh.ci;}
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
  const lim=(opts&&opts.limit)||10,q=parseQuery(query),o={st:!opts||opts.stemming!==false,fz:null},fuzzy=!opts||opts.fuzzy!==false;
  const mk=(r,sg)=>({results:r,truncated:q.truncated,suggestion:sg||null,highlightTokens:q.highlightTokens});
  if(!es||!es.length||(!q.posTerms.length&&!q.phrases.length&&!q.tagFilters.length&&!q.titleFilters.length&&!q.inFilters.length))return mk([]);
  const st=getSt(es,true),pos=new Set(q.posTerms),req=[...q.posTerms,...q.tagFilters,...q.titleFilters];
  for(const p of q.phrases)req.push(...p);
  let cs=null;
  if(req.length){
    const sets=[];
    for(const t of req){
      let s=candIds(st,t,o);
      if(!s.size&&pos.has(t)){
        const m=t.length>=8?2:t.length>=4?1:0,v=fuzzy&&m?near(st,t,m,20):[];
        if(v.length){o.fz=o.fz||new Map();o.fz.set(t,new Set(v));s=candIds(st,t,o);}
      }
      if(!s.size){
        let sg=null;
        if(pos.size){let ch=false;const w=q.posTerms.map(x=>{if(candIds(st,x,o).size)return x;const n=near(st,x,2,1);if(n.length){ch=true;return n[0];}return x;});if(ch)sg=w.join(" ");}
        return mk([],sg);
      }
      sets.push(s);
    }
    sets.sort((a,b)=>a.size-b.size);cs=new Set(sets[0]);
    for(let i=1;i<sets.length;i++){for(const id of cs)if(!sets[i].has(id))cs.delete(id);if(!cs.size)break;}
  }
  const res=[];for(const idx of cs||es.keys()){const h=score(es[idx],st.m[idx],st.b[idx],q,o);if(h)res.push(h);}
  res.sort((a,b)=>b.score!==a.score?b.score-a.score:(a.entry.u.length!==b.entry.u.length?a.entry.u.length-b.entry.u.length:(a.entry.u<b.entry.u?-1:a.entry.u>b.entry.u?1:0)));
  return mk(res.slice(0,lim));
}
const api={stem,dl,normalizeText,tokenize,parseQuery,buildHeadingSets:buildH,stepPrepare,invalidateEntryBody,searchWithMeta,searchEntries:(e,q,o)=>searchWithMeta(e,q,o).results};
if(typeof module!=="undefined"&&module.exports)module.exports=api;
R.__MD2SITE_SEARCH_CORE__=api;
})(typeof window!=="undefined"?window:globalThis);
