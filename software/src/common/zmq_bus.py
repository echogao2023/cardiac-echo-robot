"""
ZeroMQ 通信基础设施 (移植自HomeBot)
"""
import zmq
import json
import time
import threading
import numpy as np
import cv2
from typing import Callable, Optional, Any


class MessageBus:
    """ZeroMQ 消息总线"""

    def __init__(self):
        self.context = zmq.Context()
        self._sockets = {}

    def create_publisher(self, port: int, host: str = "0.0.0.0") -> zmq.Socket:
        sock = self.context.socket(zmq.PUB)
        sock.bind(f"tcp://{host}:{port}")
        self._sockets[f"pub_{port}"] = sock
        return sock

    def create_subscriber(self, port: int, host: str = "localhost",
                          topic: str = "") -> zmq.Socket:
        sock = self.context.socket(zmq.SUB)
        sock.connect(f"tcp://{host}:{port}")
        sock.setsockopt_string(zmq.SUBSCRIBE, topic)
        self._sockets[f"sub_{port}"] = sock
        return sock

    def create_requester(self, port: int, host: str = "localhost") -> zmq.Socket:
        sock = self.context.socket(zmq.REQ)
        sock.connect(f"tcp://{host}:{port}")
        self._sockets[f"req_{port}"] = sock
        return sock

    def create_responder(self, port: int, host: str = "0.0.0.0") -> zmq.Socket:
        sock = self.context.socket(zmq.REP)
        sock.bind(f"tcp://{host}:{port}")
        self._sockets[f"rep_{port}"] = sock
        return sock

    def close(self):
        for sock in self._sockets.values():
            sock.close()
        self.context.term()


class ImagePublisher:
    """超声/相机图像流发布器"""

    def __init__(self, port: int, host: str = "0.0.0.0"):
        self.context = zmq.Context()
        self.socket = self.context.socket(zmq.PUB)
        self.socket.bind(f"tcp://{host}:{port}")
        self.frame_id = 0

    def publish_frame(self, frame: np.ndarray, topic: str = "frame"):
        self.frame_id += 1
        _, buffer = cv2.imencode('.jpg', frame, [cv2.IMWRITE_JPEG_QUALITY, 85])
        metadata = json.dumps({
            "frame_id": self.frame_id,
            "timestamp": time.time(),
            "shape": list(frame.shape),
        }).encode()
        self.socket.send_multipart([
            topic.encode(),
            metadata,
            buffer.tobytes(),
        ])

    def close(self):
        self.socket.close()
        self.context.term()


class ImageSubscriber:
    """超声/相机图像流订阅器"""

    def __init__(self, port: int, host: str = "localhost", topic: str = "frame"):
        self.context = zmq.Context()
        self.socket = self.context.socket(zmq.SUB)
        self.socket.connect(f"tcp://{host}:{port}")
        self.socket.setsockopt_string(zmq.SUBSCRIBE, topic)
        self.socket.setsockopt(zmq.RCVTIMEO, 5000)

    def read_frame(self) -> Optional[tuple]:
        try:
            parts = self.socket.recv_multipart()
            if len(parts) == 3:
                metadata = json.loads(parts[1].decode())
                frame = cv2.imdecode(
                    np.frombuffer(parts[2], dtype=np.uint8),
                    cv2.IMREAD_COLOR
                )
                return metadata, frame
        except zmq.Again:
            return None
        return None

    def read_loop(self, callback: Callable, stop_event: Optional[threading.Event] = None):
        while not (stop_event and stop_event.is_set()):
            result = self.read_frame()
            if result:
                callback(result[0], result[1])

    def close(self):
        self.socket.close()
        self.context.term()


class CommandClient:
    """指令客户端 (REQ/REP模式)"""

    def __init__(self, port: int, host: str = "localhost", timeout: int = 5000):
        self.context = zmq.Context()
        self.socket = self.context.socket(zmq.REQ)
        self.socket.setsockopt(zmq.RCVTIMEO, timeout)
        self.socket.connect(f"tcp://{host}:{port}")

    def send_command(self, cmd: dict) -> Optional[dict]:
        self.socket.send_json(cmd)
        try:
            return self.socket.recv_json()
        except zmq.Again:
            return None

    def close(self):
        self.socket.close()
        self.context.term()


class StatePublisher:
    """系统状态广播"""

    def __init__(self, port: int, host: str = "0.0.0.0"):
        self.context = zmq.Context()
        self.socket = self.context.socket(zmq.PUB)
        self.socket.bind(f"tcp://{host}:{port}")

    def publish_state(self, state: dict, topic: str = "state"):
        state["timestamp"] = time.time()
        self.socket.send_multipart([
            topic.encode(),
            json.dumps(state).encode(),
        ])

    def close(self):
        self.socket.close()
        self.context.term()
