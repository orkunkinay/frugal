import { createRequire } from "node:module";
import { resolve } from "node:path";
import { mock } from "node:test";

const require = createRequire(resolve(process.env.FRUGAL_SUPABASE_NODE_ROOT, "package.json"));
const { RealtimeClient } = require("@supabase/realtime-js");

const token = [JSON.stringify({alg:"TEST"}),JSON.stringify({role:"authenticated",exp:2500000000}),"test-only"]
  .map(text => Buffer.from(text).toString("base64url")).join(".");

function hub(fixture) {
  const active = new Set();
  const counts = {peak:0, publisher_opens:0, sends:0, user_deliveries:0, publisher_deliveries:0, rest:0};
  function publish(topic, isPrivate, payload, initiator = undefined) {
    counts.sends++;
    for (const connection of active) {
      const options = connection.topics.get(topic);
      if (!options || options.private !== isPrivate || (connection === initiator && !options.broadcast.self)) continue;
      counts[connection.role === "publisher" ? "publisher_deliveries" : "user_deliveries"]++;
      connection.reply({ topic, ref: null, event:"broadcast", payload });
    }
  }
  function client(role) {
    class Transport {
      readyState = 0;
      bufferedAmount = 0;
      topics = new Map();
      role = role;
      constructor() {
        queueMicrotask(() => {
          this.readyState = 1;
          active.add(this);
          counts.peak = Math.max(counts.peak, active.size);
          if (role === "publisher") counts.publisher_opens++;
          this.onopen?.();
        });
      }
      send(raw) {
        const frame = JSON.parse(raw);
        let status = "ok";
        if (frame.event === "phx_join") {
          if (frame.payload.config.private && frame.payload.access_token !== token) status = "error";
          if (status === "ok") this.topics.set(frame.topic, frame.payload.config);
        } else if (frame.event === "phx_leave") {
          this.topics.delete(frame.topic);
        } else if (frame.event === "broadcast") {
          const config = this.topics.get(frame.topic);
          if (!config || fixture.deny) status = "error";
          else publish(frame.topic, config.private, frame.payload, this);
        }
        this.reply({topic:frame.topic, event:"phx_reply", ref:frame.ref, payload:{status,response:{}}});
      }
      reply(frame) {
        queueMicrotask(() => this.onmessage?.({data:JSON.stringify(frame)}));
      }
      close(code = 1000, reason = "finished") {
        this.readyState = 3;
        active.delete(this);
        this.onclose?.({code, reason, wasClean:true});
      }
    }
    return new RealtimeClient("wss://fixture.invalid/realtime/v1", {
      params:{apikey:"test-only"}, transport:Transport, vsn:"1.0.0", timeout:250, disconnectOnEmptyChannelsAfterMs:0,
      fetch:async (input, init) => {
        counts.rest++;
        const url = new URL(input);
        if (url.hostname !== "fixture.invalid" || init.method !== "POST") throw Error("unexpected request");
        const match = url.pathname.match(/\/api\/broadcast\/([^/]+)\/events\/([^/]+)$/);
        if (!match) throw Error("unexpected path " + url.pathname);
        const topic = "realtime:" + decodeURIComponent(match[1]);
        const event = decodeURIComponent(match[2]);
        const isPrivate = url.searchParams.get("private") === "true";
        if (isPrivate && new Headers(init.headers).get("authorization") !== "Bearer " + token) {
          return Response.json({error:"fixture forbidden"}, {status:403});
        }
        if (fixture.deny) return Response.json({error:"fixture forbidden"}, {status:403});
        if (fixture.throttle) return Response.json({error:"fixture rate limit"}, {status:429});
        publish(topic, isPrivate, {type:"broadcast", event, payload:JSON.parse(init.body)});
        return new Response(null,{status:202});
      },
    });
  }
  return { client, counts, active };
}

async function join(channel) {
  return new Promise((resolve, reject) => {
    channel.subscribe((status) => {
      if (status === "SUBSCRIBED") resolve();
      if (status === "CHANNEL_ERROR" || status === "TIMED_OUT") reject(Error(status));
    });
  });
}

const FIXTURES = {
  "send-only-private": { publishers:3, private:true },
  "public-send-only": { publishers:3, private:false },
  "required-subscriber": { publishers:3, private:true, subscriber:0 },
  "one-publisher": { publishers:1, private:true },
  "forbidden": { publishers:3, private:true, deny:true },
  "http-throttled": { publishers:3, private:true, throttle:true },
  "visibility-isolation": { publishers:3, private:true, opposite:true },
  "already-rest": { publishers:3, private:true, alwaysRest:true },
};

async function exercise(fixture, mode) {
  const {client, counts, active} = hub(fixture);
  const workers = [];
  const publishers = [];
  const consumers = [[],[]];
  const inbound = [];
  const receipts = [];
  try {
    for (let index = 0; index < 2; index++) {
      const viewer = client("viewer");
      workers.push(viewer);
      await viewer.setAuth(token);
      const isPrivate = fixture.opposite && index === 1 ? !fixture.private : fixture.private;
      const room = viewer.channel("topic", {config:{private:isPrivate}});
      await join(room.on("broadcast", {event:"update"}, data => consumers[index].push(data.payload.revision)));
    }
    for (let index = 0; index < fixture.publishers; index++) {
      const worker = client("publisher");
      workers.push(worker);
      await worker.setAuth(token);
      const channel = worker.channel("topic", {config:{private:fixture.private, broadcast:{ack:true}}});
      const required = index === fixture.subscriber;
      if (required) channel.on("broadcast", {event:"update"}, data => inbound.push(data.payload.revision));
      const useSocket = required || (mode === "ws" && !fixture.alwaysRest);
      if (useSocket) await join(channel);
      publishers.push({channel, useSocket});
    }
    for (const [index, {channel, useSocket}] of publishers.entries()) {
      const payload = {revision:index+1};
      if (useSocket) {
        receipts.push(await channel.send({type:"broadcast", event:"update", payload}) === "ok");
      } else {
        try {
          receipts.push((await channel.httpSend("update", payload)).success === true);
        } catch (error) {
          if (error.message !== "fixture forbidden" && error.message !== "fixture rate limit") throw error;
          receipts.push(false);
        }
      }
    }
  } finally {
    for (const worker of workers) await worker.removeAllChannels();
  }
  return {...counts, consumers, inbound, receipts, retained:workers.reduce((sum, worker) => sum + worker.getChannels().length,0),
    active_after_cleanup:active.size};
}

const mode = process.argv[2];
if (!["ws", "rest"].includes(mode)) throw new Error("choose a known publisher strategy");
const report = {};
mock.timers.enable({apis:["setTimeout"]});
try {
  for (const [name, fixture] of Object.entries(FIXTURES)) report[name] = await exercise(fixture, mode);
  mock.timers.tick(10000);
} finally {
  mock.timers.reset();
}
process.stdout.write(JSON.stringify(report));
