"""
扩展测试套件 - 移动底盘 + 视觉跟随 + 语音控制 + PicoClaw技能
"""
import sys
import os
import unittest
import numpy as np
import cv2

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(__file__)), "software", "src"))

from configs.config import DEFAULT_CONFIG, ChassisConfig, CameraConfig, PatientFollowConfig, VoiceConfig


# ═══════════════════════════════════════════════════════════
#  1. 麦克纳姆轮运动学测试
# ═══════════════════════════════════════════════════════════
class TestMecanumKinematics(unittest.TestCase):

    def setUp(self):
        from hal.chassis.chassis_driver import MecanumKinematics
        self.kin = MecanumKinematics(
            wheel_radius=0.076, length=0.40, width=0.35
        )

    def test_forward_motion(self):
        """纯前进: 所有轮子同向"""
        speeds = self.kin.inverse(0.5, 0, 0)
        self.assertEqual(len(speeds), 4)
        # 前进时所有轮子应为正速度
        for s in speeds:
            self.assertGreater(s, 0)

    def test_pure_rotation(self):
        """纯旋转: 左右轮反向"""
        speeds = self.kin.inverse(0, 0, 1.0)
        # 左侧轮应为负, 右侧轮应为正 (逆时针)
        self.assertLess(speeds[0], 0)   # 左前
        self.assertGreater(speeds[1], 0)  # 右前

    def test_strafe_right(self):
        """纯横移"""
        speeds = self.kin.inverse(0, -0.3, 0)
        self.assertEqual(len(speeds), 4)

    def test_zero_velocity(self):
        """零速度"""
        speeds = self.kin.inverse(0, 0, 0)
        for s in speeds:
            self.assertAlmostEqual(s, 0.0)

    def test_fk_ik_consistency(self):
        """正逆运动学一致性"""
        vx, vy, omega = 0.3, 0.1, 0.5
        wheel_speeds = self.kin.inverse(vx, vy, omega)
        recovered = self.kin.forward(wheel_speeds)
        self.assertAlmostEqual(recovered.vx, vx, places=3)
        self.assertAlmostEqual(recovered.vy, vy, places=3)
        self.assertAlmostEqual(recovered.omega, omega, places=3)


# ═══════════════════════════════════════════════════════════
#  2. 底盘驱动测试
# ═══════════════════════════════════════════════════════════
class TestChassisDriver(unittest.TestCase):

    def test_speed_clamping(self):
        """底盘速度应被限幅"""
        from hal.chassis.chassis_driver import ChassisDriver
        chassis = ChassisDriver("/dev/null")
        # 不连接, 仅验证运动学计算不崩溃
        chassis.set_velocity(10.0, 10.0, 10.0)  # 极端值

    def test_chassis_config(self):
        """底盘配置合理性"""
        cfg = DEFAULT_CONFIG.chassis
        self.assertGreater(cfg.wheel_radius, 0)
        self.assertGreater(cfg.chassis_length, 0)
        self.assertGreater(cfg.max_linear_speed, 0)
        self.assertEqual(len(cfg.servo_ids), 4)
        self.assertEqual(len(cfg.servo_directions), 4)


# ═══════════════════════════════════════════════════════════
#  3. 视觉跟随测试
# ═══════════════════════════════════════════════════════════
class TestPatientFollow(unittest.TestCase):

    def test_detection_dataclass(self):
        """检测结果数据结构"""
        from applications.patient_follow.patient_follow import Detection
        det = Detection(bbox=(100, 100, 300, 400), confidence=0.9, class_name="person")
        self.assertEqual(det.center, (200, 250))
        self.assertEqual(det.area, 200 * 300)

    def test_tracker_update(self):
        """跟踪器更新"""
        from applications.patient_follow.patient_follow import Detection, TargetTracker
        tracker = TargetTracker(max_age=30)
        det = Detection(bbox=(100, 100, 300, 400), confidence=0.9, class_name="person")
        target = tracker.update([det])
        self.assertIsNotNone(target)
        self.assertTrue(target.is_valid)

    def test_tracker_lost_target(self):
        """目标丢失处理"""
        from applications.patient_follow.patient_follow import Detection, TargetTracker
        tracker = TargetTracker(max_age=5)
        det = Detection(bbox=(100, 100, 300, 400), confidence=0.9, class_name="person")
        tracker.update([det])
        # 连续丢失
        for _ in range(6):
            target = tracker.update([])
        # 超过max_age应返回None
        self.assertIsNone(target)

    def test_follow_controller_deadzone(self):
        """跟随控制器死区"""
        from applications.patient_follow.patient_follow import (
            Detection, TrackedTarget, FollowController
        )
        cfg = DEFAULT_CONFIG.patient_follow
        ctrl = FollowController(cfg)
        ctrl.set_frame_size(1280, 720)
        # 目标在正中心
        det = Detection(bbox=(540, 260, 740, 460), confidence=0.9, class_name="person")
        target = TrackedTarget(detection=det, track_id=0)
        vx, vy, omega = ctrl.compute(target)
        # 中心目标角速度应很小
        self.assertAlmostEqual(omega, 0.0, delta=0.1)

    def test_iou_computation(self):
        """IoU计算"""
        from applications.patient_follow.patient_follow import TargetTracker
        # 完全重叠
        iou = TargetTracker._compute_iou((0, 0, 100, 100), (0, 0, 100, 100))
        self.assertAlmostEqual(iou, 1.0)
        # 不重叠
        iou = TargetTracker._compute_iou((0, 0, 50, 50), (100, 100, 200, 200))
        self.assertAlmostEqual(iou, 0.0)


# ═══════════════════════════════════════════════════════════
#  4. 语音控制测试
# ═══════════════════════════════════════════════════════════
class TestVoiceControl(unittest.TestCase):

    def setUp(self):
        from applications.voice_control.voice_control import CommandParser
        self.parser = CommandParser()

    def test_forward_command(self):
        """前进指令解析"""
        from applications.voice_control.voice_control import CommandType
        cmd = self.parser.parse("前进20厘米")
        self.assertEqual(cmd.command_type, CommandType.MOVE_FORWARD)
        self.assertAlmostEqual(cmd.parameters["distance_cm"], 20.0)

    def test_turn_command(self):
        """转弯指令解析"""
        from applications.voice_control.voice_control import CommandType
        cmd = self.parser.parse("右转90度")
        self.assertEqual(cmd.command_type, CommandType.TURN_RIGHT)
        self.assertAlmostEqual(cmd.parameters["degrees"], 90.0)

    def test_scan_view_command(self):
        """切面扫描指令"""
        from applications.voice_control.voice_control import CommandType
        cmd = self.parser.parse("扫描胸骨旁长轴切面")
        self.assertEqual(cmd.command_type, CommandType.SCAN_VIEW)
        self.assertEqual(cmd.parameters.get("view"), "PLAX")

    def test_a4c_view_command(self):
        """A4C切面指令"""
        from applications.voice_control.voice_control import CommandType
        cmd = self.parser.parse("获取四腔心切面")
        self.assertEqual(cmd.command_type, CommandType.SCAN_VIEW)
        self.assertEqual(cmd.parameters.get("view"), "A4C")

    def test_emergency_stop_command(self):
        """紧急停止指令"""
        from applications.voice_control.voice_control import CommandType
        cmd = self.parser.parse("紧急停止!")
        self.assertEqual(cmd.command_type, CommandType.EMERGENCY_STOP)

    def test_unknown_command(self):
        """未知指令"""
        from applications.voice_control.voice_control import CommandType
        cmd = self.parser.parse("今天天气怎么样")
        self.assertEqual(cmd.command_type, CommandType.UNKNOWN)

    def test_probe_home_command(self):
        """探头回位指令"""
        from applications.voice_control.voice_control import CommandType
        cmd = self.parser.parse("探头回位")
        self.assertEqual(cmd.command_type, CommandType.PROBE_HOME)

    def test_start_scan_command(self):
        """开始扫查指令"""
        from applications.voice_control.voice_control import CommandType
        cmd = self.parser.parse("开始全面超声检查")
        self.assertEqual(cmd.command_type, CommandType.START_SCAN)

    def test_follow_patient_command(self):
        """跟随患者指令"""
        from applications.voice_control.voice_control import CommandType
        cmd = self.parser.parse("靠近检查床")
        self.assertEqual(cmd.command_type, CommandType.FOLLOW_PATIENT)


# ═══════════════════════════════════════════════════════════
#  5. 扩展配置验证
# ═══════════════════════════════════════════════════════════
class TestExtendedConfig(unittest.TestCase):

    def test_all_zmq_ports_unique(self):
        """所有ZMQ端口不冲突 (含新增端口)"""
        cfg = DEFAULT_CONFIG.zmq
        ports = [
            cfg.probe_cmd_port, cfg.force_pub_port,
            cfg.us_image_pub_port, cfg.camera_pub_port,
            cfg.state_pub_port, cfg.chassis_cmd_port,
            cfg.voice_cmd_port, cfg.web_port,
        ]
        self.assertEqual(len(ports), len(set(ports)), "存在端口冲突!")

    def test_patient_follow_config(self):
        """跟随配置合理性"""
        cfg = DEFAULT_CONFIG.patient_follow
        self.assertGreater(cfg.max_follow_speed, 0)
        self.assertGreater(cfg.max_tracking_age, 0)
        self.assertGreater(cfg.kp_linear, 0)
        self.assertGreater(cfg.kp_angular, 0)

    def test_voice_config(self):
        """语音配置合理性"""
        cfg = DEFAULT_CONFIG.voice
        self.assertIn(cfg.asr_language, ["zh", "en"])
        self.assertGreater(cfg.command_timeout, 0)
        self.assertTrue(len(cfg.wake_word) > 0)

    def test_chassis_config_complete(self):
        """底盘配置完整性"""
        cfg = DEFAULT_CONFIG.chassis
        self.assertEqual(len(cfg.servo_ids), 4)
        self.assertEqual(len(cfg.servo_directions), 4)
        for d in cfg.servo_directions:
            self.assertIn(d, [1, -1])


# ═══════════════════════════════════════════════════════════
#  6. PicoClaw 技能集成测试
# ═══════════════════════════════════════════════════════════
class TestPicoClawSkills(unittest.TestCase):

    def test_skill_scripts_importable(self):
        """PicoClaw技能脚本可导入"""
        skill_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "skills", "cardiac-echo-robot", "scripts"
        )
        sys.path.insert(0, skill_path)
        try:
            import robot_config
            self.assertEqual(robot_config.CHASSIS_CMD_PORT, 5563)
            self.assertEqual(robot_config.PROBE_CMD_PORT, 5556)
            self.assertEqual(robot_config.US_IMAGE_PORT, 5560)
        finally:
            sys.path.pop(0)

    def test_scan_sequence_defined(self):
        """扫查工作流切面序列已定义"""
        skill_path = os.path.join(
            os.path.dirname(os.path.dirname(__file__)),
            "skills", "cardiac-echo-robot", "scripts"
        )
        sys.path.insert(0, skill_path)
        try:
            from scan_workflow import STANDARD_SEQUENCE
            self.assertEqual(len(STANDARD_SEQUENCE), 6)
            views = [s["view"] for s in STANDARD_SEQUENCE]
            self.assertIn("PLAX", views)
            self.assertIn("A4C", views)
            self.assertIn("SUBCOSTAL", views)
        finally:
            sys.path.pop(0)


if __name__ == "__main__":
    print("=" * 60)
    print("  心脏超声检查机器人 - 扩展模块测试")
    print("=" * 60)
    unittest.main(verbosity=2)
