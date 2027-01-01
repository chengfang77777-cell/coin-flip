import { initPhysics, TossSim } from "./sim.ts";
import { makePlan } from "./plan.ts";
import { STRIDE, type TossPlan } from "./spec.ts";

export interface TossRequest {
  id: number;
  plan: TossPlan;
  power: number;
}

export type WorkerMessage =
  | { type: "ready" }
  | { type: "chunk"; id: number; frames: Float32Array; length: number; events: Float32Array }
  | { type: "done"; id: number; up: Float32Array }
  | { type: "error"; id: number; message: string };

const CHUNK = 24;
const post = (message: WorkerMessage, transfer: Transferable[] = []): void => self.postMessage(message, { transfer });

function run({ id, plan, power }: TossRequest): void {
  const sim = new TossSim(plan, power);
  let more = true;
  while (more) {
    const frames = new Float32Array(CHUNK * sim.count * STRIDE);
    let length = 0;
    while (length < CHUNK && more) {
      more = sim.advance(frames, length * sim.count * STRIDE);
      length++;
    }
    const events = Float32Array.from(sim.events);
    sim.events.length = 0;
    post({ type: "chunk", id, frames, length, events }, [frames.buffer, events.buffer]);
  }
  const up = sim.up();
  sim.free();
  post({ type: "done", id, up }, [up.buffer]);
}

self.onmessage = (e: MessageEvent<TossRequest>): void => {
  void initPhysics()
    .then(() => run(e.data))
    .catch((err: unknown) => post({ type: "error", id: e.data.id, message: String(err) }));
};

void initPhysics().then(() => {
  // 预热：先空跑一小段，让 WASM 完成编译，首次投掷不卡
  const warm = new TossSim(makePlan(3, 2), 0.3);
  const scratch = new Float32Array(5 * STRIDE);
  for (let i = 0; i < 90 && warm.advance(scratch, 0); i++);
  warm.free();
  post({ type: "ready" });
});
