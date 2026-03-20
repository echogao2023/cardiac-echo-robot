"""
心脏超声标准切面定义
依据《中国成人超声心动图检查操作指南》
"""
from dataclasses import dataclass, field
from typing import List, Dict, Optional, Tuple
import numpy as np


@dataclass
class AnatomicalLandmark:
    """解剖标志点"""
    name: str
    name_cn: str
    required: bool = True    # 是否为该切面必须可见结构
    description: str = ""


@dataclass
class ProbePosition:
    """探头在体表的定位参数"""
    # 体表参考位置
    anatomical_region: str       # 解剖区域
    rib_space: Optional[str]     # 肋间隙 (如 "3-4", "4-5")
    reference_line: str          # 参考线 (如 "锁骨中线")

    # 探头方向标记指向
    marker_direction: str        # 探头标记点指向 (如 "右肩")
    marker_clock: str            # 时钟位置 (如 "2点钟方向")

    # 患者体位
    patient_position: str        # 患者体位


@dataclass
class ProbeAdjustment:
    """探头微调参数 (机器人运动学目标)"""
    # 相对于初始接触点的偏移量 (mm)
    slide_x: float = 0.0        # 左右滑动
    slide_y: float = 0.0        # 上下滑动

    # 探头姿态角 (度)
    tilt_angle: float = 0.0     # 倾斜角 (俯仰)
    rotation_angle: float = 0.0 # 轴向旋转角
    rock_angle: float = 0.0     # 摇摆角 (偏航)

    # 接触力 (N)
    target_force: float = 8.0


@dataclass
class CardiacView:
    """心脏超声标准切面完整定义"""
    view_type: str
    name_cn: str
    name_en: str
    abbreviation: str

    # 探头定位
    probe_position: ProbePosition

    # 初始调整参数 (标准位置)
    initial_adjustment: ProbeAdjustment

    # 期望可见的解剖结构
    expected_landmarks: List[AnatomicalLandmark] = field(default_factory=list)

    # 质量验证标准
    validation_criteria: List[str] = field(default_factory=list)

    # 从前一个切面过渡的运动策略
    transition_from: Dict[str, str] = field(default_factory=dict)

    # 扫查技巧说明
    technique_notes: List[str] = field(default_factory=list)


# ═══════════════════════════════════════════════════════════
#  标准切面定义
# ═══════════════════════════════════════════════════════════

PLAX_VIEW = CardiacView(
    view_type="PLAX",
    name_cn="胸骨旁长轴切面",
    name_en="Parasternal Long Axis",
    abbreviation="PLAX",

    probe_position=ProbePosition(
        anatomical_region="左胸骨旁",
        rib_space="3-4",
        reference_line="锁骨中线",
        marker_direction="右肩方向",
        marker_clock="10点钟方向",
        patient_position="左侧卧位",
    ),

    initial_adjustment=ProbeAdjustment(
        slide_x=0.0,
        slide_y=0.0,
        tilt_angle=0.0,
        rotation_angle=0.0,      # 基准切面 0°
        rock_angle=0.0,
        target_force=8.0,
    ),

    expected_landmarks=[
        AnatomicalLandmark("RV_wall", "右室前壁", True, "最浅层结构"),
        AnatomicalLandmark("RV_cavity", "右室腔", True),
        AnatomicalLandmark("IVS", "室间隔", True, "前壁"),
        AnatomicalLandmark("LV_cavity", "左室腔", True, "长轴方向"),
        AnatomicalLandmark("LV_posterior_wall", "左室后壁", True),
        AnatomicalLandmark("MV", "二尖瓣", True, "前后叶"),
        AnatomicalLandmark("AV", "主动脉瓣", True, "瓣环及瓣叶"),
        AnatomicalLandmark("Ao_root", "主动脉根部", True),
        AnatomicalLandmark("LA", "左心房", True, "长轴方向"),
        AnatomicalLandmark("Desc_Ao", "降主动脉", False, "短轴,远场"),
    ],

    validation_criteria=[
        "二尖瓣位于图像中心",
        "室间隔前缘与升主动脉前缘在同一水平线",
        "左室前后壁舒张/收缩期平行运动",
        "无乳头肌重叠影像",
        "右室流出道可见",
    ],

    transition_from={},  # 作为首个切面无需过渡

    technique_notes=[
        "这是最重要的起始参考切面",
        "探头标记点指向右肩方向",
        "调整探头角度使二尖瓣位于画面中央",
        "记录舒张末期和收缩中期图像",
    ],
)


PSAX_VIEW = CardiacView(
    view_type="PSAX",
    name_cn="胸骨旁短轴切面",
    name_en="Parasternal Short Axis",
    abbreviation="PSAX",

    probe_position=ProbePosition(
        anatomical_region="左胸骨旁",
        rib_space="3-4",
        reference_line="锁骨中线",
        marker_direction="左肩方向",
        marker_clock="2点钟方向",
        patient_position="左侧卧位",
    ),

    initial_adjustment=ProbeAdjustment(
        slide_x=0.0,
        slide_y=0.0,
        tilt_angle=0.0,
        rotation_angle=90.0,     # 从PLAX顺时针旋转90°
        rock_angle=0.0,
        target_force=8.0,
    ),

    expected_landmarks=[
        AnatomicalLandmark("RV_wall", "右室前壁", True),
        AnatomicalLandmark("RV_cavity", "右室腔", True),
        AnatomicalLandmark("IVS", "室间隔", True),
        AnatomicalLandmark("LV_short_axis", "左室短轴", True, "圆形截面"),
        AnatomicalLandmark("PM_anterolateral", "前外侧乳头肌", True, "乳头肌水平"),
        AnatomicalLandmark("PM_posteromedial", "后内侧乳头肌", True, "乳头肌水平"),
        AnatomicalLandmark("MV_short_axis", "二尖瓣短轴", False, "二尖瓣水平"),
        AnatomicalLandmark("AV_short_axis", "主动脉瓣短轴", False, "大动脉水平"),
        AnatomicalLandmark("PA_trunk", "肺动脉干", False, "长轴,向上倾斜"),
    ],

    validation_criteria=[
        "左室短轴呈圆形(非椭圆形)",
        "M型超声验证: 室间隔前缘与升主动脉前缘对齐",
        "乳头肌水平可见两组乳头肌",
        "大动脉水平: 主动脉瓣呈三叶草形",
        "记录8-12个心动周期",
    ],

    transition_from={
        "PLAX": "从PLAX位置原地顺时针旋转90°，保持接触点不变"
    },

    technique_notes=[
        "从PLAX位置顺时针旋转探头90°获得",
        "通过上下倾斜可扫查不同水平: 乳头肌→二尖瓣→主动脉瓣→肺动脉",
        "大动脉水平是评估房间隔缺损和肺动脉瓣的重要切面",
    ],
)


A4C_VIEW = CardiacView(
    view_type="A4C",
    name_cn="心尖四腔心切面",
    name_en="Apical Four Chamber",
    abbreviation="A4C",

    probe_position=ProbePosition(
        anatomical_region="心尖搏动点",
        rib_space="5-6",
        reference_line="左锁骨中线外侧",
        marker_direction="4-5点钟方向",
        marker_clock="4点钟方向",
        patient_position="左侧卧位",
    ),

    initial_adjustment=ProbeAdjustment(
        slide_x=0.0,
        slide_y=0.0,
        tilt_angle=0.0,
        rotation_angle=0.0,     # 心尖位基准 0°
        rock_angle=0.0,
        target_force=8.0,
    ),

    expected_landmarks=[
        AnatomicalLandmark("LV_apex", "左室心尖", True, "锥形,位于探头尖端"),
        AnatomicalLandmark("IVS", "室间隔", True),
        AnatomicalLandmark("LV_lateral_wall", "左室侧壁", True),
        AnatomicalLandmark("MV", "二尖瓣", True, "前后叶 A2/P2区"),
        AnatomicalLandmark("LA", "左心房", True),
        AnatomicalLandmark("RV_inflow", "右室流入道", True),
        AnatomicalLandmark("RV_medial_wall", "右室内侧壁", True),
        AnatomicalLandmark("TV", "三尖瓣", True),
        AnatomicalLandmark("RA", "右心房", True),
        AnatomicalLandmark("crux", "十字交叉", True, "关键解剖标志"),
    ],

    validation_criteria=[
        "左室心尖位于探头顶端且呈锥形",
        "十字交叉(crux cordis)清晰可见",
        "四个心腔均清晰显示",
        "二尖瓣和三尖瓣同时可见",
        "室间隔与房间隔在画面中央",
    ],

    transition_from={
        "PSAX": "探头从胸骨旁移至心尖搏动点，重新定位"
    },

    technique_notes=[
        "探头置于心尖搏动最明显处",
        "左室心尖必须位于探头顶端(锥形)",
        "十字交叉是验证正确A4C的关键标志",
        "可通过微调评估二尖瓣不同区域的瓣叶",
        "组织多普勒测量需在此切面进行",
    ],
)


A5C_VIEW = CardiacView(
    view_type="A5C",
    name_cn="心尖五腔心切面",
    name_en="Apical Five Chamber",
    abbreviation="A5C",

    probe_position=ProbePosition(
        anatomical_region="心尖搏动点",
        rib_space="5-6",
        reference_line="左锁骨中线外侧",
        marker_direction="4-5点钟方向",
        marker_clock="4点钟方向",
        patient_position="左侧卧位",
    ),

    initial_adjustment=ProbeAdjustment(
        slide_x=0.0,
        slide_y=0.0,
        tilt_angle=-15.0,        # 向前(腹侧)倾斜约15°
        rotation_angle=0.0,      # 与A4C相同旋转基准
        rock_angle=0.0,
        target_force=8.0,
    ),

    expected_landmarks=[
        AnatomicalLandmark("LV_apex", "左室心尖", True),
        AnatomicalLandmark("IVS", "室间隔", True),
        AnatomicalLandmark("MV", "二尖瓣", True),
        AnatomicalLandmark("LA", "左心房", True),
        AnatomicalLandmark("RV_inflow", "右室流入道", True),
        AnatomicalLandmark("TV", "三尖瓣", True),
        AnatomicalLandmark("RA", "右心房", True),
        AnatomicalLandmark("LVOT", "左室流出道", True, "第五腔"),
        AnatomicalLandmark("AV", "主动脉瓣", True, "长轴方向"),
        AnatomicalLandmark("Ao_root", "主动脉根部", True),
    ],

    validation_criteria=[
        "在A4C基础上额外显示LVOT和主动脉瓣",
        "主动脉瓣在左室流出道方向清晰可见",
        "LVOT呈管状结构连接左室与主动脉",
        "适合脉冲多普勒取样LVOT血流",
    ],

    transition_from={
        "A4C": "从A4C位置向前(腹侧)倾斜探头约15°"
    },

    technique_notes=[
        "从A4C向腹侧(前方)倾斜探头即可获得",
        "又称左室流出道切面",
        "脉冲多普勒取样容积置于主动脉瓣环下5-10mm处",
        "主动脉狭窄/关闭不全的重要评估切面",
    ],
)


A3C_VIEW = CardiacView(
    view_type="A3C",
    name_cn="心尖三腔心切面",
    name_en="Apical Three Chamber",
    abbreviation="A3C",

    probe_position=ProbePosition(
        anatomical_region="心尖搏动点",
        rib_space="5-6",
        reference_line="左锁骨中线外侧",
        marker_direction="3点钟方向",
        marker_clock="3点钟方向",
        patient_position="左侧卧位",
    ),

    initial_adjustment=ProbeAdjustment(
        slide_x=0.0,
        slide_y=0.0,
        tilt_angle=0.0,
        rotation_angle=60.0,     # 从A4C顺时针旋转约60°
        rock_angle=0.0,
        target_force=8.0,
    ),

    expected_landmarks=[
        AnatomicalLandmark("LV_apex", "左室心尖", True, "锥形"),
        AnatomicalLandmark("anterior_IVS", "前室间隔", True),
        AnatomicalLandmark("LV_inferior_wall", "左室下壁", True),
        AnatomicalLandmark("MV", "二尖瓣", True, "前后叶"),
        AnatomicalLandmark("LA", "左心房", True),
        AnatomicalLandmark("LVOT", "左室流出道", False),
        AnatomicalLandmark("AV", "主动脉瓣", False),
        AnatomicalLandmark("LAA", "左心耳", False),
    ],

    validation_criteria=[
        "前室间隔和下壁完整显示",
        "左室心尖锥形位于探头顶端",
        "二尖瓣前后叶清晰",
        "与A4C互补: A4C显示间隔+侧壁, A3C显示前间隔+下壁",
    ],

    transition_from={
        "A5C": "从A5C/A4C位置顺时针旋转探头约60°"
    },

    technique_notes=[
        "从A4C顺时针旋转约60°",
        "又称心尖长轴切面",
        "完整显示前室间隔和下壁(与A4C显示的间隔和侧壁互补)",
        "评估二尖瓣A2/P2区域及前后交界区",
    ],
)


SUBCOSTAL_VIEW = CardiacView(
    view_type="SUBCOSTAL",
    name_cn="剑突下切面",
    name_en="Subcostal View",
    abbreviation="SC",

    probe_position=ProbePosition(
        anatomical_region="剑突下方",
        rib_space=None,
        reference_line="前正中线",
        marker_direction="患者左侧",
        marker_clock="3点钟方向",
        patient_position="仰卧位(膝关节屈曲)",
    ),

    initial_adjustment=ProbeAdjustment(
        slide_x=0.0,
        slide_y=0.0,
        tilt_angle=30.0,         # 向头侧倾斜约30°
        rotation_angle=0.0,
        rock_angle=0.0,
        target_force=6.0,        # 剑突下力度略小
    ),

    expected_landmarks=[
        AnatomicalLandmark("liver", "肝脏", True, "声窗"),
        AnatomicalLandmark("RV", "右心室", True),
        AnatomicalLandmark("IVS", "室间隔", True),
        AnatomicalLandmark("LV", "左心室", True),
        AnatomicalLandmark("RA", "右心房", True),
        AnatomicalLandmark("LA", "左心房", True),
        AnatomicalLandmark("MV", "二尖瓣", True),
        AnatomicalLandmark("TV", "三尖瓣", True),
        AnatomicalLandmark("IAS", "房间隔", True),
        AnatomicalLandmark("IVC", "下腔静脉", False, "汇入右心房处"),
        AnatomicalLandmark("hepatic_veins", "肝静脉", False),
    ],

    validation_criteria=[
        "以肝脏为声窗四个心腔均可见",
        "房间隔几乎垂直于超声束(评估ASD最佳切面)",
        "下腔静脉与右心房汇合处可见",
        "深吸气可改善图像质量",
    ],

    transition_from={
        "A3C": "探头从心尖移至剑突下方，患者改为仰卧位"
    },

    technique_notes=[
        "患者仰卧位，膝关节屈曲以放松腹肌",
        "深吸气时肝脏下移可改善声窗",
        "是胸骨旁声窗欠佳时的替代切面",
        "评估房间隔缺损(ASD)的最佳切面",
        "可评估下腔静脉直径及塌陷率以估测右房压",
    ],
)


# ─── 切面注册表 ──────────────────────────────────────────
STANDARD_VIEWS = {
    "PLAX": PLAX_VIEW,
    "PSAX": PSAX_VIEW,
    "A4C": A4C_VIEW,
    "A5C": A5C_VIEW,
    "A3C": A3C_VIEW,
    "SUBCOSTAL": SUBCOSTAL_VIEW,
}


def get_view(view_name: str) -> CardiacView:
    """获取标准切面定义"""
    view = STANDARD_VIEWS.get(view_name.upper())
    if view is None:
        raise ValueError(f"未知切面: {view_name}, 可选: {list(STANDARD_VIEWS.keys())}")
    return view


def get_scan_sequence() -> List[CardiacView]:
    """获取标准检查顺序的切面列表"""
    sequence = ["PLAX", "PSAX", "A4C", "A5C", "A3C", "SUBCOSTAL"]
    return [STANDARD_VIEWS[name] for name in sequence]
