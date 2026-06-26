
#!/usr/bin/env python3
"""
DTWIN v4 — One file. Run it. Done.
    python dtwin_v4.py
Then open:  http://localhost:5000
"""

import json, math, random, socket, threading, time, os
from http.server import HTTPServer, BaseHTTPRequestHandler
from socketserver import ThreadingMixIn
from queue import Queue, Empty

# ── STATE ─────────────────────────────────────────────────────────────────────
sse_clients     = []
sse_lock        = threading.Lock()
inject_mode     = 'none'
sim_step        = 0
heat_step       = 0
curr_step       = 0
sample_count    = 0
esp32_connected = False   # True ONLY when real ESP32 POSTs data

def broadcast(data):
    msg = ("data: " + json.dumps(data) + "\n\n").encode()
    dead = []
    with sse_lock:
        for q in sse_clients:
            try:    q.put_nowait(msg)
            except: dead.append(q)
        for q in dead:
            sse_clients.remove(q)

def apply_inject(data):
    global heat_step, curr_step
    d = dict(data)
    if inject_mode == 'heat':
        ramp = min(42.0, heat_step * 0.7)
        heat_step += 1
        d['temperature'] = round(d.get('temperature', 30) + ramp, 2)
        d['_injected'] = 'heat'
    elif inject_mode == 'current':
        curr_step += 1
        if curr_step % 6 < 4:
            d['current'] = round(d.get('current', 2.0) + 2.8, 3)
        d['_injected'] = 'current'
    elif inject_mode == 'wear':
        d['wear']        = min(100, round(d.get('wear', 10) + 75, 1))
        d['temperature'] = round(d.get('temperature', 30) + 8, 2)
        d['_injected'] = 'wear'
    else:
        heat_step = 0
        curr_step = 0
    return d

# ── SIMULATION THREAD (only when no real hardware) ───────────────────────────
def sim_thread():
    global sim_step, sample_count
    while True:
        time.sleep(1.0)
        if esp32_connected:
            continue
        sim_step += 1
        current     = 1.2 + math.sin(sim_step * 0.05) * 0.4 + random.uniform(0, 0.1)
        voltage     = 12.0 + math.sin(sim_step * 0.08) * 0.3 + random.uniform(-0.05, 0.05)
        temperature = 30   + math.sin(sim_step * 0.03) * 3.0 + random.uniform(-0.3, 0.3)
        wear        = min(100, sim_step * 0.01 + 10)
        data = {
            'current':     round(current, 3),
            'voltage':     round(voltage, 3),
            'temperature': round(temperature, 2),
            'power':       round(voltage * current, 2),
            'wear':        round(wear, 1),
            'fault':       0,
            '_source':     'simulation',
        }
        data = apply_inject(data)
        sample_count += 1
        data['_sample'] = sample_count
        broadcast(data)

# ─── HTML DASHBOARD ───────────────────────────────────────────────────────────
HTML = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1.0">
<title>DTWIN — Digital Twin Dashboard</title>
<link href="https://fonts.googleapis.com/css2?family=Space+Grotesk:wght@300;400;500;600;700&family=JetBrains+Mono:wght@400;500&display=swap" rel="stylesheet">
<script src="https://cdnjs.cloudflare.com/ajax/libs/Chart.js/4.4.1/chart.umd.min.js"></script>
<style>
*, *::before, *::after { margin: 0; padding: 0; box-sizing: border-box; }

:root {
  --bg:     #0a0e17;
  --bg1:    #0f1623;
  --bg2:    #141e2e;
  --bg3:    #1a2540;
  --bg4:    #1f2d4d;
  --line:   rgba(99,179,237,0.1);
  --line2:  rgba(99,179,237,0.06);
  --blue:   #63b3ed;
  --blue2:  #90cdf4;
  --cyan:   #4fd1c5;
  --green:  #68d391;
  --red:    #fc8181;
  --orange: #f6ad55;
  --yellow: #fbd38d;
  --purple: #b794f4;
  --text:   #e2e8f0;
  --text2:  #718096;
  --text3:  #2d3748;
  --sim-color: #f6ad55;
  --hw-color:  #68d391;
}

body {
  background: var(--bg);
  color: var(--text);
  font-family: 'Space Grotesk', sans-serif;
  min-height: 100vh;
  overflow-x: hidden;
}

/* subtle grid bg */
body::before {
  content: '';
  position: fixed;
  inset: 0;
  background-image:
    linear-gradient(var(--line2) 1px, transparent 1px),
    linear-gradient(90deg, var(--line2) 1px, transparent 1px);
  background-size: 48px 48px;
  pointer-events: none;
  z-index: 0;
}

.wrap {
  position: relative;
  z-index: 1;
  max-width: 1540px;
  margin: 0 auto;
  padding: 14px;
  display: flex;
  flex-direction: column;
  gap: 12px;
}

/* ─── HEADER ─── */
.header {
  display: flex;
  align-items: center;
  justify-content: space-between;
  padding: 16px 22px;
  background: var(--bg1);
  border: 1px solid var(--line);
  border-radius: 14px;
  position: relative;
  overflow: hidden;
}
.header::after {
  content: '';
  position: absolute;
  top: 0; left: 0; right: 0;
  height: 1px;
  background: linear-gradient(90deg, transparent, var(--blue), transparent);
}
.hdr-brand { display: flex; align-items: center; gap: 14px; }
.hdr-dot {
  width: 36px; height: 36px; border-radius: 10px;
  background: linear-gradient(135deg, var(--blue), var(--cyan));
  display: flex; align-items: center; justify-content: center;
  font-size: 18px;
}
.hdr-name {
  font-size: 18px; font-weight: 700; letter-spacing: 0.5px;
  color: var(--text);
}
.hdr-sub {
  font-size: 11px; color: var(--text2); margin-top: 1px;
  font-family: 'JetBrains Mono', monospace; letter-spacing: 0.5px;
}
.hdr-pills { display: flex; gap: 8px; flex-wrap: wrap; }
.pill {
  display: flex; align-items: center; gap: 6px;
  padding: 5px 12px; border-radius: 20px;
  border: 1px solid var(--line);
  font-size: 11px; font-family: 'JetBrains Mono', monospace;
  background: var(--bg2);
}
.pill-dot { width: 7px; height: 7px; border-radius: 50%; }
@keyframes pulse { 0%,100%{opacity:1;transform:scale(1)} 50%{opacity:.4;transform:scale(.8)} }
.blink { animation: pulse 1.5s infinite; }
.hdr-clock {
  font-family: 'JetBrains Mono', monospace;
  font-size: 16px; font-weight: 500; color: var(--blue);
  text-align: right;
}
.hdr-date { font-size: 10px; color: var(--text2); margin-top: 2px; text-align: right; }

/* ─── CONNECTION STATUS BAR ─── */
.conn-bar {
  padding: 10px 18px;
  border-radius: 10px;
  border: 1px solid;
  display: flex;
  align-items: center;
  gap: 12px;
  font-size: 12px;
  font-family: 'JetBrains Mono', monospace;
  transition: all .4s;
}
.conn-bar.sim {
  border-color: rgba(246,173,85,.3);
  background: rgba(246,173,85,.05);
  color: var(--orange);
}
.conn-bar.hw {
  border-color: rgba(104,211,145,.3);
  background: rgba(104,211,145,.05);
  color: var(--green);
}
.conn-bar.offline {
  border-color: rgba(252,129,129,.3);
  background: rgba(252,129,129,.05);
  color: var(--red);
}
.conn-icon { font-size: 20px; }
.conn-text { flex: 1; }
.conn-title { font-weight: 600; font-size: 13px; }
.conn-detail { opacity: .75; font-size: 11px; margin-top: 2px; }

/* ─── INJECT TOOLBAR ─── */
.toolbar {
  display: flex; align-items: center; gap: 8px;
  padding: 10px 16px;
  background: var(--bg1); border: 1px solid var(--line);
  border-radius: 10px; flex-wrap: wrap;
}
.tb-label {
  font-size: 10px; color: var(--text2);
  text-transform: uppercase; letter-spacing: 1px; white-space: nowrap;
}
.btn {
  padding: 7px 14px; border-radius: 8px;
  border: 1px solid var(--line);
  background: var(--bg2); color: var(--text2);
  font-family: 'Space Grotesk', sans-serif;
  font-size: 11px; font-weight: 500;
  cursor: pointer; transition: all .2s;
}
.btn:hover { background: var(--bg3); color: var(--text); }
.btn.inj-heat.active   { border-color: var(--red);    color: var(--red);    background: rgba(252,129,129,.1); }
.btn.inj-curr.active   { border-color: var(--blue);   color: var(--blue);   background: rgba(99,179,237,.1); }
.btn.inj-wear.active   { border-color: var(--yellow); color: var(--yellow); background: rgba(251,211,141,.1); }
.btn.inj-none.active   { border-color: var(--green);  color: var(--green);  background: rgba(104,211,145,.1); }
.btn.inj-none { border-color: var(--green); color: var(--green); }
.inject-badge {
  margin-left: auto;
  font-size: 11px; font-family: 'JetBrains Mono', monospace;
  color: var(--orange); display: none;
}
.inject-badge.show { display: block; }

/* ─── SENSOR CARDS ─── */
.cards {
  display: grid;
  grid-template-columns: repeat(6, 1fr);
  gap: 10px;
}
.card {
  background: var(--bg1);
  border: 1px solid var(--line);
  border-radius: 12px;
  padding: 16px;
  position: relative;
  overflow: hidden;
  transition: border-color .3s, box-shadow .3s;
}
.card-accent {
  position: absolute; top: 0; left: 0;
  width: 3px; height: 100%;
  border-radius: 12px 0 0 12px;
}
.card-lbl {
  font-size: 10px; text-transform: uppercase;
  letter-spacing: 1.2px; color: var(--text2); margin-bottom: 8px;
}
.card-val {
  font-family: 'JetBrains Mono', monospace;
  font-size: 26px; font-weight: 500; line-height: 1;
  color: var(--text);
}
.card-unit { font-size: 13px; color: var(--text2); margin-left: 3px; }
.card-sub {
  display: flex; justify-content: space-between;
  margin-top: 8px; font-size: 10px; color: var(--text2);
  font-family: 'JetBrains Mono', monospace;
}
.card-bar {
  height: 3px; background: var(--bg4);
  border-radius: 2px; margin-top: 10px; overflow: hidden;
}
.card-fill {
  height: 100%; border-radius: 2px;
  transition: width .6s ease;
}
/* warn states */
.card.warn { border-color: rgba(251,211,141,.3); animation: warnGlow 2s infinite; }
.card.crit { border-color: rgba(252,129,129,.4); animation: critGlow 1s infinite; }
@keyframes warnGlow { 0%,100%{box-shadow:none} 50%{box-shadow:0 0 12px rgba(251,211,141,.15)} }
@keyframes critGlow { 0%,100%{box-shadow:none} 50%{box-shadow:0 0 16px rgba(252,129,129,.2)} }

/* ─── MAIN ROW ─── */
.main-row {
  display: grid;
  grid-template-columns: 220px 1fr 270px;
  gap: 12px;
}

/* Gauge panel */
.gauge-panel {
  background: var(--bg1); border: 1px solid var(--line);
  border-radius: 12px; padding: 18px;
  display: flex; flex-direction: column;
  align-items: center; gap: 10px;
}
.panel-title {
  font-size: 10px; text-transform: uppercase;
  letter-spacing: 1.5px; color: var(--text2);
  font-weight: 600;
}
.gauge-wrap { position: relative; width: 160px; height: 100px; }
.gauge-nums {
  position: absolute; bottom: 0; left: 50%;
  transform: translateX(-50%); text-align: center;
}
.gauge-num {
  font-family: 'JetBrains Mono', monospace;
  font-size: 32px; font-weight: 700;
  transition: color .4s;
}
.gauge-lbl { font-size: 9px; color: var(--text2); letter-spacing: 1px; }
.hs-badge {
  font-size: 11px; font-weight: 600; letter-spacing: 1.5px;
  padding: 5px 16px; border-radius: 20px;
  transition: all .4s;
}
.hs-normal { color: var(--green); background: rgba(104,211,145,.08); border: 1px solid rgba(104,211,145,.25); }
.hs-warn   { color: var(--yellow); background: rgba(251,211,141,.08); border: 1px solid rgba(251,211,141,.25); }
.hs-crit   { color: var(--red); background: rgba(252,129,129,.1); border: 1px solid rgba(252,129,129,.3); animation: critGlow 1s infinite; }
.dev-block { width: 100%; }
.dev-lbl { font-size: 10px; color: var(--text2); margin-bottom: 4px; }
.dev-val {
  font-family: 'JetBrains Mono', monospace;
  font-size: 18px; font-weight: 500;
  transition: color .3s;
}
.dev-bar { height: 5px; background: var(--bg4); border-radius: 3px; overflow: hidden; margin-top: 4px; }
.dev-fill { height: 100%; border-radius: 3px; transition: width .5s, background .3s; }

/* Chart panel */
.chart-panel {
  background: var(--bg1); border: 1px solid var(--line);
  border-radius: 12px; padding: 16px;
}
.chart-head {
  display: flex; justify-content: space-between; align-items: center;
  margin-bottom: 10px;
}
.chart-tabs { display: flex; gap: 3px; }
.ctab {
  font-size: 10px; padding: 4px 10px; border-radius: 6px;
  cursor: pointer; border: 1px solid transparent;
  color: var(--text2); transition: all .2s; font-weight: 500;
  background: none;
}
.ctab.on { border-color: var(--blue); color: var(--blue); background: rgba(99,179,237,.08); }
.ctab:hover:not(.on) { color: var(--text); border-color: var(--line); }
.chart-area { height: 240px; position: relative; }

/* Predictions */
.pred-panel {
  background: var(--bg1); border: 1px solid var(--line);
  border-radius: 12px; padding: 14px;
  display: flex; flex-direction: column; gap: 8px;
}
.pred-item {
  padding: 10px 12px; background: var(--bg2);
  border-radius: 8px; border-left: 3px solid var(--line);
  transition: border-color .3s;
}
.pred-item.ok   { border-left-color: var(--green); }
.pred-item.warn { border-left-color: var(--yellow); }
.pred-item.crit { border-left-color: var(--red); }
.pred-ico { font-size: 16px; margin-bottom: 2px; }
.pred-ttl { font-size: 9px; color: var(--text2); text-transform: uppercase; letter-spacing: .8px; }
.pred-val { font-family: 'JetBrains Mono', monospace; font-size: 13px; font-weight: 500; transition: color .3s; }
.pred-det { font-size: 10px; color: var(--text2); margin-top: 2px; }

/* Compare row */
.cmp-row { display: grid; grid-template-columns: 1fr 1fr; gap: 12px; }
.cmp-panel {
  background: var(--bg1); border: 1px solid var(--line);
  border-radius: 12px; padding: 14px;
}
.cmp-area { height: 170px; margin-top: 8px; }

/* Bottom row */
.btm-row { display: grid; grid-template-columns: 1fr 300px; gap: 12px; }
.log-panel {
  background: var(--bg1); border: 1px solid var(--line);
  border-radius: 12px; padding: 14px;
}
.log-head { display: flex; justify-content: space-between; align-items: center; margin-bottom: 8px; }
.log-list { height: 150px; overflow-y: auto; display: flex; flex-direction: column; gap: 3px; }
.log-list::-webkit-scrollbar { width: 3px; }
.log-list::-webkit-scrollbar-thumb { background: var(--bg4); border-radius: 2px; }
.log-entry {
  display: grid; grid-template-columns: 64px 72px 1fr;
  gap: 6px; padding: 5px 8px; border-radius: 6px;
  font-family: 'JetBrains Mono', monospace; font-size: 10px;
  align-items: center; border-left: 2px solid transparent;
  animation: fadeUp .2s ease;
}
@keyframes fadeUp { from{opacity:0;transform:translateY(3px)} to{opacity:1;transform:translateY(0)} }
.log-entry.info { background: rgba(99,179,237,.04); border-left-color: var(--blue); }
.log-entry.warn { background: rgba(251,211,141,.04); border-left-color: var(--yellow); }
.log-entry.crit { background: rgba(252,129,129,.05); border-left-color: var(--red); }
.le-t { color: var(--text3); }
.le-k { color: var(--text2); }
.le-m { color: var(--text); }

/* Stats panel */
.stats-panel {
  background: var(--bg1); border: 1px solid var(--line);
  border-radius: 12px; padding: 14px;
  display: flex; flex-direction: column; gap: 6px;
}
.stat-row {
  display: flex; justify-content: space-between; align-items: center;
  padding: 7px 10px; background: var(--bg2); border-radius: 7px;
}
.stat-lbl { font-size: 11px; color: var(--text2); }
.stat-val { font-family: 'JetBrains Mono', monospace; font-size: 12px; font-weight: 500; color: var(--blue); }

/* Alert banner */
.alert-bar {
  display: none; align-items: center; gap: 12px;
  padding: 10px 18px; border-radius: 10px;
  border: 1px solid rgba(252,129,129,.4);
  background: rgba(252,129,129,.06);
  color: var(--red); font-weight: 600; font-size: 13px;
  animation: critGlow 1s infinite;
}
.alert-bar.show { display: flex; }

/* Sim overlay badge */
.sim-badge {
  position: fixed; bottom: 16px; right: 16px;
  padding: 8px 16px; border-radius: 8px;
  background: rgba(246,173,85,.1); border: 1px solid rgba(246,173,85,.3);
  color: var(--orange); font-family: 'JetBrains Mono', monospace;
  font-size: 11px; font-weight: 500; z-index: 100;
  display: none;
}
.sim-badge.show { display: block; }

/* How to connect box */
.howto {
  background: var(--bg1); border: 1px solid rgba(99,179,237,.2);
  border-radius: 12px; padding: 16px 20px;
}
.howto h3 {
  font-size: 12px; color: var(--blue); text-transform: uppercase;
  letter-spacing: 1px; margin-bottom: 10px; font-weight: 600;
}
.howto pre {
  background: var(--bg3); border: 1px solid var(--line);
  border-radius: 8px; padding: 12px;
  font-family: 'JetBrains Mono', monospace;
  font-size: 11px; color: var(--text); overflow-x: auto;
  line-height: 1.7; white-space: pre;
}
.howto-steps {
  display: grid; grid-template-columns: 1fr 1fr; gap: 10px;
  margin-top: 10px;
}
.howto-step {
  background: var(--bg2); border-radius: 8px;
  padding: 10px 14px; font-size: 11px; color: var(--text2);
  border-left: 3px solid var(--blue);
}
.howto-step b { color: var(--text); display: block; margin-bottom: 3px; }

@media(max-width:1200px) {
  .cards { grid-template-columns: repeat(3,1fr); }
  .main-row { grid-template-columns: 1fr 1fr; }
  .main-row .chart-panel { grid-column: 1/-1; order: -1; }
}
@media(max-width:800px) {
  .cards { grid-template-columns: repeat(2,1fr); }
  .cmp-row { grid-template-columns: 1fr; }
  .btm-row { grid-template-columns: 1fr; }
  .howto-steps { grid-template-columns: 1fr; }
}
</style>
</head>
<body>
<div class="wrap">

<!-- HEADER -->
<header class="header">
  <div class="hdr-brand">
    <div class="hdr-dot">⬡</div>
    <div>
      <div class="hdr-name">DTWIN Dashboard</div>
      <div class="hdr-sub">ESP32 · ACS712 · DHT22 · Random Forest</div>
    </div>
  </div>
  <div class="hdr-pills">
    <div class="pill">
      <span class="pill-dot blink" id="conn-dot" style="background:var(--text3)"></span>
      <span id="conn-lbl" style="color:var(--text2)">CONNECTING</span>
    </div>
    <div class="pill">
      <span class="pill-dot" style="background:var(--green);box-shadow:0 0 5px var(--green)"></span>
      <span id="n-samples" style="color:var(--text)">0</span>&nbsp;
      <span style="color:var(--text2)">SAMPLES</span>
    </div>
    <div class="pill" id="src-pill" style="color:var(--orange)">⏵ SIM</div>
  </div>
  <div>
    <div class="hdr-clock" id="clk">--:--:--</div>
    <div class="hdr-date" id="datelbl"></div>
  </div>
</header>

<!-- CONNECTION STATUS BAR — shows honestly what is happening -->
<div class="conn-bar offline" id="conn-bar">
  <span class="conn-icon">📡</span>
  <div class="conn-text">
    <div class="conn-title" id="conn-title">Connecting to server...</div>
    <div class="conn-detail" id="conn-detail">Starting up</div>
  </div>
</div>

<!-- INJECT TOOLBAR -->
<div class="toolbar">
  <span class="tb-label">Fault Injection →</span>
  <button class="btn inj-heat" id="bi-heat" onclick="inject('heat')">🌡 Overheat</button>
  <button class="btn inj-curr" id="bi-curr" onclick="inject('current')">⚡ Overcurrent</button>
  <button class="btn inj-wear" id="bi-wear" onclick="inject('wear')">⚙ Wear</button>
  <button class="btn inj-none active" id="bi-none" onclick="inject('none')">✓ Normal</button>
  <span class="inject-badge" id="inj-badge">— INJECT ACTIVE —</span>
</div>

<!-- ALERT -->
<div class="alert-bar" id="alert-bar">
  <span style="font-size:20px">⚠</span>
  <span id="alert-msg">Fault detected</span>
</div>

<!-- SENSOR CARDS -->
<div class="cards">
  <div class="card" id="card-I">
    <div class="card-accent" style="background:var(--blue)"></div>
    <div class="card-lbl">Current</div>
    <div><span class="card-val" id="v-I">—</span><span class="card-unit">A</span></div>
    <div class="card-sub"><span>Max: <b id="mx-I">—</b>A</span><span id="tr-I">—</span></div>
    <div class="card-bar"><div class="card-fill" id="b-I" style="width:0%;background:linear-gradient(90deg,#4299e1,var(--blue2))"></div></div>
  </div>
  <div class="card" id="card-T">
    <div class="card-accent" style="background:var(--orange)"></div>
    <div class="card-lbl">Temperature</div>
    <div><span class="card-val" id="v-T">—</span><span class="card-unit">°C</span></div>
    <div class="card-sub"><span>Max: <b id="mx-T">—</b>°C</span><span id="tr-T">—</span></div>
    <div class="card-bar"><div class="card-fill" id="b-T" style="width:0%;background:linear-gradient(90deg,#dd6b20,var(--orange))"></div></div>
  </div>
  <div class="card" id="card-V">
    <div class="card-accent" style="background:var(--cyan)"></div>
    <div class="card-lbl">Voltage</div>
    <div><span class="card-val" id="v-V">—</span><span class="card-unit">V</span></div>
    <div class="card-sub"><span>Nominal 12V</span><span id="tr-V">—</span></div>
    <div class="card-bar"><div class="card-fill" id="b-V" style="width:0%;background:linear-gradient(90deg,#319795,var(--cyan))"></div></div>
  </div>
  <div class="card" id="card-P">
    <div class="card-accent" style="background:var(--purple)"></div>
    <div class="card-lbl">Power</div>
    <div><span class="card-val" id="v-P">—</span><span class="card-unit">W</span></div>
    <div class="card-sub"><span>Avg: <b id="av-P">—</b>W</span><span id="tr-P">—</span></div>
    <div class="card-bar"><div class="card-fill" id="b-P" style="width:0%;background:linear-gradient(90deg,#805ad5,var(--purple))"></div></div>
  </div>
  <div class="card" id="card-W">
    <div class="card-accent" style="background:var(--yellow)"></div>
    <div class="card-lbl">Wear Index</div>
    <div><span class="card-val" id="v-W">—</span><span class="card-unit">%</span></div>
    <div class="card-sub"><span>Life: <b id="li-W">—</b></span><span id="tr-W">—</span></div>
    <div class="card-bar"><div class="card-fill" id="b-W" style="width:0%;background:linear-gradient(90deg,#b7791f,var(--yellow))"></div></div>
  </div>
  <div class="card" id="card-H">
    <div class="card-accent" id="ha-H" style="background:var(--green)"></div>
    <div class="card-lbl">Health Score</div>
    <div><span class="card-val" id="v-H" style="color:var(--green)">—</span><span class="card-unit">/100</span></div>
    <div class="card-sub"><span>DT Pred: <b id="v-DT">—</b></span><span>Δ <b id="v-Dev">—</b></span></div>
    <div class="card-bar"><div class="card-fill" id="b-H" style="width:0%"></div></div>
  </div>
</div>

<!-- MAIN ROW -->
<div class="main-row">
  <!-- GAUGE -->
  <div class="gauge-panel">
    <div class="panel-title">System Health</div>
    <div class="gauge-wrap">
      <canvas id="gauge-c" width="160" height="100"></canvas>
      <div class="gauge-nums">
        <div class="gauge-num" id="g-num" style="color:var(--green)">—</div>
        <div class="gauge-lbl">HEALTH</div>
      </div>
    </div>
    <div class="hs-badge hs-normal" id="hs-badge">● NORMAL</div>
    <div class="dev-block">
      <div class="dev-lbl">DT Deviation (Δ)</div>
      <div class="dev-val" id="dev-val">—</div>
      <div class="dev-bar"><div class="dev-fill" id="dev-fill" style="width:0%"></div></div>
    </div>
    <div class="dev-block" style="margin-top:4px">
      <div class="dev-lbl">DT Predicted Health</div>
      <div style="font-family:'JetBrains Mono',monospace;font-size:20px;font-weight:500;color:var(--blue)" id="dt-big">—</div>
    </div>
  </div>

  <!-- CHART -->
  <div class="chart-panel">
    <div class="chart-head">
      <span class="panel-title">Real-Time Feed</span>
      <div class="chart-tabs">
        <button class="ctab on" onclick="stab('s',this)">Sensors</button>
        <button class="ctab" onclick="stab('h',this)">Health</button>
        <button class="ctab" onclick="stab('t',this)">DT Compare</button>
        <button class="ctab" onclick="stab('f',this)">Fault Prob</button>
      </div>
    </div>
    <div class="chart-area"><canvas id="mc"></canvas></div>
  </div>

  <!-- PREDICTIONS -->
  <div class="pred-panel">
    <div class="panel-title" style="text-align:left">🔮 Live Predictions</div>
    <div class="pred-item ok" id="pi-T">
      <div class="pred-ico">🌡</div>
      <div class="pred-ttl">Overtemperature</div>
      <div class="pred-val" id="pv-T" style="color:var(--green)">Normal</div>
      <div class="pred-det" id="pd-T">Temp within safe range</div>
    </div>
    <div class="pred-item ok" id="pi-I">
      <div class="pred-ico">⚡</div>
      <div class="pred-ttl">Overcurrent</div>
      <div class="pred-val" id="pv-I" style="color:var(--green)">Normal</div>
      <div class="pred-det" id="pd-I">Current within limits</div>
    </div>
    <div class="pred-item ok" id="pi-W">
      <div class="pred-ico">⚙</div>
      <div class="pred-ttl">Component Wear</div>
      <div class="pred-val" id="pv-W" style="color:var(--green)">Low</div>
      <div class="pred-det" id="pd-W">Life remaining</div>
    </div>
    <div class="pred-item ok" id="pi-H">
      <div class="pred-ico">💡</div>
      <div class="pred-ttl">Health in 60s</div>
      <div class="pred-val" id="pv-H" style="color:var(--green)">Stable</div>
      <div class="pred-det" id="pd-H">No change predicted</div>
    </div>
  </div>
</div>

<!-- COMPARE ROW -->
<div class="cmp-row">
  <div class="cmp-panel">
    <div class="panel-title" style="text-align:left">Actual vs DT Predicted Health</div>
    <div class="cmp-area"><canvas id="cmp-c"></canvas></div>
  </div>
  <div class="cmp-panel">
    <div class="panel-title" style="text-align:left">Fault Probability (%)</div>
    <div class="cmp-area"><canvas id="flt-c"></canvas></div>
  </div>
</div>

<!-- BOTTOM ROW -->
<div class="btm-row">
  <div class="log-panel">
    <div class="log-head">
      <span class="panel-title">Event Log</span>
      <button class="btn" style="font-size:10px;padding:3px 8px" onclick="clrLog()">Clear</button>
    </div>
    <div class="log-list" id="log-list"></div>
  </div>
  <div class="stats-panel">
    <div class="panel-title">Model Stats</div>
    <div class="stat-row"><span class="stat-lbl">Model</span><span class="stat-val">Random Forest</span></div>
    <div class="stat-row"><span class="stat-lbl">Test R²</span><span class="stat-val">0.993</span></div>
    <div class="stat-row"><span class="stat-lbl">Inference</span><span class="stat-val" id="s-inf">—</span></div>
    <div class="stat-row"><span class="stat-lbl">Updates</span><span class="stat-val" id="s-upd">0</span></div>
    <div class="stat-row"><span class="stat-lbl">Avg Deviation</span><span class="stat-val" id="s-dev">0.00</span></div>
    <div class="stat-row"><span class="stat-lbl">Fault Events</span><span class="stat-val" id="s-flt" style="color:var(--red)">0</span></div>
    <div class="stat-row"><span class="stat-lbl">Source</span><span class="stat-val" id="s-src">—</span></div>
  </div>
</div>

<!-- HOW TO CONNECT ESP32 -->
<div class="howto">
  <h3>⚡ How to Connect Your ESP32</h3>
  <pre id="esp32-code">Loading your server IP...</pre>
  <div class="howto-steps">
    <div class="howto-step">
      <b>Step 1 — Run this server</b>
      Open terminal in the folder and type:<br>
      <code style="color:var(--blue)">python dtwin_v4.py</code>
    </div>
    <div class="howto-step">
      <b>Step 2 — Copy the LAN IP</b>
      Server prints: LAN: http://192.168.x.x:5000<br>
      Copy that IP number
    </div>
    <div class="howto-step">
      <b>Step 3 — Paste in Arduino code</b>
      Find: <code style="color:var(--orange)">#define SERVER_IP "192.168.1.4"</code><br>
      Replace with your IP from Step 2
    </div>
    <div class="howto-step">
      <b>Step 4 — Same WiFi network</b>
      Your laptop AND ESP32 must connect to the same WiFi router. Check both are on "Mukesh" network.
    </div>
    <div class="howto-step">
      <b>Step 5 — Firewall (Windows)</b>
      Open Windows Defender Firewall → Allow an app → Add Python → Allow on Private networks
    </div>
    <div class="howto-step">
      <b>Step 6 — Test connection</b>
      Open browser and go to: <code style="color:var(--blue)" id="test-url">http://YOUR_IP:5000</code><br>
      If dashboard loads, ESP32 can reach it too
    </div>
  </div>
</div>

</div><!-- /wrap -->
<div class="sim-badge" id="sim-badge">⏵ SIMULATION MODE</div>

<script>
// ═══════════════════════════════
// RF MODEL (5 trees, browser-side)
// ═══════════════════════════════
const TREES = [
  (i,v,p,t,w,f)=>{
    if(t>55)return f?20+(100-w)*.2:35+(100-w)*.25;
    if(i>4)return f?25+(100-w)*.22:40+(100-w)*.3;
    if(w>80)return 30+((65-t)/65)*20+((5-i)/5)*10;
    if(t>45)return 55+((5-i)/5)*15+((100-w)/100)*10;
    if(i>3)return 60+(65-t)/65*15+((100-w)/100)*10;
    return 85+((65-t)/65)*8+((5-i)/5)*5+((100-w)/100)*2;
  },
  (i,v,p,t,w,f)=>{
    const b=100-22*(i/5)-28*(t/65)-50*(w/100);
    if(f)return Math.max(5,b-25);
    if(t>58)return Math.max(10,b*.55);
    if(i>4.2)return Math.max(8,b*.5);
    return Math.min(100,Math.max(0,b));
  },
  (i,v,p,t,w,f)=>{
    let s=100-Math.pow(i/5,1.3)*22-Math.pow(t/65,1.4)*30-Math.pow(w/100,1.2)*48;
    if(f)s-=20; if(t>50&&i>3)s-=8; if(v<11)s-=5;
    return Math.min(100,Math.max(0,s));
  },
  (i,v,p,t,w,f)=>{
    if(w>90)return f?10:18+(65-t)/65*10+(5-i)/5*8;
    if(t>60&&i>3.5)return f?12:22+(100-w)/100*12;
    if(t>50)return f?30:50+(5-i)/5*18+(100-w)/100*12;
    const b=100-20*(i/5)-30*(t/65)-50*(w/100);
    return f?Math.max(5,b-22):Math.min(100,Math.max(0,b));
  },
  (i,v,p,t,w,f)=>{
    const hI=100-20*Math.min(1,i/5),hT=100-30*Math.min(1,t/65),hW=100-50*Math.min(1,w/100);
    let s=hI*.30+hT*.32+hW*.38;
    if(f)s*=.65; if(t>55&&i>3)s*=.85; if(v<11.5)s*=.95;
    return Math.min(100,Math.max(0,s));
  }
];
function rfPred(i,v,p,t,w,f){
  const t0=performance.now();
  const m=TREES.map(fn=>fn(i,v,p,t,w,f?1:0)).reduce((a,b)=>a+b,0)/TREES.length;
  return{score:Math.min(100,Math.max(0,m)),ms:(performance.now()-t0).toFixed(2)};
}

// ═══════════════════════════════
// STATE
// ═══════════════════════════════
const N=80;
const buf={ts:[],I:[],T:[],V:[],P:[],W:[],H:[],DT:[],Dev:[],ph:{n:[],h:[],c:[],w:[]}};
let sN=0,dtu=0,fN=0,mxI=0,mxT=0,pHist=[],dHist=[],lastFs='',curInj='none';
let serverConnected=false, hwConnected=false;

const push=(a,v)=>{a.push(v);if(a.length>N)a.shift()};
const tl=()=>new Date().toLocaleTimeString('en-US',{hour12:false});
const se=(id,v)=>{const e=document.getElementById(id);if(e)e.textContent=v};
const pct=(id,v)=>{const e=document.getElementById(id);if(e)e.style.width=Math.min(100,Math.max(0,v))+'%'};

// ═══════════════════════════════
// SSE CONNECTION
// ═══════════════════════════════
let sse=null;
function connectSSE(){
  setConnBar('offline','📡','Connecting to server...','Opening SSE stream at /stream');
  sse=new EventSource('/stream');

  sse.onopen=()=>{
    serverConnected=true;
    setPill('SERVER LIVE','var(--blue)');
    setConnBar('sim','⏵','Simulation Mode Active','Server connected — waiting for ESP32 hardware');
    document.getElementById('sim-badge').classList.add('show');
    addLog('Server connected — simulation running','info');
  };

  sse.onmessage=e=>{
    try{
      const d=JSON.parse(e.data);
      if(d._type==='hw_connected'){
        hwConnected=true;
        setPill('ESP32 LIVE','var(--green)');
        setConnBar('hw','✅','ESP32 Hardware Connected','Real sensor data streaming from your ESP32');
        se('src-pill','⬡ ESP32'); document.getElementById('src-pill').style.color='var(--green)';
        se('s-src','Hardware (ESP32)');
        document.getElementById('sim-badge').classList.remove('show');
        addLog('ESP32 connected — real sensor data active','info');
      }else if(d._type==='hw_disconnected'){
        hwConnected=false;
        setPill('SIMULATION','var(--orange)');
        setConnBar('sim','⏵','Simulation Mode Active','Hardware disconnected — simulation resumed');
        se('src-pill','⏵ SIM'); document.getElementById('src-pill').style.color='var(--orange)';
        se('s-src','Simulation');
        document.getElementById('sim-badge').classList.add('show');
        addLog('Hardware disconnected — simulation resumed','warn');
      }else if(d._type==='inject_mode'){
        updInjBtns(d.mode);
      }else if(!d._type){
        processData(d);
      }
    }catch(x){}
  };

  sse.onerror=()=>{
    serverConnected=false;
    setPill('OFFLINE','var(--red)');
    setConnBar('offline','❌','Server Offline','Run: python dtwin_v4.py in terminal');
    document.getElementById('sim-badge').classList.remove('show');
  };
}

function setConnBar(type, icon, title, detail){
  const bar=document.getElementById('conn-bar');
  bar.className='conn-bar '+type;
  bar.querySelector('.conn-icon').textContent=icon;
  document.getElementById('conn-title').textContent=title;
  document.getElementById('conn-detail').textContent=detail;
}

// ═══════════════════════════════
// INJECT — posts to server so it works with BOTH sim AND real hardware
// ═══════════════════════════════
function inject(mode){
  fetch('/inject',{
    method:'POST',
    headers:{'Content-Type':'application/json'},
    body:JSON.stringify({mode})
  }).then(r=>r.json()).then(()=>{
    updInjBtns(mode);
    const msgs={
      heat:'🌡 Overheat injection active — temp ramping up',
      current:'⚡ Overcurrent injection — current spiking',
      wear:'⚙ Wear injection — wear elevated',
      none:'✓ Injection cleared — back to normal'
    };
    addLog(msgs[mode], mode==='none'?'info':'crit');
  }).catch(()=>{
    addLog('Inject failed — is server running?','warn');
  });
}

function updInjBtns(mode){
  curInj=mode;
  ['heat','curr','wear','none'].forEach(m=>{
    const el=document.getElementById('bi-'+m);
    if(el) el.classList.toggle('active', m===mode);
  });
  const badge=document.getElementById('inj-badge');
  if(mode!=='none'){
    badge.textContent='⚠ '+mode.toUpperCase()+' INJECT ON';
    badge.classList.add('show');
  }else{
    badge.classList.remove('show');
  }
}

// ═══════════════════════════════
// DATA PROCESSING
// ═══════════════════════════════
function processData(d){
  const I=+d.current||0, V=+d.voltage||0, T=+d.temperature||0;
  const W=+d.wear||Math.min(100,sN*.01+10);
  const P=+d.power||(V*I); const F=+d.fault||0;
  const src=d._source||'sim';

  // If source is simulation, mark it clearly
  const isSim = src==='simulation';
  se('s-src', isSim ? 'Simulation' : 'Hardware (ESP32)');
  document.getElementById('src-pill').style.color = isSim ? 'var(--orange)' : 'var(--green)';

  const rf=rfPred(I,V,P,T,W,F);
  const H=Math.min(100,Math.max(0,100-15*Math.min(1,I/5)-25*Math.min(1,T/65)-40*Math.min(1,W/100)));
  const DT=rf.score, Dev=Math.abs(H-DT);

  const pH=Math.min(1,Math.max(0,(T-40)/30));
  const pI=Math.min(1,Math.max(0,(I-3)/2.5));
  const pW=Math.min(1,Math.max(0,(W-50)/60));
  const pN=Math.max(0,1-Math.max(pH,pI,pW));

  sN++; se('n-samples',sN);
  const l=tl();
  push(buf.ts,l); push(buf.I,I); push(buf.T,T); push(buf.V,V); push(buf.P,P);
  push(buf.W,W); push(buf.H,H); push(buf.DT,DT); push(buf.Dev,Dev);
  push(buf.ph.h,+(pH*100).toFixed(1)); push(buf.ph.c,+(pI*100).toFixed(1));
  push(buf.ph.w,+(pW*100).toFixed(1)); push(buf.ph.n,+(pN*100).toFixed(1));

  if(I>mxI)mxI=I; if(T>mxT)mxT=T;
  pHist.push(P); if(pHist.length>60)pHist.shift();
  dHist.push(Dev); if(dHist.length>60)dHist.shift();
  dtu++;

  updCards(I,V,T,P,W,H,DT,Dev);
  drawGauge(H);
  updPreds(I,T,W,H);
  chkAlerts(I,T,W,H,Dev);
  updCharts();

  se('s-inf',rf.ms+'ms');
  se('s-upd',dtu);
  se('s-dev',(dHist.reduce((a,b)=>a+b,0)/dHist.length).toFixed(2));
}

function updCards(I,V,T,P,W,H,DT,Dev){
  se('v-I',I.toFixed(2)); se('mx-I',mxI.toFixed(2)); pct('b-I',(I/5)*100);
  setTr('tr-I',buf.I,'A'); wCard('card-I',I,3.5,4.0);
  se('v-T',T.toFixed(1)); se('mx-T',mxT.toFixed(1)); pct('b-T',(T/80)*100);
  setTr('tr-T',buf.T,'°'); wCard('card-T',T,45,55);
  se('v-V',V.toFixed(1)); pct('b-V',((V-0)/14)*100);
  se('tr-V',V>11.5&&V<12.5?'Nominal':V===0?'No load':'⚠ Check');
  se('v-P',P.toFixed(1));
  const ap=pHist.reduce((a,b)=>a+b,0)/pHist.length||0; se('av-P',ap.toFixed(1));
  pct('b-P',(P/65)*100);
  se('v-W',Math.round(W)); pct('b-W',W); se('li-W',Math.round(100-W)+'%');
  wCard('card-W',W,70,85);

  const hc=H>70?'var(--green)':H>50?'var(--yellow)':'var(--red)';
  document.getElementById('v-H').style.color=hc;
  se('v-H',Math.round(H)); se('v-DT',DT.toFixed(1)); se('v-Dev',Dev.toFixed(1));
  pct('b-H',H);
  document.getElementById('b-H').style.background=H>70?'linear-gradient(90deg,#276749,var(--green))':H>50?'linear-gradient(90deg,#b7791f,var(--yellow))':'linear-gradient(90deg,#9b2c2c,var(--red))';
  document.getElementById('ha-H').style.background=hc;

  const dc=Dev<5?'var(--green)':Dev<10?'var(--yellow)':'var(--red)';
  se('dev-val','Δ '+Dev.toFixed(1));
  document.getElementById('dev-val').style.color=dc;
  pct('dev-fill',(Dev/20)*100);
  document.getElementById('dev-fill').style.background=dc;
  se('dt-big',DT.toFixed(1));
}

function wCard(id,v,w,c){
  const el=document.getElementById(id);
  el.classList.remove('warn','crit');
  if(v>=c)el.classList.add('crit');
  else if(v>=w)el.classList.add('warn');
}

function setTr(id,a,u){
  if(a.length<3)return;
  const d=a[a.length-1]-a[a.length-3];
  se(id,(d>0.05?'↑':d<-0.05?'↓':'→')+' '+Math.abs(d).toFixed(2)+u);
}

function drawGauge(H){
  const cv=document.getElementById('gauge-c');
  const ctx=cv.getContext('2d'), cx=80, cy=97, r=70;
  ctx.clearRect(0,0,160,100);
  ctx.beginPath(); ctx.arc(cx,cy,r,Math.PI,2*Math.PI);
  ctx.lineWidth=10; ctx.strokeStyle='rgba(255,255,255,.06)'; ctx.stroke();
  const col=H>70?'#68d391':H>50?'#fbd38d':'#fc8181';
  const g=ctx.createLinearGradient(cx-r,cy,cx+r,cy);
  g.addColorStop(0,'#63b3ed'); g.addColorStop(1,col);
  ctx.beginPath(); ctx.arc(cx,cy,r,Math.PI,Math.PI+Math.PI*(H/100));
  ctx.lineWidth=10; ctx.strokeStyle=g; ctx.lineCap='round'; ctx.stroke();
  for(let i=0;i<=10;i++){
    const a=Math.PI+(Math.PI*i/10);
    ctx.beginPath();
    ctx.moveTo(cx+Math.cos(a)*(r-12),cy+Math.sin(a)*(r-12));
    ctx.lineTo(cx+Math.cos(a)*(r-5),cy+Math.sin(a)*(r-5));
    ctx.lineWidth=1.5; ctx.strokeStyle='rgba(255,255,255,.1)'; ctx.stroke();
  }
  const n=document.getElementById('g-num');
  n.textContent=Math.round(H); n.style.color=col;
  const b=document.getElementById('hs-badge');
  b.className='hs-badge '+(H>70?'hs-normal':H>50?'hs-warn':'hs-crit');
  b.textContent=H>70?'● NORMAL':H>50?'⚠ WARNING':'🔴 CRITICAL';
}

function updPreds(I,T,W,H){
  const tTr=buf.T.length>10?(buf.T[buf.T.length-1]-buf.T[buf.T.length-10])/10:0;
  const iTr=buf.I.length>5?(buf.I[buf.I.length-1]-buf.I[buf.I.length-5])/5:0;

  if(T>55)sp('pi-T','crit','pv-T','pd-T','⚠ CRITICAL',`T=${T.toFixed(1)}°C — FAULT`,'var(--red)');
  else if(T>45||tTr>.4){
    const ttf=tTr>0?((55-T)/tTr).toFixed(0):null;
    sp('pi-T','warn','pv-T','pd-T',`T=${T.toFixed(1)}°C`,ttf?`Fault in ~${ttf}s`:`Rising +${tTr.toFixed(2)}°/s`,'var(--yellow)');
  }else sp('pi-T','ok','pv-T','pd-T',`T=${T.toFixed(1)}°C`,'Safe (limit 55°C)','var(--green)');

  if(I>4)sp('pi-I','crit','pv-I','pd-I','⚠ CRITICAL',`I=${I.toFixed(2)}A — FAULT`,'var(--red)');
  else if(I>3||iTr>.08){
    const ttf=iTr>0?((4-I)/iTr).toFixed(0):null;
    sp('pi-I','warn','pv-I','pd-I',`I=${I.toFixed(2)}A`,ttf?`Fault in ~${ttf}s`:'Trending up','var(--yellow)');
  }else sp('pi-I','ok','pv-I','pd-I',`I=${I.toFixed(2)}A`,'Within limits','var(--green)');

  if(W>85)sp('pi-W','crit','pv-W','pd-W',`${W.toFixed(0)}% worn`,'Replace soon','var(--red)');
  else if(W>70)sp('pi-W','warn','pv-W','pd-W',`${W.toFixed(0)}% worn`,'Monitor closely','var(--yellow)');
  else sp('pi-W','ok','pv-W','pd-W',W.toFixed(0)+'% worn',`${(100-W).toFixed(0)}% life left`,'var(--green)');

  if(buf.H.length>10){
    const sl=buf.H.slice(-Math.min(20,buf.H.length));
    const delta=(sl[sl.length-1]-sl[0])/sl.length;
    const f60=Math.min(100,Math.max(0,H+delta*60)), drop=H-f60;
    if(drop>15)sp('pi-H','crit','pv-H','pd-H',`→${f60.toFixed(0)} in 60s`,`Dropping ${drop.toFixed(1)} pts`,'var(--red)');
    else if(drop>5)sp('pi-H','warn','pv-H','pd-H',`→${f60.toFixed(0)} in 60s`,`Declining ${drop.toFixed(1)} pts`,'var(--yellow)');
    else sp('pi-H','ok','pv-H','pd-H','Stable',`Forecast: ${f60.toFixed(0)}/100`,'var(--green)');
  }
}

function sp(cid,state,vid,did,val,det,col){
  document.getElementById(cid).className='pred-item '+state;
  const v=document.getElementById(vid); if(v){v.textContent=val;v.style.color=col;}
  const d=document.getElementById(did); if(d)d.textContent=det;
}

function chkAlerts(I,T,W,H,Dev){
  const bar=document.getElementById('alert-bar');
  let a=[];
  if(T>55)a.push(`OVERTEMP: ${T.toFixed(1)}°C`);
  if(I>4)a.push(`OVERCURRENT: ${I.toFixed(2)}A`);
  if(W>85)a.push(`HIGH WEAR: ${W.toFixed(0)}%`);
  if(H<30)a.push(`CRITICAL HEALTH: ${H.toFixed(0)}`);
  if(a.length){
    bar.classList.add('show');
    se('alert-msg',a.join('  |  '));
    if(a.join('')!==lastFs){fN++;se('s-flt',fN);addLog(a[0],'crit');lastFs=a.join('');}
  }else{
    bar.classList.remove('show');
    if(lastFs){addLog('System returned to normal','info');lastFs='';}
  }
}

// ═══════════════════════════════
// CHARTS
// ═══════════════════════════════
Chart.defaults.font.family="'JetBrains Mono',monospace";
Chart.defaults.font.size=9;
Chart.defaults.color='rgba(113,128,150,.9)';

const cOpts={
  responsive:true, maintainAspectRatio:false, animation:{duration:0},
  plugins:{
    legend:{position:'top',labels:{boxWidth:9,padding:8,color:'rgba(226,232,240,.8)'}},
    tooltip:{backgroundColor:'rgba(15,22,35,.95)',borderColor:'rgba(99,179,237,.2)',borderWidth:1,padding:8}
  },
  scales:{
    x:{grid:{color:'rgba(99,179,237,.04)'},ticks:{maxTicksLimit:7,maxRotation:0}},
    y:{grid:{color:'rgba(99,179,237,.04)'}}
  }
};

const mc=new Chart(document.getElementById('mc'),{type:'line',data:{labels:[],datasets:[
  {label:'Current A',data:[],borderColor:'#63b3ed',tension:.4,borderWidth:2,pointRadius:0,fill:false},
  {label:'Temp÷10',data:[],borderColor:'#f6ad55',tension:.4,borderWidth:2,pointRadius:0,fill:false},
  {label:'Volt−9',data:[],borderColor:'#4fd1c5',tension:.4,borderWidth:2,pointRadius:0,fill:false},
  {label:'Power÷10',data:[],borderColor:'#b794f4',tension:.4,borderWidth:2,pointRadius:0,fill:false},
]},options:{...cOpts,scales:{x:{...cOpts.scales.x,ticks:{maxTicksLimit:7,maxRotation:0}},y:{...cOpts.scales.y,min:0,max:20}}}});

const cc=new Chart(document.getElementById('cmp-c'),{type:'line',data:{labels:[],datasets:[
  {label:'Actual Health',data:[],borderColor:'#68d391',tension:.4,borderWidth:2,pointRadius:0,fill:false},
  {label:'DT Predicted',data:[],borderColor:'#63b3ed',tension:.4,borderWidth:1.5,pointRadius:0,fill:false,borderDash:[5,3]},
]},options:{...cOpts,scales:{x:{...cOpts.scales.x,ticks:{maxTicksLimit:6,maxRotation:0}},y:{...cOpts.scales.y,min:0,max:100}}}});

const fc=new Chart(document.getElementById('flt-c'),{type:'line',data:{labels:[],datasets:[
  {label:'Normal%',data:[],borderColor:'#68d391',tension:.4,borderWidth:1.5,pointRadius:0,fill:false},
  {label:'Overheat%',data:[],borderColor:'#f6ad55',tension:.4,borderWidth:1.5,pointRadius:0,fill:false},
  {label:'Overcurrent%',data:[],borderColor:'#63b3ed',tension:.4,borderWidth:1.5,pointRadius:0,fill:false},
  {label:'Wear%',data:[],borderColor:'#fbd38d',tension:.4,borderWidth:1.5,pointRadius:0,fill:false},
]},options:{...cOpts,scales:{x:{...cOpts.scales.x,ticks:{maxTicksLimit:6,maxRotation:0}},y:{...cOpts.scales.y,min:0,max:100}}}});

let tv='s';
function stab(v,el){
  document.querySelectorAll('.ctab').forEach(t=>t.classList.remove('on'));
  el.classList.add('on'); tv=v; updCharts();
}

function updCharts(){
  if(tv==='s'){
    mc.data.labels=[...buf.ts];
    mc.data.datasets=[
      {label:'Current A',data:[...buf.I],borderColor:'#63b3ed',tension:.4,borderWidth:2,pointRadius:0,fill:false},
      {label:'Temp÷10',data:buf.T.map(v=>v/10),borderColor:'#f6ad55',tension:.4,borderWidth:2,pointRadius:0,fill:false},
      {label:'Volt−9',data:buf.V.map(v=>Math.max(0,v-9)),borderColor:'#4fd1c5',tension:.4,borderWidth:2,pointRadius:0,fill:false},
      {label:'Power÷10',data:buf.P.map(v=>v/10),borderColor:'#b794f4',tension:.4,borderWidth:2,pointRadius:0,fill:false},
    ];
  }else if(tv==='h'){
    mc.data.labels=[...buf.ts];
    mc.data.datasets=[{label:'Health Score',data:[...buf.H],borderColor:'#68d391',backgroundColor:'rgba(104,211,145,.07)',tension:.4,borderWidth:2,pointRadius:0,fill:true}];
  }else if(tv==='t'){
    mc.data.labels=[...buf.ts];
    mc.data.datasets=[
      {label:'Actual Health',data:[...buf.H],borderColor:'#68d391',tension:.4,borderWidth:2,pointRadius:0,fill:false},
      {label:'DT Predicted',data:[...buf.DT],borderColor:'#63b3ed',tension:.4,borderWidth:2,pointRadius:0,fill:false,borderDash:[5,3]},
      {label:'Deviation×4',data:buf.Dev.map(v=>v*4),borderColor:'#fc8181',tension:.4,borderWidth:1.5,pointRadius:0,fill:false},
    ];
  }else if(tv==='f'){
    mc.data.labels=[...buf.ts];
    mc.data.datasets=[
      {label:'Normal%',data:[...buf.ph.n],borderColor:'#68d391',tension:.4,borderWidth:1.5,pointRadius:0,fill:false},
      {label:'Overheat%',data:[...buf.ph.h],borderColor:'#f6ad55',tension:.4,borderWidth:1.5,pointRadius:0,fill:false},
      {label:'Overcurrent%',data:[...buf.ph.c],borderColor:'#63b3ed',tension:.4,borderWidth:1.5,pointRadius:0,fill:false},
      {label:'Wear%',data:[...buf.ph.w],borderColor:'#fbd38d',tension:.4,borderWidth:1.5,pointRadius:0,fill:false},
    ];
  }
  mc.update('none');
  cc.data.labels=[...buf.ts]; cc.data.datasets[0].data=[...buf.H]; cc.data.datasets[1].data=[...buf.DT]; cc.update('none');
  fc.data.labels=[...buf.ts]; fc.data.datasets[0].data=[...buf.ph.n]; fc.data.datasets[1].data=[...buf.ph.h]; fc.data.datasets[2].data=[...buf.ph.c]; fc.data.datasets[3].data=[...buf.ph.w]; fc.update('none');
}

function addLog(msg,level){
  const l=document.getElementById('log-list'), e=document.createElement('div');
  e.className='log-entry '+level;
  const t=new Date().toLocaleTimeString('en-US',{hour12:false});
  const k=level==='crit'?'[FAULT]':level==='warn'?'[WARN]':'[INFO]';
  e.innerHTML=`<span class="le-t">${t}</span><span class="le-k">${k}</span><span class="le-m">${msg}</span>`;
  l.insertBefore(e,l.firstChild);
  while(l.children.length>120)l.removeChild(l.lastChild);
}
function clrLog(){document.getElementById('log-list').innerHTML='';}
function setPill(lbl,col){
  const l=document.getElementById('conn-lbl'), d=document.getElementById('conn-dot');
  if(l){l.textContent=lbl; l.style.color=col;}
  if(d){d.style.background=col; d.style.boxShadow='0 0 5px '+col;}
}

setInterval(()=>{
  const n=new Date();
  se('clk',n.toLocaleTimeString('en-US',{hour12:false}));
  se('datelbl',n.toDateString());
},1000);

// Load server IP into how-to box
fetch('/status').then(r=>r.json()).then(d=>{
  const ip=d.lan_ip||'YOUR_IP';
  document.getElementById('esp32-code').textContent =
`// In your dtwin_esp32_v3.ino, find this line and update it:

#define SERVER_IP   "${ip}"    // ← Your laptop IP (already correct if shown)
#define SERVER_PORT 5000

// Make sure your ESP32 WiFi matches:
#define WIFI_SSID     "Mukesh"
#define WIFI_PASSWORD "mslm5710"

// Then upload to ESP32 — it will auto-connect to this dashboard`;
  document.getElementById('test-url').textContent=`http://${ip}:5000`;
}).catch(()=>{});

window.addEventListener('load',()=>{
  se('datelbl',new Date().toDateString());
  addLog('DTWIN v4 loaded','info');
  connectSSE();
});
</script>
</html>"""

# ── HTTP HANDLER ──────────────────────────────────────────────────────────────
class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args): pass
    def _cors(self):
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, OPTIONS')
        self.send_header('Access-Control-Allow-Headers', 'Content-Type')

    def do_OPTIONS(self):
        self.send_response(200); self._cors(); self.end_headers()

    def do_GET(self):
        if self.path in ('/', '/index.html'):
            body = HTML.encode('utf-8')
            self.send_response(200)
            self.send_header('Content-Type', 'text/html; charset=utf-8')
            self.send_header('Content-Length', str(len(body)))
            self._cors(); self.end_headers(); self.wfile.write(body)

        elif self.path == '/stream':
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-cache')
            self.send_header('Connection', 'keep-alive')
            self.send_header('X-Accel-Buffering', 'no')
            self._cors(); self.end_headers()
            q = Queue(maxsize=300)
            with sse_lock: sse_clients.append(q)
            print(f"  Browser connected (clients: {len(sse_clients)})")
            try:
                self.wfile.write(f"data: {json.dumps({'_type':'connected'})}\n\n".encode())
                self.wfile.flush()
                while True:
                    try:
                        self.wfile.write(q.get(timeout=20)); self.wfile.flush()
                    except Empty:
                        self.wfile.write(b": ping\n\n"); self.wfile.flush()
            except (BrokenPipeError, ConnectionResetError, OSError): pass
            finally:
                with sse_lock:
                    if q in sse_clients: sse_clients.remove(q)
                print(f"  Browser disconnected (clients: {len(sse_clients)})")

        elif self.path == '/status':
            payload = json.dumps({
                'esp32_connected': esp32_connected,
                'inject_mode': inject_mode,
                'sample_count': sample_count,
                'lan_ip': lan_ip,
            }).encode()
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self._cors(); self.end_headers(); self.wfile.write(payload)
        else:
            self.send_error(404)

    def do_POST(self):
        global inject_mode, sample_count, esp32_connected, heat_step, curr_step, last_esp32_data
        length = int(self.headers.get('Content-Length', 0))
        body = self.rfile.read(length).decode('utf-8', errors='ignore').strip()
        try:    data = json.loads(body) if body else {}
        except: self.send_response(400); self.end_headers(); return

        if self.path == '/data':
            if not esp32_connected:
                esp32_connected = True
                print("  ESP32 CONNECTED — real sensor data active")
                broadcast({'_type': 'hw_connected'})
            last_esp32_data = time.time()   # ← watchdog heartbeat
            data = apply_inject(data)
            data['_source'] = 'hardware'
            sample_count += 1
            data['_sample'] = sample_count
            broadcast(data)
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self._cors(); self.end_headers(); self.wfile.write(b'{"ok":true}')

        elif self.path == '/inject':
            inject_mode = data.get('mode', 'none')
            heat_step = curr_step = 0
            broadcast({'_type': 'inject_mode', 'mode': inject_mode})
            print(f"  Inject mode: {inject_mode}")
            self.send_response(200)
            self.send_header('Content-Type', 'application/json')
            self._cors(); self.end_headers()
            self.wfile.write(json.dumps({'ok': True, 'mode': inject_mode}).encode())

        elif self.path == '/disconnect':
            esp32_connected = False
            broadcast({'_type': 'hw_disconnected'})
            self.send_response(200); self._cors(); self.end_headers(); self.wfile.write(b'{"ok":true}')
        else:
            self.send_error(404)

# ── THREADED SERVER (fixes SSE + ESP32 POST blocking each other) ─────────────
class ThreadedHTTPServer(ThreadingMixIn, HTTPServer):
    daemon_threads = True          # threads die when main process exits
    allow_reuse_address = True     # prevent "address already in use" on restart

# ── ESP32 connection watchdog — marks disconnected if no data for 5 s ────────
last_esp32_data = 0   # epoch time of last POST /data

def watchdog_thread():
    global esp32_connected, last_esp32_data
    while True:
        time.sleep(2)
        if esp32_connected and last_esp32_data > 0:
            if time.time() - last_esp32_data > 5:
                esp32_connected = False
                last_esp32_data = 0
                print("  [WATCHDOG] ESP32 timed out — switching to simulation")
                broadcast({'_type': 'hw_disconnected'})

# ── MAIN ─────────────────────────────────────────────────────────────────────
try:
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    s.connect(('8.8.8.8', 80)); lan_ip = s.getsockname()[0]; s.close()
except: lan_ip = '127.0.0.1'

PORT = 5000
threading.Thread(target=sim_thread,  daemon=True).start()
threading.Thread(target=watchdog_thread, daemon=True).start()
server = ThreadedHTTPServer(('0.0.0.0', PORT), Handler)

print(f"""
╔══════════════════════════════════════════════════════╗
║         DTWIN v4 FIXED — Digital Twin Dashboard      ║
╠══════════════════════════════════════════════════════╣
║  Open in browser : http://localhost:{PORT}              ║
║  Your LAN IP     : http://{lan_ip}:{PORT}         ║
╠══════════════════════════════════════════════════════╣
║  ESP32 sends to  : POST http://{lan_ip}:{PORT}/data ║
╠══════════════════════════════════════════════════════╣
║  FIXES: Multi-threaded server + ESP32 watchdog       ║
╚══════════════════════════════════════════════════════╝
""")

try:    server.serve_forever()
except KeyboardInterrupt: print("\nStopped.")
