const sizes = [5, 50, 95];
const variants = ["unindexed", "full", "partial"];
const fullIndex = "CREATE INDEX listing_idx ON listings(status, tenant, id DESC)";
const seedSql = `
  WITH RECURSIVE sequence(id) AS (
    VALUES(1) UNION ALL SELECT id + 1 FROM sequence WHERE id < 6000
  )
  INSERT INTO listings
  SELECT id, id % 17, CASE WHEN id % 100 < ? THEN 'active' ELSE 'archive' END, (id * 29) % 997
  FROM sequence
`;
const insertSql = `
  WITH RECURSIVE sequence(id) AS (
    SELECT ? UNION ALL SELECT id + 1 FROM sequence WHERE id < ?
  )
  INSERT INTO listings SELECT id, id % 17, ?, (id * 29) % 997 FROM sequence
`;
const listingSql = "SELECT id, score FROM listings WHERE tenant = ? AND status = ?";
const activeListingSql = "SELECT id, score FROM listings WHERE tenant = ? AND status = 'active'";
const orderedListing = " ORDER BY id DESC LIMIT 30";

async function digest(data) {
  const bytes = new TextEncoder().encode(JSON.stringify(data));
  const hash = await crypto.subtle.digest("SHA-256", bytes);
  return Array.from(new Uint8Array(hash), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

async function exercise(db, activePercent, indexSql) {
  const stage = {};
  const results = {};

  async function run(name, sql, ...args) {
    const result = await db.prepare(sql).bind(...args).run();
    const { rows_read: reads, rows_written: writes, size_after: bytes } = result.meta;
    if (!result.success || ![reads, writes, bytes].every(Number.isSafeInteger)) {
      throw new Error("D1 statement did not return whole resource counters");
    }
    const counts = stage[name] ??= { reads: 0, writes: 0, bytes: 0, statements: 0 };
    counts.reads += reads;
    counts.writes += writes;
    counts.bytes = bytes;
    counts.statements += 1;
    if (name !== "migration") {
      (results[name] ??= []).push(result.results);
    }
  }

  await run("seed", "CREATE TABLE listings (id INTEGER PRIMARY KEY, tenant INTEGER NOT NULL, status TEXT NOT NULL, score INTEGER NOT NULL)");
  await run("seed", seedSql, activePercent);
  if (indexSql) await run("migration", indexSql);
  for (const tenant of [3, 5, 8]) {
    await run("active_listing", activeListingSql + orderedListing, tenant);
    await run("archive_listing", listingSql + orderedListing, tenant, "archive");
  }
  await run("archive_ingest", insertSql, 6001, 6096, "archive");
  await run("active_ingest", insertSql, 6097, 6160, "active");
  await run("lifecycle", "UPDATE listings SET status = 'active' WHERE id BETWEEN 6001 AND 6004");
  await run("lifecycle", "UPDATE listings SET status = 'archive' WHERE id BETWEEN 6097 AND 6100");
  await run("lifecycle", "UPDATE listings SET score = score + 1 WHERE id BETWEEN 6101 AND 6104");
  await run("final_state", "SELECT id, tenant, status, score FROM listings ORDER BY id");
  return {
    stage,
    outputs: await digest(results),
    final_rows: results.final_state[0].length,
    active_rows: results.active_listing.map((rows) => rows.length),
    archive_rows: results.archive_listing.map((rows) => rows.length)
  };
}

export default {
  async fetch(_request, env) {
    const rows = {};
    for (const ratio of sizes) {
      const group = rows[String(ratio)] = {};
      for (const variant of variants) {
        if (variant === "partial" && !env.PARTIAL_INDEX_SQL) {
          group[variant] = null;
          continue;
        }
        const sql = variant === "full" ? fullIndex : variant === "partial" ? env.PARTIAL_INDEX_SQL : "";
        group[variant] = await exercise(env[`DB_${ratio}_${variant}`], ratio, sql);
      }
    }
    return Response.json(rows);
  }
};
