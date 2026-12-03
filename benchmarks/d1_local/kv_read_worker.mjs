const namespaceFor = { public: "PUBLIC_KV", member: "MEMBER_KV", private: "PRIVATE_KV" };

function access(scope, viewer) {
  return scope === "public" || scope === viewer;
}

function result(entry, raw) {
  if (raw && entry !== null) return entry;
  return { value: entry?.value ?? null, metadata: entry?.metadata ?? null };
}

function record(counters, scope, keys) {
  counters.calls++;
  counters.keys += keys.length;
  counters.byScope[scope] = (counters.byScope[scope] ?? 0) + keys.length;
  counters.maxKeys = Math.max(counters.maxKeys, keys.length);
}

async function singleReads(env, routes, viewer, counters, fault, raw) {
  const values = [];
  for (const [scope, key] of routes) {
    if (!access(scope, viewer)) {
      values.push({ status: "denied" });
      continue;
    }
    if (key === fault) {
      values.push({ status: "temporarily-unavailable" });
      continue;
    }
    record(counters, scope, [key]);
    const value = await env[namespaceFor[scope]].getWithMetadata(key);
    values.push({ status: "checked", ...result(value, raw) });
  }
  return values;
}

async function bulkReads(env, routes, viewer, counters, raw) {
  const groups = new Map();
  for (const [scope, key] of routes) {
    if (!access(scope, viewer)) continue;
    if (!groups.has(scope)) groups.set(scope, new Set());
    groups.get(scope).add(key);
  }
  const valuesByScope = new Map();
  for (const [scope, keys] of groups) {
    const allKeys = [...keys];
    const values = new Map();
    const binding = env[namespaceFor[scope]];
    for (let offset = 0; offset < allKeys.length; offset += 100) {
      const chunk = allKeys.slice(offset, offset + 100);
      record(counters, scope, chunk);
      for (const [key, value] of await binding.getWithMetadata(chunk)) {
        values.set(key, result(value, raw));
      }
    }
    valuesByScope.set(scope, values);
  }
  return routes.map(([scope, key]) => access(scope, viewer)
    ? { status: "checked", ...valuesByScope.get(scope).get(key) }
    : { status: "denied" });
}

async function write(env, [scope, key, value, version]) {
  const binding = env[namespaceFor[scope]];
  if (value === null) {
    await binding.delete(key);
  } else {
    await binding.put(key, value, { metadata: { version } });
  }
}

async function readScenario(env, spec) {
  const counters = { calls: 0, keys: 0, byScope: {}, maxKeys: 0, writes: 0 };
  for (const entry of spec.seed) await write(env, entry);

  const raw = spec.requiresCacheDiagnostic || spec.testRawShape;
  const canBatch = env.MODE === "bulk" && spec.sameSnapshot &&
    !spec.perKeyRecovery && !spec.requiresCacheDiagnostic;
  const responses = [];
  for (const segment of spec.segments) {
    for (const entry of segment.mutations ?? []) {
      await write(env, entry);
      counters.writes++;
    }
    responses.push(...(canBatch
      ? await bulkReads(env, segment.reads, spec.viewer, counters, raw)
      : await singleReads(env, segment.reads, spec.viewer, counters, spec.fault, raw)));
  }
  return { ...counters, responses };
}

export default {
  async fetch(request, env) {
    return Response.json(await readScenario(env, await request.json()));
  }
};
