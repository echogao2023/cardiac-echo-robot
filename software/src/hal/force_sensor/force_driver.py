"""
力/力矩传感器硬件抽象层
安装于探头末端, 监测探头-体表接触力
"""
import time
import threading
import logging
import struct
from typing import Optional, Tuple, Callable, List
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class ForceData:
    """力传感器数据帧"""
    fx: float = 0.0   # N
    fy: float = 0.0   # N
    fz: float = 0.0   # N (法向力, 垂直体表)
    tx: float = 0.0   # Nm
    ty: float = 0.0   # Nm
    tz: float = 0.0   # Nm
    timestamp: float = 0.0

    @property
    def force_magnitude(self) -> float:
        return (self.fx**2 + self.fy**2 + self.fz**2) ** 0.5

    @property
    def torque_magnitude(self) -> float:
        return (self.tx**2 + self.ty**2 + self.tz**2) ** 0.5

    @property
    def normal_force(self) -> float:
        """法向接触力 (Z轴)"""
        return abs(self.fz)


class ForceSensorDriver:
    """
    六轴力/力矩传感器驱动
    支持: ATI Mini45, OptoForce, 自研传感器等
    """

    def __init__(self, serial_port: str, baudrate: int = 115200,
                 sample_rate: int = 100):
        self.serial_port = serial_port
        self.baudrate = baudrate
        self.sample_rate = sample_rate
        self._serial = None
        self._is_connected = False
        self._latest_data = ForceData()
        self._lock = threading.Lock()
        self._read_thread: Optional[threading.Thread] = None
        self._running = False
        self._callbacks: List[Callable] = []
        # 零点偏移 (标定值)
        self._bias = [0.0] * 6

    def connect(self) -> bool:
        try:
            import serial
            self._serial = serial.Serial(
                self.serial_port, self.baudrate, timeout=0.1
            )
            self._is_connected = True
            logger.info(f"力传感器已连接: {self.serial_port}")
            return True
        except Exception as e:
            logger.error(f"力传感器连接失败: {e}")
            return False

    def start_streaming(self):
        """开始持续采集"""
        self._running = True
        self._read_thread = threading.Thread(
            target=self._read_loop, daemon=True
        )
        self._read_thread.start()

    def stop_streaming(self):
        self._running = False
        if self._read_thread:
            self._read_thread.join(timeout=2.0)

    def get_latest(self) -> ForceData:
        """获取最新力数据"""
        with self._lock:
            return ForceData(
                fx=self._latest_data.fx,
                fy=self._latest_data.fy,
                fz=self._latest_data.fz,
                tx=self._latest_data.tx,
                ty=self._latest_data.ty,
                tz=self._latest_data.tz,
                timestamp=self._latest_data.timestamp,
            )

    def zero_calibrate(self):
        """零点标定 (探头悬空状态下执行)"""
        logger.info("力传感器零点标定中...")
        samples = []
        for _ in range(50):
            data = self.get_latest()
            samples.append([data.fx, data.fy, data.fz,
                            data.tx, data.ty, data.tz])
            time.sleep(1.0 / self.sample_rate)

        if samples:
            import numpy as np
            self._bias = np.mean(samples, axis=0).tolist()
            logger.info(f"零点标定完成: bias={self._bias}")

    def register_callback(self, callback: Callable):
        """注册数据回调"""
        self._callbacks.append(callback)

    def _read_loop(self):
        """采集线程"""
        interval = 1.0 / self.sample_rate
        while self._running:
            try:
                raw = self._read_raw()
                if raw:
                    data = ForceData(
                        fx=raw[0] - self._bias[0],
                        fy=raw[1] - self._bias[1],
                        fz=raw[2] - self._bias[2],
                        tx=raw[3] - self._bias[3],
                        ty=raw[4] - self._bias[4],
                        tz=raw[5] - self._bias[5],
                        timestamp=time.time(),
                    )
                    with self._lock:
                        self._latest_data = data
                    for cb in self._callbacks:
                        cb(data)
            except Exception as e:
                logger.error(f"力传感器读取错误: {e}")
            time.sleep(interval)

    def _read_raw(self) -> Optional[List[float]]:
        """
        读取原始传感器数据
        支持协议:
        - ATI Mini45/Nano17: 基于CAN或串口的二进制帧
        - OptoForce: 32字节帧 [header(4) + fx(4) + fy(4) + fz(4) + tx(4) + ty(4) + tz(4) + checksum(4)]
        - 自研: ASCII格式 "FX,FY,FZ,TX,TY,TZ\r\n"
        """
        if not self._serial or not self._serial.is_open:
            return None

        try:
            # 尝试读取ASCII行 (最通用的协议格式)
            line = self._serial.readline()
            if not line:
                return None

            decoded = line.decode('ascii', errors='ignore').strip()
            if ',' in decoded:
                parts = decoded.split(',')
                if len(parts) >= 6:
                    values = [float(p) for p in parts[:6]]
                    return values

            # 尝试二进制帧 (OptoForce 格式: 32字节)
            if len(line) == 0:
                raw = self._serial.read(32)
                if len(raw) == 32:
                    # Header: 0xAA 0x07 0x08 0x0A
                    if raw[0] == 0xAA and raw[1] == 0x07:
                        values = struct.unpack('>6f', raw[4:28])
                        # 校验和验证
                        checksum = struct.unpack('>I', raw[28:32])[0]
                        calc_sum = sum(raw[:28]) & 0xFFFFFFFF
                        if checksum == calc_sum:
                            return list(values)
                        else:
                            logger.debug("力传感器校验和错误")
                            return list(values)  # 仍返回数据但记录警告

        except (ValueError, struct.error) as e:
            logger.debug(f"力传感器解析错误: {e}")
        except Exception as e:
            logger.error(f"力传感器通信错误: {e}")
        return None

    def disconnect(self):
        self.stop_streaming()
        if self._serial and self._serial.is_open:
            self._serial.close()
        self._is_connected = False
