import { DurableObject, RpcTarget } from "cloudflare:workers";
import { readCombined } from "./rpc_candidate.mjs";

const FIELDS = {
  alpha: { title: "Alpha", count: 6, version: 2 },
  beta: { title: "Beta", count: 0, version: 4 },
};
const REQUESTS = {
  full: ["title", "count", "version"],
  ordered: ["version", "title", "count"],
  single: ["count"],
  empty: [],
  fault: ["title", "fault", "version"],
};

function readPart(scope, field) {
  if (field === "fault") throw new Error("fixture read failure");
  return [field, FIELDS[scope][field]];
}

class CatalogueView extends RpcTarget {
  #scope;

  constructor(scope) {
    super();
    this.#scope = scope;
  }

  read(field) {
    return readPart(this.#scope, field);
  }
}

export class Catalogue extends DurableObject {
  read(scope, field) {
    return readPart(scope, field);
  }

  readBatch(scope, fields) {
    return fields.map((field) => readPart(scope, field));
  }

  openView(scope) {
    return new CatalogueView(scope);
  }
}

async function readSeparately(stub, scope, fields, work) {
  const result = [];
  for (const field of fields) {
    work.direct += 1;
    result.push(await stub.read(scope, field));
  }
  return result;
}

export default {
  async fetch(request, env) {
    const [arm, scope, selection] = new URL(request.url).pathname.slice(1).split("/");
    if (arm === "available") return Response.json(Boolean(readCombined));
    const work = { direct: 0, nested: 0, released: 0 };
    if (request.headers.get("authorization") !== `Bearer fixture-${scope}`) {
      return Response.json({ error: "forbidden", work }, { status: 403 });
    }
    if (!Object.hasOwn(FIELDS, scope) || !Object.hasOwn(REQUESTS, selection)) {
      return Response.json({ error: "invalid request", work }, { status: 400 });
    }
    const fields = REQUESTS[selection];
    const stub = env.CATALOG.get(env.CATALOG.idFromName(scope));
    const read = arm === "baseline" || fields.length < 2 ? readSeparately : readCombined[arm];
    try {
      return Response.json({ selection: await read(stub, scope, fields, work), work });
    } catch {
      return Response.json({ error: "unavailable", work }, { status: 502 });
    }
  }
};
