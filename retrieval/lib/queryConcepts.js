"use strict";
Object.defineProperty(exports, "__esModule", { value: true });
exports.expandSearchQuery = expandSearchQuery;
/** Generic preprocessing hook; never inserts domain-specific terms or facts. */
function expandSearchQuery(query) {
    return query.normalize('NFKC').trim();
}
