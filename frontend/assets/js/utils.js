/**
 * Small DOM and formatting helpers shared by the support workspace.
 */

/** Retrieve an element by its unique HTML id. */
export const $ = id => document.getElementById(id);
/** Format a numeric ticket ID as the human-readable RD reference. */
export const label = t => `RD-${String(t.id).padStart(4,'0')}`;
/** Display a stored timestamp using the browser locale. */
export const date = t => new Date(t).toLocaleString();
/** Create an element with textContent rather than interpreting user text as HTML. */
export function el(tag, text, cls) { const n=document.createElement(tag); if(text!==undefined)n.textContent=text; if(cls)n.className=cls; return n; }
