import { DurableObject } from "cloudflare:workers";
import { boundedCursor } from "./cursor_candidate.mjs";

const TABLE = "CREATE TABLE tasks (id INTEGER PRIMARY KEY, category TEXT NOT NULL, priority INTEGER NOT NULL)";
const SEED = `
  WITH RECURSIVE sequence(i) AS (
    SELECT 1 UNION ALL SELECT i + 1 FROM sequence WHERE i < 10011
  )
  INSERT INTO tasks
  SELECT i, CASE WHEN i <= 10000 THEN 'dense' WHEN i <= 10005 THEN 'five' ELSE 'six' END, (i * 17) % 11
  FROM sequence
`;
const INDEX = "CREATE INDEX ordered_tasks ON tasks (category, priority, id)";
const BY_CATEGORY = "SELECT id FROM tasks WHERE category = ? ORDER BY priority, id";
const BY_PRIMARY_KEY = "SELECT id FROM tasks WHERE id > ? ORDER BY id";
const PAGE_SIZE = 5;

function capture(sql, create, statement, values) {
  const cursor = create(sql, statement, values, PAGE_SIZE);
  const initial = cursor.rowsRead;
  const rows = cursor.toArray();
  return { items: rows.slice(0, PAGE_SIZE).map(({ id }) => id), has_more: rows.length > PAGE_SIZE,
    initial, reads: cursor.rowsRead, writes: cursor.rowsWritten, yielded: rows.length };
}

function fullCursor(sql, statement, values) {
  return sql.exec(statement, ...values);
}

export class CursorStudy extends DurableObject {
  run(arm) {
    if (arm !== "baseline" && !boundedCursor) return null;

    const sql = this.ctx.storage.sql;
    sql.exec(TABLE).toArray();
    sql.exec(SEED).toArray();
    const loaded = sql.databaseSize;
    if (arm === "indexed") sql.exec(INDEX).toArray();
    const size = sql.databaseSize;
    const create = arm === "baseline" ? fullCursor : boundedCursor;
    const categories = ["dense", "five", "six", "empty"].map((kind) => [kind, capture(sql, create, BY_CATEGORY, [kind])]);
    const primary = capture(sql, create, BY_PRIMARY_KEY, [0]);
    const rowWrite = sql.exec("INSERT INTO tasks VALUES (10012, 'dense', 0)");
    rowWrite.toArray();
    return { cases: Object.fromEntries([...categories, ["primary", primary]]), size, loaded,
      insert_writes: rowWrite.rowsWritten };
  }
}

export default {
  async fetch(request, env) {
    const { arm } = await request.json();
    const study = env.TABLES.get(env.TABLES.idFromName(arm));
    return Response.json(await study.run(arm));
  }
};
