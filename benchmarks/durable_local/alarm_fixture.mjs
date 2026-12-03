import { DurableObject } from "cloudflare:workers";
import { schedule } from "./alarm_candidate.mjs";

export class AlarmSchedule extends DurableObject {
  constructor(ctx, env) {
    super(ctx, env);
    this.instance = crypto.randomUUID();
  }

  async plan(time, guarded) {
    const storage = this.ctx.storage;
    let reads = 0;
    let writes = 0;
    const get = () => {
      reads += 1;
      return storage.getAlarm();
    };
    const set = () => {
      writes += 1;
      return storage.setAlarm(time);
    };
    if (guarded) {
      await schedule(this.ctx, time, get, set);
    } else {
      await set();
    }
    return { reads, writes };
  }

  async state() {
    return { time: await this.ctx.storage.getAlarm(), instance: this.instance };
  }

  async clear() {
    await this.ctx.storage.deleteAlarm();
  }

  async alarm() {}
}

export default {
  async fetch(request, env) {
    const { name, guarded, commands, parallel } = await request.json();
    if (guarded && !schedule) return Response.json(null);

    const stub = env.CLOCK.get(env.CLOCK.idFromName(name));
    const states = [];
    let reads = 0;
    let writes = 0;
    const apply = async (time) => {
      if (time === null) {
        await stub.clear();
        return;
      }
      const work = await stub.plan(time, guarded);
      reads += work.reads;
      writes += work.writes;
    };
    if (parallel) {
      await Promise.all(commands.map(apply));
      states.push(await stub.state());
    } else {
      for (const time of commands) {
        await apply(time);
        states.push(await stub.state());
      }
    }
    return Response.json({ reads, writes, states });
  }
};
