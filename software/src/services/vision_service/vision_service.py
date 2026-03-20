"""
超声图像采集服务 (对应HomeBot的vision_service)
从超声设备采集图像并通过ZMQ发布
"""
import cv2
import time
import logging
import threading
from typing import Optional

from common.zmq_bus import ImagePublisher
from configs.config import UltrasoundConfig, ZMQConfig, DEFAULT_CONFIG

logger = logging.getLogger(__name__)


class UltrasoundCapture:
    """超声图像采集器"""

    def __init__(self, config: UltrasoundConfig):
        self.config = config
        self._cap: Optional[cv2.VideoCapture] = None
        self._is_open = False

    def open(self) -> bool:
        try:
            self._cap = cv2.VideoCapture(self.config.capture_device)
            if not self._cap.isOpened():
                # 尝试数字设备索引
                self._cap = cv2.VideoCapture(0)

            if self._cap.isOpened():
                self._cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.config.image_width)
                self._cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.config.image_height)
                self._cap.set(cv2.CAP_PROP_FPS, self.config.capture_fps)
                self._is_open = True
                logger.info("超声图像采集器已打开")
                return True
        except Exception as e:
            logger.error(f"打开采集设备失败: {e}")
        return False

    def read_frame(self):
        if self._cap and self._is_open:
            ret, frame = self._cap.read()
            if ret:
                return frame
        return None

    def close(self):
        if self._cap:
            self._cap.release()
        self._is_open = False


class VisionService:
    """
    超声图像服务
    - 采集超声设备图像
    - 通过ZMQ PUB发布图像流
    - 支持外部相机流(用于探头定位辅助)
    """

    def __init__(self, config=DEFAULT_CONFIG):
        self.us_config = config.ultrasound
        self.zmq_config = config.zmq
        self._capture = UltrasoundCapture(self.us_config)
        self._publisher: Optional[ImagePublisher] = None
        self._running = False
        self._display = False

    def start(self, display: bool = False):
        self._display = display
        logger.info("超声图像服务启动中...")

        if not self._capture.open():
            logger.warning("使用模拟图像源")

        self._publisher = ImagePublisher(
            self.zmq_config.us_image_pub_port,
            self.zmq_config.host,
        )

        self._running = True
        self._capture_loop()

    def _capture_loop(self):
        interval = 1.0 / self.us_config.frame_rate
        frame_count = 0

        while self._running:
            frame = self._capture.read_frame()
            if frame is None:
                # 模拟: 生成测试图像
                import numpy as np
                frame = np.zeros(
                    (self.us_config.image_height, self.us_config.image_width, 3),
                    dtype=np.uint8
                )
                cv2.putText(frame, f"US Sim Frame {frame_count}",
                            (50, 300), cv2.FONT_HERSHEY_SIMPLEX, 1.0,
                            (0, 255, 0), 2)

            self._publisher.publish_frame(frame, topic="us_frame")
            frame_count += 1

            if self._display:
                cv2.imshow("Ultrasound Feed", frame)
                if cv2.waitKey(1) & 0xFF == 27:  # ESC
                    break

            time.sleep(interval)

    def stop(self):
        self._running = False
        self._capture.close()
        if self._publisher:
            self._publisher.close()
        cv2.destroyAllWindows()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    service = VisionService()
    try:
        service.start(display=True)
    except KeyboardInterrupt:
        service.stop()
