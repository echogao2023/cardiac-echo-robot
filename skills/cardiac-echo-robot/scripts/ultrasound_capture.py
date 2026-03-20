"""
PicoClaw 技能: 超声图像捕获
获取实时超声图像并交给AI分析
"""
import zmq
import json
import time
import os
from datetime import datetime
from PIL import Image
import numpy as np
import io

try:
    from robot_config import ROBOT_IP, US_IMAGE_PORT, CAPTURE_TIMEOUT, OUTPUT_DIR
except ImportError:
    ROBOT_IP = "192.168.1.100"
    US_IMAGE_PORT = 5560
    CAPTURE_TIMEOUT = 10.0
    OUTPUT_DIR = "."


class UltrasoundCapture:
    """超声图像订阅与捕获"""

    def __init__(self, ip: str = ROBOT_IP, port: int = US_IMAGE_PORT):
        self.address = f"tcp://{ip}:{port}"
        self.context = zmq.Context()
        self.socket = self.context.socket(zmq.SUB)
        self.socket.connect(self.address)
        self.socket.setsockopt_string(zmq.SUBSCRIBE, "us_frame")
        self.socket.setsockopt(zmq.RCVTIMEO, int(CAPTURE_TIMEOUT * 1000))

    def capture_frame(self) -> tuple:
        """
        捕获最新一帧超声图像
        返回: (metadata_dict, jpeg_bytes) 或 (None, None)
        """
        try:
            parts = self.socket.recv_multipart()
            if len(parts) >= 3:
                metadata = json.loads(parts[1].decode())
                jpeg_bytes = parts[2]
                return metadata, jpeg_bytes
        except zmq.Again:
            print("超声图像接收超时")
        return None, None

    def save_latest_frame(self, prefix: str = "echo") -> str:
        """捕获并保存最新帧, 返回文件路径"""
        metadata, jpeg_bytes = self.capture_frame()
        if jpeg_bytes is None:
            return ""

        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = os.path.join(OUTPUT_DIR, f"{prefix}_{timestamp}.jpg")

        with open(filename, "wb") as f:
            f.write(jpeg_bytes)

        print(f"超声图像已保存: {filename}")
        return filename

    def close(self):
        self.socket.close()
        self.context.term()


def capture_latest_frame() -> str:
    """一键捕获 (供PicoClaw技能调用)"""
    cap = UltrasoundCapture()
    path = cap.save_latest_frame()
    cap.close()
    return path


if __name__ == "__main__":
    path = capture_latest_frame()
    if path:
        print(f"图像已保存至: {path}")
    else:
        print("捕获失败")
