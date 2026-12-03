import { spawn } from "node:child_process";
import { createHash } from "node:crypto";
import { copyFile, mkdir, mkdtemp, readFile, rm, symlink, writeFile } from "node:fs/promises";
import { createServer } from "node:http";
import { tmpdir } from "node:os";
import { join } from "node:path";

const dependencies = process.env.FRUGAL_NEXT_BUILD_ROOT;
const next = join(dependencies, "node_modules/next/dist/bin/next");
const catalog = { east: ["apple", "pear"], north: ["beet", "kale", "mint"], west: ["cherry"] };
const expected = Object.entries(catalog).flatMap(([group, items]) => items.map((item) => ({ group, item })));
const baseRoute = "/collections/";
const mode = process.argv[2];

const fullLayout = `
import { catalog } from '../../../catalog.mjs';
export async function generateStaticParams() {
  const groups = await catalog('/groups');
  return groups.map(group => ({ group }));
}
export default function Collection({ children }) { return children; }
`;
const readCatalog = "import { catalog } from '../../../../catalog.mjs';";
const itemParams = `
export async function generateStaticParams({ params }) {
  const items = await catalog('/items/' + params.group);
  return items.map(item => ({ item }));
}
`;
const snapshotParams = `
export async function generateStaticParams() {
  return catalog('/publication');
}
`;
const render = `
export const dynamicParams = false;
export default async function Page({ params }) {
  const { group, item } = await params;
  return <main data-entry={group + ':' + item}><h1>{item}</h1></main>;
}
`;
const rootLayout = "export default function Root({children}) {return <html lang='en'><body>{children}</body></html>;}";

function build(cwd) {
  return new Promise((resolve, reject) => {
    const child = spawn(process.execPath, [next, "build", "--webpack"], {
      cwd,
      stdio: ["ignore", "pipe", "pipe"],
      env: { ...process.env, NEXT_TELEMETRY_DISABLED: "1" },
      detached: process.platform !== "win32"
    });
    let output = "";
    const capture = (chunk) => { output = (output + chunk).slice(-16_384); };
    child.stdout.on("data", capture);
    child.stderr.on("data", capture);
    const clock = setTimeout(() => {
      if (process.platform === "win32") child.kill("SIGKILL");
      else {
        try {
          process.kill(-child.pid, "SIGKILL");
        } catch (error) {
          if (error.code !== "ESRCH") reject(error);
        }
      }
      reject(new Error("Local Next.js build exceeded 45 seconds"));
    }, 45_000);
    child.on("error", (error) => {
      clearTimeout(clock);
      reject(error);
    });
    child.on("close", (exit) => {
      clearTimeout(clock);
      resolve({ exit, output });
    });
  });
}

async function project(root, server, useSnapshot) {
  const folder = join(root, "app/collections/[group]/[item]");
  await mkdir(folder, { recursive: true });
  await symlink(join(dependencies, "node_modules"), join(root, "node_modules"), "junction");
  await copyFile(join(dependencies, "package.json"), join(root, "package.json"));
  await writeFile(join(root, "next.config.mjs"), "export default {output: 'export', experimental: {cpus: 2}};\n");
  await writeFile(join(root, "app/layout.js"), rootLayout);
  await writeFile(join(root, "catalog.mjs"), `
export async function catalog(path) {
  const response = await fetch("http://127.0.0.1:${server.address().port}" + path, { cache: 'force-cache' });
  if (!response.ok) throw new Error("Fixture catalog request failed");
  return response.json();
}
`);
  if (!useSnapshot) await writeFile(join(folder, "../layout.js"), fullLayout);
  await writeFile(join(folder, "page.js"), readCatalog + (useSnapshot ? snapshotParams : itemParams) + render);
}

async function inspect(root) {
  const manifest = JSON.parse(await readFile(join(root, ".next/prerender-manifest.json"), "utf8"));
  const routes = Object.keys(manifest.routes).filter((path) => path.startsWith(baseRoute)).sort();
  const contents = await Promise.all(routes.map(async (path) => {
    const [group, item] = path.slice(baseRoute.length).split("/");
    const body = await readFile(join(root, "out", path.slice(1) + ".html"), "utf8");
    return [path, body.includes(`data-entry="${group}:${item}"`) && body.includes(`<h1>${item}</h1>`)];
  }));
  return {
    paths: routes, page_content_preserved: contents.every(([, present]) => present),
    content_hash: createHash("sha256").update(JSON.stringify(contents)).digest("hex"),
    fallback: manifest.dynamicRoutes["/collections/[group]/[item]"]?.fallback ?? null
  };
}

async function exercise(name) {
  const useSnapshot = mode === "snapshot";
  const groups = name === "empty-group" ? { ...catalog, unlisted: [] } : catalog;
  const publication = name === "truncated-publication" ? expected.slice(0, -1) : expected;
  const calls = [];
  const server = createServer((request, response) => {
    const path = request.url;
    const payload = path === "/groups" ? Object.keys(groups)
      : path === "/publication" ? publication
      : path.startsWith("/items/") ? groups[path.slice(7)] : null;
    if (!payload) {
      response.writeHead(404).end();
      return;
    }
    const body = JSON.stringify(payload);
    calls.push({ path, body_bytes: Buffer.byteLength(body) });
    response.writeHead(200, { "Content-Type": "application/json" }).end(body);
  });
  const root = await mkdtemp(join(tmpdir(), "frugal-next-route-"));
  try {
    await new Promise((resolve, reject) => server.once("error", reject).listen(0, "127.0.0.1", resolve));
    await project(root, server, useSnapshot);
    const { exit, output } = await build(root);
    if (exit !== 0) {
      if (name !== "empty-group" || !output.includes("returned an empty array")) {
        throw new Error(`Fixture build did not finish as expected: ${output.slice(-1600)}`);
      }
      return { calls, build_ok: false, failure: "empty-child-parameter-list" };
    }
    return { calls, build_ok: true, ...(await inspect(root)) };
  } finally {
    server.close();
    await rm(root, { recursive: true, force: true });
  }
}

if (!["top-down", "snapshot"].includes(mode)) throw new Error("Unsupported fixture mode");
const rows = { catalog: await exercise("catalog"), "empty-group": await exercise("empty-group") };
// The source is unchanged for the top-down arm. Only the snapshot can be truncated.
rows["truncated-publication"] = mode === "snapshot" ? await exercise("truncated-publication") : rows.catalog;
process.stdout.write(JSON.stringify(rows));
