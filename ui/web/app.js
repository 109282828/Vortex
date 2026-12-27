let bridge = null;
let chartMain = null;
let chartAnalytics = null;
let logsBuf = [];
let lastKpiUpdate = 0;
let lastModulesUpdate = 0;
let currentPage = "main";
let statusTimer = null;

function initQWebChannel() {
  if (typeof QWebChannel === "undefined" || !window.qt || !qt.webChannelTransport) {
    setTimeout(initQWebChannel, 100);
    return;
  }
  new QWebChannel(qt.webChannelTransport, function (channel) {
    bridge = channel.objects.bridge;
    bridge.botsChanged.connect(onBotsChanged);
    bridge.statusChanged.connect(onStatus);
    bridge.logLine.connect(onLogLine);
    bridge.logsReset.connect(onLogsReset);
    bridge.frameReady.connect(onFrame);
    bridge.kpisChanged.connect(onKpis);
    bridge.codeRequested.connect(onCodeRequested);
    bridge.configChanged.connect(onConfig);
    bridge.accountsChanged.connect(onAccounts);
    bridge.modulesChanged.connect(onModules);
    bridge.timeseriesChanged.connect(onTimeseries);
    bridge.actionsChanged.connect(onActions);
    bridge.agentChanged.connect(onAgent);
    nav("main");
    requestKpis();
    requestModules();
    requestTimeseries(7);
    requestActions();
    requestBots();
  });
}

function requestKpis() { if (bridge) bridge.requestKpis(); }
function requestModules() { if (bridge) bridge.requestModules(); }
function requestTimeseries(d) { if (bridge) bridge.requestTimeseries(d); }
function requestActions() { if (bridge) bridge.requestActions(); }
function requestBots() { if (bridge) bridge.requestBots(); }

function nav(page) {
  currentPage = page;
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
  const el = document.getElementById("page-" + page);
  if (el) {
    el.classList.add("active");
    el.classList.remove("appear");
    void el.offsetWidth;
    el.classList.add("appear");
  }
  document.querySelectorAll(".nav-item").forEach(n => {
    n.classList.toggle("active", n.dataset.page === page);
  });
  if (page === "settings" && bridge) bridge.getConfig();
  if (page === "tiktok" && bridge) bridge.getAccounts();
  if (page === "chart" && bridge) bridge.getAccounts();
  if (page === "analytics" && bridge) {
    requestKpis();
    requestTimeseries(30);
    requestActions();
  }
  if (page === "logs" && bridge) bridge.requestLogs();
}

function buildNav() {
  const items = [
    ["main", "Главная"],
    ["tiktok", "TikTok Manager"],
    ["chart", "BinoDex"],
    ["agent", "AI Agent"],
    ["screen", "Экран"],
    ["analytics", "Аналитика"],
    ["settings", "Настройки"],
    ["logs", "Логи"]
  ];
  const navRoot = document.getElementById("nav");
  if (!navRoot) return;
  items.forEach(([id, label]) => {
    const d = document.createElement("div");
    d.className = "nav-item";
    d.dataset.page = id;
    d.textContent = label;
    d.onclick = () => nav(id);
    navRoot.appendChild(d);
  });
}

/* ---------- 3D фон (только если THREE загружен) ---------- */

let scene, camera, renderer, clock;
let bots = {}, botMeshes = [], raycaster, mouse;
let threeReady = false;

function makeLabelSprite(text, color) {
  const canvas = document.createElement("canvas");
  canvas.width = 256;
  canvas.height = 64;
  const ctx = canvas.getContext("2d");
  ctx.fillStyle = "rgba(0,0,0,0.35)";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.font = "bold 40px Segoe UI, Arial";
  ctx.fillStyle = color;
  ctx.textAlign = "center";
  ctx.textBaseline = "middle";
  ctx.fillText(text, canvas.width / 2, canvas.height / 2);
  const tex = new THREE.CanvasTexture(canvas);
  const mat = new THREE.SpriteMaterial({ map: tex, transparent: true, depthWrite: false });
  const sprite = new THREE.Sprite(mat);
  sprite.scale.set(1.6, 0.4, 1);
  return sprite;
}

function initThree() {
  const canvas = document.getElementById("scene");
  if (!canvas || typeof THREE === "undefined") {
    threeReady = false;
    return;
  }
  threeReady = true;
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(window.innerWidth, window.innerHeight);
  scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x05030b, 0.035);
  camera = new THREE.PerspectiveCamera(55, window.innerWidth / window.innerHeight, 0.1, 200);
  camera.position.set(0, 9, 16);
  camera.lookAt(0, 0, 0);
  scene.add(new THREE.AmbientLight(0x7a3cff, 0.7));
  const p1 = new THREE.PointLight(0xa855f7, 2.2, 60); p1.position.set(-8, 10, 6); scene.add(p1);
  const p2 = new THREE.PointLight(0x7a3cff, 2.2, 60); p2.position.set(8, 8, -6); scene.add(p2);
  const grid = new THREE.GridHelper(60, 60, 0x7a3cff, 0x241a3f);
  grid.position.y = -2; scene.add(grid);
  clock = new THREE.Clock();
  raycaster = new THREE.Raycaster();
  mouse = new THREE.Vector2();
  window.addEventListener("resize", () => {
    camera.aspect = window.innerWidth / window.innerHeight;
    camera.updateProjectionMatrix();
    renderer.setSize(window.innerWidth, window.innerHeight);
  });
  canvas.addEventListener("click", onSceneClick);
  animate();
}

function makeBotMesh(kind, label) {
  const color = kind === "tiktok" ? 0xa855f7 : 0x7a3cff;
  const geo = new THREE.BoxGeometry(1.1, 1.1, 1.1);
  const mat = new THREE.MeshStandardMaterial({
    color, emissive: color, emissiveIntensity: 0.55,
    metalness: 0.6, roughness: 0.25
  });
  const group = new THREE.Group();
  const mesh = new THREE.Mesh(geo, mat);
  group.add(mesh);
  if (label) {
    const sprite = makeLabelSprite(label, "#f2eaff");
    sprite.position.set(0, 1.0, 0);
    group.add(sprite);
    group.userData.sprite = sprite;
  }
  group.userData.kind = kind;
  group.userData.label = label || "";
  group.userData.mesh = mesh;
  return group;
}

function layoutBots() {
  if (!threeReady) return;
  const arr = Object.values(bots);
  const n = arr.length;
  if (!n) return;
  const cols = Math.ceil(Math.sqrt(n));
  let i = 0;
  arr.forEach(b => {
    const col = i % cols, row = Math.floor(i / cols);
    b.mesh.position.set((col - (cols - 1) / 2) * 2.4, 0, (row - 0) * 2.4);
    i++;
  });
}

function onBotsChanged(json) {
  let list = [];
  try { list = JSON.parse(json); } catch (e) { return; }
  const seen = new Set();
  list.forEach(item => {
    const id = item.id; seen.add(id);
    const label = item.title || id.split(":").pop();
    if (!bots[id]) {
      if (threeReady) {
        const mesh = makeBotMesh(item.kind, label);
        scene.add(mesh);
        bots[id] = { id, kind: item.kind, engine: item.engine || "", mesh, alive: !!item.alive };
        botMeshes.push(mesh);
      } else {
        bots[id] = { id, kind: item.kind, engine: item.engine || "", mesh: null, alive: !!item.alive };
      }
    } else {
      bots[id].alive = !!item.alive;
    }
  });
  Object.keys(bots).forEach(id => {
    if (!seen.has(id)) {
      if (threeReady && bots[id].mesh) scene.remove(bots[id].mesh);
      delete bots[id];
    }
  });
  if (threeReady) {
    botMeshes = Object.values(bots).filter(b => b.mesh).map(b => b.mesh);
    layoutBots();
  }
}

function animate() {
  requestAnimationFrame(animate);
  if (!threeReady) return;
  const t = clock.getElapsedTime();
  Object.values(bots).forEach((b, idx) => {
    if (!b.mesh) return;
    const base = b.mesh.userData.mesh || b.mesh;
    const pulse = b.alive ? 0.5 + 0.5 * Math.sin(t * 2.2 + idx) : 0.1;
    if (base.material) base.material.emissiveIntensity = 0.25 + pulse * 0.6;
    b.mesh.position.y = Math.sin(t * 1.4 + idx) * 0.15;
    b.mesh.rotation.y += 0.004;
  });
  renderer.render(scene, camera);
}

function onSceneClick(e) {
  if (!threeReady) return;
  const rect = renderer.domElement.getBoundingClientRect();
  mouse.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
  mouse.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(mouse, camera);
  const hits = raycaster.intersectObjects(botMeshes, true);
  if (hits.length) {
    let obj = hits[0].object;
    let foundId = null;
    while (obj) {
      for (const k of Object.keys(bots)) {
        if (bots[k].mesh === obj) { foundId = k; break; }
      }
      if (foundId) break;
      obj = obj.parent;
    }
    if (foundId && bridge) bridge.logLine.emit("bot " + foundId + " focused");
  }
}

/* ---------- данные ---------- */

function onStatus(text) {
  const el = document.getElementById("sys-text");
  if (el) el.textContent = text || "idle";
  const sb = document.getElementById("sb-left");
  if (sb) sb.textContent = text || "Подключено к серверу";
  clearTimeout(statusTimer);
  const dot = document.getElementById("sys-dot");
  if (dot) {
    dot.style.background = "#ffb347";
    statusTimer = setTimeout(() => { dot.style.background = "#3ddc84"; }, 1200);
  }
}

function onLogsReset(_payload) {
  logsBuf = [];
  const el = document.getElementById("logs");
  if (el) el.textContent = "";
}

function onLogLine(line) {
  logsBuf.push(line);
  if (logsBuf.length > 300) logsBuf.shift();
  const el = document.getElementById("logs");
  if (el) { el.textContent = logsBuf.join("\n"); el.scrollTop = el.scrollHeight; }
}

function fmtMoney(v) {
  const n = Number(v || 0);
  const sign = n > 0 ? "+" : "";
  return sign + n.toFixed(2);
}

function onKpis(json) {
  const now = Date.now();
  if (now - lastKpiUpdate < 700) return;
  lastKpiUpdate = now;
  let data = {}; try { data = JSON.parse(json); } catch (e) { return; }

  const pnlDaily = Number(data.pnl_daily || 0);
  const pnlTotal = Number(data.pnl_total || 0);
  const winrate = Math.round((data.winrate || 0) * 100);
  const balance = Number(data.balance || 0);

  const k = document.getElementById("kpis");
  if (k) {
    const items = [
      ["Активные задачи", data.alive + " / " + data.total, "боты"],
      ["Создано видео", data.videos, "файлов"],
      ["Публикации 24ч", data.posts_today, "за сегодня"],
      ["BinoDex PnL (день)", fmtMoney(pnlDaily), "винрейт " + winrate + "%"]
    ];
    k.innerHTML = items.map(([l, v, s]) => {
      const cls = (l.indexOf("PnL") >= 0)
        ? (pnlDaily >= 0 ? "pos" : "neg") : "";
      return `<div class="kpi appear"><div class="v ${cls}">${v}</div><div class="l">${l}</div><div class="s">${s}</div></div>`;
    }).join("");
  }

  const pnlBlock = document.getElementById("pnl-block");
  if (pnlBlock) {
    pnlBlock.innerHTML = `
      <div class="pnl-row">
        <div class="pnl-item"><div class="v ${pnlDaily >= 0 ? "pos" : "neg"}">${fmtMoney(pnlDaily)}</div><div class="l">PnL за день</div></div>
        <div class="pnl-item"><div class="v ${pnlTotal >= 0 ? "pos" : "neg"}">${fmtMoney(pnlTotal)}</div><div class="l">PnL общий</div></div>
        <div class="pnl-item"><div class="v">${balance.toFixed(2)}</div><div class="l">Баланс</div></div>
        <div class="pnl-item"><div class="v">${winrate}%</div><div class="l">Винрейт</div></div>
      </div>`;
  }

  const ak = document.getElementById("ana-kpi");
  if (ak) {
    const items = [
      ["Капч решено", data.captcha_wins],
      ["Сделок", data.trades],
      ["Ошибок", data.errors],
      ["PnL день", fmtMoney(pnlDaily)]
    ];
    ak.innerHTML = items.map(([l, v]) =>
      `<div class="kpi appear"><div class="v">${v}</div><div class="l">${l}</div></div>`
    ).join("");
  }
}

function onModules(json) {
  const now = Date.now();
  if (now - lastModulesUpdate < 1500) return;
  lastModulesUpdate = now;
  let list = []; try { list = JSON.parse(json); } catch (e) { return; }
  const el = document.getElementById("modules");
  if (!el) return;
  el.innerHTML = list.map(m =>
    `<div class="module"><div class="name">${m.name}</div>
      <div class="badge ${m.ok ? "ok" : "fail"}">${m.ok ? "● Активен" : "○ Ошибка"}</div></div>`
  ).join("");
}

function drawChart(canvasId, type, data) {
  const ctx = document.getElementById(canvasId);
  if (!ctx) return null;
  if (typeof Chart === "undefined") return null;
  if (type === "line") {
    return new Chart(ctx, {
      type: "line",
      data: {
        labels: data.labels || [],
        datasets: [
          { label: "события", data: data.events || [], borderColor: "#a855f7", backgroundColor: "rgba(168,85,247,.18)", fill: true, tension: .35 },
          { label: "сделки", data: data.trades || [], borderColor: "#7a3cff", fill: false, tension: .35 },
          { label: "публикации", data: data.posts || [], borderColor: "#3ddc84", fill: false, tension: .35 }
        ]
      },
      options: {
        animation: { duration: 400 },
        plugins: { legend: { labels: { color: "#c9bfe6" } } },
        scales: {
          x: { ticks: { color: "#8a7fa8" }, grid: { color: "rgba(255,255,255,.05)" } },
          y: { ticks: { color: "#8a7fa8" }, grid: { color: "rgba(255,255,255,.05)" } }
        }
      }
    });
  }
  return new Chart(ctx, {
    type: "bar",
    data: {
      labels: data.labels || [],
      datasets: [{ label: "события", data: data.events || [], backgroundColor: "rgba(168,85,247,.6)" }]
    },
    options: {
      animation: { duration: 400 },
      plugins: { legend: { display: false } },
      scales: {
        x: { ticks: { color: "#8a7fa8" } },
        y: { ticks: { color: "#8a7fa8" } }
      }
    }
  });
}

function onTimeseries(json) {
  let data = {}; try { data = JSON.parse(json); } catch (e) { return; }
  if (chartMain) chartMain.destroy();
  chartMain = drawChart("chart-main", "line", data);
  if (chartAnalytics) chartAnalytics.destroy();
  chartAnalytics = drawChart("chart-analytics", "bar", data);
}

function onActions(json) {
  let list = []; try { list = JSON.parse(json); } catch (e) { return; }
  const render = (el, items) => {
    if (!el) return;
    el.innerHTML = items.map(a => {
      const t = a.ts ? new Date(a.ts * 1000).toLocaleTimeString() : "";
      return `<div class="act appear"><div>${a.kind || ""} · ${a.action || ""} · ${a.outcome || ""}</div>
        <div class="t">${t}</div></div>`;
    }).join("");
  };
  render(document.getElementById("actions"), list);
  render(document.getElementById("ana-actions"), list);
}

function onAgent(json) {
  let data = {}; try { data = JSON.parse(json); } catch (e) { return; }
  const status = document.getElementById("agent-status");
  const log = document.getElementById("agent-log");
  if (status) {
    status.textContent = data.task ?
      `Задача: ${data.task} · шаг ${data.done}/${data.steps ? data.steps.length : 0} · ${data.status}` :
      "Агент свободен";
  }
  const ring = document.getElementById("ring");
  const ringVal = document.getElementById("ring-val");
  if (ring && data.steps && data.steps.length) {
    const p = Math.round((data.done / data.steps.length) * 100);
    ring.style.setProperty("--p", p + "%");
    if (ringVal) ringVal.textContent = p + "%";
  }
  const title = document.getElementById("task-title");
  const sub = document.getElementById("task-sub");
  if (title) title.textContent = data.task || "Нет активных задач";
  if (sub) sub.textContent = data.status === "running" ? "Выполняется…" : "Ожидание";
  if (log) {
    const lines = (data.log || []).map(l => JSON.stringify(l)).join("\n");
    log.textContent = lines;
  }
}

function onConfig(json) {
  const ta = document.getElementById("cfg-json");
  if (ta) ta.value = json;
}

function escHtml(s) {
  return String(s == null ? "" : s)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;")
    .replace(/'/g, "&#39;");
}

function onAccounts(json) {
  let data = {}; try { data = JSON.parse(json); } catch (e) { return; }
  const tt = document.getElementById("tt-list");
  const tr = document.getElementById("tr-list");
  if (tt) {
    tt.innerHTML = (data.tiktok || []).map(a =>
      `<div class="list-item appear"><div>[T${escHtml(a.number || "?")}] ${escHtml(a.login)} · ${escHtml(a.topic || "auto")}</div>
       <div class="x" onclick="window._del('tiktok','${escHtml(a.id)}')">✕</div></div>`
    ).join("");
  }
  if (tr) {
    tr.innerHTML = (data.trading || []).map(a =>
      `<div class="list-item appear"><div>[B${escHtml(a.number || "?")}] ${escHtml(a.email)} · ${a.demo ? "demo" : "real"}</div>
       <div class="x" onclick="window._del('trading','${escHtml(a.id)}')">✕</div></div>`
    ).join("");
  }
}

function onFrame(botId, b64) {
  const grid = document.getElementById("screen-grid");
  if (!grid) return;
  const bid = String(botId);
  let tile = grid.querySelector(`[data-bot="${CSS.escape(bid)}"]`);
  if (!tile) {
    tile = document.createElement("div");
    tile.className = "screen-tile appear";
    tile.dataset.bot = bid;
    tile.innerHTML = `<div class="screen-label">${escHtml(bid)}</div><img alt="${escHtml(bid)}" />`;
    grid.appendChild(tile);
  }
  const img = tile.querySelector("img");
  if (img) img.src = "data:image/jpeg;base64," + b64;
}

function onCodeRequested(prompt) {
  const modal = document.getElementById("modal-code");
  const p = document.getElementById("modal-prompt");
  const inp = document.getElementById("modal-input");
  if (p) p.textContent = prompt;
  if (inp) inp.value = "";
  if (modal) modal.classList.remove("hidden");
  if (inp) inp.focus();
}

function submitCode(ok) {
  const modal = document.getElementById("modal-code");
  const inp = document.getElementById("modal-input");
  const val = ok && inp ? inp.value.trim() : "";
  if (modal) modal.classList.add("hidden");
  if (bridge) bridge.submitCode(val);
}

window._del = function (kind, id) {
  if (bridge) bridge.removeAccount(kind, id);
};

/* ---------- buttons ---------- */

function bindButtons() {
  const bind = (id, fn) => {
    const el = document.getElementById(id);
    if (el) el.onclick = fn;
  };
  bind("q-start", () => bridge && bridge.startAll());
  bind("q-stop", () => bridge && bridge.stopAll());
  bind("q-analyze", () => nav("analytics"));
  bind("q-agent", () => nav("agent"));
  bind("tt-add", () => {
    const l = document.getElementById("tt-login").value.trim();
    const p = document.getElementById("tt-pass").value;
    if (!l || !p) return;
    if (bridge) bridge.addTikTok(l, p);
    document.getElementById("tt-login").value = "";
    document.getElementById("tt-pass").value = "";
  });
  bind("tr-add", () => {
    const e = document.getElementById("tr-email").value.trim();
    if (!e) return;
    if (bridge) bridge.addTrading(e);
    document.getElementById("tr-email").value = "";
  });
  bind("cfg-save", () => {
    const ta = document.getElementById("cfg-json");
    if (bridge && ta) bridge.saveConfig(ta.value);
  });
  bind("tg-test", () => { if (bridge) bridge.telegramTest(); });
  bind("agent-run", () => {
    const inp = document.getElementById("agent-task");
    if (!inp || !bridge) return;
    const task = inp.value.trim();
    if (!task) return;
    bridge.agentRun(task);
    inp.value = "";
  });
  bind("agent-stop", () => { if (bridge) bridge.agentStop(); });
  bind("ana-export", () => { if (bridge) bridge.analyticsExport(); });
  bind("modal-ok", () => submitCode(true));
  bind("modal-cancel", () => submitCode(false));
  document.querySelectorAll(".range").forEach(btn => {
    btn.onclick = () => {
      document.querySelectorAll(".range").forEach(b => b.classList.remove("active"));
      btn.classList.add("active");
      requestTimeseries(parseInt(btn.dataset.days || "7", 10));
    };
  });
}

window.addEventListener("load", () => {
  buildNav();
  bindButtons();
  initThree();
  initQWebChannel();
});
