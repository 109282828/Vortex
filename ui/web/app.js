let bridge = null;
let scene, camera, renderer, clock;
let bots = {};
let botMeshes = [];
let raycaster, mouse;
let logLines = [];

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
    bridge.frameReady.connect(onFrame);
    bridge.kpisChanged.connect(onKpis);
    bridge.codeRequested.connect(onCodeRequested);
    bridge.configChanged.connect(onConfig);
    bridge.accountsChanged.connect(onAccounts);
    nav("main");
  });
}

function nav(page) {
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
  const el = document.getElementById("page-" + page);
  if (el) el.classList.add("active");
  document.querySelectorAll(".nav-item").forEach(n => {
    n.classList.toggle("active", n.dataset.page === page);
  });
  if (page === "settings" && bridge) bridge.getConfig();
  if (page === "tiktok" && bridge) bridge.getAccounts();
  if (page === "chart" && bridge) bridge.getAccounts();
}

function buildNav() {
  const items = [
    ["main", "Главная"],
    ["tiktok", "TikTok"],
    ["chart", "График"],
    ["screen", "Экран"],
    ["settings", "Настройки"]
  ];
  const nav = document.getElementById("nav");
  items.forEach(([id, label]) => {
    const d = document.createElement("div");
    d.className = "nav-item";
    d.dataset.page = id;
    d.textContent = label;
    d.onclick = () => nav(id);
    nav.appendChild(d);
  });
}

/* ---------- 3D ---------- */

function initThree() {
  const canvas = document.getElementById("scene");
  renderer = new THREE.WebGLRenderer({ canvas, antialias: true, alpha: true });
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2));
  renderer.setSize(window.innerWidth, window.innerHeight);

  scene = new THREE.Scene();
  scene.fog = new THREE.FogExp2(0x05030b, 0.035);

  camera = new THREE.PerspectiveCamera(55, window.innerWidth / window.innerHeight, 0.1, 200);
  camera.position.set(0, 9, 16);
  camera.lookAt(0, 0, 0);

  const amb = new THREE.AmbientLight(0x7a3cff, 0.7);
  scene.add(amb);
  const p1 = new THREE.PointLight(0xff2fbf, 2.2, 60);
  p1.position.set(-8, 10, 6);
  scene.add(p1);
  const p2 = new THREE.PointLight(0x7a3cff, 2.2, 60);
  p2.position.set(8, 8, -6);
  scene.add(p2);

  const grid = new THREE.GridHelper(60, 60, 0x7a3cff, 0x241a3f);
  grid.position.y = -2;
  scene.add(grid);

  const floor = new THREE.Mesh(
    new THREE.PlaneGeometry(80, 80),
    new THREE.MeshBasicMaterial({ color: 0x080512, transparent: true, opacity: 0.6 })
  );
  floor.rotation.x = -Math.PI / 2;
  floor.position.y = -2.01;
  scene.add(floor);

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

function makeBotMesh(kind) {
  const color = kind === "tiktok" ? 0xff2fbf : 0x7a3cff;
  const geo = new THREE.BoxGeometry(1.1, 1.1, 1.1);
  const mat = new THREE.MeshStandardMaterial({
    color,
    emissive: color,
    emissiveIntensity: 0.55,
    metalness: 0.6,
    roughness: 0.25
  });
  const mesh = new THREE.Mesh(geo, mat);
  const edges = new THREE.LineSegments(
    new THREE.EdgesGeometry(geo),
    new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.25 })
  );
  mesh.add(edges);
  mesh.userData = { kind };
  return mesh;
}

function layoutBots() {
  const arr = Object.values(bots);
  const n = arr.length;
  if (!n) return;
  const cols = Math.ceil(Math.sqrt(n));
  const rows = Math.ceil(n / cols);
  let i = 0;
  arr.forEach(b => {
    const col = i % cols;
    const row = Math.floor(i / cols);
    const x = (col - (cols - 1) / 2) * 2.4;
    const z = (row - (rows - 1) / 2) * 2.4;
    if (b.mesh) {
      b.mesh.position.set(x, 0, z);
      b.baseY = 0;
    }
    i++;
  });
}

function onBotsChanged(json) {
  let list = [];
  try { list = JSON.parse(json); } catch (e) { return; }
  const seen = new Set();
  list.forEach(item => {
    const id = item.id;
    seen.add(id);
    if (!bots[id]) {
      const mesh = makeBotMesh(item.kind);
      scene.add(mesh);
      bots[id] = { id, kind: item.kind, engine: item.engine || "", mesh, alive: true };
      botMeshes.push(mesh);
    } else {
      bots[id].alive = !!item.alive;
      bots[id].engine = item.engine || "";
      const col = item.kind === "tiktok" ? 0xff2fbf : 0x7a3cff;
      bots[id].mesh.material.emissiveIntensity = bots[id].alive ? 0.55 : 0.15;
      bots[id].mesh.material.color.setHex(col);
      bots[id].mesh.material.emissive.setHex(col);
    }
  });
  Object.keys(bots).forEach(id => {
    if (!seen.has(id)) {
      scene.remove(bots[id].mesh);
      delete bots[id];
    }
  });
  botMeshes = Object.values(bots).map(b => b.mesh);
  layoutBots();
}

function animate() {
  requestAnimationFrame(animate);
  const t = clock.getElapsedTime();
  Object.values(bots).forEach((b, idx) => {
    if (!b.mesh) return;
    const pulse = b.alive ? 0.5 + 0.5 * Math.sin(t * 2.2 + idx) : 0.1;
    b.mesh.material.emissiveIntensity = 0.25 + pulse * 0.6;
    b.mesh.position.y = (b.baseY || 0) + Math.sin(t * 1.4 + idx) * 0.15;
    b.mesh.rotation.y += 0.004;
  });
  renderer.render(scene, camera);
}

function onSceneClick(e) {
  const rect = renderer.domElement.getBoundingClientRect();
  mouse.x = ((e.clientX - rect.left) / rect.width) * 2 - 1;
  mouse.y = -((e.clientY - rect.top) / rect.height) * 2 + 1;
  raycaster.setFromCamera(mouse, camera);
  const hits = raycaster.intersectObjects(botMeshes, false);
  if (hits.length) {
    const id = Object.keys(bots).find(k => bots[k].mesh === hits[0].object);
    if (id && bridge) bridge.logLine.emit("bot " + id + " focused");
  }
}

/* ---------- UI data ---------- */

function onStatus(text) {
  const el = document.getElementById("status");
  if (el) el.textContent = text;
}

function onLogLine(line) {
  logLines.push(line);
  if (logLines.length > 200) logLines.shift();
  const el = document.getElementById("log");
  if (el) {
    el.textContent = logLines.join("\n");
    el.scrollTop = el.scrollHeight;
  }
}

function onKpis(json) {
  let data = {};
  try { data = JSON.parse(json); } catch (e) { return; }
  const k = document.getElementById("kpis");
  if (!k) return;
  const items = [
    ["боты живы", data.alive + " / " + data.total],
    ["tiktok", data.tiktok],
    ["трейдинг", data.trading],
    ["капч решено", data.captcha],
    ["публикаций", data.posts]
  ];
  k.innerHTML = items.map(([l, v]) =>
    `<div class="kpi"><div class="v">${v}</div><div class="l">${l}</div></div>`
  ).join("");
}

function onFrame(botId, b64) {
  const grid = document.getElementById("screen-grid");
  if (!grid) return;
  let tile = grid.querySelector(`[data-bot="${botId}"]`);
  if (!tile) {
    tile = document.createElement("div");
    tile.className = "screen-tile";
    tile.dataset.bot = botId;
    tile.innerHTML = `<img alt="${botId}" />`;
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

function onAccounts(json) {
  let data = {};
  try { data = JSON.parse(json); } catch (e) { return; }
  const tt = document.getElementById("tt-list");
  const tr = document.getElementById("tr-list");
  if (tt) {
    tt.innerHTML = (data.tiktok || []).map(a =>
      `<div class="list-item"><div>${a.login} · ${a.topic || "auto"}</div>
       <div class="x" onclick="window._del('tiktok','${a.id}')">✕</div></div>`
    ).join("");
  }
  if (tr) {
    tr.innerHTML = (data.trading || []).map(a =>
      `<div class="list-item"><div>${a.email} · ${a.demo ? "demo" : "real"}</div>
       <div class="x" onclick="window._del('trading','${a.id}')">✕</div></div>`
    ).join("");
  }
}

function onConfig(json) {
  const ta = document.getElementById("cfg-json");
  if (ta) ta.value = json;
}

window._del = function (kind, id) {
  if (bridge) bridge.removeAccount(kind, id);
};

/* ---------- buttons ---------- */

function bindButtons() {
  const s = document.getElementById("btn-start");
  const st = document.getElementById("btn-stop");
  const r = document.getElementById("btn-restart");
  if (s) s.onclick = () => bridge && bridge.startAll();
  if (st) st.onclick = () => bridge && bridge.stopAll();
  if (r) r.onclick = () => bridge && bridge.restartAll();

  const ttAdd = document.getElementById("tt-add");
  if (ttAdd) ttAdd.onclick = () => {
    const l = document.getElementById("tt-login").value.trim();
    const p = document.getElementById("tt-pass").value;
    if (!l || !p) return;
    if (bridge) bridge.addTikTok(l, p);
    document.getElementById("tt-login").value = "";
    document.getElementById("tt-pass").value = "";
  };

  const trAdd = document.getElementById("tr-add");
  if (trAdd) trAdd.onclick = () => {
    const e = document.getElementById("tr-email").value.trim();
    if (!e) return;
    if (bridge) bridge.addTrading(e);
    document.getElementById("tr-email").value = "";
  };

  const cfgSave = document.getElementById("cfg-save");
  if (cfgSave) cfgSave.onclick = () => {
    const ta = document.getElementById("cfg-json");
    if (bridge && ta) bridge.saveConfig(ta.value);
  };

  const ok = document.getElementById("modal-ok");
  const cancel = document.getElementById("modal-cancel");
  if (ok) ok.onclick = () => submitCode(true);
  if (cancel) cancel.onclick = () => submitCode(false);
}

/* ---------- init ---------- */

window.addEventListener("load", () => {
  buildNav();
  bindButtons();
  initThree();
  initQWebChannel();
});
