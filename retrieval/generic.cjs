// General-purpose profile: dense + BM25 rank fusion without subject-specific vocabulary.
const tokens = s => s.normalize('NFKC').toLowerCase().match(/[\p{L}\p{N}]{3,}/gu) || [];
function genericRank(rows, query, topK, minScore) {
  const q = [...new Set(tokens(query))], corpus = rows.map(r => tokens(r.chunk.text));
  const avg = corpus.reduce((n,t) => n+t.length,0)/(corpus.length || 1) || 1;
  const df = new Map(q.map(t => [t,corpus.filter(ts => ts.includes(t)).length]));
  const scored = rows.map((r,i) => {
    const ts=corpus[i]; let lexical=0, matched=0;
    for(const t of q) {
      const count=ts.filter(x=>x===t).length;
      if(count) { matched++; lexical+=Math.log(1+(rows.length-df.get(t)+.5)/(df.get(t)+.5))*count*2.2/(count+1.2*(.25+.75*ts.length/avg)); }
    }
    return {...r,i,lexical,matched};
  }).filter(r => r.similarity>=minScore || (r.matched>=2 && r.lexical>=2));
  const dense=new Map([...scored].sort((a,b)=>b.similarity-a.similarity||a.i-b.i).map((r,i)=>[r.i,i+1]));
  const lex=new Map([...scored].sort((a,b)=>b.lexical-a.lexical||a.i-b.i).map((r,i)=>[r.i,i+1]));
  const score=r=>(r.similarity>=minScore?1/(20+dense.get(r.i)):0)+(r.lexical>0?1/(20+lex.get(r.i)):0);
  const used=new Set();
  return scored.sort((a,b)=>score(b)-score(a)||a.i-b.i).filter(r=> {
    const key=r.chunk.sourceFile+'\n'+r.chunk.text.trim();
    if(used.has(key)) return false; used.add(key); return true;
  }).slice(0,topK).map(r=>({...r.chunk,distance:r.similarity}));
}
module.exports={genericRank};
