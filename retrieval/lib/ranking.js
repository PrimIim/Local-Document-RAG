"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.requestedArticle = requestedArticle;
exports.rankChunks = rankChunks;
const queryConcepts_1 = require("./queryConcepts");
function stem(t) {
    if (t.length > 3 && /[а-я]/u.test(t))
        t = t.replace(/(?:иями|ами|ями|ого|ему|ому|ыми|ими|его|ий|ый|ой|ая|яя|ое|ее|ие|ые|ых|их|ов|ев|ам|ям|ах|ях|а|я|ы|и|у|ю|е|о)$/u, '');
    return t.length > 5 ? t.slice(0, 5) : t;
}
const STOP = new Set(('регламент правила статья пункт сезон редакция согласно который какие какой каким должен нужно необходимо ответ укажи источник список перечень полный данные загруженный числе также этого такое можно порядок года году для при или как что это все раздели категория номер pdf the and for with from').split(' ').map(stem));
function normalized(text) {
    return text.normalize('NFKC').replace(/([a-z])([A-Z])/g, '$1 $2').toLowerCase().replace(/ё/g, 'е');
}
function terms(text) {
    return (normalized(text).match(/[\p{L}\p{N}]+/gu) ?? [])
        .map(stem)
        .filter(t => t.length > 2 && !STOP.has(t));
}
function positiveQuery(query) {
    // Excluded documents must not become positive title/keyword matches.
    return query.replace(/(?:^|[.!?\n])\s*(?:не\s+(?:включай|используй|учитывай)|исключи)[^.!?\n]*/giu, ' ');
}
function documentKey(c) {
    return JSON.stringify([c.scope, c.documentId, c.sourceFile, c.version]);
}
function requestedArticle(query) {
    return /(?:стать[еяию]|ст\.|article)\s*№?\s*(\d+)(?!\d)/iu.exec(query)?.[1];
}
/** Scope only an explicitly named file; no subject-specific vocabulary. */
function selectDocuments(rows, query) {
    const clean = (s) => s.normalize('NFKC').toLowerCase().replace(/ё/g, 'е');
    const q = clean(query);
    const docs = new Map();
    for (const { chunk } of rows)
        docs.set(documentKey(chunk), chunk);
    const selected = [...docs].filter(([, c]) => q.includes(clean(c.sourceFile)));
    return selected.length ? new Set(selected.map(([key]) => key)) : undefined;
}
/** Preserve article continuations across chunks; do not mistake a contents page for an article. */
const articleHeadings = (text) => [...text.matchAll(/(?:^|[\n.!?]\s+)(?:СТАТЬЯ|Статья|ARTICLE|Article)\s+(\d+)(?!\d)\s*[.:]?/gu)];
const isContents = (text) => (articleHeadings(text).length >= 3 && text.length / articleHeadings(text).length < 100) || /(?:ОГЛАВЛЕНИЕ|TABLE OF CONTENTS|Содержание\s+СТАТЬЯ)/iu.test(text);
const startsAppendix = (text) => /(?:^|\n)\s*(?:ПРИЛОЖЕНИЕ|Приложение|ANNEXE?)\s+(?:\d+|[IVX]+)(?=[\s.:]|$)/u.test(text);
function articleRows(rows, article) {
    const active = new Map();
    const found = [];
    for (const row of rows) {
        const key = documentKey(row.chunk), text = row.chunk.text;
        const headings = articleHeadings(text);
        if (isContents(text)) {
            active.delete(key);
            continue;
        }
        if (startsAppendix(text))
            active.delete(key);
        let current = active.get(key), start = 0;
        const parts = [];
        for (const heading of headings) {
            const offset = heading.index;
            if (current === article && offset > start)
                parts.push(text.slice(start, offset));
            current = heading[1];
            start = offset;
        }
        if (current === article)
            parts.push(text.slice(start));
        if (current)
            active.set(key, current);
        if (parts.length)
            found.push({ ...row, chunk: { ...row.chunk, text: parts.join('\n').trim() } });
    }
    return found;
}
/** Recover a short article as one cited passage, including continuations with low independent scores. */
function naturalPassage(rows, index) {
    const seed = rows[index];
    const doc = rows.map((r, i) => ({ ...r, i })).filter(r => documentKey(r.chunk) === documentKey(seed.chunk));
    let article;
    for (const row of doc) {
        if (row.i > index)
            break;
        if (isContents(row.chunk.text) || startsAppendix(row.chunk.text))
            article = undefined;
        if (!isContents(row.chunk.text))
            article = articleHeadings(row.chunk.text).at(-1)?.[1] ?? article;
    }
    if (!article) {
        if (/[а-я]/iu.test(seed.chunk.text))
            return { chunk: seed.chunk, covered: [index] };
        // Numbered English regulations and PDF fragments may have no "Article" label.
        // Recover a cut sentence within this document, without crossing headings.
        const at = doc.findIndex(r => r.i === index);
        let start = at, end = at + 1, size = seed.chunk.text.length;
        const boundary = (s) => articleHeadings(s).length > 0 || startsAppendix(s) || /^(?:\s*\d+[a-z]*[.]?\s+[A-Z]|\s*[A-Z][A-Z ]{8})/u.test(s);
        if (at > 0 && /^[a-zа-я]/u.test(seed.chunk.text) && !boundary(seed.chunk.text) &&
            doc[at].chunk.pageStart <= doc[at - 1].chunk.pageEnd + 1 && size + doc[at - 1].chunk.text.length <= 3400) {
            start--;
            size += doc[start].chunk.text.length;
        }
        while (end < doc.length && end - start < 3 && !/[.!?]\s*$/u.test(doc[end - 1].chunk.text) &&
            !boundary(doc[end].chunk.text) && doc[end].chunk.pageStart <= doc[end - 1].chunk.pageEnd + 1 && size + doc[end].chunk.text.length <= 3400) {
            size += doc[end++].chunk.text.length;
        }
        const pieces = doc.slice(start, end);
        return { chunk: { ...seed.chunk, text: pieces.map(r => r.chunk.text).join('\n'), pageStart: pieces[0].chunk.pageStart, pageEnd: pieces.at(-1).chunk.pageEnd }, covered: pieces.map(r => r.i) };
    }
    const section = articleRows(doc, article);
    const at = section.findIndex(r => r.i === index);
    if (at < 0)
        return { chunk: seed.chunk, covered: [index] };
    const maxChars = 3400;
    let start = at, end = at + 1;
    if (section.reduce((n, r) => n + r.chunk.text.length, 0) <= maxChars &&
        section.at(-1).chunk.pageEnd - section[0].chunk.pageStart <= 4) {
        start = 0;
        end = section.length;
    }
    else {
        // Include the preceding sentence fragment, then bounded forward continuations.
        let size = section[at].chunk.text.length;
        if (at > 0 && /^[а-яa-z]/u.test(section[at].chunk.text) && size + section[at - 1].chunk.text.length <= maxChars) {
            start--;
            size += section[start].chunk.text.length;
        }
        while (end < section.length && end - start < 3 && section[end].chunk.pageStart <= section[end - 1].chunk.pageEnd + 1 &&
            size + section[end].chunk.text.length <= maxChars) {
            size += section[end++].chunk.text.length;
        }
    }
    const pieces = section.slice(start, end);
    let text = '';
    for (const piece of pieces) {
        const next = piece.chunk.text;
        if (text.includes(next))
            continue;
        let overlap = Math.min(text.length, next.length);
        while (overlap >= 40 && text.slice(-overlap) !== next.slice(0, overlap))
            overlap--;
        text += (text ? '\n' : '') + next.slice(overlap >= 40 ? overlap : 0);
    }
    return { chunk: { ...seed.chunk, text, pageStart: Math.min(...pieces.map(r => r.chunk.pageStart)),
            pageEnd: Math.max(...pieces.map(r => r.chunk.pageEnd)) }, covered: pieces.map(r => r.i) };
}
/** Hybrid retrieval with document/article constraints, retaining cosine similarity for diagnostics. */
function rankChunks(rows, query, topK, minScore) {
    const positive = positiveQuery(query), scope = selectDocuments(rows, positive), article = requestedArticle(positive);
    let candidates = scope ? rows.filter(r => scope.has(documentKey(r.chunk))) : rows;
    if (article) {
        const exact = articleRows(candidates, article);
        // An explicitly named article must not silently fall back to different articles.
        candidates = exact;
    }
    if (!candidates.length)
        return [];
    const unique = new Set();
    candidates = candidates.filter(r => {
        const key = documentKey(r.chunk) + '\n' + r.chunk.text.replace(/\s+/gu, ' ').trim();
        if (unique.has(key))
            return false;
        unique.add(key);
        return true;
    });
    const titleTerms = new Set(scope ? candidates.flatMap(r => terms(r.chunk.sourceFile)) : []);
    const q = [...new Set(terms((0, queryConcepts_1.expandSearchQuery)(positive)))].filter(t => !titleTerms.has(t));
    const corpus = candidates.map(r => terms(r.chunk.text));
    const avg = corpus.reduce((sum, ts) => sum + ts.length, 0) / corpus.length || 1;
    const df = new Map(q.map(t => [t, corpus.filter(ts => ts.includes(t)).length]));
    const ranked = candidates.map((row, i) => {
        const ts = corpus[i];
        let lexical = 0, matched = 0;
        for (const t of q) {
            const count = ts.filter(x => x === t).length;
            if (!count)
                continue;
            matched++;
            const frequency = df.get(t) ?? 0;
            const idf = Math.log(1 + (corpus.length - frequency + 0.5) / (frequency + 0.5));
            lexical += idf * count * 2.2 / (count + 1.2 * (0.25 + 0.75 * ts.length / avg));
        }
        const score = 0.75 * lexical / (lexical + 2) + 0.25 * Math.max(0, row.similarity);
        return { ...row, i, score, lexical, matched };
    }).filter(r => (article && scope) || r.similarity >= minScore || (r.matched >= 2 && r.lexical >= 2))
        .sort((a, b) => b.score - a.score || a.i - b.i);
    const limit = Math.max(1, Math.min(12, topK));
    if (!article) {
        const semantic = [...ranked].sort((a, b) => b.similarity - a.similarity || a.i - b.i);
        const lexical = [...ranked].sort((a, b) => b.lexical - a.lexical || a.i - b.i);
        const denseRanks = new Map(semantic.map((r, i) => [r.i, i + 1]));
        const lexicalRanks = new Map(lexical.map((r, i) => [r.i, i + 1]));
        const fused = [...ranked].sort((a, b) => {
            const score = (r) => (r.similarity >= minScore ? 1 / (20 + denseRanks.get(r.i)) : 0) +
                (r.lexical > 0 ? 1 / (20 + lexicalRanks.get(r.i)) : 0);
            return score(b) - score(a) || b.lexical - a.lexical || a.i - b.i;
        });
        // Keep the strongest semantic evidence even when the question uses everyday
        // words rather than the terminology in a regulation. Remaining slots use RRF.
        const anchors = limit >= 3 ? semantic.filter(r => r.similarity >= minScore).slice(0, 2) : [];
        const covered = new Set(), result = [];
        for (const row of [...anchors, ...fused]) {
            if (covered.has(row.i))
                continue;
            const passage = naturalPassage(candidates, row.i);
            passage.covered.forEach(i => covered.add(i));
            result.push({ ...passage.chunk, distance: row.similarity });
            if (result.length >= limit)
                break;
        }
        return result;
    }
    const selected = [], used = new Set();
    const add = (row) => { if (!used.has(row.i) && selected.length < limit) {
        used.add(row.i);
        selected.push(row);
    } };
    for (const row of ranked) {
        add(row);
        // Requirements often span several 1000-character chunks. Bound expansion so
        // a long article cannot crowd out every other relevant passage.
        let tail = row;
        for (let hop = 0; article && scope && hop < 2 && !/[.!?]\s*$/u.test(tail.chunk.text); hop++) {
            const next = ranked.find(r => r.i === tail.i + 1 && documentKey(r.chunk) === documentKey(tail.chunk) && r.chunk.pageStart <= tail.chunk.pageEnd + 1);
            if (!next)
                break;
            add(next);
            tail = next;
        }
        if (selected.length >= limit)
            break;
    }
    return selected.map(r => ({ ...r.chunk, distance: r.similarity }));
}
