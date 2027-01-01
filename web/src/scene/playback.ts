import { EVENT_STRIDE, FRAME_DT, STRIDE } from "../core/spec.ts";

const PATH_STEPS = 6;

/** 接收物理线程流式送来的轨迹，按任意刷新率插值播放。 */
export class Playback {
  time = 0;
  complete = false;
  private readonly count: number;
  private readonly frames: { data: Float32Array; length: number; start: number }[] = [];
  private total = 1;
  private readonly events: number[] = [];
  private eventCursor = 0;

  constructor(first: Float32Array, count: number) {
    this.count = count;
    this.frames.push({ data: first, length: 1, start: 0 });
  }

  append(data: Float32Array, length: number, events: Float32Array): void {
    this.frames.push({ data, length, start: this.total });
    this.total += length;
    for (const v of events) this.events.push(v);
  }

  get available(): number {
    return (this.total - 1) * FRAME_DT;
  }

  get finished(): boolean {
    return this.complete && this.time >= this.available - 1e-6;
  }

  private cursor = 0;
  private locate(index: number): { data: Float32Array; offset: number } {
    while (this.cursor > 0 && this.frames[this.cursor].start > index) this.cursor--;
    while (this.frames[this.cursor].start + this.frames[this.cursor].length <= index) this.cursor++;
    const f = this.frames[this.cursor];
    return { data: f.data, offset: (index - f.start) * this.count * STRIDE };
  }

  /** 前进 dt 秒并写出插值姿态；数据没跟上时原地等待，不外推。 */
  step(dt: number, out: Float32Array, onEvent: (kind: number, impulse: number, x: number) => void): void {
    this.time = Math.min(this.time + dt, this.available);
    const f = this.time / FRAME_DT;
    const i = Math.min(Math.floor(f), this.total - 1);
    const t = f - i;
    const a = this.locate(i);
    const b = this.locate(Math.min(i + 1, this.total - 1));
    for (let c = 0; c < this.count; c++) {
      const o = c * STRIDE;
      const p = a.offset + o;
      const q = b.offset + o;
      for (let k = 0; k < 3; k++) out[o + k] = a.data[p + k] + (b.data[q + k] - a.data[p + k]) * t;
      let dot = 0;
      for (let k = 3; k < 7; k++) dot += a.data[p + k] * b.data[q + k];
      const s = dot < 0 ? -1 : 1;
      let len = 0;
      for (let k = 3; k < 7; k++) {
        const v = a.data[p + k] + (b.data[q + k] * s - a.data[p + k]) * t;
        out[o + k] = v;
        len += v * v;
      }
      len = Math.sqrt(len);
      for (let k = 3; k < 7; k++) out[o + k] /= len;
    }
    while (this.eventCursor < this.events.length && this.events[this.eventCursor] <= this.time) {
      const e = this.eventCursor;
      onEvent(this.events[e + 1], this.events[e + 2], this.events[e + 3]);
      this.eventCursor += EVENT_STRIDE;
    }
  }

  /** 从现在到 seconds 秒后，隔一段取一次各物体的位置 */
  path(seconds: number): Float32Array[] {
    const keep = this.cursor;
    const out: Float32Array[] = [];
    for (let k = 0; k <= PATH_STEPS; k++) {
      const index = Math.min(this.total - 1, Math.floor((this.time + (seconds * k) / PATH_STEPS) / FRAME_DT));
      const { data, offset } = this.locate(index);
      out.push(data.subarray(offset, offset + this.count * STRIDE));
    }
    this.cursor = keep;
    return out;
  }

  /** 稍后时刻的整体位置（平均 x、z 与偏高处的高度），给镜头提前量，抵消跟随滞后 */
  ahead(seconds: number): { x: number; y: number; z: number } {
    const index = Math.min(this.total - 1, Math.floor((this.time + seconds) / FRAME_DT));
    const keep = this.cursor;
    const { data, offset } = this.locate(index);
    this.cursor = keep;
    let [x, y, z, top] = [0, 0, 0, 0];
    for (let i = 0; i < this.count; i++) {
      const o = offset + i * STRIDE;
      x += data[o];
      y += data[o + 1];
      z += data[o + 2];
      top = Math.max(top, data[o + 1]);
    }
    return { x: x / this.count, y: (y / this.count) * 0.4 + top * 0.6, z: z / this.count };
  }
}
