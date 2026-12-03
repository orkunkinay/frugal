const encoder = new TextEncoder();
const metadataLimit = 1024;

function projection(body) {
  return { v: 1, title: body.title, revision: body.revision };
}

function serializedBytes(value) {
  return encoder.encode(JSON.stringify(value)).length;
}

function validProjection(data) {
  return data?.v === 1 && typeof data.title === "string" && Number.isInteger(data.revision);
}

async function seed(env, spec) {
  let projectedKeys = 0;
  let addedBytes = 0;
  for (const [scope, name, body, kind] of spec.entries) {
    let metadata;
    if (env.MODE === "metadata" && kind === "projected") {
      const candidate = projection(body);
      const bytes = serializedBytes(candidate);
      if (bytes <= metadataLimit) {
        metadata = candidate;
        projectedKeys++;
        addedBytes += bytes;
      }
    } else if (kind === "legacy") {
      metadata = { v: 0, label: body.title };
    }
    await env.DATA.put(`${spec.prefix}/${scope}/${name}`, JSON.stringify(body), { metadata });
  }
  return { projectedKeys, addedBytes };
}

async function summary(env, spec) {
  const counters = { lists: 0, reads: 0, listedBytes: 0, valueBytes: 0 };
  const response = [];
  if (spec.viewer !== "authorized") return { counters, response, status: 403 };
  const prefix = `${spec.prefix}/visible/`;
  let cursor;
  for (let page = 0; page < 16; page++) {
    const listing = await env.DATA.list({ prefix, limit: spec.pageLimit, cursor });
    counters.lists++;
    counters.listedBytes += serializedBytes(listing.keys);
    for (const row of listing.keys) {
      const metadata = spec.injectProjectionLag && validProjection(row.metadata)
        ? { ...row.metadata, title: "old version", revision: 0 }
        : row.metadata;
      let value = metadata;
      if (env.MODE !== "metadata" || !spec.freshnessReviewed || !validProjection(metadata)) {
        const serialized = await env.DATA.get(row.name);
        counters.reads++;
        if (serialized === null) continue;
        counters.valueBytes += encoder.encode(serialized).length;
        value = projection(JSON.parse(serialized));
      }
      response.push({ key: row.name.slice(prefix.length), title: value.title, revision: value.revision });
    }
    if (listing.list_complete) return { counters, response, status: 200 };
    if (!listing.cursor || listing.cursor === cursor) throw new Error("KV listing cursor did not advance");
    cursor = listing.cursor;
  }
  throw new Error("KV listing exceeded its predeclared page bound");
}

export default {
  async fetch(request, env) {
    const spec = await request.json();
    const inventory = await seed(env, spec);
    return Response.json({ ...inventory, ...(await summary(env, spec)) });
  }
};
