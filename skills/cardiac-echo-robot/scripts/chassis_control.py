"""
PicoClaw 技能: 底盘控制
自然语言控制心超机器人移动
使用方法: install_skill url="https://github.com/<repo>/skills/cardiac-echo-robot"
"""
import zmq
import json
import time
import sys

try:
    from robot_config import ROBOT_IP, CHASSIS_CMD_PORT, COMMAND_TIMEOUT
except ImportError:
    ROBOT_IP = "192.168.1.100"
    CHASSIS_CMD_PORT = 5563
    COMMAND_TIMEOUT = 5000


class EchoRobotChassis:
    """心超机器人底盘控制客户端"""

    def __init__(self, ip: str = ROBOT_IP, port: int = CHASSIS_CMD_PORT):
        self.address = f"tcp://{ip}:{port}"
        self.context = zmq.Context()
        self.socket = self.context.socket(zmq.REQ)
        self.socket.setsockopt(zmq.RCVTIMEO, COMMAND_TIMEOUT)
        self.socket.connect(self.address)
        print(f"底盘已连接: {self.address}")

    def send(self, cmd: dict) -> dict:
        cmd.setdefault("source", "voice")
        self.socket.send_json(cmd)
        try:
            return self.socket.recv_json()
        except zmq.Again:
            print("底盘通信超时!")
            return {"status": "error", "msg": "timeout"}

    def forward_cm(self, distance: float = 20):
        return self.send({"action": "forward_cm", "distance": distance})

    def backward_cm(self, distance: float = 20):
        return self.send({"action": "forward_cm", "distance": -distance})

    def turn_left(self, degrees: float = 90):
        return self.send({"action": "rotate_deg", "degrees": degrees})

    def turn_right(self, degrees: float = 90):
        return self.send({"action": "rotate_deg", "degrees": -degrees})

    def set_velocity(self, vx: float = 0, vy: float = 0, omega: float = 0):
        return self.send({"action": "set_velocity", "vx": vx, "vy": vy, "omega": omega})

    def stop(self):
        return self.send({"action": "stop"})

    def close(self):
        self.socket.close()
        self.context.term()


if __name__ == "__main__":
    robot = EchoRobotChassis()
    if len(sys.argv) > 1:
        action = sys.argv[1]
        value = float(sys.argv[2]) if len(sys.argv) > 2 else 20
        if action == "forward":
            robot.forward_cm(value)
        elif action == "backward":
            robot.backward_cm(value)
        elif action == "left":
            robot.turn_left(value)
        elif action == "right":
            robot.turn_right(value)
        elif action == "stop":
            robot.stop()
    else:
        # 交互模式 (WASD)
        print("WASD控制: W=前进 S=后退 A=左转 D=右转 Q=退出")
        while True:
            try:
                key = input("> ").strip().lower()
                if key == 'w':
                    robot.forward_cm(10)
                elif key == 's':
                    robot.backward_cm(10)
                elif key == 'a':
                    robot.turn_left(15)
                elif key == 'd':
                    robot.turn_right(15)
                elif key == 'q':
                    break
            except (KeyboardInterrupt, EOFError):
                break
    robot.stop()
    robot.close()
