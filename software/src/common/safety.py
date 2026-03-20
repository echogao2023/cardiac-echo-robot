"""
安全监控模块 - 患者安全第一
"""
import time
import threading
import logging
from typing import Optional, Callable
from configs.config import SafetyConfig, ForceSensorConfig

logger = logging.getLogger(__name__)


class SafetyMonitor:
    """
    安全监控器
    - 力/力矩超限紧急停止
    - 通信看门狗
    - 工作空间包络检查
    - 速度监控
    """

    def __init__(self, config: SafetyConfig,
                 emergency_callback: Optional[Callable] = None):
        self.config = config
        self.emergency_callback = emergency_callback
        self._is_emergency = False
        self._lock = threading.Lock()
        self._last_heartbeat = time.time()
        self._watchdog_thread: Optional[threading.Thread] = None
        self._running = False

    @property
    def is_emergency(self) -> bool:
        return self._is_emergency

    def start(self):
        self._running = True
        self._watchdog_thread = threading.Thread(
            target=self._watchdog_loop, daemon=True
        )
        self._watchdog_thread.start()
        logger.info("安全监控器已启动")

    def stop(self):
        self._running = False
        if self._watchdog_thread:
            self._watchdog_thread.join(timeout=2.0)

    def heartbeat(self):
        """通信心跳更新"""
        self._last_heartbeat = time.time()

    def check_force(self, force_xyz: list, torque_xyz: list) -> bool:
        """
        力传感器数据安全检查
        返回 True 表示安全, False 触发紧急停止
        """
        force_mag = sum(f**2 for f in force_xyz) ** 0.5
        torque_mag = sum(t**2 for t in torque_xyz) ** 0.5

        if force_mag > self.config.emergency_force_threshold:
            logger.critical(
                f"力超限! |F|={force_mag:.1f}N > {self.config.emergency_force_threshold}N"
            )
            self.trigger_emergency("force_overload")
            return False

        if torque_mag > self.config.emergency_torque_threshold:
            logger.critical(
                f"力矩超限! |T|={torque_mag:.2f}Nm > {self.config.emergency_torque_threshold}Nm"
            )
            self.trigger_emergency("torque_overload")
            return False

        return True

    def check_workspace(self, x: float, y: float, z: float) -> bool:
        """工作空间包络检查"""
        xr = self.config.workspace_x_range
        yr = self.config.workspace_y_range
        zr = self.config.workspace_z_range

        if not (xr[0] <= x <= xr[1] and yr[0] <= y <= yr[1] and zr[0] <= z <= zr[1]):
            logger.warning(f"接近工作空间边界: ({x:.1f}, {y:.1f}, {z:.1f})")
            return False
        return True

    def check_speed(self, speed: float, in_contact: bool) -> bool:
        """速度安全检查"""
        limit = (self.config.max_contact_speed if in_contact
                 else self.config.max_approach_speed)
        if speed > limit:
            logger.warning(f"速度超限: {speed:.1f}mm/s > {limit:.1f}mm/s")
            return False
        return True

    def trigger_emergency(self, reason: str):
        """触发紧急停止"""
        with self._lock:
            if not self._is_emergency:
                self._is_emergency = True
                logger.critical(f"紧急停止! 原因: {reason}")
                if self.emergency_callback:
                    self.emergency_callback(reason)

    def reset_emergency(self):
        """手动复位紧急停止 (需人工确认)"""
        with self._lock:
            self._is_emergency = False
            logger.info("紧急停止已复位")

    def _watchdog_loop(self):
        """通信看门狗线程"""
        while self._running:
            elapsed = time.time() - self._last_heartbeat
            if elapsed > self.config.watchdog_timeout:
                logger.critical(f"通信超时 {elapsed:.2f}s")
                self.trigger_emergency("watchdog_timeout")
            time.sleep(0.1)
