/*
 * World: an app in the CF Playground, served at /apps/world/ through vf-apps-proxy.
 *
 * Sandbox rules this page keeps (CF's apps handbook): every request is relative, so it keeps the ticket in the
 * page's path; no storage, cookies, window.open or iframes; nothing from another origin; it never reads
 * location, because the address carries the ticket.
 *
 * The world advances one segment per POST: the proxy forwards plain HTTP only (no WebSocket or SSE), and each
 * POST counts against the app's per-minute limit; world holds a POST until a segment is ready and answers every
 * ready one, each clip's bytes in the answer (a clip without them is fetched with GET). A segment is a short H.264
 * clip, played back to back: appended to one <video> through MediaSource when world turns it on
 * (WORLD_PAGE_MSE), else on two alternating <video> elements.
 */
(() => {
  "use strict";

  const ZH = {
    "World": "世界",
    "Free trial": "免费体验",
    "Step into a world": "走进一个世界",
    "lead": "从一张图开始。进入后用 WASD 移动、方向键转镜头。",
    "Upload the first frame": "上传首帧",
    "PNG, JPEG or WebP, landscape works best": "PNG、JPEG 或 WebP，横图效果最好",
    "cap": "每个世界最长 60 秒 · 体验期免费",
    "Enter world": "进入世界",
    "Download video": "下载视频",
    "New world": "新建世界",
    "hint": "用 WASD 移动、方向键转镜头，空格停下，从下一段起生效。",
    "End and save": "结束并保存",
    "World log": "世界记录",
    "Move": "移动",
    "Camera": "镜头",
    "Keys": "按键",
    "key.W": "前进",
    "key.A": "左移",
    "key.S": "后退",
    "key.D": "右移",
    "key.I": "抬头",
    "key.K": "低头",
    "key.J": "左转",
    "key.L": "右转",
    "key.stop": "停",
    "Opening": "开场",
    "Generating": "生成中",
    "Paused": "已暂停",
    "Ended": "已结束",
    "Pause": "暂停",
    "Resume": "继续",
    "Lag about": "延迟约",
    "s": "秒",
    "Next segment": "下一段生效",
    "Not applied": "未采用",
    "Prompt enhancement": "提示词增强",
    "Subject": "主体",
    "Environment": "环境",
    "View": "视角",
    "Entering the world": "正在进入世界…",
    "World saved": "世界已保存",
    "busy": "现在有人在用，稍后再试。",
    "expired": "登录已过期，请刷新页面。",
    "failed": "生成失败，请重试。",
    "blocked": "这条提示词不能用，换个说法试试。",
    "too_long": "提示词太长了。",
    "bad_image": "这张图片读不了，换一张试试。",
    "save hint": "如果没有开始下载，在视频上右键另存为。",
    "ph.start": "说说这张图里的世界接下来怎么展开（可不填）",
    "Image to world ·": "图生世界 ·",
    "seconds saved": "秒，已存入本次会话，可下载",
  };
  const EN = {
    "lead": "Start from a picture. Inside, move with WASD and turn the view with the arrow keys.",
    "cap": "Up to 60 s per world · free during the trial",
    "hint": "Move with WASD, turn the view with the arrow keys, Space stops; from the next segment on.",
    "key.W": "Forward",
    "key.A": "Step left",
    "key.S": "Back",
    "key.D": "Step right",
    "key.I": "Look up",
    "key.K": "Look down",
    "key.J": "Turn left",
    "key.L": "Turn right",
    "key.stop": "Stop",
    "busy": "Someone else is in a world right now, try again shortly.",
    "expired": "Your sign-in expired. Reload the page.",
    "failed": "Generation failed, try again.",
    "blocked": "That prompt can't be used, try wording it differently.",
    "too_long": "That prompt is too long.",
    "bad_image": "That picture can't be read, try another one.",
    "save hint": "If the download does not start, right-click the video and save it.",
    "ph.start": "How should the world in this picture unfold? (optional)",
    "seconds saved": "s, kept for this session, ready to download",
  };
  const zh = /^zh/i.test(navigator.language || "");
  const t = (k) => (zh ? ZH[k] ?? k : EN[k] ?? k);
  // Iris reads W/A/S/D to move and I/K/J/L to look (world_app/motion.py); the keyboard's arrows are the look keys.
  const MOVE = ["W", "A", "S", "D"];
  const KEYMAP = { w: "W", a: "A", s: "S", d: "D", ArrowUp: "I", ArrowDown: "K", ArrowLeft: "J", ArrowRight: "L", " ": "stop" };

  const $ = (id) => document.getElementById(id);
  const el = (tag, cls, text) => { const n = document.createElement(tag); if (cls) n.className = cls; if (text != null) n.textContent = text; return n; };
  const fmt = (s) => `${Math.floor(s / 60)}:${(s % 60).toFixed(1).padStart(4, "0")}`;

  document.documentElement.lang = zh ? "zh" : "en";
  document.querySelectorAll("[data-i18n]").forEach((n) => { n.textContent = t(n.dataset.i18n); });

  let image = null;
  // The keys held, one to move and one to look; a world starts walking forward (motion.DEFAULT_KEYS).
  const keys = { move: "W", look: null };
  let w = null;          // the world: { id, max, clock, state, queue, done, marks, openedAt }
  let toastTimer = 0;

  function toast(msg) {
    const n = $("toast");
    n.textContent = msg; n.hidden = false;
    clearTimeout(toastTimer); toastTimer = setTimeout(() => { n.hidden = true; }, 6000);
  }

  async function call(path, body) {
    const r = await fetch(path, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(body || {}) });
    if (r.status === 429 || r.status === 503) throw Object.assign(new Error("busy"), { busy: true });
    if (r.status === 401) throw Object.assign(new Error("expired"), { expired: true });
    if (r.status === 400) {
      const e = await r.json().catch(() => ({}));
      throw Object.assign(new Error("rejected"), { code: e.error || "failed", rejected: true });
    }
    if (!r.ok) throw new Error("failed");
    return r.json();
  }

  // ---- the player: clips back to back, on one <video> through MediaSource or on two alternating ones ----
  // Downloaded before they are due, so the link's round trip never sits between two clips (12-10 on creative: a
  // 0.75 s clip every 1.4 s). Playback starts with the first clip, and restarts after running dry with BUFFER.
  const BUFFER = 2;
  // The first frame crosses the ~150 KB/s link before anything plays: about 100 KB (reports/cr32/upload).
  const UPLOAD_WIDTH = 1280, UPLOAD_WEBP = 0.55, UPLOAD_JPEG = 0.45;
  const CODEC = 'video/mp4; codecs="avc1.640028"';
  const players = [$("v0"), $("v1")];
  const player = { clips: [], cur: 0, playing: false, started: false, waiters: [], endedAt: 0, fetching: 0, mse: null,
    stats: newStats() };

  // What the page saw since its last segments call, sent with the next one: world logs it. A stall is the time
  // from one clip's end to the next one's first frame; stalls counts those of 100 ms or more. open: Enter to the
  // first frame (world's answer); first: that to the first clip playing; prompt: a key press to the first clip it changed.
  function newStats() {
    return { clips: 0, stalls: 0, stall_ms: 0, max_stall_ms: 0, fetch_ms: 0, post_ms: 0, open_ms: 0, first_ms: 0, prompt_ms: 0 };
  }
  function takeStats() { const s = player.stats; player.stats = newStats(); return s; }
  function stall() {
    if (!player.endedAt) return;
    const ms = performance.now() - player.endedAt;
    player.endedAt = 0;
    player.stats.stall_ms += ms;
    player.stats.max_stall_ms = Math.max(player.stats.max_stall_ms, ms);
    if (ms >= 100) player.stats.stalls++;
  }
  const wake = () => player.waiters.splice(0).forEach((f) => f());
  // A clip on screen: the opening's and the prompts' latencies end here.
  function shown(c) {
    player.stats.clips++;
    if (!w) return;
    const now = performance.now();
    if (w.openedAt) { player.stats.first_ms = now - w.openedAt; w.openedAt = 0; }
    w.marks = w.marks.filter((m) => {
      if (c.start < m.at - 0.001) return true;
      player.stats.prompt_ms = Math.max(player.stats.prompt_ms, now - m.t0);
      return false;
    });
  }

  function enqueue(clip) {
    player.clips.push(clip);
    if (clip.data) { unpack(clip); kick(); }
    pump();
  }
  // The bytes from the segments answer, as fetched ones would be.
  function unpack(c) {
    const s = atob(c.data), a = new Uint8Array(s.length);
    for (let i = 0; i < s.length; i++) a[i] = s.charCodeAt(i);
    if (player.mse) c.data = a.buffer; else { c.data = null; c.blob = URL.createObjectURL(new Blob([a], { type: "video/mp4" })); }
    c.fetching = c.ready = true;
  }
  // In order, at most three at a time: the next clips first, without starving the link.
  function pump() {
    for (const c of player.clips) {
      if (player.fetching >= 3) return;
      if (c.fetching) continue;
      c.fetching = true; player.fetching++;
      const t0 = performance.now(), mse = !!player.mse;
      fetch(c.url).then((r) => (r.ok ? (mse ? r.arrayBuffer() : r.blob()) : Promise.reject(new Error("clip"))))
        .then((b) => { if (mse) c.data = b; else c.blob = URL.createObjectURL(b); },
          () => { if (mse) c.lost = true; else c.blob = c.url; })
        .then(() => {
          player.fetching--;
          player.stats.fetch_ms = Math.max(player.stats.fetch_ms, performance.now() - t0);
          pump();
          if (player.clips.includes(c)) { c.ready = !c.lost; kick(); }
          else if (c.blob && c.blob.startsWith("blob:")) URL.revokeObjectURL(c.blob);
        });
    }
  }
  function readyClips() { let n = 0; while (n < player.clips.length && player.clips[n].ready) n++; return n; }
  // Under one clip waiting the page slows down a little, over three it catches up.
  function pace(v, n) { v.defaultPlaybackRate = v.playbackRate = n < 1 ? 0.9 : n > 4 ? 1.15 : n > 3 ? 1.05 : 1; }
  function kick() {
    if (player.mse) return mseKick();
    if (player.playing) return preload();
    const n = readyClips();
    if (n && (n >= BUFFER || (w && w.done))) playNext();
  }
  function setSrc(v, src) {
    const was = v.dataset.src || "";
    if (was === src) return;
    if (was.startsWith("blob:")) URL.revokeObjectURL(was);
    v.dataset.src = src; v.src = src; v.load();
  }
  function preload() {
    const next = players[player.cur ^ 1], c = player.clips[0];
    // Until the playing clip shows its first frame, the other video is still on screen.
    if (!next.hidden) return;
    if (c && c.blob) setSrc(next, c.blob);
  }
  function playNext() {
    const c = player.clips[0];
    if (!c || !c.blob) { player.playing = false; wake(); return; }
    player.clips.shift();
    wake();
    const v = players[player.cur ^ 1], old = players[player.cur];
    setSrc(v, c.blob);
    pace(v, readyClips());
    player.playing = player.started = true;
    let first = true;
    v.onplaying = () => {
      if (first) { first = false; shown(c); stall(); }
      v.hidden = false; old.hidden = true; $("frame").hidden = true; preload();
    };
    v.onended = v.onerror = () => { player.endedAt = performance.now(); playNext(); };
    player.cur ^= 1;
    if (w) { w.clock = c.end; tick(); }
    if (!w || w.state !== "paused") v.play().catch(() => {});
    preload();
  }

  // MediaSource: fragmented MP4 clips (world's media.py) appended in sequence mode join into one timeline, so no
  // video element is ever switched. shown holds the appended clips not yet played through, the current one first.
  function openMse() {
    const v = players[0], ms = new MediaSource(), m = { ms, sb: null, shown: [], appending: null, removing: false };
    setSrc(v, URL.createObjectURL(ms));
    // A late event from an earlier world's MediaSource must not touch this one.
    ms.addEventListener("sourceopen", () => {
      if (player.mse !== m) return;
      const sb = m.sb = ms.addSourceBuffer(CODEC);
      sb.mode = "sequence";
      sb.onupdateend = () => {
        if (player.mse !== m) return;
        if (m.appending) { m.appending.t1 = end(sb); m.shown.push(m.appending); m.appending = null; }
        m.removing = false;
        kick();
      };
      kick();
    }, { once: true });
    v.onplaying = () => { stall(); v.hidden = false; $("frame").hidden = true; };
    v.onwaiting = () => {
      // Ran dry: hold until BUFFER clips are in again.
      if (!player.playing) return;
      player.playing = false; player.endedAt = performance.now(); v.pause();
    };
    v.ontimeupdate = () => {
      const s = m.shown;
      while (s.length > 1 && v.currentTime >= s[0].t1) { s.shift(); wake(); }
      if (s[0] && w && w.clock !== s[0].c.end) { w.clock = s[0].c.end; tick(); shown(s[0].c); }
      pace(v, ahead(m) - 1 + readyClips());
    };
    v.onended = () => { player.playing = false; m.shown = []; wake(); };
    v.onerror = () => mseFailed(m);
    return m;
  }
  // The world plays on without a picture rather than leave finish() waiting for clips that cannot play.
  function mseFailed(m) {
    if (player.mse !== m) return;
    player.clips = []; m.shown = []; player.playing = false; wake();
  }
  // Appended clips not played through yet, the current one included. A video that ran dry stops on a clip's last
  // frame, one frame (a twelfth of the clip) before its end.
  function ahead(m) {
    const t = players[0].currentTime + 0.01;
    return m.shown.filter((x) => x.t1 - (x.t1 - x.t0) / 12 > t).length;
  }
  function end(sb) { return sb.buffered.length ? sb.buffered.end(sb.buffered.length - 1) : 0; }
  function mseFeed() {
    const m = player.mse, v = players[0], sb = m.sb;
    // updating is false a moment before updateend runs: m.appending and m.removing cover that moment.
    if (!sb || sb.updating || m.appending || m.removing) return;
    try {
      if (player.clips[0] && player.clips[0].lost) { while (player.clips[0] && player.clips[0].lost) player.clips.shift(); wake(); }
      // What played more than 30 s ago leaves the buffer, cut every 10 s rather than before every append.
      if (sb.buffered.length && sb.buffered.start(0) < v.currentTime - 40) {
        m.removing = true; return sb.remove(0, v.currentTime - 30);
      }
      const c = player.clips[0];
      if (c && c.data) {
        player.clips.shift(); wake();
        m.appending = { t0: end(sb), c };
        sb.appendBuffer(c.data); c.data = null;
      } else if (!c && w && w.done && m.ms.readyState === "open") m.ms.endOfStream();
    } catch (e) {
      mseFailed(m);
    }
  }
  function mseKick() {
    const m = player.mse, v = players[0];
    mseFeed();
    if (player.mse !== m) return;
    const n = ahead(m), last = w && w.done && !player.clips.length && !m.appending;
    pace(v, n - 1 + readyClips());
    if (player.playing) return;
    // Ran dry on the world's last clip: nothing more will play.
    if (!n && last) { m.shown = []; wake(); return; }
    if (!n || (n < BUFFER && !last)) return;
    player.playing = player.started = true;
    if (!w || w.state !== "paused") v.play().catch(() => {});
  }

  // Up to four clips wait behind the one playing, more than BUFFER: while it fills, the page still asks for segments.
  function waiting() { return player.clips.length + (player.mse ? Math.max(0, ahead(player.mse) - 1) : 0); }
  function room() {
    if (waiting() < 4 || (w && w.queue.length)) return Promise.resolve();
    return new Promise((r) => player.waiters.push(r));
  }
  // What the page holds ahead of its playhead, in clips: world generates only so far ahead of the picture.
  function held() {
    const m = player.mse, v = players[m ? 0 : player.cur], t = v.currentTime;
    let left = 0;
    if (m && m.shown[0]) left = (m.shown[0].t1 - t) / (m.shown[0].t1 - m.shown[0].t0);
    else if (!m && player.playing && v.duration > 0) left = (v.duration - t) / v.duration;
    return Math.round((waiting() + Math.min(1, Math.max(0, left || 0))) * 100) / 100;
  }
  function stopPlayer() {
    player.clips.forEach((c) => { if (c.blob && c.blob.startsWith("blob:")) URL.revokeObjectURL(c.blob); });
    player.clips = []; player.playing = player.started = false; player.endedAt = 0; player.mse = null; player.cur = 0; wake();
    players.forEach((v) => {
      v.pause(); v.onended = v.onplaying = v.onerror = null;
      v.onwaiting = v.ontimeupdate = null;
      if ((v.dataset.src || "").startsWith("blob:")) URL.revokeObjectURL(v.dataset.src);
      v.removeAttribute("src"); v.dataset.src = ""; v.load(); v.hidden = true;
      v.defaultPlaybackRate = v.playbackRate = 1;
    });
  }

  // ---- opening ----
  function validate() { $("enter").disabled = !image; }
  $("startPrompt").placeholder = t("ph.start");
  $("file").addEventListener("change", () => {
    const f = $("file").files[0];
    if (!f) return;
    // Downscaled before upload: the proxy takes at most 2 MB per request.
    const img = new Image();
    img.onload = () => {
      const c = document.createElement("canvas"), k = Math.min(1, UPLOAD_WIDTH / img.width);
      c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
      c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
      // About 100 KB over the ~150 KB/s link; browsers without a WebP encoder (Safari) hand back PNG, so JPEG then.
      const webp = c.toDataURL("image/webp", UPLOAD_WEBP);
      image = webp.startsWith("data:image/webp") ? webp : c.toDataURL("image/jpeg", UPLOAD_JPEG);
      $("dropImg").src = image; $("dropImg").hidden = false;
      $("dropText").firstElementChild.textContent = f.name;
      URL.revokeObjectURL(img.src);
      validate();
    };
    img.src = URL.createObjectURL(f);
  });

  $("startForm").addEventListener("submit", async (e) => {
    e.preventDefault();
    const prompt = $("startPrompt").value.trim();
    $("start").hidden = true; $("world").hidden = false;
    $("log").replaceChildren(); $("endCard").hidden = true;
    stopPlayer();
    $("frame").hidden = false;
    $("frame").src = image;
    $("modeLabel").textContent = `${t("Image to world ·")} ABot-World 0.5 Iris`;
    $("entering").hidden = false;
    $("enteringText").textContent = t("Entering the world");
    w = null; setState("entering");
    keys.move = "W"; keys.look = null; showKeys();
    const t0 = performance.now();
    try {
      const r = await call("api/worlds", { mode: "i2w", prompt, image });
      w = { id: r.id, max: r.max_seconds, clock: 0, queue: [], state: "entering", done: false, marks: [],
        openedAt: performance.now() };
      player.stats.open_ms = w.openedAt - t0;
      player.mse = r.mse && window.MediaSource && MediaSource.isTypeSupported(CODEC) ? openMse() : null;
      showFps(r.fps);
      $("lag").textContent = `${t("Lag about")} ${Math.round(r.lag_seconds)} ${t("s")}`;
      $("frame").src = r.first_frame;
      $("log").append(openingCard(prompt, r));
      $("entering").hidden = true;
      tick(); setState("running"); loop();
    } catch (err) {
      fail(err);
      if (!w) { $("entering").hidden = true; $("world").hidden = true; $("start").hidden = false; }
    }
  });

  function showFps(fps) { if (fps) $("fps").textContent = `${fps.toFixed(1)} FPS`; }

  function openingCard(prompt, r) {
    const li = el("li", "card");
    const head = el("div", "cardHead");
    head.append(el("span", "tag", t("Opening")), el("span", "at mono", fmt(0)));
    li.append(head);
    const img = el("img", "thumb"); img.src = r.first_frame; img.alt = ""; li.append(img);
    li.append(el("div", null, prompt || r.enhanced.environment));
    const d = el("details"); d.append(el("summary", null, t("Prompt enhancement")));
    const dl = el("dl", "enh");
    for (const [k, v] of [["Subject", r.enhanced.subject], ["Environment", r.enhanced.environment], ["View", r.enhanced.view]]) dl.append(el("dt", null, t(k)), el("dd", null, v));
    d.append(dl); li.append(d);
    return li;
  }

  // ---- the world ----
  function setState(s) {
    if (w) w.state = s;
    const st = $("status");
    st.className = "pill " + (s === "running" || s === "entering" ? "live" : "held");
    st.textContent = t(s === "paused" ? "Paused" : s === "ended" ? "Ended" : "Generating");
    $("pause").textContent = t(s === "paused" ? "Resume" : "Pause");
    $("pause").disabled = s === "entering";
    $("end").disabled = s === "entering";
    document.querySelector(".ctrls").hidden = s === "ended";
    document.querySelectorAll(".key").forEach((b) => { b.disabled = s === "ended" || s === "entering"; });
  }
  function tick() {
    $("clock").textContent = fmt(w.clock);
    $("time").textContent = `${fmt(w.clock)} / ${fmt(w.max)}`;
    $("bar").style.width = `${Math.min(100, (w.clock / w.max) * 100)}%`;
  }

  async function loop() {
    const me = w;
    while (w === me && w.state === "running" && !w.done) {
      await room();
      if (w !== me || w.state !== "running") return;
      const sending = w.queue.splice(0);
      const t0 = performance.now();
      let r;
      try {
        r = await call(`api/worlds/${w.id}/segments`,
          { prompts: sending.map((q) => ({ kind: "keys", keys: q.keys })), stats: takeStats(), held: held() });
      } catch (err) {
        if (w !== me) return;
        if (err.rejected) { sending.forEach(reject); toast(t(err.code)); continue; }
        w.queue.unshift(...sending);
        return fail(err);
      }
      player.stats.post_ms = performance.now() - t0;
      if (w !== me || r.world !== w.id) return;
      sending.forEach((q, i) => settle(q, r.applied[i]));
      showFps(r.fps);
      for (const c of r.clips) enqueue({ url: c.clip, start: c.start, end: c.end, data: c.data });
      if (r.done) { w.done = true; kick(); await drained(); return finish(); }
    }
  }
  async function drained() {
    while (player.playing || player.clips.length || (player.mse && player.mse.shown.length)) {
      await new Promise((r) => player.waiters.push(r));
    }
  }

  function settle(q, applied) {
    q.li.classList.remove("queued");
    q.li.querySelector(".at").textContent = applied ? fmt(applied.at) : t("Not applied");
    if (applied) w.marks.push({ at: applied.at, t0: q.t0 });
  }
  function reject(q) {
    q.li.classList.remove("queued"); q.li.classList.add("rejected");
    q.li.querySelector(".at").textContent = t("Not applied");
  }

  // A press holds its key from the next segment on, until another key of its group, the same key again or stop.
  function press(k) {
    if (!w || w.state === "ended" || w.state === "entering") return;
    if (k === "stop") keys.move = keys.look = null;
    else if (MOVE.includes(k)) keys.move = keys.move === k ? null : k;
    else keys.look = keys.look === k ? null : k;
    showKeys();
    const now = [keys.move, keys.look].filter(Boolean);
    const li = el("li", "card queued");
    const head = el("div", "cardHead");
    head.append(el("span", "tag", t("Keys")), el("span", "at", t("Next segment")));
    li.append(head, el("div", null, (now.length ? now : ["stop"]).map((x) => t("key." + x)).join(" · ")));
    $("log").append(li); li.scrollIntoView({ block: "nearest" });
    // Each press carries every key held, so one not sent yet is replaced rather than sent too.
    w.queue.splice(0).forEach(reject);
    w.queue.push({ keys: now, li, t0: performance.now() });
    wake();
  }
  function showKeys() {
    document.querySelectorAll(".key").forEach((b) => b.classList.toggle("on", b.dataset.key === keys.move || b.dataset.key === keys.look));
  }
  document.querySelectorAll(".key").forEach((b) => b.addEventListener("click", () => press(b.dataset.key)));
  document.addEventListener("keydown", (e) => {
    if ($("world").hidden || e.repeat || e.isComposing || e.ctrlKey || e.metaKey || e.altKey) return;
    if (["INPUT", "TEXTAREA", "SELECT"].includes(e.target.tagName)) return;
    const k = KEYMAP[e.key.length === 1 ? e.key.toLowerCase() : e.key];
    if (!k) return;
    e.preventDefault(); press(k);
  });

  $("pause").addEventListener("click", () => {
    if (!w) return;
    if (w.state === "running") { setState("paused"); players[player.cur].pause(); player.endedAt = 0; }
    else if (w.state === "paused") {
      setState("running");
      const v = players[player.cur];
      if (player.playing && v.paused) v.play().catch(() => {});
      kick(); loop();
    }
  });
  $("end").addEventListener("click", finish);

  async function finish() {
    if (!w || w.state === "ended") return;
    setState("ended");
    try {
      const r = await call(`api/worlds/${w.id}/end`);
      w.video = r.video;
      $("endTitle").textContent = t("World saved");
      $("endSub").textContent = `${r.seconds.toFixed(1)} ${t("seconds saved")}`;
      $("endCard").hidden = false;
    } catch (err) { fail(err); }
  }
  window.addEventListener("pagehide", () => {
    // A simple request with keepalive: no preflight, and the browser finishes it after the page is gone.
    if (w && w.state !== "ended") fetch(`api/worlds/${w.id}/end`, { method: "POST", keepalive: true });
  });
  $("download").addEventListener("click", () => {
    // The download needs allow-downloads in the proxy's sandbox; without it the saved world plays here instead.
    stopPlayer();
    const v = players[0];
    v.src = w.video; v.controls = true; v.muted = true; v.hidden = false; $("frame").hidden = true;
    $("endCard").hidden = true;
    v.onended = () => { $("endCard").hidden = false; };
    v.play().catch(() => {});
    const a = el("a"); a.href = w.video; a.download = "world.mp4"; a.click();
    toast(t("save hint"));
  });
  $("again").addEventListener("click", () => {
    stopPlayer(); players[0].controls = false;
    w = null; image = null;
    document.querySelector(".ctrls").hidden = false;
    $("dropImg").hidden = true; $("file").value = "";
    $("startPrompt").value = ""; $("world").hidden = true; $("start").hidden = false;
    $("dropText").firstElementChild.textContent = t("Upload the first frame");
    validate();
  });

  function fail(err) {
    if (w && w.state === "running") setState("paused");
    $("entering").hidden = true;
    toast(t(err.busy ? "busy" : err.expired ? "expired" : err.rejected ? err.code : "failed"));
  }

  validate(); showKeys();
})();
