// Tiny Standard MIDI File reader and WebAudio player (no dependencies).
// parseMidi(bytes) -> {notes: [{t, dur, pitch, vel, ch}], length}   (times in seconds)
(function (root) {
  function parseMidi(buf) {
    const d = new DataView(buf.buffer || buf, buf.byteOffset || 0, buf.byteLength);
    let p = 0;
    const u32 = () => { const v = d.getUint32(p); p += 4; return v; };
    const u16 = () => { const v = d.getUint16(p); p += 2; return v; };
    const tag = () => { const s = String.fromCharCode(d.getUint8(p), d.getUint8(p + 1), d.getUint8(p + 2), d.getUint8(p + 3)); p += 4; return s; };
    if (tag() !== "MThd") throw new Error("not a MIDI file");
    u32(); u16(); const ntrks = u16(); const div = u16();
    const tempos = [[0, 500000]], raw = [];
    for (let t = 0; t < ntrks; t++) {
      if (tag() !== "MTrk") throw new Error("bad track");
      const end = u32() + p; let tick = 0, run = 0; const on = {};
      const vlq = () => { let v = 0, b; do { b = d.getUint8(p++); v = (v << 7) | (b & 127); } while (b & 128); return v; };
      while (p < end) {
        tick += vlq(); let st = d.getUint8(p);
        if (st < 128) st = run; else { p++; if (st < 240) run = st; }
        if (st === 255) { const type = d.getUint8(p++), len = vlq(); if (type === 81) tempos.push([tick, (d.getUint8(p) << 16) | (d.getUint8(p + 1) << 8) | d.getUint8(p + 2)]); p += len; }
        else if (st === 240 || st === 247) { p += vlq(); }
        else {
          const k = st & 240, ch = st & 15, a = d.getUint8(p++), b = k === 192 || k === 208 ? 0 : d.getUint8(p++);
          const key = ch * 128 + a;
          if (k === 144 && b > 0) on[key] = [tick, b];
          else if ((k === 128 || k === 144) && on[key]) { raw.push({ s: on[key][0], e: tick, pitch: a, vel: on[key][1], ch }); delete on[key]; }
        }
      }
    }
    tempos.sort((x, y) => x[0] - y[0]);
    const sec = (tick) => { let s = 0, lt = 0, us = tempos[0][1]; for (const [tt, v] of tempos) { if (tt >= tick) break; if (tt > lt) { s += ((tt - lt) / div) * (us / 1e6); lt = tt; } us = v; } return s + ((tick - lt) / div) * (us / 1e6); };
    const notes = raw.map((n) => ({ t: sec(n.s), dur: sec(n.e) - sec(n.s), pitch: n.pitch, vel: n.vel, ch: n.ch })).sort((a, b) => a.t - b.t);
    return { notes, length: notes.reduce((m, n) => Math.max(m, n.t + n.dur), 0) };
  }
  // playMidi(ctx, song, {gain, loop}) schedules oscillator notes one loop ahead; returns stop().
  function playMidi(ctx, song, opts) {
    const out = ctx.createGain(); out.gain.value = (opts && opts.gain) || 0.12; out.connect(ctx.destination);
    let stopped = false, base = ctx.currentTime + 0.05;
    const schedule = (at) => song.notes.forEach((n) => {
      const o = ctx.createOscillator(), g = ctx.createGain(), t0 = at + n.t, t1 = t0 + Math.max(0.06, n.dur);
      o.type = n.pitch < 55 ? "triangle" : "square"; o.frequency.value = 440 * Math.pow(2, (n.pitch - 69) / 12);
      const v = (n.vel / 127) * (n.pitch < 55 ? 1 : 0.5);
      g.gain.setValueAtTime(0, t0); g.gain.linearRampToValueAtTime(v, t0 + 0.01); g.gain.exponentialRampToValueAtTime(0.001, t1);
      o.connect(g); g.connect(out); o.start(t0); o.stop(t1 + 0.02);
    });
    const tick = () => { if (stopped) return; schedule(base); base += song.length; if (!opts || opts.loop !== false) setTimeout(tick, Math.max(500, (song.length - 0.5) * 1000)); };
    tick();
    return () => { stopped = true; out.disconnect(); };
  }
  const api = { parseMidi, playMidi };
  if (typeof module !== "undefined") module.exports = api; else root.MidiLite = api;
})(typeof window !== "undefined" ? window : globalThis);
