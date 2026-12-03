export const readCombined = {
  batch(stub, scope, fields, work) {
    work.direct += 1;
    return stub.readBatch(scope, fields);
  },

  async view(stub, scope, fields, work) {
    work.direct += 1;
    const handle = await stub.openView(scope);
    try {
      const values = [];
      for (const field of fields) {
        work.nested += 1;
        values.push(await handle.read(field));
      }
      return values;
    } finally {
      handle[Symbol.dispose]();
      work.released += 1;
    }
  },
};
