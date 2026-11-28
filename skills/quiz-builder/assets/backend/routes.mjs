// Owner-only study-state backend. Single row per owner holds the whole quiz state.
// Dependency injection is only for local tests; index.ts retains Deno.serve.
export function application({ db, requireUser, BackendError }) {
  const fail = (code, status) => { throw new BackendError(code, status); };
  const rows = result => { if (result.error) fail(result.error.code, result.error.status); return result.data; };

  async function input(request, limit = 4 * 1024 * 1024) {
    if (!request.headers.get('content-type')?.startsWith('application/json')) fail('invalid_input', 400);
    const reader = request.body?.getReader(); if (!reader) fail('invalid_input', 400);
    let size = 0; const chunks = [];
    try {
      while (true) {
        const { done, value } = await reader.read(); if (done) break;
        size += value.length; if (size > limit) { await reader.cancel(); fail('payload_too_large', 413); }
        chunks.push(value);
      }
    } finally { reader.releaseLock(); }
    const bytes = new Uint8Array(size); let offset = 0;
    for (const chunk of chunks) { bytes.set(chunk, offset); offset += chunk.length; }
    try { return JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(bytes)); }
    catch { fail('invalid_input', 400); }
  }

  function validState(s) {
    return s && typeof s === 'object' && Array.isArray(s.log) && Array.isArray(s.marks)
      && Array.isArray(s.sessions) && s.coach && typeof s.coach === 'object' && s.sched && typeof s.sched === 'object';
  }

  return async ctx => {
    const request = ctx.request;
    const pathname = new URL(request.url).pathname;
    const match = pathname.match(/^\/(?:functions\/v1\/)?(?:app|app-d[0-9a-f]{32})(\/.*)?$/);
    if (!match) fail('not_found', 404);
    const path = match[1] || '/';
    if (path === '/api/health' && request.method === 'GET') return Response.json({ ok: true });
    const user = requireUser(ctx);

    if (path === '/api/state' && request.method === 'GET') {
      const found = rows(await db.from('quiz_state').select('state,version').eq('owner_id', user.id).limit(1));
      return Response.json(found?.length ? { state: found[0].state, version: found[0].version } : { state: null, version: 0 });
    }

    if (path === '/api/state' && request.method === 'PUT') {
      const body = await input(request);
      if (!validState(body?.state)) fail('invalid_input', 400);
      const v = Number.isInteger(body.version) ? body.version : -1;
      const cur = rows(await db.from('quiz_state').select('version').eq('owner_id', user.id).limit(1));
      if (!cur?.length) {
        if (v !== 0) fail('write_conflict', 409);
        const ins = rows(await db.from('quiz_state').insert({ owner_id: user.id, state: body.state, version: 1 }).select('version'));
        return Response.json({ version: ins[0].version });
      }
      if (cur[0].version !== v) fail('write_conflict', 409);
      const up = rows(await db.from('quiz_state')
        .update({ state: body.state, version: v + 1, updated_at: new Date().toISOString() })
        .eq('owner_id', user.id).eq('version', v).select('version'));
      if (!up?.length) fail('write_conflict', 409);
      return Response.json({ version: up[0].version });
    }

    fail('not_found', 404);
  };
}