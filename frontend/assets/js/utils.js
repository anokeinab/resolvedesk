export const $ = id => document.getElementById(id);
export const label = t => `RD-${String(t.id).padStart(4,'0')}`;
export const date = t => new Date(t).toLocaleString();
export function el(tag, text, cls) { const n=document.createElement(tag); if(text!==undefined)n.textContent=text; if(cls)n.className=cls; return n; }
