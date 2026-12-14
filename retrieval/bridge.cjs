const fs = require('node:fs');
const {rankChunks} = require('./lib/ranking');
const {expandSearchQuery} = require('./lib/queryConcepts');
const {genericRank} = require('./generic.cjs');
try {
  const request = JSON.parse(fs.readFileSync(0, 'utf8'));
  let result;
  if(request.action === 'expand') result = request.profile === 'generic' ? request.query : expandSearchQuery(request.query);
  else if(request.action === 'rank') result = request.profile === 'generic'
    ? genericRank(request.rows, request.query, request.topK, request.minScore)
    : rankChunks(request.rows, request.query, request.topK, request.minScore);
  else throw new Error('Unknown action');
  process.stdout.write(JSON.stringify(result));
} catch(error) { console.error(error.message); process.exitCode = 1; }
