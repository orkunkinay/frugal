import { AlarmSchedule } from "./alarm_fixture.mjs";
import { makeScheduler } from "./alarm_memo_candidate.mjs";

export class ObservedAlarm extends AlarmSchedule {
  async alarm() {
    const runs = await this.ctx.storage.get("runs") ?? 0;
    await this.ctx.storage.put("runs", runs + 1);
  }

  async observation() {
    return { ...await this.state(), runs: await this.ctx.storage.get("runs") ?? 0 };
  }
}

export class MemoAlarm extends ObservedAlarm {
  scheduler = makeScheduler?.(this.ctx);

  plan(time) {
    return this.scheduler.plan(time);
  }

  async clear() {
    await this.scheduler.clear();
  }

  async alarm() {
    this.scheduler.forget();
    await super.alarm();
  }
}

export default {
  async fetch(request, env) {
    const { variant, name, times, parallel } = await request.json();
    if (variant === "memo" && !makeScheduler) return Response.json(null);
    const namespace = variant === "memo" ? env.MEMO : env.OBSERVED;
    const stub = namespace.get(namespace.idFromName(name));
    const apply = (time) => time === null ? stub.clear() : stub.plan(time, true);
    const operations = [];
    const states = [];
    if (parallel) {
      operations.push(...await Promise.all(times.map(apply)));
      states.push(await stub.observation());
    } else {
      for (const time of times) {
        operations.push(await apply(time));
        states.push(await stub.observation());
      }
    }
    return Response.json({
      reads: operations.reduce((total, row) => total + (row?.reads ?? 0), 0),
      writes: operations.reduce((total, row) => total + (row?.writes ?? 0), 0),
      states,
      final: await stub.observation(),
    });
  }
};
