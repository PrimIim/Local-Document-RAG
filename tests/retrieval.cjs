const assert = require('node:assert/strict');
const {rankChunks} = require('../retrieval/lib/ranking');
const {genericRank} = require('../retrieval/generic.cjs');
const {retrievalQuery,needsRag} = require('../retrieval/lib/policy');
const {expandSearchQuery} = require('../retrieval/lib/queryConcepts');
const row=(file,text,similarity=.5,page=1,extra={})=>({chunk:{sourceFile:file,text,pageStart:page,pageEnd:page,containsTable:0,scope:'shared',...extra},similarity});
const rows=[
  row('manual.pdf','ОГЛАВЛЕНИЕ. Статья 5. Хранение. Статья 6. Ремонт. Статья 10. Утилизация',.99),
  row('manual.pdf','СТАТЬЯ 5. ХРАНЕНИЕ. Перед хранением нужно отключить питание',.2,5),
  row('manual.pdf','и убрать прибор в сухое помещение. Влажность не должна превышать 70 процентов.',.1,6),
  row('manual.pdf','СТАТЬЯ 6. РЕМОНТ. Обратитесь в сервисный центр.',.99,7),
  row('other.pdf','СТАТЬЯ 5. Иные условия хранения.',1,1)
];
const exact=rankChunks(rows,'Статья 5 manual.pdf',10,.3);
assert.equal(exact.length,2);
assert(exact.every(r=>r.sourceFile==='manual.pdf'));
assert(!exact.some(r=>/ОГЛАВЛЕНИЕ|СТАТЬЯ 6/.test(r.text)));
assert.equal(rankChunks(rows,'Статья 99 manual.pdf',10,.3).length,0);
assert.equal(rankChunks([...rows,rows[1]],'Статья 5 manual.pdf',10,.3).length,2);
const naturalRows=[{...rows[1],similarity:.99},rows[2],rows[3]];
const natural=rankChunks(naturalRows,'Как правильно хранить прибор?',5,.3);
const passage=natural.find(r=>r.text.includes('СТАТЬЯ 5'));
assert(passage.text.includes('70 процентов'));
assert(!passage.text.includes('СТАТЬЯ 6'));
assert.equal(passage.pageStart,5);assert.equal(passage.pageEnd,6);
const mixed=[row('manual.pdf','СТАТЬЯ 5. Хранение. СТАТЬЯ 6. ЧУЖОЙ ТЕКСТ.',.9)];
assert(!rankChunks(mixed,'Статья 5 manual.pdf',10,.3).some(r=>r.text.includes('ЧУЖОЙ')));
assert.equal(rankChunks(rows,'NO_MATCH',5,1.1).length,0);
assert.equal(expandSearchQuery('  arbitrary vocabulary  '),'arbitrary vocabulary');
const generic=genericRank([row('a.txt','battery voltage battery voltage',.1),row('b.txt','unrelated text',.9),row('c.txt','another passage',.1),row('d.txt','different material',.1)],'battery voltage',5,.3);
assert(generic.some(r=>r.sourceFile==='a.txt'));
assert(generic.some(r=>r.sourceFile==='b.txt'));
assert.equal(needsRag('off','document').use,false);
assert.equal(needsRag('on','hello').use,true);
assert(retrievalQuery('А подробнее?',[{role:'user',content:'Хранение прибора'}]).includes('Хранение прибора'));
console.log('PASS: article boundaries, exact filenames, absent articles, duplicate suppression, low-score continuations, source pages, generic rank fusion, routing.');
