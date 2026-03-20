"""
USB 摄像头驱动 (用于视觉跟随和环境感知)
"""
import cv2
import time
import logging
import threading
from typing import Optional
import numpy as np

logger = logging.getLogger(__name__)


class USBCamera:
    """USB摄像头驱动"""

    def __init__(self, device_id: int = 1, width: int = 1280,
                 height: int = 720, fps: int = 30):
        self.device_id = device_id
        self.width = width
        self.height = height
        self.fps = fps
        self._cap: Optional[cv2.VideoCapture] = None
        self._is_open = False
        self._lock = threading.Lock()

    def open(self) -> bool:
        try:
            self._cap = cv2.VideoCapture(self.device_id)
            if self._cap.isOpened():
                self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
                self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
                self._cap.set(cv2.CAP_PROP_FPS, self.fps)
                self._is_open = True
                actual_w = int(self._cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                actual_h = int(self._cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                logger.info(f"摄像头已打开: device={self.device_id}, {actual_w}x{actual_h}")
                return True
            else:
                logger.warning(f"无法打开摄像头设备 {self.device_id}")
                return False
        except Exception as e:
            logger.error(f"摄像头打开失败: {e}")
            return False

    def read(self) -> Optional[np.ndarray]:
        with self._lock:
            if self._cap and self._is_open:
                ret, frame = self._cap.read()
                if ret:
                    return frame
        return None

    @property
    def is_open(self) -> bool:
        return self._is_open

    def close(self):
        with self._lock:
            if self._cap:
                self._cap.release()
            self._is_open = False
