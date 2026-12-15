/**
 * Shared JSON API helper for same-origin ticket requests.
 */

/** Send a request, return decoded JSON and convert non-success responses into errors. */
export async function api(path, options={}) {
  const response = await fetch(path, {...options, headers: {'Content-Type':'application/json', 'X-ResolveDesk-Request':'1', ...options.headers}});
  // Extract FastAPI validation messages when available; fall back to the HTTP status.
  if(!response.ok) {
    const body = await response.json().catch(()=>({}));
    const error = new Error(typeof body.detail==='string'?body.detail:Array.isArray(body.detail)?body.detail.map(x=>`${x.loc.at(-1)}: ${x.msg}`).join('; '):`Request failed (${response.status})`);
    // Keep the HTTP status so callers can distinguish revoked access from transient errors.
    error.status = response.status;
    throw error;
  }
  return response.json();
}
