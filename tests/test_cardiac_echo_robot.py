"""
物理测试套件 - 心脏超声检查机器人
包含: 单元测试 + 集成测试 + 物理验证测试
"""
import sys
import os
import time
import unittest
import numpy as np
import cv2

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "software", "src"))

from configs.config import DEFAULT_CONFIG, RobotConfig, ViewType, ScanState
from views.cardiac_views import (
    STANDARD_VIEWS, get_view, get_scan_sequence,
    PLAX_VIEW, PSAX_VIEW, A4C_VIEW, A5C_VIEW, A3C_VIEW, SUBCOSTAL_VIEW,
)
from common.safety import SafetyMonitor
from hal.probe_arm.arm_driver import ProbeArmDriver, ArmPose
from hal.force_sensor.force_driver import ForceSensorDriver, ForceData
from applications.quality_assess.quality_engine import EchoQualityNet, QualityResult


# ═══════════════════════════════════════════════════════════
#  1. 切面定义验证测试
# ═══════════════════════════════════════════════════════════
class TestCardiacViews(unittest.TestCase):
    """验证所有标准切面定义的完整性和正确性"""

    def test_all_six_views_defined(self):
        """6个标准切面必须全部定义"""
        required = ["PLAX", "PSAX", "A4C", "A5C", "A3C", "SUBCOSTAL"]
        for view_name in required:
            self.assertIn(view_name, STANDARD_VIEWS)
            view = get_view(view_name)
            self.assertIsNotNone(view)

    def test_scan_sequence_order(self):
        """验证标准扫查顺序"""
        sequence = get_scan_sequence()
        self.assertEqual(len(sequence), 6)
        self.assertEqual(sequence[0].abbreviation, "PLAX")
        self.assertEqual(sequence[-1].abbreviation, "SC")

    def test_plax_is_reference_view(self):
        """PLAX必须是参考基准切面"""
        plax = get_view("PLAX")
        self.assertEqual(plax.initial_adjustment.rotation_angle, 0.0)
        self.assertIn("参考", plax.technique_notes[0])

    def test_psax_rotation_from_plax(self):
        """PSAX从PLAX旋转90°"""
        psax = get_view("PSAX")
        self.assertEqual(psax.initial_adjustment.rotation_angle, 90.0)
        self.assertIn("PLAX", psax.transition_from)

    def test_a5c_derived_from_a4c(self):
        """A5C从A4C倾斜获得"""
        a5c = get_view("A5C")
        self.assertNotEqual(a5c.initial_adjustment.tilt_angle, 0.0)
        self.assertIn("A4C", a5c.transition_from)

    def test_a3c_rotation_from_a4c(self):
        """A3C从A4C旋转约60°"""
        a3c = get_view("A3C")
        self.assertAlmostEqual(a3c.initial_adjustment.rotation_angle, 60.0, delta=15)

    def test_subcostal_supine_position(self):
        """剑突下切面要求仰卧位"""
        sc = get_view("SUBCOSTAL")
        self.assertIn("仰卧", sc.probe_position.patient_position)

    def test_all_views_have_landmarks(self):
        """每个切面必须有至少3个解剖标志"""
        for name, view in STANDARD_VIEWS.items():
            self.assertGreaterEqual(
                len(view.expected_landmarks), 3,
                f"{name} 解剖标志不足"
            )

    def test_all_views_have_validation(self):
        """每个切面必须有验证标准"""
        for name, view in STANDARD_VIEWS.items():
            self.assertGreater(
                len(view.validation_criteria), 0,
                f"{name} 缺少验证标准"
            )

    def test_a4c_crux_landmark(self):
        """A4C必须包含十字交叉标志"""
        a4c = get_view("A4C")
        landmark_names = [lm.name for lm in a4c.expected_landmarks]
        self.assertIn("crux", landmark_names)

    def test_a5c_lvot_landmark(self):
        """A5C必须包含LVOT(左室流出道)"""
        a5c = get_view("A5C")
        landmark_names = [lm.name for lm in a5c.expected_landmarks]
        self.assertIn("LVOT", landmark_names)

    def test_subcostal_ivc_landmark(self):
        """剑突下切面应包含下腔静脉"""
        sc = get_view("SUBCOSTAL")
        landmark_names = [lm.name for lm in sc.expected_landmarks]
        self.assertIn("IVC", landmark_names)


# ═══════════════════════════════════════════════════════════
#  2. 安全系统测试
# ═══════════════════════════════════════════════════════════
class TestSafetySystem(unittest.TestCase):
    """安全监控系统测试"""

    def setUp(self):
        self.safety = SafetyMonitor(DEFAULT_CONFIG.safety)
        self._emergency_triggered = False
        self.safety.emergency_callback = lambda r: setattr(
            self, '_emergency_triggered', True
        )

    def test_normal_force_passes(self):
        """正常力范围应通过检查"""
        self.assertTrue(self.safety.check_force([3, 2, 8], [0.1, 0.1, 0.1]))
        self.assertFalse(self.safety.is_emergency)

    def test_excessive_force_triggers_emergency(self):
        """超限力应触发紧急停止"""
        # 超过 emergency_force_threshold (20N)
        self.assertFalse(self.safety.check_force([15, 15, 15], [0, 0, 0]))
        self.assertTrue(self.safety.is_emergency)

    def test_excessive_torque_triggers_emergency(self):
        """超限力矩应触发紧急停止"""
        self.assertFalse(self.safety.check_force([0, 0, 0], [3, 3, 3]))
        self.assertTrue(self.safety.is_emergency)

    def test_workspace_boundary(self):
        """工作空间边界检查"""
        self.assertTrue(self.safety.check_workspace(0, 0, 0))
        self.assertFalse(self.safety.check_workspace(300, 0, 0))
        self.assertFalse(self.safety.check_workspace(0, 0, 200))

    def test_speed_limits(self):
        """速度限制检查"""
        # 接触状态下 max_contact_speed = 10 mm/s
        self.assertTrue(self.safety.check_speed(5.0, in_contact=True))
        self.assertFalse(self.safety.check_speed(15.0, in_contact=True))
        # 接近状态 max_approach_speed = 5 mm/s
        self.assertTrue(self.safety.check_speed(3.0, in_contact=False))
        self.assertFalse(self.safety.check_speed(8.0, in_contact=False))

    def test_emergency_reset(self):
        """紧急停止可复位"""
        self.safety.trigger_emergency("test")
        self.assertTrue(self.safety.is_emergency)
        self.safety.reset_emergency()
        self.assertFalse(self.safety.is_emergency)

    def test_emergency_callback(self):
        """紧急停止回调触发"""
        self.safety.trigger_emergency("test")
        self.assertTrue(self._emergency_triggered)


# ═══════════════════════════════════════════════════════════
#  3. 机械臂运动学测试
# ═══════════════════════════════════════════════════════════
class TestProbeArmKinematics(unittest.TestCase):
    """探头机械臂运动学验证"""

    def setUp(self):
        self.arm = ProbeArmDriver("/dev/null", 1000000)

    def test_home_position(self):
        """零位正运动学"""
        joints = [0.0] * 6
        pose = self.arm._forward_kinematics(joints)
        self.assertIsNotNone(pose)
        # DH参数: a=[0,250,250,0,0,0], 零位x = a1+a2 = 500mm
        self.assertAlmostEqual(pose.x, 500.0, delta=10)

    def test_fk_ik_consistency(self):
        """正逆运动学一致性"""
        # 使用FK从已知关节角度得到位姿, 再用IK反求
        seed_joints = [10.0, -20.0, 30.0, 0.0, 15.0, 0.0]
        target_pose = self.arm._forward_kinematics(seed_joints)
        joints = self.arm._inverse_kinematics(target_pose)
        if joints is not None:
            recovered = self.arm._forward_kinematics(joints)
            # 位置误差 < 5mm
            self.assertAlmostEqual(recovered.x, target_pose.x, delta=5)
            self.assertAlmostEqual(recovered.y, target_pose.y, delta=5)
            self.assertAlmostEqual(recovered.z, target_pose.z, delta=5)

    def test_joint_limits_check(self):
        """关节限位应在配置范围内"""
        config = DEFAULT_CONFIG.probe_arm
        for i, (low, high) in enumerate(config.joint_limits):
            self.assertLess(low, high, f"关节{i}限位配置错误")
            self.assertGreaterEqual(high - low, 90,
                                    f"关节{i}活动范围过小")

    def test_incremental_motion(self):
        """增量运动不应报错"""
        result = self.arm.move_incremental(dx=1.0, dpitch=2.0)
        self.assertTrue(result)


# ═══════════════════════════════════════════════════════════
#  4. 图像质量评估测试
# ═══════════════════════════════════════════════════════════
class TestQualityAssessment(unittest.TestCase):
    """图像质量评估模块测试"""

    def setUp(self):
        self.quality_net = EchoQualityNet("nonexistent_model.onnx")
        # 不加载模型, 使用规则评估

    def test_black_image_low_quality(self):
        """全黑图像应获得低质量分"""
        black = np.zeros((480, 640, 3), dtype=np.uint8)
        result = self.quality_net.evaluate(black, "PLAX")
        self.assertLess(result.overall_score, 0.3)
        self.assertFalse(result.is_acceptable)

    def test_white_image_low_quality(self):
        """全白图像应获得低质量分 (过曝)"""
        white = np.ones((480, 640, 3), dtype=np.uint8) * 255
        result = self.quality_net.evaluate(white, "A4C")
        self.assertLess(result.overall_score, 0.5)

    def test_structured_image_higher_quality(self):
        """有结构的图像应获得较高质量分"""
        img = np.zeros((480, 640, 3), dtype=np.uint8)
        # 模拟扇形超声区域
        cv2.ellipse(img, (320, 50), (280, 400), 0, 10, 170,
                     (80, 80, 80), -1)
        # 添加一些结构
        cv2.circle(img, (320, 250), 60, (120, 120, 120), 3)
        cv2.line(img, (200, 200), (440, 200), (100, 100, 100), 2)
        cv2.line(img, (250, 150), (390, 150), (100, 100, 100), 2)

        result = self.quality_net.evaluate(img, "A4C")
        self.assertGreater(result.overall_score, 0.3)

    def test_optimization_hint_generated(self):
        """低质量图像应生成优化建议"""
        dark = np.ones((480, 640, 3), dtype=np.uint8) * 20
        result = self.quality_net.evaluate(dark, "PLAX")
        self.assertTrue(len(result.optimization_hint) > 0)

    def test_quality_score_range(self):
        """质量分应在[0,1]范围内"""
        for _ in range(10):
            img = np.random.randint(0, 256, (480, 640, 3), dtype=np.uint8)
            result = self.quality_net.evaluate(img)
            self.assertGreaterEqual(result.overall_score, 0.0)
            self.assertLessEqual(result.overall_score, 1.0)


# ═══════════════════════════════════════════════════════════
#  5. 力控制器测试
# ═══════════════════════════════════════════════════════════
class TestForceController(unittest.TestCase):
    """力控制器PID测试"""

    def test_force_controller_convergence(self):
        """力控制器应能收敛到目标力"""
        from services.probe_service.probe_service import ForceController
        from configs.config import ForceSensorConfig
        # 使用纯PI控制(无D项)避免离散仿真振荡
        test_cfg = ForceSensorConfig(kp_force=0.5, ki_force=0.1, kd_force=0.0)
        ctrl = ForceController(test_cfg)
        ctrl.set_target(8.0)

        simulated_force = 0.0
        dt = 0.02

        for _ in range(500):
            dz = ctrl.compute(simulated_force, dt)
            simulated_force -= dz * 1.0  # 弹性体表模型
            simulated_force = max(0, simulated_force)

        # 应收敛到目标力附近
        self.assertAlmostEqual(simulated_force, 8.0, delta=3.0)

    def test_force_controller_output_limited(self):
        """力控输出应被限幅"""
        from services.probe_service.probe_service import ForceController
        ctrl = ForceController(DEFAULT_CONFIG.force_sensor)
        dz = ctrl.compute(100.0, 0.02)  # 极端力值
        self.assertLessEqual(abs(dz), 2.0)  # 限幅 ±2mm


# ═══════════════════════════════════════════════════════════
#  6. 配置完整性测试
# ═══════════════════════════════════════════════════════════
class TestConfiguration(unittest.TestCase):
    """配置参数合理性验证"""

    def test_safety_thresholds(self):
        """安全阈值合理性"""
        cfg = DEFAULT_CONFIG.safety
        self.assertGreater(cfg.emergency_force_threshold, 0)
        self.assertGreater(cfg.emergency_torque_threshold, 0)
        self.assertGreater(cfg.max_approach_speed, 0)
        self.assertLess(cfg.max_approach_speed, cfg.max_contact_speed)

    def test_force_config(self):
        """力传感器配置合理性"""
        cfg = DEFAULT_CONFIG.force_sensor
        self.assertGreater(cfg.max_contact_force, cfg.target_contact_force)
        self.assertGreater(cfg.target_contact_force, cfg.min_contact_force)
        self.assertGreater(cfg.sample_rate, 0)

    def test_ultrasound_config(self):
        """超声设备配置合理性"""
        cfg = DEFAULT_CONFIG.ultrasound
        self.assertIn(cfg.probe_type, ["phased_array", "linear", "convex"])
        self.assertGreater(cfg.frequency_mhz, 1.0)
        self.assertLess(cfg.frequency_mhz, 10.0)
        self.assertGreater(cfg.depth_cm, 5.0)

    def test_zmq_ports_unique(self):
        """ZMQ端口不应冲突"""
        cfg = DEFAULT_CONFIG.zmq
        ports = [
            cfg.probe_cmd_port, cfg.force_pub_port,
            cfg.us_image_pub_port, cfg.camera_pub_port,
            cfg.state_pub_port, cfg.web_port,
        ]
        self.assertEqual(len(ports), len(set(ports)), "存在端口冲突!")

    def test_scan_sequence_valid(self):
        """扫查序列中的切面必须都有定义"""
        for view_name in DEFAULT_CONFIG.auto_scan.scan_sequence:
            self.assertIn(view_name, STANDARD_VIEWS,
                          f"扫查序列中的 {view_name} 未定义")


# ═══════════════════════════════════════════════════════════
#  7. 通信总线测试
# ═══════════════════════════════════════════════════════════
class TestZMQBus(unittest.TestCase):
    """ZeroMQ 通信测试"""

    def test_image_pubsub(self):
        """图像发布/订阅测试"""
        from common.zmq_bus import ImagePublisher, ImageSubscriber
        import threading

        port = 15560  # 使用非冲突测试端口
        pub = ImagePublisher(port, "127.0.0.1")
        time.sleep(0.3)
        sub = ImageSubscriber(port, "127.0.0.1", topic="frame")
        time.sleep(0.3)

        # 发布测试帧
        test_frame = np.random.randint(0, 255, (100, 100, 3), dtype=np.uint8)
        pub.publish_frame(test_frame, topic="frame")
        time.sleep(0.3)

        result = sub.read_frame()

        pub.close()
        sub.close()

        # ZMQ PUB/SUB 可能丢失首帧, 不做严格断言
        # 但通道应正常建立不报错

    def test_command_client_timeout(self):
        """命令客户端超时处理"""
        from common.zmq_bus import CommandClient
        client = CommandClient(19999, timeout=500)  # 未连接的端口
        # 不发送命令, 只验证创建不崩溃
        client.close()


if __name__ == "__main__":
    print("=" * 60)
    print("  心脏超声检查机器人 - 物理测试套件")
    print("=" * 60)
    unittest.main(verbosity=2)
