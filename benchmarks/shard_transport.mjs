import { createHash } from "node:crypto";
import http from "node:http";
import http2 from "node:http2";

const [encoding, operation, scenario] = process.argv.slice(2);
const groups = Array.from({ length: 8 }, (_, i) => `collection-${i}`);
const changed = scenario === "one-change" ? 1 : scenario === "all-changed" ? groups.length : 0;
const old = Object.fromEntries(groups.map((group) => [group, entries(group, 1)]));
const current = Object.fromEntries(groups.map((group, i) => [group, entries(group, i < changed ? 2 : 1)]));
const generation = changed ? "edition-2" : "edition-1";
const fullTags = scenario !== "short-tags";
const json = (value) => Buffer.from(JSON.stringify(value));
const hash = (buffer) => createHash("sha256").update(buffer).digest("hex");
const tag = (body) => '"' + hash(body) + '"';
const groupTag = (group, body, latest) => (
  fullTags ? tag(body) : '"' + group.slice(-1) + (latest && groups.indexOf(group) < changed ? "-2" : "-1") + '"'
);
const index = json({ generation, groups });
const manifestFor = (data, revision) => json({
  generation: revision,
  groups: Object.fromEntries(groups.map((group) => [group, hash(data[group])]))
});
const manifest = manifestFor(current, generation);
const previousManifest = manifestFor(old, "edition-1");
const cachedManifest = scenario === "damaged-manifest" ? previousManifest.subarray(0, -2) : previousManifest;
const previousValidator = tag(previousManifest);
const allowed = "public-test";
const empty = Buffer.alloc(0);

function entries(group, version) {
  return Buffer.from(JSON.stringify(Array.from({ length: 18 }, (_, i) => `${group}-item-${i}-${version}`)));
}

function response(path, headers) {
  if (path === "/handshake") return [200, json([]), null];
  if (headers["x-scope"] !== allowed) return [403, empty, null];
  if (path === "/index") return [200, index, null];
  if (path === "/manifest") {
    const opaque = tag(manifest);
    return headers["if-none-match"] === opaque ? [304, empty, opaque] : [200, manifest, opaque];
  }
  const group = path.slice("/group/".length);
  const body = current[group];
  if (!body || headers["x-generation"] !== generation) return [409, empty, null];
  const opaque = groupTag(group, body, true);
  return headers["if-none-match"] === opaque ? [304, empty, opaque] : [200, body, opaque];
}

function fields(status, body, opaque) {
  const headers = { "cache-control": "private, must-revalidate", "content-type": "application/json",
    date: "Thu, 03 Dec 2026 08:40:00 GMT" };
  if (status !== 304) headers["content-length"] = String(body.length);
  if (opaque) headers.etag = opaque;
  return headers;
}

function receive(stream, headers, status, resolve, reject) {
  const chunks = [];
  stream.on("data", (item) => chunks.push(item));
  stream.on("error", reject);
  stream.on("end", () => {
    const body = Buffer.concat(chunks);
    if (status === 304 && (body.length || headers["content-length"] !== undefined)) {
      reject(new Error("A fixture 304 carried a body or Content-Length"));
    } else {
      resolve({ status, body });
    }
  });
}

async function connection() {
  let socket, request, close;
  const server = encoding === "h2" ? http2.createServer() : http.createServer();
  if (encoding === "h2") {
    server.on("session", (session) => { socket = session.socket; });
    server.on("stream", (stream, input) => {
      const [status, body, opaque] = response(input[":path"], input);
      stream.respond({ ":status": status, ...fields(status, body, opaque) }, { endStream: status === 304 });
      if (status !== 304) stream.end(body);
    });
  } else {
    server.on("connection", (active) => { socket = active; });
    server.on("request", (input, output) => {
      const [status, body, opaque] = response(input.url, input.headers);
      output.writeHead(status, fields(status, body, opaque));
      output.end(body);
    });
  }
  await new Promise((ready, fail) => server.once("error", fail).listen(0, "127.0.0.1", ready));
  const url = `http://127.0.0.1:${server.address().port}`;
  if (encoding === "h2") {
    const session = http2.connect(url);
    request = (path, headers) => new Promise((resolve, reject) => {
      const stream = session.request({ ":path": path, ...headers });
      stream.once("error", reject);
      stream.on("response", (reply) => receive(stream, reply, reply[":status"], resolve, reject));
    });
    close = () => session.close();
  } else {
    const agent = new http.Agent({ keepAlive: true, maxSockets: 1 });
    request = (path, headers) => new Promise((resolve, reject) => {
      const client = http.get(url + path, { agent, headers }, (reply) =>
        receive(reply, reply.headers, reply.statusCode, resolve, reject));
      client.once("error", reject);
    });
    close = () => agent.destroy();
  }
  return { request, socket: () => socket, close: () => { close(); server.close(); } };
}

async function run() {
  const transport = await connection();
  try {
    await transport.request("/handshake", {});
    const socket = transport.socket();
    const start = socket.bytesWritten;
    const useManifest = operation !== "conditional-groups";
    const warm = scenario !== "cold";
    const counts = { requests: 0, body_bytes: 0 };
    const acquire = async (path, headers) => {
      counts.requests++;
      const response = await transport.request(path, { "x-scope": allowed, ...headers });
      counts.body_bytes += response.body.length;
      return response;
    };
    const descriptorHeader = operation === "conditional-manifest" && warm && tag(cachedManifest) === previousValidator
      ? { "if-none-match": previousValidator } : {};
    const descriptor = await acquire(useManifest ? "/manifest" : "/index", descriptorHeader);
    const metadata = JSON.parse(descriptor.status === 304 ? cachedManifest : descriptor.body);
    const keys = useManifest ? Object.keys(metadata.groups) : metadata.groups;
    const loaded = {};
    for (const group of keys) {
      if (useManifest && warm && metadata.groups[group] === hash(old[group])) {
        loaded[group] = old[group];
        continue;
      }
      const headers = { "x-generation": metadata.generation };
      if (!useManifest && warm) headers["if-none-match"] = groupTag(group, old[group], false);
      const response = await acquire("/group/" + group, headers);
      if (response.status !== 200 && response.status !== 304) throw new Error("Fixture group returned unexpected status");
      loaded[group] = response.status === 304 ? old[group] : response.body;
      if (useManifest && hash(loaded[group]) !== metadata.groups[group]) throw new Error("Fixture shard digest changed");
    }
    if (socket !== transport.socket()) throw new Error("Fixture changed connections during measurement");
    const matches = JSON.stringify(Object.keys(loaded)) === JSON.stringify(groups) &&
      groups.every((group) => loaded[group].equals(current[group]));
    return { ...counts, descriptor_status: descriptor.status, output_matches: matches,
      response_bytes: socket.bytesWritten - start };
  } finally {
    transport.close();
  }
}

if (!["h1", "h2"].includes(encoding)) throw new Error("Unknown HTTP fixture encoding");
process.stdout.write(JSON.stringify(await run()));
