// Development only: npm install in retrieval/, then run this script.
const fs = require('node:fs');
const path = require('node:path');
const ts = require('../retrieval/node_modules/typescript');
const root=path.resolve(__dirname,'../retrieval');
for(const name of ['ranking','queryConcepts','policy','types']) {
  const result=ts.transpileModule(fs.readFileSync(path.join(root,'src',name+'.ts'),'utf8'), {
    compilerOptions:{target:ts.ScriptTarget.ES2022,module:ts.ModuleKind.CommonJS,strict:true}, fileName:name+'.ts',reportDiagnostics:true
  });
  if(result.diagnostics?.length) throw new Error(ts.formatDiagnosticsWithColorAndContext(result.diagnostics,{getCanonicalFileName:f=>f,getCurrentDirectory:()=>root,getNewLine:()=> '\n'}));
  fs.writeFileSync(path.join(root,'lib',name+'.js'),result.outputText);
}
