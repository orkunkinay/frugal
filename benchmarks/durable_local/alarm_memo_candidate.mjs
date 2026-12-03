export function makeScheduler(ctx) {
  let timestamp;
  const forget = () => { timestamp = undefined; };

  return {
    plan(time) {
      return ctx.blockConcurrencyWhile(async () => {
        let reads = 0;
        if (timestamp === undefined || (timestamp !== null && timestamp <= Date.now())) {
          forget();
          timestamp = await ctx.storage.getAlarm();
          reads = 1;
        }
        if (timestamp === time) return { reads, writes: 0 };
        forget();
        await ctx.storage.setAlarm(time);
        timestamp = time;
        return { reads, writes: 1 };
      });
    },
    clear() {
      return ctx.blockConcurrencyWhile(async () => {
        forget();
        await ctx.storage.deleteAlarm();
        timestamp = null;
      });
    },
    forget,
  };
}
