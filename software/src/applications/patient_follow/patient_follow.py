"""
患者/检查床视觉跟随应用 (移植自HomeBot human_follow)
机器人自主移动到患者检查床旁的合适位置
"""
import time
import logging
import threading
import numpy as np
import cv2
from typing import Optional, Tuple, List
from dataclasses import dataclass, field
from enum import Enum

from common.zmq_bus import ImageSubscriber, CommandClient
from configs.config import RobotConfig, DEFAULT_CONFIG, PatientFollowConfig

logger = logging.getLogger(__name__)


# ─── 检测器 (移植自HomeBot detector.py) ───────────────────
@dataclass
class Detection:
    """检测结果"""
    bbox: Tuple[int, int, int, int]  # x1, y1, x2, y2
    confidence: float
    class_name: str

    @property
    def center(self) -> Tuple[int, int]:
        return ((self.bbox[0] + self.bbox[2]) // 2,
                (self.bbox[1] + self.bbox[3]) // 2)

    @property
    def area(self) -> int:
        return (self.bbox[2] - self.bbox[0]) * (self.bbox[3] - self.bbox[1])


class PatientDetector:
    """
    患者/检查床检测器
    使用 YOLO26 (与HomeBot相同) 检测人体或检查床
    """

    TARGET_CLASSES = {"person", "bed", "couch"}

    def __init__(self, model_path: str = "models/yolo26n.pt"):
        self.model_path = model_path
        self._model = None

    def load(self) -> bool:
        try:
            from ultralytics import YOLO
            self._model = YOLO(self.model_path)
            logger.info(f"检测模型已加载: {self.model_path}")
            return True
        except Exception as e:
            logger.warning(f"模型加载失败: {e}, 使用模拟检测")
            return False

    def detect(self, frame: np.ndarray) -> List[Detection]:
        if self._model is None:
            return self._simulate_detect(frame)

        results = self._model(frame, verbose=False)
        detections = []
        for r in results:
            for box in r.boxes:
                cls_name = r.names[int(box.cls)]
                if cls_name in self.TARGET_CLASSES:
                    x1, y1, x2, y2 = map(int, box.xyxy[0].tolist())
                    detections.append(Detection(
                        bbox=(x1, y1, x2, y2),
                        confidence=float(box.conf),
                        class_name=cls_name,
                    ))
        return detections

    def _simulate_detect(self, frame: np.ndarray) -> List[Detection]:
        """模拟检测 (无模型时)"""
        h, w = frame.shape[:2]
        return [Detection(
            bbox=(w // 4, h // 4, 3 * w // 4, 3 * h // 4),
            confidence=0.85,
            class_name="person",
        )]


# ─── 跟踪器 (移植自HomeBot tracker.py) ───────────────────
@dataclass
class TrackedTarget:
    """跟踪目标"""
    detection: Detection
    track_id: int
    age: int = 0           # 已跟踪帧数
    lost_count: int = 0    # 连续丢失帧数
    velocity: Tuple[float, float] = (0.0, 0.0)

    @property
    def is_valid(self) -> bool:
        return self.lost_count == 0


class TargetTracker:
    """IoU匹配 + 速度预测跟踪器"""

    def __init__(self, max_age: int = 60):
        self.max_age = max_age
        self._targets: List[TrackedTarget] = []
        self._next_id = 0
        self._primary_id: Optional[int] = None

    def update(self, detections: List[Detection]) -> Optional[TrackedTarget]:
        """更新跟踪, 返回主目标"""
        if not detections:
            for t in self._targets:
                t.lost_count += 1
            self._targets = [t for t in self._targets if t.lost_count < self.max_age]
            return self._get_primary()

        # IoU 贪心匹配
        matched = set()
        for det in detections:
            best_iou = 0.3
            best_target = None
            for t in self._targets:
                if t.track_id in matched:
                    continue
                iou = self._compute_iou(det.bbox, t.detection.bbox)
                if iou > best_iou:
                    best_iou = iou
                    best_target = t

            if best_target:
                old_center = best_target.detection.center
                best_target.detection = det
                best_target.age += 1
                best_target.lost_count = 0
                new_center = det.center
                best_target.velocity = (
                    new_center[0] - old_center[0],
                    new_center[1] - old_center[1],
                )
                matched.add(best_target.track_id)
            else:
                new_target = TrackedTarget(
                    detection=det,
                    track_id=self._next_id,
                )
                self._targets.append(new_target)
                matched.add(new_target.track_id)
                self._next_id += 1

        # 清理丢失目标
        for t in self._targets:
            if t.track_id not in matched and t.lost_count < self.max_age:
                t.lost_count += 1
        self._targets = [t for t in self._targets if t.lost_count < self.max_age]

        return self._get_primary()

    def _get_primary(self) -> Optional[TrackedTarget]:
        valid = [t for t in self._targets if t.is_valid]
        if not valid:
            return None
        # 选择最大目标 (最近)
        return max(valid, key=lambda t: t.detection.area)

    @staticmethod
    def _compute_iou(box1, box2) -> float:
        x1 = max(box1[0], box2[0])
        y1 = max(box1[1], box2[1])
        x2 = min(box1[2], box2[2])
        y2 = min(box1[3], box2[3])
        inter = max(0, x2 - x1) * max(0, y2 - y1)
        area1 = (box1[2] - box1[0]) * (box1[3] - box1[1])
        area2 = (box2[2] - box2[0]) * (box2[3] - box2[1])
        union = area1 + area2 - inter
        return inter / max(union, 1e-6)


# ─── 跟随控制器 (移植自HomeBot controller.py) ─────────────
class FollowController:
    """视觉伺服跟随控制器"""

    def __init__(self, config: PatientFollowConfig):
        self.config = config
        self._frame_w = 1280
        self._frame_h = 720

    def set_frame_size(self, w: int, h: int):
        self._frame_w = w
        self._frame_h = h

    def compute(self, target: TrackedTarget) -> Tuple[float, float, float]:
        """
        根据目标位置计算底盘速度
        返回: (vx, vy, omega)
        """
        cx, cy = target.detection.center
        frame_cx = self._frame_w // 2
        frame_area = self._frame_w * self._frame_h

        # 水平偏差 → 角速度
        dx = cx - frame_cx
        if abs(dx) < self.config.dead_zone_px:
            omega = 0.0
        else:
            omega = -self.config.kp_angular * (dx / frame_cx)
            omega = max(-self.config.max_follow_angular,
                        min(self.config.max_follow_angular, omega))

        # 面积偏差 → 线速度 (面积小=远→前进)
        target_area_ratio = self.config.target_distance  # 简化: 用归一化面积
        current_ratio = target.detection.area / frame_area
        area_error = target_area_ratio - current_ratio

        if abs(area_error) < self.config.area_dead_zone:
            vx = 0.0
        else:
            vx = self.config.kp_linear * area_error
            vx = max(-self.config.max_follow_speed,
                     min(self.config.max_follow_speed, vx))
            # 只前进不后退 (安全)
            if vx < 0:
                vx *= 0.3

        return vx, 0.0, omega


# ─── 跟随状态机 ──────────────────────────────────────────
class FollowMode(Enum):
    IDLE = "idle"
    FOLLOWING = "following"
    SEARCHING = "searching"
    ARRIVED = "arrived"      # 已到达检查位置
    PAUSED = "paused"


class PatientFollowApp:
    """
    患者跟随应用
    让机器人自主移动到检查床旁的合适位置
    """

    def __init__(self, config: RobotConfig = DEFAULT_CONFIG):
        self.config = config
        self.follow_config = config.patient_follow

        self.detector = PatientDetector(self.follow_config.model_path)
        self.tracker = TargetTracker(self.follow_config.max_tracking_age)
        self.controller = FollowController(self.follow_config)

        self._cam_sub: Optional[ImageSubscriber] = None
        self._chassis_client: Optional[CommandClient] = None
        self._mode = FollowMode.IDLE
        self._running = False
        self._search_start = 0.0

    @property
    def mode(self) -> FollowMode:
        return self._mode

    def start(self, display: bool = False):
        logger.info("患者跟随应用启动...")

        self.detector.load()

        self._cam_sub = ImageSubscriber(
            self.config.zmq.camera_pub_port,
            topic="cam_frame",
        )
        self._chassis_client = CommandClient(
            self.config.zmq.chassis_cmd_port,
        )

        self._running = True
        self._mode = FollowMode.FOLLOWING

        while self._running:
            result = self._cam_sub.read_frame()
            if result is None:
                continue

            metadata, frame = result
            self.controller.set_frame_size(frame.shape[1], frame.shape[0])

            # 检测 + 跟踪
            detections = self.detector.detect(frame)
            target = self.tracker.update(detections)

            # 状态机
            if self._mode == FollowMode.FOLLOWING:
                if target and target.is_valid:
                    vx, vy, omega = self.controller.compute(target)
                    # 到达判定: 速度足够小
                    if abs(vx) < 0.02 and abs(omega) < 0.05:
                        self._mode = FollowMode.ARRIVED
                        self._send_velocity(0, 0, 0)
                        logger.info("已到达检查位置!")
                    else:
                        self._send_velocity(vx, vy, omega)
                else:
                    self._mode = FollowMode.SEARCHING
                    self._search_start = time.time()

            elif self._mode == FollowMode.SEARCHING:
                if target and target.is_valid:
                    self._mode = FollowMode.FOLLOWING
                else:
                    self._send_velocity(
                        0, 0, self.follow_config.search_angular_speed
                    )
                    if time.time() - self._search_start > 15.0:
                        self._send_velocity(0, 0, 0)
                        self._mode = FollowMode.IDLE
                        logger.warning("搜索超时, 进入空闲状态")

            elif self._mode == FollowMode.ARRIVED:
                self._send_velocity(0, 0, 0)

            # 可视化
            if display:
                vis = self._draw_overlay(frame, detections, target)
                cv2.imshow("Patient Follow", vis)
                if cv2.waitKey(1) & 0xFF == 27:
                    break

    def _send_velocity(self, vx: float, vy: float, omega: float):
        if self._chassis_client:
            self._chassis_client.send_command({
                "action": "set_velocity",
                "source": "patient_follow",
                "vx": vx, "vy": vy, "omega": omega,
            })

    def _draw_overlay(self, frame: np.ndarray, detections: List[Detection],
                      target: Optional[TrackedTarget]) -> np.ndarray:
        vis = frame.copy()
        for det in detections:
            x1, y1, x2, y2 = det.bbox
            color = (0, 255, 0) if target and det is target.detection else (0, 255, 255)
            cv2.rectangle(vis, (x1, y1), (x2, y2), color, 2)
            cv2.putText(vis, f"{det.class_name} {det.confidence:.2f}",
                        (x1, y1 - 10), cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

        # 状态面板
        cv2.putText(vis, f"Mode: {self._mode.value}",
                    (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (255, 255, 255), 2)
        return vis

    def stop(self):
        self._running = False
        self._send_velocity(0, 0, 0)
        if self._cam_sub:
            self._cam_sub.close()
        if self._chassis_client:
            self._chassis_client.close()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    app = PatientFollowApp()
    try:
        app.start(display=True)
    except KeyboardInterrupt:
        app.stop()
