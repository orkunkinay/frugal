import { DurableObject } from "cloudflare:workers";
import { shortcut } from "./routing_candidate.mjs";

const HEADERS = { "cache-control": "no-store" };

function result(body, status = 200) {
  return Response.json(body, { status, headers: HEADERS });
}

function publicProbe() {
  return result({ service: "catalog", payload_version: 1 });
}

export class RefreshObject extends DurableObject {
  async fetch(request) {
    const [arm, action] = new URL(request.url).pathname.slice(1).split("/");
    if (action === "independent") return publicProbe();
    if (action === "summary") {
      return result({ version: await this.ctx.storage.get("version") ?? 0 });
    }
    return this.ctx.blockConcurrencyWhile(async () => {
      const wait = await this.env.RECORDER.fetch(`http://fixture.invalid/${arm}/hold`);
      if (!wait.ok) return result({ error: "refresh unavailable" }, 503);
      const version = (await this.ctx.storage.get("version") ?? 0) + 1;
      await this.ctx.storage.put("version", version);
      return result({ version });
    });
  }
}

export default {
  async fetch(request, env) {
    const [arm, action] = new URL(request.url).pathname.slice(1).split("/");
    if (action === "available") return result({ available: Boolean(shortcut) });
    if (request.headers.get("authorization") !== "Bearer fixture") return result({ error: "forbidden" }, 403);
    if (!["independent", "summary", "refresh"].includes(action)) return result({ error: "not found" }, 404);
    const direct = arm === "candidate" && shortcut?.(action, publicProbe);
    if (direct) return direct;

    const object = env.CATALOG.get(env.CATALOG.idFromName(arm));
    const response = object.fetch(request);
    await env.RECORDER.fetch(`http://fixture.invalid/${arm}/forward/${action}`);
    return response;
  }
};
