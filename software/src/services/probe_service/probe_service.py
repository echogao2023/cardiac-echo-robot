"""
探头定位服务 (对应HomeBot的motion_service)
负责探头机械臂运动控制 + 力控 + 安全监控
"""
import zmq
import json
import time
import threading
import logging
from typing import Optional

from common.zmq_bus import MessageBus
from common.safety import SafetyMonitor
from hal.probe_arm.arm_driver import ProbeArmDriver, ArmPose
from hal.force_sensor.force_driver import ForceSensorDriver, ForceData
from configs.config import (
    RobotConfig, DEFAULT_CONFIG, ProbeArmConfig,
    ForceSensorConfig, SafetyConfig
)

logger = logging.getLogger(__name__)


class ForceController:
    """阻抗/力控制器 - 维持目标接触力"""

    def __init__(self, config: ForceSensorConfig):
        self.target_force = config.target_contact_force
        self.kp = config.kp_force
        self.ki = config.ki_force
        self.kd = config.kd_force
        self._integral = 0.0
        self._prev_error = 0.0
        self._max_force = config.max_contact_force
        self._min_force = config.min_contact_force

    def compute(self, current_force: float, dt: float) -> float:
        """
        计算Z轴(垂直体表)位移补偿量
        正值: 远离体表, 负值: 接近体表
        """
        error = self.target_force - current_force
        self._integral += error * dt
        self._integral = max(-10, min(10, self._integral))  # 积分限幅
        derivative = (error - self._prev_error) / max(dt, 0.001)
        self._prev_error = error

        output = -(self.kp * error + self.ki * self._integral + self.kd * derivative)
        return max(-2.0, min(2.0, output))  # 输出限幅 ±2mm

    def set_target(self, force: float):
        self.target_force = max(self._min_force, min(self._max_force, force))
        self._integral = 0.0
        self._prev_error = 0.0


class ProbeArbiter:
    """
    探头运动仲裁器 (移植自HomeBot chassis_arbiter)
    管理多源控制命令的优先级
    """
    PRIORITY_MAP = {
        "emergency": 0,   # 最高 - 紧急停止
        "force_ctrl": 1,  # 力控制
        "auto_scan": 2,   # 自动扫查
        "web": 3,         # Web手动控制
        "optimize": 4,    # 图像优化微调
    }

    def __init__(self):
        self._lock = threading.Lock()
        self._latest_commands = {}
        self._emergency = False

    def submit(self, source: str, command: dict):
        with self._lock:
            command["source"] = source
            command["priority"] = self.PRIORITY_MAP.get(source, 99)
            command["timestamp"] = time.time()
            self._latest_commands[source] = command

    def get_active_command(self) -> Optional[dict]:
        with self._lock:
            if self._emergency:
                return {"action": "stop", "source": "emergency"}

            if not self._latest_commands:
                return None

            # 过滤过期指令 (>1秒)
            now = time.time()
            active = {k: v for k, v in self._latest_commands.items()
                      if now - v["timestamp"] < 1.0}

            if not active:
                return None

            # 返回最高优先级
            return min(active.values(), key=lambda c: c["priority"])

    def set_emergency(self, state: bool):
        with self._lock:
            self._emergency = state


class ProbeService:
    """
    探头定位服务主类
    ZeroMQ REP端: 接收运动指令
    ZeroMQ PUB端: 广播探头状态
    """

    def __init__(self, config: RobotConfig = DEFAULT_CONFIG):
        self.config = config
        self.arm = ProbeArmDriver(
            config.probe_arm.serial_port,
            config.probe_arm.baudrate
        )
        self.force_sensor = ForceSensorDriver(
            config.force_sensor.serial_port,
            config.force_sensor.baudrate,
            config.force_sensor.sample_rate,
        )
        self.force_ctrl = ForceController(config.force_sensor)
        self.arbiter = ProbeArbiter()
        self.safety = SafetyMonitor(
            config.safety,
            emergency_callback=self._on_emergency
        )

        # ZMQ
        self._bus = MessageBus()
        self._cmd_socket: Optional[zmq.Socket] = None
        self._state_pub: Optional[zmq.Socket] = None
        self._running = False

        # 状态
        self._in_contact = False
        self._force_control_enabled = False

    def start(self):
        """启动服务"""
        logger.info("探头定位服务启动中...")

        # 连接硬件
        if not self.arm.connect():
            logger.error("机械臂连接失败, 使用模拟模式")
        if not self.force_sensor.connect():
            logger.error("力传感器连接失败, 使用模拟模式")

        # ZMQ 端口
        self._cmd_socket = self._bus.create_responder(
            self.config.zmq.probe_cmd_port
        )
        self._state_pub = self._bus.create_publisher(
            self.config.zmq.state_pub_port
        )

        # 启动子系统
        self.force_sensor.start_streaming()
        self.force_sensor.register_callback(self._on_force_data)
        self.safety.start()

        # 主循环
        self._running = True
        self._control_thread = threading.Thread(
            target=self._control_loop, daemon=True
        )
        self._control_thread.start()

        logger.info("探头定位服务已就绪")
        self._command_loop()

    def _command_loop(self):
        """ZMQ 命令接收循环"""
        poller = zmq.Poller()
        poller.register(self._cmd_socket, zmq.POLLIN)

        while self._running:
            events = dict(poller.poll(100))
            if self._cmd_socket in events:
                cmd = self._cmd_socket.recv_json()
                response = self._handle_command(cmd)
                self._cmd_socket.send_json(response)

    def _handle_command(self, cmd: dict) -> dict:
        """处理运动指令"""
        action = cmd.get("action", "")
        source = cmd.get("source", "unknown")

        if self.safety.is_emergency and action != "reset_emergency":
            return {"status": "error", "msg": "紧急停止状态, 需先复位"}

        self.safety.heartbeat()

        if action == "move_to_view":
            # 移动到指定切面的初始位置
            self.arbiter.submit(source, cmd)
            return {"status": "ok", "msg": "指令已接受"}

        elif action == "adjust":
            # 微调探头
            self.arbiter.submit(source, cmd)
            return {"status": "ok"}

        elif action == "set_force":
            force = cmd.get("target_force", 8.0)
            self.force_ctrl.set_target(force)
            return {"status": "ok", "target_force": force}

        elif action == "enable_force_control":
            self._force_control_enabled = cmd.get("enable", True)
            return {"status": "ok", "force_control": self._force_control_enabled}

        elif action == "stop":
            self.arm.stop()
            return {"status": "ok", "msg": "已停止"}

        elif action == "home":
            self.arm.home()
            return {"status": "ok", "msg": "回归原位"}

        elif action == "get_state":
            pose = self.arm.get_end_effector_pose()
            force = self.force_sensor.get_latest()
            return {
                "status": "ok",
                "pose": {"x": pose.x, "y": pose.y, "z": pose.z,
                         "roll": pose.roll, "pitch": pose.pitch, "yaw": pose.yaw},
                "force": {"fz": force.normal_force, "magnitude": force.force_magnitude},
                "in_contact": self._in_contact,
                "emergency": self.safety.is_emergency,
            }

        elif action == "reset_emergency":
            self.safety.reset_emergency()
            self.arbiter.set_emergency(False)
            return {"status": "ok", "msg": "紧急停止已复位"}

        else:
            return {"status": "error", "msg": f"未知指令: {action}"}

    def _control_loop(self):
        """控制执行循环 (高频)"""
        dt = 0.02  # 50Hz
        while self._running:
            if self.safety.is_emergency:
                self.arm.stop()
                time.sleep(dt)
                continue

            # 力控补偿
            if self._force_control_enabled and self._in_contact:
                force_data = self.force_sensor.get_latest()
                dz = self.force_ctrl.compute(force_data.normal_force, dt)
                if abs(dz) > 0.01:
                    self.arm.move_incremental(dz=dz, speed=3.0)

            # 仲裁器输出
            cmd = self.arbiter.get_active_command()
            if cmd and cmd.get("action") != "stop":
                self._execute_motion(cmd)

            # 广播状态
            self._publish_state()

            time.sleep(dt)

    def _execute_motion(self, cmd: dict):
        """执行运动指令"""
        action = cmd.get("action", "")
        if action == "move_to_view":
            target = cmd.get("target_pose", {})
            pose = ArmPose(**target)
            self.arm.move_cartesian(pose, speed=cmd.get("speed", 10.0))

        elif action == "adjust":
            self.arm.move_incremental(
                dx=cmd.get("dx", 0), dy=cmd.get("dy", 0), dz=cmd.get("dz", 0),
                droll=cmd.get("droll", 0), dpitch=cmd.get("dpitch", 0),
                dyaw=cmd.get("dyaw", 0),
                speed=cmd.get("speed", 3.0),
            )

    def _on_force_data(self, data: ForceData):
        """力传感器回调"""
        self.safety.check_force(
            [data.fx, data.fy, data.fz],
            [data.tx, data.ty, data.tz]
        )
        self._in_contact = data.normal_force > 1.0

    def _on_emergency(self, reason: str):
        """紧急停止回调"""
        self.arm.stop()
        self.arbiter.set_emergency(True)
        logger.critical(f"探头服务紧急停止: {reason}")

    def _publish_state(self):
        """广播探头状态"""
        if self._state_pub:
            pose = self.arm.get_end_effector_pose()
            force = self.force_sensor.get_latest()
            state = {
                "service": "probe",
                "pose": {"x": pose.x, "y": pose.y, "z": pose.z,
                         "roll": pose.roll, "pitch": pose.pitch, "yaw": pose.yaw},
                "force_z": force.normal_force,
                "in_contact": self._in_contact,
                "force_control": self._force_control_enabled,
                "emergency": self.safety.is_emergency,
            }
            self._state_pub.send_multipart([
                b"probe_state",
                json.dumps(state).encode()
            ])

    def stop(self):
        self._running = False
        self.arm.stop()
        self.force_sensor.stop_streaming()
        self.safety.stop()
        self._bus.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    service = ProbeService()
    try:
        service.start()
    except KeyboardInterrupt:
        service.stop()
