export function schedule(ctx, time, get, set) {
  return ctx.blockConcurrencyWhile(async () => {
    if (await get() !== time) {
      await set();
    }
  });
}
