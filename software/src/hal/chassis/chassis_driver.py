"""
四轮麦克纳姆轮底盘驱动 (移植自HomeBot chassis driver)
支持全向移动: 前后/左右/旋转
"""
import time
import math
import threading
import logging
from typing import List, Optional
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class Velocity:
    """底盘速度指令"""
    vx: float = 0.0    # 前后 (m/s, 正=前)
    vy: float = 0.0    # 左右 (m/s, 正=左)
    omega: float = 0.0  # 旋转 (rad/s, 正=逆时针)


class MecanumKinematics:
    """麦克纳姆轮运动学"""

    def __init__(self, wheel_radius: float, length: float, width: float):
        self.R = wheel_radius
        self.L = length / 2   # 半轴距
        self.W = width / 2    # 半轮距

    def inverse(self, vx: float, vy: float, omega: float) -> List[float]:
        """
        逆运动学: 底盘速度 → 四轮角速度
        返回 [左前, 右前, 左后, 右后] (rad/s)
        """
        k = self.L + self.W
        w_fl = (vx - vy - k * omega) / self.R
        w_fr = (vx + vy + k * omega) / self.R
        w_rl = (vx + vy - k * omega) / self.R
        w_rr = (vx - vy + k * omega) / self.R
        return [w_fl, w_fr, w_rl, w_rr]

    def forward(self, wheel_speeds: List[float]) -> Velocity:
        """正运动学: 四轮角速度 → 底盘速度"""
        w_fl, w_fr, w_rl, w_rr = wheel_speeds
        vx = self.R * (w_fl + w_fr + w_rl + w_rr) / 4
        vy = self.R * (-w_fl + w_fr + w_rl - w_rr) / 4
        omega = self.R * (-w_fl + w_fr - w_rl + w_rr) / (4 * (self.L + self.W))
        return Velocity(vx=vx, vy=vy, omega=omega)


class ChassisDriver:
    """
    四轮麦克纳姆底盘驱动
    使用飞特 ST3215 舵机 (同HomeBot)
    """

    SERVO_SPEED_SCALE = 3250  # 最大舵机速度值

    def __init__(self, serial_port: str, baudrate: int = 1000000,
                 servo_ids: List[int] = None,
                 servo_directions: List[int] = None,
                 wheel_radius: float = 0.076,
                 chassis_length: float = 0.40,
                 chassis_width: float = 0.35):

        self.serial_port = serial_port
        self.baudrate = baudrate
        self.servo_ids = servo_ids or [1, 2, 3, 4]
        self.servo_directions = servo_directions or [1, -1, 1, -1]
        self._serial = None
        self._is_connected = False
        self._lock = threading.Lock()

        self.kinematics = MecanumKinematics(wheel_radius, chassis_length, chassis_width)
        self.max_wheel_speed = 10.0  # rad/s

    def connect(self) -> bool:
        try:
            import serial
            self._serial = serial.Serial(self.serial_port, self.baudrate, timeout=1.0)
            time.sleep(0.5)
            self._is_connected = True
            logger.info(f"底盘已连接: {self.serial_port}")
            return True
        except Exception as e:
            logger.error(f"底盘连接失败: {e}")
            return False

    def disconnect(self):
        self.stop()
        if self._serial and self._serial.is_open:
            self._serial.close()
        self._is_connected = False

    @property
    def is_connected(self) -> bool:
        return self._is_connected

    def set_velocity(self, vx: float, vy: float, omega: float):
        """设置底盘速度"""
        wheel_speeds = self.kinematics.inverse(vx, vy, omega)

        # 速度缩放 (防止超限)
        max_w = max(abs(w) for w in wheel_speeds)
        if max_w > self.max_wheel_speed:
            scale = self.max_wheel_speed / max_w
            wheel_speeds = [w * scale for w in wheel_speeds]

        # 转换为舵机速度值
        servo_speeds = []
        for i, w in enumerate(wheel_speeds):
            speed = int(w / self.max_wheel_speed * self.SERVO_SPEED_SCALE)
            speed *= self.servo_directions[i]
            speed = max(-self.SERVO_SPEED_SCALE, min(self.SERVO_SPEED_SCALE, speed))
            servo_speeds.append(speed)

        self._send_wheel_speeds(servo_speeds)

    def forward(self, speed: float = 0.3):
        self.set_velocity(speed, 0, 0)

    def backward(self, speed: float = 0.3):
        self.set_velocity(-speed, 0, 0)

    def strafe_left(self, speed: float = 0.3):
        self.set_velocity(0, speed, 0)

    def strafe_right(self, speed: float = 0.3):
        self.set_velocity(0, -speed, 0)

    def rotate_left(self, speed: float = 0.5):
        self.set_velocity(0, 0, speed)

    def rotate_right(self, speed: float = 0.5):
        self.set_velocity(0, 0, -speed)

    def forward_cm(self, distance_cm: float, speed: float = 0.3):
        """前进指定距离"""
        duration = abs(distance_cm / 100.0) / speed
        self.set_velocity(speed if distance_cm > 0 else -speed, 0, 0)
        time.sleep(duration)
        self.stop()

    def rotate_deg(self, degrees: float, speed: float = 0.5):
        """旋转指定角度"""
        duration = abs(math.radians(degrees)) / speed
        self.set_velocity(0, 0, speed if degrees > 0 else -speed)
        time.sleep(duration)
        self.stop()

    def stop(self):
        """停止所有轮子"""
        self._send_wheel_speeds([0, 0, 0, 0])

    def _send_wheel_speeds(self, speeds: List[int]):
        """
        发送舵机速度指令
        飞特 ST3215 舵机 轮模式速度控制协议:
        帧格式: [0xFF, 0xFF, ID, LEN, INST, ADDR_L, ADDR_H, DATA..., CHECKSUM]
        速度写入地址: 0x0020 (MOVING_SPEED_L), 2字节有符号
        """
        with self._lock:
            if not self._is_connected or not self._serial:
                logger.debug(f"底盘轮速(未连接): {speeds}")
                return

            for sid, spd in zip(self.servo_ids, speeds):
                packet = self._build_speed_packet(sid, spd)
                try:
                    self._serial.write(packet)
                except Exception as e:
                    logger.error(f"舵机{sid}写入失败: {e}")

            logger.debug(f"底盘轮速: {speeds}")

    @staticmethod
    def _build_speed_packet(servo_id: int, speed: int) -> bytes:
        """
        构造飞特 ST3215 速度控制数据包
        写指令(0x03)写入 MOVING_SPEED 寄存器(地址0x20, 2字节)
        """
        # 有符号速度转无符号 (负值用补码)
        if speed < 0:
            speed_unsigned = speed + 65536
        else:
            speed_unsigned = speed

        speed_l = speed_unsigned & 0xFF
        speed_h = (speed_unsigned >> 8) & 0xFF

        # 帧: FF FF ID LEN INST ADDR_L ADDR_H DATA_L DATA_H CHECKSUM
        inst = 0x03   # WRITE
        addr_l = 0x20  # MOVING_SPEED 低地址
        addr_h = 0x00
        length = 5     # INST(1) + ADDR(2) + DATA(2)

        data = [0xFF, 0xFF, servo_id, length, inst, addr_l, addr_h, speed_l, speed_h]
        checksum = (~(sum(data[2:]) & 0xFF)) & 0xFF
        data.append(checksum)
        return bytes(data)
