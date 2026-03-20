"""
自动扫查工作流
按照《中国成人超声心动图检查操作指南》标准顺序获取各标准切面
"""
import time
import json
import logging
import os
from datetime import datetime
from typing import Optional, List, Dict
from dataclasses import dataclass, field
from enum import Enum

import numpy as np
import cv2

from common.zmq_bus import CommandClient, ImageSubscriber, MessageBus
from configs.config import RobotConfig, DEFAULT_CONFIG, ScanState, ViewType
from views.cardiac_views import (
    CardiacView, STANDARD_VIEWS, get_view, get_scan_sequence
)
from applications.quality_assess.quality_engine import EchoQualityNet, ViewOptimizer, QualityResult

logger = logging.getLogger(__name__)


@dataclass
class ViewAcquisitionResult:
    """单个切面获取结果"""
    view_type: str
    success: bool
    quality_score: float
    best_frame: Optional[np.ndarray] = None
    attempts: int = 0
    elapsed_seconds: float = 0.0
    notes: str = ""


@dataclass
class ScanReport:
    """完整扫查报告"""
    patient_id: str
    scan_time: str
    operator: str = "auto_robot"
    results: List[ViewAcquisitionResult] = field(default_factory=list)

    @property
    def success_rate(self) -> float:
        if not self.results:
            return 0.0
        return sum(1 for r in self.results if r.success) / len(self.results)

    def summary(self) -> str:
        lines = [
            f"=== 心脏超声扫查报告 ===",
            f"患者ID: {self.patient_id}",
            f"扫查时间: {self.scan_time}",
            f"总切面数: {len(self.results)}",
            f"成功率: {self.success_rate:.0%}",
            "",
        ]
        for r in self.results:
            status = "✓" if r.success else "✗"
            view_def = STANDARD_VIEWS.get(r.view_type)
            name = view_def.name_cn if view_def else r.view_type
            lines.append(
                f"  {status} {name} ({r.view_type}): "
                f"质量={r.quality_score:.2f}, "
                f"尝试={r.attempts}, 耗时={r.elapsed_seconds:.1f}s"
            )
            if r.notes:
                lines.append(f"    备注: {r.notes}")
        return "\n".join(lines)


class AutoScanWorkflow:
    """
    自动扫查工作流引擎

    流程:
    1. 初始化 → 探头回原位
    2. 按标准顺序遍历各切面:
       a. 计算目标位姿 (基于切面定义的体表位置)
       b. 移动探头至初始位置
       c. 开启力控, 建立接触
       d. 图像质量评估
       e. 若不达标 → 自动优化微调 (最多N步)
       f. 达标 → 保存最佳图像
    3. 生成扫查报告
    """

    def __init__(self, config: RobotConfig = DEFAULT_CONFIG):
        self.config = config
        self.scan_config = config.auto_scan
        self.state = ScanState.IDLE
        self.current_view: Optional[str] = None

        # 通信
        self._probe_client: Optional[CommandClient] = None
        self._image_sub: Optional[ImageSubscriber] = None

        # 质量评估
        self._quality_net = EchoQualityNet(config.quality.model_path)
        self._optimizer = ViewOptimizer(self._quality_net)

        # 预计算的体表定位映射 (需根据实际患者标定)
        self._body_surface_map: Dict[str, dict] = {}

    def initialize(self) -> bool:
        """初始化扫查系统"""
        logger.info("自动扫查工作流初始化...")
        self.state = ScanState.IDLE

        # 连接服务
        self._probe_client = CommandClient(
            self.config.zmq.probe_cmd_port
        )
        self._image_sub = ImageSubscriber(
            self.config.zmq.us_image_pub_port,
            topic="us_frame"
        )

        # 加载质量评估模型
        self._quality_net.load()

        # 探头回原位
        resp = self._probe_client.send_command({"action": "home", "source": "auto_scan"})
        if resp and resp.get("status") == "ok":
            logger.info("探头已回原位")
            return True
        else:
            logger.error("探头回原位失败")
            return False

    def calibrate_patient(self, landmarks: Dict[str, tuple]) -> bool:
        """
        患者体表标定
        输入关键解剖标志点在机器人坐标系下的位置
        :param landmarks: {
            "sternal_notch": (x, y, z),       # 胸骨切迹
            "xiphoid": (x, y, z),             # 剑突
            "left_nipple": (x, y, z),         # 左乳头
            "apex_beat": (x, y, z),           # 心尖搏动点
        }
        """
        logger.info("患者体表标定...")

        required = ["sternal_notch", "xiphoid", "apex_beat"]
        for key in required:
            if key not in landmarks:
                logger.error(f"缺少标定点: {key}")
                return False

        # 根据标定点计算各切面的初始目标位姿
        self._compute_view_targets(landmarks)
        logger.info(f"体表标定完成, 已计算{len(self._body_surface_map)}个切面目标")
        return True

    def _compute_view_targets(self, landmarks: Dict[str, tuple]):
        """
        根据体表标定点计算各切面的机器人目标位姿
        基于解剖学关系推算
        """
        xiphoid = np.array(landmarks["xiphoid"])
        apex = np.array(landmarks["apex_beat"])
        notch = np.array(landmarks.get("sternal_notch", xiphoid + [0, 0, 100]))

        # 胸骨旁区域 = 胸骨切迹与剑突连线中点偏左
        sternal_mid = (notch + xiphoid) / 2
        parasternal = sternal_mid + np.array([-30, 0, 0])  # 偏左30mm

        # PLAX: 胸骨旁3-4肋间
        self._body_surface_map["PLAX"] = {
            "x": float(parasternal[0]),
            "y": float(parasternal[1]),
            "z": float(parasternal[2]),
            "roll": 0.0,
            "pitch": 0.0,
            "yaw": 0.0,
        }

        # PSAX: 同位置, 旋转90°
        self._body_surface_map["PSAX"] = {
            **self._body_surface_map["PLAX"],
            "yaw": 90.0,
        }

        # A4C: 心尖搏动点
        self._body_surface_map["A4C"] = {
            "x": float(apex[0]),
            "y": float(apex[1]),
            "z": float(apex[2]),
            "roll": 0.0,
            "pitch": 0.0,
            "yaw": 0.0,
        }

        # A5C: A4C向腹侧倾斜15°
        self._body_surface_map["A5C"] = {
            **self._body_surface_map["A4C"],
            "pitch": -15.0,
        }

        # A3C: A4C旋转60°
        self._body_surface_map["A3C"] = {
            **self._body_surface_map["A4C"],
            "yaw": 60.0,
        }

        # SUBCOSTAL: 剑突下方
        self._body_surface_map["SUBCOSTAL"] = {
            "x": float(xiphoid[0]),
            "y": float(xiphoid[1] - 20),  # 下方20mm
            "z": float(xiphoid[2]),
            "roll": 0.0,
            "pitch": 30.0,  # 向头侧倾斜30°
            "yaw": 0.0,
        }

    def run_full_scan(self, patient_id: str) -> ScanReport:
        """
        执行完整心脏超声扫查
        按标准顺序获取所有切面
        """
        report = ScanReport(
            patient_id=patient_id,
            scan_time=datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
        )

        sequence = self.scan_config.scan_sequence
        logger.info(f"开始完整扫查, 切面序列: {sequence}")

        for view_name in sequence:
            logger.info(f"--- 开始获取: {view_name} ---")
            self.current_view = view_name
            result = self._acquire_view(view_name)
            report.results.append(result)

            if result.success:
                logger.info(f"{view_name} 获取成功, 质量={result.quality_score:.2f}")
                # 保存图像
                if self.scan_config.auto_save_dicom and result.best_frame is not None:
                    self._save_image(result, patient_id)
            else:
                logger.warning(f"{view_name} 获取失败: {result.notes}")

            # 切面间过渡
            time.sleep(self.scan_config.transition_delay)

        # 生成报告
        logger.info("\n" + report.summary())
        self.state = ScanState.COMPLETED
        return report

    def _acquire_view(self, view_name: str) -> ViewAcquisitionResult:
        """获取单个切面"""
        view_def = get_view(view_name)
        start_time = time.time()
        best_score = 0.0
        best_frame = None
        attempts = 0

        for attempt in range(self.scan_config.max_attempts_per_view):
            attempts = attempt + 1
            self.state = ScanState.POSITIONING

            # Step 1: 移动到初始位置
            target = self._body_surface_map.get(view_name)
            if target is None:
                return ViewAcquisitionResult(
                    view_type=view_name, success=False, quality_score=0,
                    attempts=attempts, notes="未找到体表标定数据"
                )

            resp = self._probe_client.send_command({
                "action": "move_to_view",
                "source": "auto_scan",
                "target_pose": target,
                "speed": 10.0,
            })

            if not resp or resp.get("status") != "ok":
                continue

            time.sleep(1.0)  # 等待到位

            # Step 2: 开启力控
            self._probe_client.send_command({
                "action": "enable_force_control",
                "source": "auto_scan",
                "enable": True,
            })
            self._probe_client.send_command({
                "action": "set_force",
                "source": "auto_scan",
                "target_force": view_def.initial_adjustment.target_force,
            })

            time.sleep(0.5)  # 等待接触稳定

            # Step 3: 图像质量评估 + 优化
            self.state = ScanState.SCANNING
            frame = self._get_us_frame()
            if frame is None:
                continue

            quality = self._quality_net.evaluate(frame, view_name)

            if quality.overall_score > best_score:
                best_score = quality.overall_score
                best_frame = frame.copy()

            if quality.is_acceptable:
                return ViewAcquisitionResult(
                    view_type=view_name, success=True,
                    quality_score=best_score,
                    best_frame=best_frame,
                    attempts=attempts,
                    elapsed_seconds=time.time() - start_time,
                )

            # Step 4: 优化微调
            self.state = ScanState.OPTIMIZING
            optimized = self._optimize_view(view_name, view_def)
            if optimized and optimized.overall_score > best_score:
                best_score = optimized.overall_score
                frame = self._get_us_frame()
                if frame is not None:
                    best_frame = frame.copy()

                if optimized.is_acceptable:
                    return ViewAcquisitionResult(
                        view_type=view_name, success=True,
                        quality_score=best_score,
                        best_frame=best_frame,
                        attempts=attempts,
                        elapsed_seconds=time.time() - start_time,
                    )

        # 所有尝试完毕
        return ViewAcquisitionResult(
            view_type=view_name,
            success=best_score >= 0.6,
            quality_score=best_score,
            best_frame=best_frame,
            attempts=attempts,
            elapsed_seconds=time.time() - start_time,
            notes="达到最大尝试次数" if best_score < 0.6 else "",
        )

    def _optimize_view(self, view_name: str,
                       view_def: CardiacView) -> Optional[QualityResult]:
        """
        视觉伺服优化循环
        通过质量评估反馈微调探头位姿
        """
        max_steps = self.config.quality.max_optimization_steps
        timeout = self.config.quality.optimization_timeout
        start = time.time()
        best_result = None

        for step in range(max_steps):
            if time.time() - start > timeout:
                logger.info(f"优化超时 ({timeout}s)")
                break

            frame = self._get_us_frame()
            if frame is None:
                continue

            adjustment, quality = self._optimizer.optimize_step(frame, view_name)

            if best_result is None or quality.overall_score > best_result.overall_score:
                best_result = quality

            if quality.is_acceptable:
                logger.info(f"优化成功 (步骤{step+1}), 质量={quality.overall_score:.2f}")
                return quality

            # 执行微调
            if any(abs(v) > 0.01 for v in adjustment.values()):
                self._probe_client.send_command({
                    "action": "adjust",
                    "source": "optimize",
                    **adjustment,
                    "speed": 2.0,
                })
                time.sleep(0.3)

        return best_result

    def _get_us_frame(self) -> Optional[np.ndarray]:
        """从图像服务获取当前超声图像"""
        result = self._image_sub.read_frame()
        if result:
            return result[1]
        return None

    def _save_image(self, result: ViewAcquisitionResult, patient_id: str):
        """保存图像"""
        save_dir = self.scan_config.save_directory
        os.makedirs(save_dir, exist_ok=True)
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{save_dir}/{patient_id}_{result.view_type}_{timestamp}.png"
        if result.best_frame is not None:
            cv2.imwrite(filename, result.best_frame)
            logger.info(f"图像已保存: {filename}")

    def emergency_stop(self):
        """紧急停止"""
        self.state = ScanState.EMERGENCY_STOP
        if self._probe_client:
            self._probe_client.send_command({
                "action": "stop",
                "source": "emergency",
            })

    def shutdown(self):
        """关闭工作流"""
        if self._probe_client:
            self._probe_client.send_command({"action": "home", "source": "auto_scan"})
            self._probe_client.close()
        if self._image_sub:
            self._image_sub.close()
