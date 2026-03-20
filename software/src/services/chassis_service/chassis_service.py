"""
底盘运动服务 (移植自HomeBot chassis_service)
ZeroMQ REP端: 接收移动指令
支持优先级仲裁
"""
import zmq
import json
import time
import threading
import logging
from typing import Optional

from common.zmq_bus import MessageBus
from hal.chassis.chassis_driver import ChassisDriver
from configs.config import RobotConfig, DEFAULT_CONFIG

logger = logging.getLogger(__name__)


class ChassisArbiter:
    """底盘运动仲裁器 (移植自HomeBot)"""
    PRIORITY_MAP = {
        "emergency": 0,
        "patient_follow": 1,
        "voice": 2,
        "web": 3,
        "auto": 4,
    }

    def __init__(self):
        self._lock = threading.Lock()
        self._commands = {}
        self._emergency = False

    def submit(self, source: str, vx: float, vy: float, omega: float):
        with self._lock:
            self._commands[source] = {
                "source": source,
                "priority": self.PRIORITY_MAP.get(source, 99),
                "vx": vx, "vy": vy, "omega": omega,
                "timestamp": time.time(),
            }

    def get_active(self) -> Optional[dict]:
        with self._lock:
            if self._emergency:
                return {"vx": 0, "vy": 0, "omega": 0, "source": "emergency"}
            now = time.time()
            active = {k: v for k, v in self._commands.items()
                      if now - v["timestamp"] < 1.0}
            if not active:
                return None
            return min(active.values(), key=lambda c: c["priority"])

    def set_emergency(self, state: bool):
        with self._lock:
            self._emergency = state


class ChassisService:
    """底盘运动服务"""

    def __init__(self, config: RobotConfig = DEFAULT_CONFIG):
        self.config = config
        self.chassis = ChassisDriver(
            serial_port=config.chassis.serial_port,
            baudrate=config.chassis.baudrate,
            servo_ids=config.chassis.servo_ids,
            servo_directions=config.chassis.servo_directions,
            wheel_radius=config.chassis.wheel_radius,
            chassis_length=config.chassis.chassis_length,
            chassis_width=config.chassis.chassis_width,
        )
        self.arbiter = ChassisArbiter()
        self._bus = MessageBus()
        self._cmd_socket: Optional[zmq.Socket] = None
        self._running = False

    def start(self):
        logger.info("底盘服务启动中...")
        if not self.chassis.connect():
            logger.warning("底盘连接失败, 使用模拟模式")

        self._cmd_socket = self._bus.create_responder(
            self.config.zmq.chassis_cmd_port
        )

        self._running = True
        self._control_thread = threading.Thread(
            target=self._control_loop, daemon=True
        )
        self._control_thread.start()

        logger.info(f"底盘服务已就绪 (port={self.config.zmq.chassis_cmd_port})")
        self._command_loop()

    def _command_loop(self):
        poller = zmq.Poller()
        poller.register(self._cmd_socket, zmq.POLLIN)

        while self._running:
            events = dict(poller.poll(100))
            if self._cmd_socket in events:
                cmd = self._cmd_socket.recv_json()
                response = self._handle(cmd)
                self._cmd_socket.send_json(response)

    def _handle(self, cmd: dict) -> dict:
        action = cmd.get("action", "")
        source = cmd.get("source", "unknown")

        if action == "set_velocity":
            vx = cmd.get("vx", 0)
            vy = cmd.get("vy", 0)
            omega = cmd.get("omega", 0)
            # 限速
            cfg = self.config.chassis
            vx = max(-cfg.max_linear_speed, min(cfg.max_linear_speed, vx))
            vy = max(-cfg.max_linear_speed, min(cfg.max_linear_speed, vy))
            omega = max(-cfg.max_angular_speed, min(cfg.max_angular_speed, omega))
            self.arbiter.submit(source, vx, vy, omega)
            return {"status": "ok"}

        elif action == "forward_cm":
            dist = cmd.get("distance", 10)
            self.chassis.forward_cm(dist)
            return {"status": "ok", "msg": f"前进{dist}cm"}

        elif action == "rotate_deg":
            deg = cmd.get("degrees", 90)
            self.chassis.rotate_deg(deg)
            return {"status": "ok", "msg": f"旋转{deg}°"}

        elif action == "stop":
            self.chassis.stop()
            self.arbiter.set_emergency(True)
            return {"status": "ok", "msg": "紧急停止"}

        elif action == "reset":
            self.arbiter.set_emergency(False)
            return {"status": "ok", "msg": "已复位"}

        else:
            return {"status": "error", "msg": f"未知指令: {action}"}

    def _control_loop(self):
        """50Hz 控制循环"""
        while self._running:
            cmd = self.arbiter.get_active()
            if cmd:
                self.chassis.set_velocity(cmd["vx"], cmd["vy"], cmd["omega"])
            else:
                self.chassis.stop()
            time.sleep(0.02)

    def stop(self):
        self._running = False
        self.chassis.stop()
        self.chassis.disconnect()
        self._bus.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    service = ChassisService()
    try:
        service.start()
    except KeyboardInterrupt:
        service.stop()
