"""
外部相机服务 (用于视觉跟随)
通过ZMQ PUB发布摄像头图像流
"""
import cv2
import time
import logging
import numpy as np
from typing import Optional

from common.zmq_bus import ImagePublisher
from hal.camera.camera_driver import USBCamera
from configs.config import CameraConfig, ZMQConfig, DEFAULT_CONFIG

logger = logging.getLogger(__name__)


class CameraService:
    """外部USB相机图像服务"""

    def __init__(self, config=DEFAULT_CONFIG):
        self.cam_config = config.camera
        self.zmq_config = config.zmq
        self._camera = USBCamera(
            device_id=self.cam_config.device_id,
            width=self.cam_config.width,
            height=self.cam_config.height,
            fps=self.cam_config.fps,
        )
        self._publisher: Optional[ImagePublisher] = None
        self._running = False

    def start(self, display: bool = False):
        logger.info("相机服务启动中...")
        if not self._camera.open():
            logger.warning("USB相机打开失败, 使用模拟图像")

        self._publisher = ImagePublisher(
            self.zmq_config.camera_pub_port,
            self.zmq_config.host,
        )
        self._running = True
        interval = 1.0 / self.cam_config.fps
        frame_count = 0

        while self._running:
            frame = self._camera.read()
            if frame is None:
                frame = np.zeros((self.cam_config.height, self.cam_config.width, 3),
                                 dtype=np.uint8)
                cv2.putText(frame, f"Camera Sim {frame_count}",
                            (50, 360), cv2.FONT_HERSHEY_SIMPLEX, 1.5,
                            (0, 200, 0), 2)

            self._publisher.publish_frame(frame, topic="cam_frame")
            frame_count += 1

            if display:
                cv2.imshow("External Camera", frame)
                if cv2.waitKey(1) & 0xFF == 27:
                    break
            time.sleep(interval)

    def stop(self):
        self._running = False
        self._camera.close()
        if self._publisher:
            self._publisher.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    service = CameraService()
    try:
        service.start(display=True)
    except KeyboardInterrupt:
        service.stop()
