"""
超声图像质量评估模块
基于深度学习的切面质量分级 + 解剖结构检测
"""
import logging
import time
import numpy as np
import cv2
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class QualityResult:
    """图像质量评估结果"""
    overall_score: float              # 总体质量分 [0,1]
    view_classification: str          # 识别的切面类型
    view_confidence: float            # 切面分类置信度
    detected_landmarks: Dict[str, float] = field(default_factory=dict)
    is_acceptable: bool = False       # 是否达标
    optimization_hint: str = ""       # 优化建议 (自然语言)
    adjustment_vector: List[float] = field(default_factory=list)  # 建议调整 [dx,dy,dz,dr,dp,dyaw]


class EchoQualityNet:
    """
    超声心动图质量评估网络
    - 切面分类 (PLAX/PSAX/A4C/A5C/A3C/SC)
    - 质量评分 (0-1)
    - 解剖结构检测
    - 探头调整方向建议
    """

    VIEW_CLASSES = ["PLAX", "PSAX", "A4C", "A5C", "A3C", "SUBCOSTAL", "OTHER"]

    def __init__(self, model_path: str = "models/echo_quality_net.onnx"):
        self.model_path = model_path
        self._session = None
        self._input_size = (224, 224)

    def load(self) -> bool:
        """加载ONNX模型"""
        try:
            import onnxruntime as ort
            self._session = ort.InferenceSession(self.model_path)
            logger.info(f"质量评估模型已加载: {self.model_path}")
            return True
        except Exception as e:
            logger.warning(f"模型加载失败: {e}, 使用基于规则的评估")
            return False

    def evaluate(self, frame: np.ndarray, target_view: str = "") -> QualityResult:
        """
        评估超声图像质量
        :param frame: BGR图像
        :param target_view: 目标切面类型 (空=自动分类)
        """
        if self._session is not None:
            return self._nn_evaluate(frame, target_view)
        else:
            return self._rule_based_evaluate(frame, target_view)

    def _nn_evaluate(self, frame: np.ndarray, target_view: str) -> QualityResult:
        """基于神经网络的评估"""
        # 预处理
        img = cv2.resize(frame, self._input_size)
        img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        img = img.astype(np.float32) / 255.0
        img = np.expand_dims(np.expand_dims(img, 0), 0)  # [1,1,224,224]

        # 推理
        inputs = {self._session.get_inputs()[0].name: img}
        outputs = self._session.run(None, inputs)

        # 解析输出 (假设模型输出: [分类概率, 质量分, 调整向量])
        class_probs = outputs[0][0]  # [7]
        quality_score = float(outputs[1][0][0]) if len(outputs) > 1 else 0.5
        adjust = outputs[2][0].tolist() if len(outputs) > 2 else [0]*6

        pred_class = self.VIEW_CLASSES[np.argmax(class_probs)]
        pred_conf = float(np.max(class_probs))

        return QualityResult(
            overall_score=quality_score,
            view_classification=pred_class,
            view_confidence=pred_conf,
            is_acceptable=quality_score >= 0.75,
            adjustment_vector=adjust,
        )

    def _rule_based_evaluate(self, frame: np.ndarray,
                             target_view: str) -> QualityResult:
        """
        基于规则的图像质量评估 (当无模型时使用)
        评估维度:
        1. 图像亮度与对比度
        2. 扇形区域有效面积
        3. 组织可见区域比例
        4. 信噪比
        """
        gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if len(frame.shape) == 3 else frame

        # 1. 亮度评估
        mean_brightness = np.mean(gray) / 255.0
        brightness_score = 1.0 - abs(mean_brightness - 0.35) * 2  # 最优亮度约0.35

        # 2. 对比度评估
        std_val = np.std(gray) / 128.0
        contrast_score = min(std_val * 2, 1.0)

        # 3. 有效区域 (非全黑区域比例)
        _, binary = cv2.threshold(gray, 10, 255, cv2.THRESH_BINARY)
        active_ratio = np.sum(binary > 0) / binary.size
        area_score = min(active_ratio * 2, 1.0)

        # 4. 结构边缘丰富度
        edges = cv2.Canny(gray, 30, 100)
        edge_ratio = np.sum(edges > 0) / edges.size
        structure_score = min(edge_ratio * 20, 1.0)

        # 综合评分
        overall = (brightness_score * 0.15 +
                   contrast_score * 0.25 +
                   area_score * 0.25 +
                   structure_score * 0.35)
        overall = max(0, min(1, overall))

        # 生成优化建议
        hints = []
        if brightness_score < 0.5:
            hints.append("调整增益(Gain)" if mean_brightness < 0.3 else "降低增益")
        if contrast_score < 0.5:
            hints.append("调整动态范围(Dynamic Range)")
        if area_score < 0.5:
            hints.append("调整探头位置以获得更好声窗")
        if structure_score < 0.5:
            hints.append("调整探头角度以更清晰显示心脏结构")

        return QualityResult(
            overall_score=overall,
            view_classification=target_view or "UNKNOWN",
            view_confidence=0.0,
            is_acceptable=overall >= 0.6,
            optimization_hint="; ".join(hints) if hints else "图像质量可接受",
            adjustment_vector=[0.0] * 6,
        )


class ViewOptimizer:
    """
    切面优化器
    通过梯度搜索策略自动微调探头位姿以获得最佳图像
    """

    def __init__(self, quality_net: EchoQualityNet):
        self.quality_net = quality_net
        self._step_sizes = {
            "dx": 2.0,       # mm
            "dy": 2.0,       # mm
            "dz": 1.0,       # mm
            "droll": 2.0,    # 度
            "dpitch": 2.0,   # 度
            "dyaw": 3.0,     # 度
        }

    def optimize_step(self, current_frame: np.ndarray,
                      target_view: str) -> Tuple[Dict[str, float], QualityResult]:
        """
        执行一步优化
        返回: (调整增量, 质量评估结果)
        """
        result = self.quality_net.evaluate(current_frame, target_view)

        if result.is_acceptable:
            return {k: 0.0 for k in self._step_sizes}, result

        # 如果模型提供了调整向量
        if result.adjustment_vector and any(abs(v) > 0.01 for v in result.adjustment_vector):
            keys = list(self._step_sizes.keys())
            adjustments = {}
            for i, key in enumerate(keys):
                if i < len(result.adjustment_vector):
                    adjustments[key] = result.adjustment_vector[i] * self._step_sizes[key]
                else:
                    adjustments[key] = 0.0
            return adjustments, result

        # 否则使用随机探索策略
        adjustments = {}
        for key, step in self._step_sizes.items():
            adjustments[key] = np.random.uniform(-step, step) * 0.5
        return adjustments, result
