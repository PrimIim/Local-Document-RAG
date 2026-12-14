"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.needsRag = needsRag;
exports.retrievalQuery = retrievalQuery;
/** Optional generic routing helper; explicit retrieval is recommended for integration. */
function needsRag(mode, question) {
    if (mode === 'on')
        return { use: true, reason: 'Retrieval explicitly enabled' };
    if (mode === 'off')
        return { use: false, reason: 'Retrieval explicitly disabled' };
    const use = /документ|файл|источник|инструкци|стать[еяию]|руководств|document|file|source|manual|article/iu.test(question);
    return { use, reason: use ? 'Document question' : 'No explicit document reference' };
}
function retrievalQuery(question, history) {
    const q = question.trim().slice(-6000);
    const followup = q.length < 160 && /^(?:а |и |подробнее|уточни|продолжи|почему|what about|and |why)/iu.test(q);
    const previous = history.filter(m => m.role === 'user').at(-1)?.content.slice(0, 2000);
    return followup && previous ? previous + '\n' + q : q;
}
