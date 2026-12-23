// Meadow Ranger: a tiny top-down collect-the-coins game (HTML5 canvas, no dependencies).
// With no assets/manifest.json it runs on placeholder shapes and stays silent.
// With the manifest an agent writes in the demo, it draws the composed scene and sprites and plays the sounds and music.
(function () {
  const W = 640, H = 360, DT = 1 / 60, SPEED = 90;
  const DEFAULT_LEVEL = {
    start: [320, 300],
    solids: [[499, 66, 26, 12], [83, 82, 26, 12], [371, 130, 26, 12], [179, 178, 26, 12], [467, 242, 26, 12]],
    coins: [[130, 300], [210, 120], [330, 60], [500, 190], [560, 310]],
  };
  const params = new URLSearchParams(location.search);
  const canvas = document.getElementById("game"), ctx = canvas.getContext("2d");
  const keys = {}, G = { mode: "ready", x: 0, y: 0, face: "down", step: 0, coins: [], got: 0, frame: 0, level: DEFAULT_LEVEL, sprites: {}, scene: null, sounds: {}, music: null, audio: null, loaded: 0, wanted: 0, images: 0, imagesWanted: 0, bumpCool: 0 };

  function loadImage(src) { return new Promise((res) => { const i = new Image(); i.onload = () => { G.loaded++; G.images++; res(i); }; i.onerror = () => res(null); i.src = src; }); }
  async function loadManifest() {
    if (params.get("assets") === "none") return null;
    try { const r = await fetch("assets/manifest.json"); return r.ok ? await r.json() : null; } catch (e) { return null; }
  }
  async function init() {
    const m = await loadManifest();
    if (m) {
      G.level = m.level || DEFAULT_LEVEL;
      const imgs = Object.entries(m.sprites || {}), all = [m.scene, ...imgs.map((e) => e[1])];
      G.wanted = all.length; G.imagesWanted = all.length;
      G.scene = await loadImage(m.scene);
      for (const [k, src] of imgs) G.sprites[k] = await loadImage(src);
      G.audioFiles = m.sounds || {}; G.musicFile = m.music || null;
      G.wanted += Object.values(G.audioFiles).reduce((n, a) => n + a.length, 0) + (G.musicFile ? 1 : 0);
      G.manifest = true;
    }
    reset();
    document.getElementById("status").textContent = G.manifest ? "assets: scene + " + Object.keys(G.sprites).length + " sprites, " + Object.keys(G.audioFiles).length + " sound events, music loop" : "assets: none (placeholders, silent)";
    G.ready = true;
    if (params.has("shot")) runShot(parseInt(params.get("shot"), 10) || 0); else requestAnimationFrame(loop);
  }
  function reset() { G.x = G.level.start[0]; G.y = G.level.start[1]; G.coins = G.level.coins.map((c) => ({ x: c[0], y: c[1], on: true })); G.got = 0; G.face = "down"; }

  async function startAudio() {
    if (G.audio || !G.manifest) return;
    const AC = window.AudioContext || window.webkitAudioContext; if (!AC) return;
    G.audio = new AC();
    for (const [name, files] of Object.entries(G.audioFiles)) {
      G.sounds[name] = [];
      for (const f of files) { try { G.sounds[name].push(await G.audio.decodeAudioData(await (await fetch(f)).arrayBuffer())); G.loaded++; } catch (e) { /* skip */ } }
    }
    if (G.musicFile) { try { G.music = MidiLite.parseMidi(new Uint8Array(await (await fetch(G.musicFile)).arrayBuffer())); G.loaded++; MidiLite.playMidi(G.audio, G.music, { loop: true }); } catch (e) { /* skip */ } }
  }
  function play(name) {
    const list = G.sounds[name]; if (!G.audio || !list || !list.length) return;
    const s = G.audio.createBufferSource(); s.buffer = list[(Math.random() * list.length) | 0]; s.connect(G.audio.destination); s.start();
  }

  function blocked(x, y) { return G.level.solids.some((r) => x > r[0] && x < r[0] + r[2] && y > r[1] && y < r[1] + r[3]); }
  function update(dx, dy) {
    if (G.mode === "ready" || G.mode === "won") return;
    G.frame++; G.bumpCool = Math.max(0, G.bumpCool - 1);
    const mx = dx * SPEED * DT, my = dy * SPEED * DT, moving = dx || dy;
    let hit = false;
    if (!blocked(G.x + mx, G.y)) G.x = Math.min(W - 16, Math.max(16, G.x + mx)); else if (mx) hit = true;
    if (!blocked(G.x, G.y + my)) G.y = Math.min(H - 4, Math.max(60, G.y + my)); else if (my) hit = true;
    if (dy < 0) G.face = "up"; else if (dy > 0) G.face = "down"; if (dx < 0) G.face = "left"; else if (dx > 0) G.face = "right";
    if (moving) { G.step += DT; if (G.step > 0.32) { G.step = 0; play("step"); } }
    if (hit && G.bumpCool === 0) { G.bumpCool = 30; play("bump"); }
    for (const c of G.coins) if (c.on && Math.hypot(c.x - G.x, c.y - (G.y - 20)) < 22) { c.on = false; G.got++; play("coin"); }
    if (G.got === G.coins.length) { G.mode = "won"; play("win"); }
  }

  function sprite(name, x, y, scale, flip) {
    const img = G.sprites[name]; if (!img) return false;
    const w = img.width * scale, h = img.height * scale;
    ctx.save(); ctx.translate(Math.round(x), Math.round(y - h)); if (flip) { ctx.scale(-1, 1); ctx.drawImage(img, -w / 2, 0, w, h); } else ctx.drawImage(img, -w / 2, 0, w, h); ctx.restore(); return true;
  }
  function draw() {
    ctx.imageSmoothingEnabled = false; ctx.clearRect(0, 0, W, H);
    if (G.scene) ctx.drawImage(G.scene, 0, 0, W, H);
    else {
      ctx.fillStyle = "#1b1f2e"; ctx.fillRect(0, 0, W, H); ctx.strokeStyle = "#262b3f";
      for (let x = 0; x < W; x += 32) { ctx.beginPath(); ctx.moveTo(x, 0); ctx.lineTo(x, H); ctx.stroke(); }
      for (let y = 0; y < H; y += 32) { ctx.beginPath(); ctx.moveTo(0, y); ctx.lineTo(W, y); ctx.stroke(); }
      ctx.fillStyle = "#5b4636"; for (const r of G.level.solids) ctx.fillRect(r[0] - 8, r[1] - 30, r[2] + 16, 44);
    }
    const bob = Math.sin(G.frame / 12) * 2;
    for (const c of G.coins) if (c.on) { if (!sprite("coin", c.x, c.y + bob, 0.5)) { ctx.fillStyle = "#eab308"; ctx.beginPath(); ctx.arc(c.x, c.y - 8 + bob, 8, 0, 7); ctx.fill(); } }
    const names = { down: "ranger_front", up: "ranger_back", left: "ranger_side", right: "ranger_side" };
    if (!sprite(names[G.face], G.x, G.y, 0.75, G.face === "right")) { ctx.fillStyle = "#6d5dfc"; ctx.fillRect(G.x - 10, G.y - 40, 20, 40); }
    ctx.font = "bold 16px monospace"; ctx.textBaseline = "top"; ctx.fillStyle = "rgba(11,13,26,.72)"; ctx.fillRect(8, 8, 150, 26);
    ctx.fillStyle = "#e5e7ff"; ctx.fillText("COINS " + G.got + "/" + G.coins.length, 16, 13);
    if (G.mode !== "playing") {
      ctx.fillStyle = "rgba(11,13,26,.78)"; ctx.fillRect(120, 140, 400, 80); ctx.fillStyle = G.mode === "won" ? "#22d3ee" : "#a78bfa"; ctx.textAlign = "center";
      ctx.fillText(G.mode === "won" ? "ALL COINS FOUND" : "MEADOW RANGER", W / 2, 158); ctx.fillStyle = "#cbd5e1"; ctx.font = "14px monospace";
      ctx.fillText(G.mode === "won" ? "Enter to play again" : "Press Enter to start. WASD or arrows to move.", W / 2, 188); ctx.textAlign = "left";
    }
  }
  function input() { return [(keys.ArrowRight || keys.d ? 1 : 0) - (keys.ArrowLeft || keys.a ? 1 : 0), (keys.ArrowDown || keys.s ? 1 : 0) - (keys.ArrowUp || keys.w ? 1 : 0)]; }
  let acc = 0, last = 0;
  function loop(t) { acc += Math.min(0.1, (t - last) / 1000 || 0); last = t; while (acc >= DT) { const [dx, dy] = input(); update(dx, dy); acc -= DT; } draw(); requestAnimationFrame(loop); }
  function begin() { if (G.mode === "ready" || G.mode === "won") { if (G.mode === "won") reset(); G.mode = "playing"; startAudio().then(() => play("start")); } }
  addEventListener("keydown", (e) => { keys[e.key.length === 1 ? e.key.toLowerCase() : e.key] = true; if (e.key === "Enter") begin(); if (e.key.startsWith("Arrow")) e.preventDefault(); });
  addEventListener("keyup", (e) => { keys[e.key.length === 1 ? e.key.toLowerCase() : e.key] = false; });
  canvas.addEventListener("pointerdown", begin);

  // Deterministic headless run for screenshots and checks: ?shot=N plays N frames with a coin-collecting bot.
  function runShot(n) {
    G.mode = "playing";
    const until = parseInt(params.get("until") || "0", 10); let still = 0, detour = 0, lx = G.x, ly = G.y;
    for (let i = 0; i < n; i++) {
      const c = G.coins.find((k) => k.on); if (!c || (until && G.got >= until)) break;
      const tx = c.x - G.x, ty = c.y + 20 - G.y; let dx = Math.abs(tx) > 3 ? Math.sign(tx) : 0, dy = Math.abs(ty) > 3 ? Math.sign(ty) : 0;
      if (detour > 0) { detour--; dx = 0; dy = G.y > 200 ? -1 : 1; if (dy < 0 && dx === 0) dx = tx > 0 ? 1 : -1; }
      update(dx, dy);
      still = Math.abs(G.x - lx) + Math.abs(G.y - ly) < 0.2 ? still + 1 : 0; lx = G.x; ly = G.y;
      if (still > 8) { detour = 45; still = 0; }
    }
    if (params.get("title") === "1") G.mode = "ready";
    draw();
    document.getElementById("state").textContent = JSON.stringify({ mode: G.mode, coins: G.got, of: G.coins.length, manifest: !!G.manifest, images: G.images, imagesWanted: G.imagesWanted, x: Math.round(G.x), y: Math.round(G.y) });
  }
  window.__game = G; init();
})();
