"""
探头机械臂硬件抽象层 (HAL)
6-DOF 机械臂驱动接口
"""
import time
import logging
import threading
import numpy as np
from typing import List, Optional, Tuple
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ArmPose:
    """机械臂末端位姿"""
    x: float = 0.0       # mm
    y: float = 0.0       # mm
    z: float = 0.0       # mm
    roll: float = 0.0    # 度
    pitch: float = 0.0   # 度
    yaw: float = 0.0     # 度


@dataclass
class JointState:
    """关节状态"""
    positions: List[float]    # 各关节角度 (度)
    velocities: List[float]   # 各关节角速度 (度/秒)
    torques: List[float]      # 各关节力矩 (Nm)


class ProbeArmDriver:
    """
    探头机械臂驱动器
    - 提供关节空间和笛卡尔空间控制
    - 支持力控模式
    - 速度/加速度限制
    """

    NUM_JOINTS = 6

    def __init__(self, serial_port: str, baudrate: int = 1000000):
        self.serial_port = serial_port
        self.baudrate = baudrate
        self._serial = None
        self._lock = threading.Lock()
        self._current_joints = [0.0] * self.NUM_JOINTS
        self._current_pose = ArmPose()
        self._is_connected = False

    def connect(self) -> bool:
        """连接机械臂控制器"""
        try:
            import serial
            self._serial = serial.Serial(
                self.serial_port, self.baudrate, timeout=1.0
            )
            time.sleep(0.5)
            self._is_connected = True
            logger.info(f"机械臂已连接: {self.serial_port}")
            return True
        except Exception as e:
            logger.error(f"机械臂连接失败: {e}")
            return False

    def disconnect(self):
        if self._serial and self._serial.is_open:
            self._serial.close()
        self._is_connected = False

    @property
    def is_connected(self) -> bool:
        return self._is_connected

    def get_joint_positions(self) -> List[float]:
        """读取当前各关节角度"""
        with self._lock:
            if not self._is_connected:
                return self._current_joints
            # 实际实现: 发送读取指令，解析返回数据
            # self._serial.write(CMD_READ_JOINTS)
            # response = self._serial.read(...)
            return self._current_joints.copy()

    def get_end_effector_pose(self) -> ArmPose:
        """获取末端执行器(探头)位姿"""
        joints = self.get_joint_positions()
        return self._forward_kinematics(joints)

    def move_joints(self, target_joints: List[float],
                    speed: float = 10.0) -> bool:
        """
        关节空间运动
        :param target_joints: 目标关节角度 [j1..j6] (度)
        :param speed: 运动速度 (度/秒)
        """
        if len(target_joints) != self.NUM_JOINTS:
            raise ValueError(f"需要{self.NUM_JOINTS}个关节值")

        with self._lock:
            # 速度限制
            clamped_speed = min(speed, 30.0)
            # 实际实现: 编码关节目标并发送
            # packet = self._encode_joint_cmd(target_joints, clamped_speed)
            # self._serial.write(packet)
            self._current_joints = list(target_joints)
            logger.debug(f"关节运动: {target_joints}, 速度={clamped_speed}°/s")
            return True

    def move_cartesian(self, target_pose: ArmPose,
                       speed: float = 10.0) -> bool:
        """
        笛卡尔空间运动 (直线插补)
        :param target_pose: 目标位姿
        :param speed: 运动速度 (mm/s)
        """
        target_joints = self._inverse_kinematics(target_pose)
        if target_joints is None:
            logger.error(f"逆运动学求解失败: {target_pose}")
            return False
        return self.move_joints(target_joints, speed)

    def move_incremental(self, dx: float = 0, dy: float = 0, dz: float = 0,
                         droll: float = 0, dpitch: float = 0, dyaw: float = 0,
                         speed: float = 5.0) -> bool:
        """
        增量运动 (微调)
        用于超声探头姿态细微调整
        """
        current = self.get_end_effector_pose()
        target = ArmPose(
            x=current.x + dx,
            y=current.y + dy,
            z=current.z + dz,
            roll=current.roll + droll,
            pitch=current.pitch + dpitch,
            yaw=current.yaw + dyaw,
        )
        return self.move_cartesian(target, speed)

    def stop(self):
        """紧急停止"""
        with self._lock:
            # 实际实现: 发送急停指令
            # self._serial.write(CMD_EMERGENCY_STOP)
            logger.warning("机械臂紧急停止")

    def home(self) -> bool:
        """回归原位"""
        return self.move_joints([0.0] * self.NUM_JOINTS, speed=15.0)

    # ─── 运动学计算 ────────────────────────────────────────
    @staticmethod
    def _dh_matrix(theta: float, d: float, a: float, alpha: float) -> np.ndarray:
        """标准DH变换矩阵 (theta/alpha单位: 弧度)"""
        ct, st = np.cos(theta), np.sin(theta)
        ca, sa = np.cos(alpha), np.sin(alpha)
        return np.array([
            [ct, -st * ca,  st * sa, a * ct],
            [st,  ct * ca, -ct * sa, a * st],
            [0,   sa,       ca,      d     ],
            [0,   0,        0,       1     ],
        ])

    def _forward_kinematics(self, joints: List[float]) -> ArmPose:
        """
        正运动学: 关节角度 → 末端位姿
        使用标准DH参数链 (6关节)
        """
        from configs.config import DEFAULT_CONFIG
        cfg = DEFAULT_CONFIG.probe_arm

        theta = np.radians(joints)
        T = np.eye(4)

        for i in range(self.NUM_JOINTS):
            a_i = cfg.dh_a[i]          # mm
            d_i = cfg.dh_d[i]          # mm
            alpha_i = np.radians(cfg.dh_alpha[i])  # 度→弧度
            theta_i = theta[i]

            T_i = self._dh_matrix(theta_i, d_i, a_i, alpha_i)
            T = T @ T_i

        # 提取位置
        x, y, z = T[0, 3], T[1, 3], T[2, 3]

        # 提取ZYX欧拉角 (roll/pitch/yaw)
        R = T[:3, :3]
        pitch = np.degrees(np.arctan2(-R[2, 0],
                           np.sqrt(R[2, 1]**2 + R[2, 2]**2)))
        if abs(np.cos(np.radians(pitch))) > 1e-6:
            roll = np.degrees(np.arctan2(R[2, 1], R[2, 2]))
            yaw = np.degrees(np.arctan2(R[1, 0], R[0, 0]))
        else:
            roll = np.degrees(np.arctan2(-R[1, 2], R[1, 1]))
            yaw = 0.0

        return ArmPose(x=x, y=y, z=z, roll=roll, pitch=pitch, yaw=yaw)

    def _inverse_kinematics(self, pose: ArmPose) -> Optional[List[float]]:
        """
        逆运动学: 末端位姿 → 关节角度
        使用数值迭代法 (阻尼最小二乘/Levenberg-Marquardt)
        """
        from scipy.optimize import least_squares

        target = np.array([pose.x, pose.y, pose.z,
                           pose.roll, pose.pitch, pose.yaw])

        def residual(q):
            fk = self._forward_kinematics(q.tolist())
            current = np.array([fk.x, fk.y, fk.z,
                                fk.roll, fk.pitch, fk.yaw])
            err = target - current
            # 角度误差归一化
            for i in range(3, 6):
                while err[i] > 180:
                    err[i] -= 360
                while err[i] < -180:
                    err[i] += 360
            # 位置权重更高
            weights = np.array([1.0, 1.0, 1.0, 0.1, 0.1, 0.1])
            return err * weights

        try:
            from configs.config import DEFAULT_CONFIG
            cfg = DEFAULT_CONFIG.probe_arm
            bounds_low = [lim[0] for lim in cfg.joint_limits]
            bounds_high = [lim[1] for lim in cfg.joint_limits]

            result = least_squares(
                residual,
                x0=np.array(self._current_joints),
                bounds=(bounds_low, bounds_high),
                method='trf',
                ftol=1e-4,
                max_nfev=200,
            )

            if result.cost < 10.0:
                return result.x.tolist()
            else:
                logger.warning(f"IK求解精度不足: cost={result.cost:.2f}")
                return result.x.tolist()
        except Exception as e:
            logger.error(f"IK求解失败: {e}")
            return None
