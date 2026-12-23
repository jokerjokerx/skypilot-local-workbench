export const practiceUrl = "http://127.0.0.1:39817/skypilot-practice-v1";
const valid = new Set(["enabled","disabled","unavailable"]);
const failure = (status) => ({status});
const liveTab = t => t && Number.isInteger(t.id) && t.id >= 0 && Number.isInteger(t.windowId) &&
  t.windowId >= 0 && t.active === true && t.url === practiceUrl && t.status === "complete" &&
  t.incognito === false && !t.discarded && !t.frozen && !t.pendingUrl;

// The popup owns this one-shot lease. Events are installed BEFORE bind. Removing / switching
// and returning does not reauthorize a lease. No tab ID, document ID, code or URL in the receipt.
export class ReadOnce {
  #adapter; #stale = false; #used = false; #bound = null; #busyBind = false; #offer = null; #sendUsed = false;
  constructor(adapter) { this.#adapter = adapter; }
  invalidate() { this.#stale = true; this.#offer = null; }
  concernsTab(id) { return !this.#bound || this.#bound.id === id; }
  concernsWindow(id) { return !this.#bound || this.#bound.windowId === id; }
  async bind() {
    if (this.#stale || this.#bound || this.#busyBind) return false;
    this.#busyBind = true;
    try {
      const t = await this.#adapter.current();
      if (this.#stale || !liveTab(t)) { this.invalidate(); return false; }
      this.#bound = {id:t.id, windowId:t.windowId};
      return true;
    } catch { this.invalidate(); return false; }
  }
  async #current() {
    if (this.#stale || !this.#bound) return false;
    const t = await this.#adapter.current();
    return !this.#stale && liveTab(t) && this.#bound.id === t.id && this.#bound.windowId === t.windowId;
  }
  async inspect(code) {
    if (this.#used || this.#stale || !this.#bound) return failure("STALE");
    this.#used = true;
    if (typeof code !== "string" || !/^[A-F0-9]{16}$/.test(code)) return failure("REFUSED");
    try {
      if (!await this.#current()) return failure("STALE");
      const first = await this.#adapter.inject(this.#bound.id, undefined, code, "probe");
      if (first?.length !== 1 || first[0].frameId !== 0 || typeof first[0].result !== "string" || !/^[A-F0-9]{16}$/.test(first[0].result)) return failure("REFUSED");
      const doc = first[0].documentId;
      if (typeof doc !== "string" || !doc.length || doc.length > 128 || !await this.#current()) return failure("STALE");
      const second = await this.#adapter.inject(this.#bound.id, doc, code, "read");
      if (second?.length !== 1 || second[0].frameId !== 0 || second[0].documentId !== doc) return failure("STALE");
      const payload = second[0].result;
      if (!payload || Object.keys(payload).sort().join(",") !== "run,states" || payload.run !== first[0].result) return failure("REFUSED");
      const s = payload.states;
      if (!Array.isArray(s) || s.length !== 3 || ![0,1,2].every(i=>valid.has(s[i]))) return failure("REFUSED");
      if (!await this.#current()) return failure("STALE");
      this.#offer = {doc,code,run:payload.run,states:[...s]};
      return {status:"OK", receipt:{schema:"skypilot.practice.v1",run:payload.run,inventory:s[0],report:s[1],filter:s[2]}};
    } catch { return failure("REFUSED"); }
  }
  async send() {
    if (this.#sendUsed || this.#stale || !this.#bound || !this.#offer) return failure("STALE");
    this.#sendUsed = true;
    const {doc,code,run,states} = this.#offer;
    this.#offer = null;
    let dispatched = false;
    try {
      if (!await this.#current()) return failure("STALE");
      dispatched = true;
      const reply = await this.#adapter.inject(this.#bound.id,doc,code,"send",{run,states});
      if (!await this.#current()) return failure("UNCONFIRMED");
      if (reply?.length !== 1 || reply[0].frameId !== 0 || reply[0].documentId !== doc) return failure("UNCONFIRMED");
      if (reply[0].result === "accepted") return {status:"SENT"};
      return failure(reply[0].result === "refused" ? "REFUSED" : "UNCONFIRMED");
    } catch {return failure(dispatched?"UNCONFIRMED":"STALE");}
  }
}
