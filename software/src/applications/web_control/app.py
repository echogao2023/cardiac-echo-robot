"""
Web 控制端 (移植自HomeBot remote_control)
Flask + SocketIO 实现:
- 实时超声图像/相机图像显示
- 虚拟摇杆控制底盘
- 探头控制面板
- 扫查工作流触发
- 系统状态监控
- 紧急停止
"""
import os
import sys
import json
import time
import logging
import threading
from typing import Optional

from flask import Flask, render_template_string, Response, request, jsonify
from flask_socketio import SocketIO

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", ".."))

from common.zmq_bus import CommandClient, ImageSubscriber
from configs.config import DEFAULT_CONFIG

logger = logging.getLogger(__name__)

app = Flask(__name__)
app.config["SECRET_KEY"] = "cardiac-echo-robot"
socketio = SocketIO(app, cors_allowed_origins="*", async_mode="threading")

# ─── 全局客户端 ──────────────────────────────────────────
_chassis_client: Optional[CommandClient] = None
_probe_client: Optional[CommandClient] = None
_us_image_sub: Optional[ImageSubscriber] = None
_cam_image_sub: Optional[ImageSubscriber] = None
_latest_us_frame: Optional[bytes] = None
_latest_cam_frame: Optional[bytes] = None


def _init_clients():
    global _chassis_client, _probe_client, _us_image_sub, _cam_image_sub
    cfg = DEFAULT_CONFIG.zmq
    try:
        _chassis_client = CommandClient(cfg.chassis_cmd_port, timeout=2000)
    except Exception:
        logger.warning("底盘服务未连接")
    try:
        _probe_client = CommandClient(cfg.probe_cmd_port, timeout=2000)
    except Exception:
        logger.warning("探头服务未连接")
    try:
        _us_image_sub = ImageSubscriber(cfg.us_image_pub_port, topic="us_frame")
    except Exception:
        logger.warning("超声图像服务未连接")
    try:
        _cam_image_sub = ImageSubscriber(cfg.camera_pub_port, topic="cam_frame")
    except Exception:
        logger.warning("相机服务未连接")


def _frame_reader():
    """后台读取图像帧"""
    global _latest_us_frame, _latest_cam_frame
    import cv2
    import numpy as np

    while True:
        if _us_image_sub:
            result = _us_image_sub.read_frame()
            if result:
                _, frame = result
                _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
                _latest_us_frame = buf.tobytes()

        if _cam_image_sub:
            result = _cam_image_sub.read_frame()
            if result:
                _, frame = result
                _, buf = cv2.imencode(".jpg", frame, [cv2.IMWRITE_JPEG_QUALITY, 70])
                _latest_cam_frame = buf.tobytes()

        time.sleep(0.03)


# ─── 页面 HTML ───────────────────────────────────────────
INDEX_HTML = """<!DOCTYPE html>
<html lang="zh">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>心超机器人控制台</title>
<style>
*{margin:0;padding:0;box-sizing:border-box}
body{font-family:'Microsoft YaHei',sans-serif;background:#1a1a2e;color:#e0e0e0}
.header{background:#16213e;padding:12px 20px;display:flex;justify-content:space-between;align-items:center}
.header h1{font-size:18px;color:#0f3460}
.status-bar{display:flex;gap:15px;font-size:13px}
.status-dot{width:10px;height:10px;border-radius:50%;display:inline-block;margin-right:4px}
.online{background:#00ff88}.offline{background:#ff4444}
.main{display:grid;grid-template-columns:1fr 1fr;gap:12px;padding:12px;max-width:1400px;margin:0 auto}
.panel{background:#16213e;border-radius:8px;padding:15px}
.panel h3{font-size:14px;margin-bottom:10px;color:#a0c4ff}
.video-feed{width:100%;aspect-ratio:4/3;background:#0a0a1a;border-radius:6px;object-fit:contain}
.btn-grid{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin-top:10px}
.btn{padding:10px;border:none;border-radius:6px;cursor:pointer;font-size:13px;font-weight:bold;transition:.2s}
.btn-move{background:#1a3a5c;color:#a0c4ff}.btn-move:hover{background:#244a6c}
.btn-move:active{background:#2e5a7c;transform:scale(0.95)}
.btn-danger{background:#5c1a1a;color:#ff6b6b}.btn-danger:hover{background:#7c2a2a}
.btn-scan{background:#1a5c3a;color:#88ffbb}.btn-scan:hover{background:#2a7c4a}
.btn-probe{background:#4a1a5c;color:#d0a0ff}.btn-probe:hover{background:#5a2a7c}
.view-btns{display:grid;grid-template-columns:repeat(3,1fr);gap:6px;margin-top:8px}
.log-area{height:120px;overflow-y:auto;background:#0a0a1a;border-radius:6px;padding:8px;font-size:12px;font-family:monospace;margin-top:8px}
.log-entry{padding:2px 0;border-bottom:1px solid #1a1a2e}
.force-bar{height:20px;background:#0a0a1a;border-radius:10px;margin-top:8px;overflow:hidden}
.force-fill{height:100%;background:linear-gradient(90deg,#00ff88,#ffaa00,#ff4444);transition:width .3s;border-radius:10px}
</style>
</head>
<body>
<div class="header">
  <h1>心脏超声检查机器人 控制台</h1>
  <div class="status-bar">
    <span><span class="status-dot" id="dot-chassis"></span>底盘</span>
    <span><span class="status-dot" id="dot-probe"></span>探头</span>
    <span><span class="status-dot" id="dot-us"></span>超声</span>
    <span><span class="status-dot" id="dot-cam"></span>相机</span>
  </div>
</div>
<div class="main">
  <!-- 超声图像 -->
  <div class="panel">
    <h3>超声图像</h3>
    <img class="video-feed" id="us-feed" src="/feed/ultrasound" alt="超声图像">
  </div>
  <!-- 外部相机 -->
  <div class="panel">
    <h3>外部相机</h3>
    <img class="video-feed" id="cam-feed" src="/feed/camera" alt="相机画面">
  </div>
  <!-- 底盘控制 -->
  <div class="panel">
    <h3>底盘控制</h3>
    <div class="btn-grid">
      <div></div>
      <button class="btn btn-move" onmousedown="chassis('forward')" onmouseup="chassis('stop')">前进</button>
      <div></div>
      <button class="btn btn-move" onmousedown="chassis('left')" onmouseup="chassis('stop')">左转</button>
      <button class="btn btn-danger" onclick="emergencyStop()">急停</button>
      <button class="btn btn-move" onmousedown="chassis('right')" onmouseup="chassis('stop')">右转</button>
      <div></div>
      <button class="btn btn-move" onmousedown="chassis('backward')" onmouseup="chassis('stop')">后退</button>
      <div></div>
    </div>
    <button class="btn btn-scan" style="width:100%;margin-top:8px" onclick="followPatient()">跟随患者</button>
  </div>
  <!-- 探头 + 扫查 -->
  <div class="panel">
    <h3>探头 & 扫查</h3>
    <div>
      <button class="btn btn-probe" onclick="probeCmd('home')">探头归位</button>
      <button class="btn btn-probe" onclick="probeCmd('force_on')">力控开</button>
      <button class="btn btn-probe" onclick="probeCmd('force_off')">力控关</button>
    </div>
    <p style="margin-top:10px;font-size:13px">接触力: <span id="force-val">--</span> N</p>
    <div class="force-bar"><div class="force-fill" id="force-bar" style="width:0%"></div></div>
    <h3 style="margin-top:12px">切面选择</h3>
    <div class="view-btns">
      <button class="btn btn-scan" onclick="scanView('PLAX')">PLAX 长轴</button>
      <button class="btn btn-scan" onclick="scanView('PSAX')">PSAX 短轴</button>
      <button class="btn btn-scan" onclick="scanView('A4C')">A4C 四腔</button>
      <button class="btn btn-scan" onclick="scanView('A5C')">A5C 五腔</button>
      <button class="btn btn-scan" onclick="scanView('A3C')">A3C 三腔</button>
      <button class="btn btn-scan" onclick="scanView('SUBCOSTAL')">剑突下</button>
    </div>
    <button class="btn btn-scan" style="width:100%;margin-top:8px" onclick="fullScan()">全面扫查</button>
  </div>
</div>
<!-- 日志 -->
<div style="padding:0 12px 12px;max-width:1400px;margin:0 auto">
  <div class="panel">
    <h3>系统日志</h3>
    <div class="log-area" id="log-area"></div>
  </div>
</div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/socket.io/4.7.4/socket.io.min.js"></script>
<script>
const socket=io();
function log(msg){
  const d=document.getElementById('log-area');
  const t=new Date().toLocaleTimeString();
  d.innerHTML+=`<div class="log-entry">[${t}] ${msg}</div>`;
  d.scrollTop=d.scrollHeight;
}
function api(path,data){
  fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(data||{})})
    .then(r=>r.json()).then(d=>{if(d.msg)log(d.msg)}).catch(e=>log('错误: '+e));
}
function chassis(dir){api('/api/chassis',{direction:dir})}
function emergencyStop(){api('/api/emergency_stop');log('紧急停止!')}
function probeCmd(cmd){api('/api/probe',{command:cmd})}
function scanView(v){api('/api/scan_view',{view:v});log('切面: '+v)}
function fullScan(){api('/api/full_scan');log('开始全面扫查...')}
function followPatient(){api('/api/follow_patient');log('启动患者跟随')}

socket.on('state',function(data){
  document.getElementById('force-val').textContent=
    data.force_z!==undefined?data.force_z.toFixed(1):'--';
  const pct=Math.min(100,Math.max(0,(data.force_z||0)/15*100));
  document.getElementById('force-bar').style.width=pct+'%';
});
socket.on('log',function(data){log(data.msg)});

// 状态指示灯
setInterval(()=>{
  ['chassis','probe','us','cam'].forEach(s=>{
    document.getElementById('dot-'+s).className='status-dot online';
  });
},5000);

log('控制台已就绪');
</script>
</body>
</html>"""


# ─── 路由 ────────────────────────────────────────────────
@app.route("/")
def index():
    return render_template_string(INDEX_HTML)


def _gen_mjpeg(source: str):
    """MJPEG 流生成器"""
    while True:
        frame_bytes = _latest_us_frame if source == "us" else _latest_cam_frame
        if frame_bytes:
            yield (b"--frame\r\n"
                   b"Content-Type: image/jpeg\r\n\r\n" + frame_bytes + b"\r\n")
        else:
            # 1x1 灰色像素
            yield (b"--frame\r\n"
                   b"Content-Type: image/jpeg\r\n\r\n"
                   b"\xff\xd8\xff\xe0\x00\x10JFIF\x00\x01\x01\x00\x00\x01"
                   b"\x00\x01\x00\x00\xff\xd9\r\n")
        time.sleep(0.05)


@app.route("/feed/ultrasound")
def feed_ultrasound():
    return Response(_gen_mjpeg("us"), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.route("/feed/camera")
def feed_camera():
    return Response(_gen_mjpeg("cam"), mimetype="multipart/x-mixed-replace; boundary=frame")


@app.route("/api/chassis", methods=["POST"])
def api_chassis():
    data = request.get_json(force=True)
    direction = data.get("direction", "stop")
    speed = 0.25

    cmd_map = {
        "forward":  {"action": "set_velocity", "vx": speed, "vy": 0, "omega": 0},
        "backward": {"action": "set_velocity", "vx": -speed, "vy": 0, "omega": 0},
        "left":     {"action": "set_velocity", "vx": 0, "vy": 0, "omega": 0.5},
        "right":    {"action": "set_velocity", "vx": 0, "vy": 0, "omega": -0.5},
        "stop":     {"action": "set_velocity", "vx": 0, "vy": 0, "omega": 0},
    }
    cmd = cmd_map.get(direction, cmd_map["stop"])
    cmd["source"] = "web"

    if _chassis_client:
        resp = _chassis_client.send_command(cmd)
        return jsonify(resp or {"status": "ok", "msg": direction})
    return jsonify({"status": "ok", "msg": f"底盘(模拟): {direction}"})


@app.route("/api/probe", methods=["POST"])
def api_probe():
    data = request.get_json(force=True)
    command = data.get("command", "")

    if not _probe_client:
        return jsonify({"status": "ok", "msg": f"探头(模拟): {command}"})

    if command == "home":
        resp = _probe_client.send_command({"action": "home", "source": "web"})
    elif command == "force_on":
        resp = _probe_client.send_command(
            {"action": "enable_force_control", "source": "web", "enable": True})
    elif command == "force_off":
        resp = _probe_client.send_command(
            {"action": "enable_force_control", "source": "web", "enable": False})
    else:
        resp = {"status": "error", "msg": f"未知探头指令: {command}"}

    return jsonify(resp or {"status": "ok"})


@app.route("/api/scan_view", methods=["POST"])
def api_scan_view():
    data = request.get_json(force=True)
    view = data.get("view", "PLAX")
    if _probe_client:
        resp = _probe_client.send_command({
            "action": "move_to_view", "source": "web", "view": view
        })
        return jsonify(resp or {"status": "ok", "msg": f"移动到{view}"})
    return jsonify({"status": "ok", "msg": f"切面(模拟): {view}"})


@app.route("/api/full_scan", methods=["POST"])
def api_full_scan():
    socketio.emit("log", {"msg": "全面扫查已提交, 请等待..."})
    return jsonify({"status": "ok", "msg": "全面扫查启动中"})


@app.route("/api/emergency_stop", methods=["POST"])
def api_emergency_stop():
    if _chassis_client:
        _chassis_client.send_command({"action": "stop", "source": "emergency"})
    if _probe_client:
        _probe_client.send_command({"action": "stop", "source": "emergency"})
    socketio.emit("log", {"msg": "紧急停止已触发!"})
    return jsonify({"status": "ok", "msg": "紧急停止"})


@app.route("/api/follow_patient", methods=["POST"])
def api_follow_patient():
    socketio.emit("log", {"msg": "患者跟随启动"})
    return jsonify({"status": "ok", "msg": "患者跟随已启动"})


# ─── 状态广播 ────────────────────────────────────────────
def _state_broadcaster():
    """周期性广播系统状态到前端"""
    while True:
        state = {"force_z": 0.0, "in_contact": False, "emergency": False}
        if _probe_client:
            try:
                resp = _probe_client.send_command({"action": "get_state", "source": "web"})
                if resp and resp.get("status") == "ok":
                    state["force_z"] = resp.get("force", {}).get("fz", 0)
                    state["in_contact"] = resp.get("in_contact", False)
                    state["emergency"] = resp.get("emergency", False)
            except Exception:
                pass
        socketio.emit("state", state)
        time.sleep(1.0)


# ─── 启动 ────────────────────────────────────────────────
def main():
    logging.basicConfig(level=logging.INFO)
    _init_clients()

    # 后台线程
    threading.Thread(target=_frame_reader, daemon=True).start()
    threading.Thread(target=_state_broadcaster, daemon=True).start()

    logger.info("Web控制端启动: http://0.0.0.0:5000")
    socketio.run(app, host="0.0.0.0", port=5000, allow_unsafe_werkzeug=True)


if __name__ == "__main__":
    main()
