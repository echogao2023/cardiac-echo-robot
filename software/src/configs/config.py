"""
心脏超声检查机器人 - 全局配置
基于中国成人超声心动图检查操作指南
移植自 choco-robot/HomeBot 架构
"""
from dataclasses import dataclass, field
from typing import List, Tuple
from enum import Enum


class ViewType(Enum):
    """标准超声心动图切面类型"""
    PLAX = "parasternal_long_axis"       # 胸骨旁长轴切面
    PSAX = "parasternal_short_axis"      # 胸骨旁短轴切面
    A4C = "apical_four_chamber"          # 心尖四腔心切面
    A5C = "apical_five_chamber"          # 心尖五腔心切面
    A3C = "apical_three_chamber"         # 心尖三腔心切面
    SUBCOSTAL = "subcostal"              # 剑突下切面


class ScanState(Enum):
    """扫查状态机"""
    IDLE = "idle"
    POSITIONING = "positioning"          # 探头定位中
    SCANNING = "scanning"                # 图像采集中
    OPTIMIZING = "optimizing"            # 图像质量优化中
    COMPLETED = "completed"              # 切面获取完成
    ERROR = "error"                      # 异常状态
    EMERGENCY_STOP = "emergency_stop"    # 紧急停止


class ProbeMotion(Enum):
    """探头运动类型 (超声手法)"""
    SLIDING = "sliding"       # 滑动 - 沿体表平移
    TILTING = "tilting"       # 倾斜 - 改变入射角
    ROTATING = "rotating"     # 旋转 - 绕探头轴旋转
    ROCKING = "rocking"       # 摇摆 - 扇形摆动
    PRESSURE = "pressure"     # 加压/减压 - 调节接触力


# ─── ZeroMQ 通信端口 ────────────────────────────────────────
@dataclass
class ZMQConfig:
    """ZeroMQ 通信总线配置 (沿用HomeBot架构)"""
    probe_cmd_port: int = 5556       # 探头运动指令 (REQ/REP)
    force_pub_port: int = 5557       # 力传感器数据发布 (PUB/SUB)
    us_image_pub_port: int = 5560    # 超声图像流发布 (PUB/SUB)
    camera_pub_port: int = 5561      # 外部相机流 (PUB/SUB)
    state_pub_port: int = 5562       # 系统状态广播 (PUB/SUB)
    chassis_cmd_port: int = 5563     # 底盘运动指令 (REQ/REP)
    voice_cmd_port: int = 5564      # 语音指令通道 (PUB/SUB)
    web_port: int = 5000             # Web控制端 Flask
    host: str = "0.0.0.0"


# ─── 四轮底盘配置 (移植自HomeBot chassis) ─────────────────
@dataclass
class ChassisConfig:
    """四轮全向移动底盘配置"""
    serial_port: str = "/dev/ttyUSB2"
    baudrate: int = 1000000

    # 底盘几何 (麦克纳姆轮四轮)
    wheel_radius: float = 0.076      # 轮子半径 (m)
    chassis_length: float = 0.40     # 前后轴距 (m)
    chassis_width: float = 0.35      # 左右轮距 (m)

    # 速度限制
    max_linear_speed: float = 0.5    # m/s
    max_angular_speed: float = 1.0   # rad/s

    # 舵机ID映射 [左前, 右前, 左后, 右后]
    servo_ids: List[int] = field(default_factory=lambda: [1, 2, 3, 4])
    # 方向修正 (1或-1)
    servo_directions: List[int] = field(default_factory=lambda: [1, -1, 1, -1])


# ─── USB 外部相机配置 ─────────────────────────────────────
@dataclass
class CameraConfig:
    """USB摄像头配置 (用于视觉跟随和环境感知)"""
    device_id: int = 1               # 摄像头设备ID (/dev/video1)
    width: int = 1280
    height: int = 720
    fps: int = 30


# ─── 患者跟随配置 (视觉伺服) ──────────────────────────────
@dataclass
class PatientFollowConfig:
    """视觉跟随配置 (移植自HomeBot human_follow)"""
    # 检测模型
    model_path: str = "models/yolo26n.pt"
    detection_class: str = "bed"      # 检测目标: 检查床/患者

    # 跟随PID
    kp_linear: float = 0.8           # 线速度P系数
    kp_angular: float = 1.5          # 角速度P系数
    target_distance: float = 0.6     # 目标距离 (m, 到检查床)

    # 安全参数
    max_follow_speed: float = 0.3    # m/s
    max_follow_angular: float = 0.5  # rad/s
    dead_zone_px: int = 50           # 像素死区 (水平)
    area_dead_zone: float = 0.10     # 面积死区 (10%)

    # 跟踪参数
    max_tracking_age: int = 60       # 最大丢失帧数 (~2s@30fps)
    search_angular_speed: float = 0.3  # 搜索旋转速度


# ─── 语音控制配置 ─────────────────────────────────────────
@dataclass
class VoiceConfig:
    """语音控制与PicoClaw集成配置"""
    # ASR (自动语音识别)
    asr_model: str = "paraformer"     # FunASR / Whisper
    asr_language: str = "zh"

    # TTS (文本转语音)
    tts_enabled: bool = True
    tts_model: str = "edge_tts"

    # PicoClaw 连接
    picoclaw_host: str = "127.0.0.1"
    picoclaw_port: int = 18789

    # 唤醒词
    wake_word: str = "超声助手"
    wake_word_enabled: bool = True

    # 指令映射模式
    command_timeout: float = 10.0     # 语音指令超时


# ─── 探头臂 (6-DOF) 配置 ───────────────────────────────────
@dataclass
class ProbeArmConfig:
    """6自由度探头机械臂配置"""
    serial_port: str = "/dev/ttyUSB0"
    baudrate: int = 1000000

    # 关节限位 (角度, 度)
    joint_limits: List[Tuple[float, float]] = field(default_factory=lambda: [
        (-180, 180),   # J1: 基座旋转
        (-90, 90),     # J2: 肩关节
        (-120, 120),   # J3: 肘关节
        (-180, 180),   # J4: 腕旋转
        (-90, 90),     # J5: 腕俯仰
        (-180, 180),   # J6: 末端旋转 (探头轴向)
    ])

    # 运动学参数 (DH参数, 单位mm)
    dh_a: List[float] = field(default_factory=lambda: [0, 250, 250, 0, 0, 0])
    dh_d: List[float] = field(default_factory=lambda: [150, 0, 0, 0, 0, 50])
    dh_alpha: List[float] = field(default_factory=lambda: [90, 0, 0, 90, -90, 0])

    # 速度限制
    max_joint_speed: float = 30.0        # 度/秒 (安全限速)
    max_cartesian_speed: float = 20.0    # mm/秒
    max_angular_speed: float = 10.0      # 度/秒 (末端姿态)


# ─── 力传感器配置 ──────────────────────────────────────────
@dataclass
class ForceSensorConfig:
    """探头末端力/力矩传感器配置"""
    serial_port: str = "/dev/ttyUSB1"
    baudrate: int = 115200
    sample_rate: int = 100  # Hz

    # 安全力阈值 (N)
    max_contact_force: float = 15.0      # 最大接触力
    min_contact_force: float = 2.0       # 最小接触力 (确保耦合)
    target_contact_force: float = 8.0    # 目标接触力
    force_tolerance: float = 2.0         # 力控容差

    # 力控PID参数
    kp_force: float = 0.5
    ki_force: float = 0.05
    kd_force: float = 0.1


# ─── 超声设备配置 ──────────────────────────────────────────
@dataclass
class UltrasoundConfig:
    """超声探头与采集设备配置"""
    probe_type: str = "phased_array"     # 相控阵探头 (心脏超声标准)
    frequency_mhz: float = 3.5           # 中心频率 (成人心脏: 2-4MHz)
    depth_cm: float = 16.0               # 扫查深度
    frame_rate: int = 30                  # 帧率
    image_width: int = 800
    image_height: int = 600

    # 图像采集接口
    capture_device: str = "/dev/video0"  # USB采集卡
    capture_fps: int = 30


# ─── 图像质量评估配置 ─────────────────────────────────────
@dataclass
class QualityConfig:
    """超声图像质量评估配置"""
    model_path: str = "models/echo_quality_net.onnx"
    quality_threshold: float = 0.75      # 最低可接受质量分
    optimization_timeout: float = 30.0   # 优化超时 (秒)
    max_optimization_steps: int = 50     # 最大优化步数

    # 结构检测阈值
    structure_confidence: float = 0.6    # 解剖结构检测置信度
    landmark_min_count: int = 3          # 最少可见解剖标志数


# ─── 自动扫查工作流配置 ───────────────────────────────────
@dataclass
class AutoScanConfig:
    """自动扫查流程配置"""
    # 标准检查顺序 (依据中国成人超声心动图操作指南)
    scan_sequence: List[str] = field(default_factory=lambda: [
        "PLAX",         # 1. 胸骨旁长轴 (参考基准切面)
        "PSAX",         # 2. 胸骨旁短轴
        "A4C",          # 3. 心尖四腔心
        "A5C",          # 4. 心尖五腔心
        "A3C",          # 5. 心尖三腔心
        "SUBCOSTAL",    # 6. 剑突下切面
    ])

    # 每个切面最大尝试次数
    max_attempts_per_view: int = 3
    # 切面间过渡等待时间
    transition_delay: float = 2.0  # 秒
    # 是否自动保存DICOM
    auto_save_dicom: bool = True
    save_directory: str = "data/scans"


# ─── 患者安全配置 ─────────────────────────────────────────
@dataclass
class SafetyConfig:
    """患者安全参数"""
    # 紧急停止触发条件
    emergency_force_threshold: float = 20.0   # N
    emergency_torque_threshold: float = 5.0   # Nm
    watchdog_timeout: float = 0.5             # 通信看门狗超时

    # 运动包络限制 (防止超出人体表面范围)
    workspace_x_range: Tuple[float, float] = (-200, 200)   # mm
    workspace_y_range: Tuple[float, float] = (-200, 200)   # mm
    workspace_z_range: Tuple[float, float] = (-50, 100)    # mm (Z轴为垂直体表)

    # 速度监控
    max_approach_speed: float = 5.0   # mm/s (接近人体时)
    max_contact_speed: float = 10.0   # mm/s (接触状态下)


# ─── 主配置聚合 ──────────────────────────────────────────
@dataclass
class RobotConfig:
    """机器人系统总配置"""
    zmq: ZMQConfig = field(default_factory=ZMQConfig)
    probe_arm: ProbeArmConfig = field(default_factory=ProbeArmConfig)
    force_sensor: ForceSensorConfig = field(default_factory=ForceSensorConfig)
    ultrasound: UltrasoundConfig = field(default_factory=UltrasoundConfig)
    quality: QualityConfig = field(default_factory=QualityConfig)
    auto_scan: AutoScanConfig = field(default_factory=AutoScanConfig)
    safety: SafetyConfig = field(default_factory=SafetyConfig)
    chassis: ChassisConfig = field(default_factory=ChassisConfig)
    camera: CameraConfig = field(default_factory=CameraConfig)
    patient_follow: PatientFollowConfig = field(default_factory=PatientFollowConfig)
    voice: VoiceConfig = field(default_factory=VoiceConfig)


# 全局默认配置实例
DEFAULT_CONFIG = RobotConfig()
