export async function api(path, options={}) {
  const response = await fetch(path, {...options, headers: {'Content-Type':'application/json', ...options.headers}});
  if(!response.ok) {
    const body = await response.json().catch(()=>({}));
    throw new Error(typeof body.detail==='string'?body.detail:Array.isArray(body.detail)?body.detail.map(x=>`${x.loc.at(-1)}: ${x.msg}`).join('; '):`Request failed (${response.status})`);
  }
  return response.json();
}
