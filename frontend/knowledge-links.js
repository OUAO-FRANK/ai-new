'use strict';

function showOfficialSourceLink(link, content) {
  const urls = String(content ?? '').match(/^https:\/\/[^\s]+$/gm) || [];
  const source = urls.find(value => {
    try {
      const url = new URL(value);
      return !url.username && !url.password &&
        ((url.hostname === 'www.postgresql.org' && url.pathname.startsWith('/files/documentation/')) ||
         (url.hostname === 'www.postgresql.org' && url.pathname.startsWith('/docs/')) ||
         (url.hostname === 'redis.io' && url.pathname.startsWith('/docs/')));
    } catch {
      return false;
    }
  });
  link.hidden = !source;
  if (source) link.href = source;
}

function renderKnowledgeContent(target, content) {
  const doc = target.ownerDocument;
  const parts = String(content ?? '').split(/(^https:\/\/[^\s]+$)/m);
  target.replaceChildren(...parts.map((part, index) => {
    if (index % 2 === 0) return doc.createTextNode(part);
    try {
      const url = new URL(part);
      if (url.protocol !== 'https:' || url.username || url.password) return doc.createTextNode(part);
      const link = doc.createElement('a');
      link.href = url.href;
      link.target = '_blank';
      link.rel = 'noopener noreferrer';
      link.textContent = part;
      return link;
    } catch {
      return doc.createTextNode(part);
    }
  }));
}
