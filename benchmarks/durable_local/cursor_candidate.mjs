export function boundedCursor(sql, statement, values, pageSize) {
  return sql.exec(`${statement} LIMIT ?`, ...values, pageSize + 1);
}
