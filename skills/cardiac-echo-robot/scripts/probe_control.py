"""
PicoClaw 技能: 探头控制
自然语言控制超声探头机械臂
"""
import zmq
import json
import sys

try:
    from robot_config import ROBOT_IP, PROBE_CMD_PORT, COMMAND_TIMEOUT
except ImportError:
    ROBOT_IP = "192.168.1.100"
    PROBE_CMD_PORT = 5556
    COMMAND_TIMEOUT = 5000


class EchoRobotProbe:
    """探头机械臂控制客户端"""

    # 切面名称映射
    VIEW_MAP = {
        "长轴": "PLAX", "PLAX": "PLAX", "plax": "PLAX",
        "短轴": "PSAX", "PSAX": "PSAX", "psax": "PSAX",
        "四腔": "A4C", "A4C": "A4C", "a4c": "A4C",
        "五腔": "A5C", "A5C": "A5C", "a5c": "A5C",
        "三腔": "A3C", "A3C": "A3C", "a3c": "A3C",
        "剑突下": "SUBCOSTAL", "剑突": "SUBCOSTAL",
    }

    def __init__(self, ip: str = ROBOT_IP, port: int = PROBE_CMD_PORT):
        self.address = f"tcp://{ip}:{port}"
        self.context = zmq.Context()
        self.socket = self.context.socket(zmq.REQ)
        self.socket.setsockopt(zmq.RCVTIMEO, COMMAND_TIMEOUT)
        self.socket.connect(self.address)
        print(f"探头已连接: {self.address}")

    def send(self, cmd: dict) -> dict:
        cmd.setdefault("source", "voice")
        self.socket.send_json(cmd)
        try:
            return self.socket.recv_json()
        except zmq.Again:
            print("探头通信超时!")
            return {"status": "error", "msg": "timeout"}

    def home(self):
        """探头回原位"""
        return self.send({"action": "home"})

    def get_status(self):
        """获取探头状态"""
        return self.send({"action": "get_state"})

    def move_to_view(self, view_name: str):
        """移动到指定切面位置"""
        mapped = self.VIEW_MAP.get(view_name, view_name)
        return self.send({
            "action": "move_to_view",
            "view": mapped,
        })

    def adjust(self, dx=0, dy=0, dz=0, droll=0, dpitch=0, dyaw=0):
        """微调探头"""
        return self.send({
            "action": "adjust",
            "dx": dx, "dy": dy, "dz": dz,
            "droll": droll, "dpitch": dpitch, "dyaw": dyaw,
        })

    def set_force(self, target_force: float = 8.0):
        """设置目标接触力"""
        return self.send({"action": "set_force", "target_force": target_force})

    def enable_force_control(self, enable: bool = True):
        """开关力控"""
        return self.send({"action": "enable_force_control", "enable": enable})

    def stop(self):
        """紧急停止"""
        return self.send({"action": "stop", "source": "emergency"})

    def close(self):
        self.socket.close()
        self.context.term()


if __name__ == "__main__":
    robot = EchoRobotProbe()
    if len(sys.argv) > 1:
        cmd = sys.argv[1]
        if cmd == "home":
            print(robot.home())
        elif cmd == "status":
            print(json.dumps(robot.get_status(), indent=2, ensure_ascii=False))
        elif cmd == "view":
            view = sys.argv[2] if len(sys.argv) > 2 else "PLAX"
            print(robot.move_to_view(view))
        elif cmd == "stop":
            print(robot.stop())
    else:
        print(json.dumps(robot.get_status(), indent=2, ensure_ascii=False))
    robot.close()
