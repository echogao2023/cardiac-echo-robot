# 心脏超声检查机器人 / Cardiac Echo Robot

[![License](https://img.shields.io/badge/License-Apache%202.0-blue.svg)](LICENSE)
[![Stars](https://img.shields.io/github/stars/echogao2023/cardiac-echo-robot.svg)](https://github.com/echogao2023/cardiac-echo-robot/stargazers)
[![Issues](https://img.shields.io/github/issues/echogao2023/cardiac-echo-robot.svg)](https://github.com/echogao2023/cardiac-echo-robot/issues)

## 项目简介 / Project Description

**心脏超声检查机器人**是一款基于 AI 的移动式心脏超声检查机器人系统，集成了语音控制、视觉患者跟随和自动化扫查功能，可自动完成 6 个标准超声心动图切面的采集。

**Cardiac Echo Robot** is an AI-powered mobile cardiac ultrasound examination robot with voice control, visual patient following, and automated scanning of 6 standard echocardiographic views.

---

## 系统架构 / System Architecture

```
┌─────────────────────────────────────────────────────────┐
│                    应用层 (Applications)                  │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────────┐ │
│  │ 自动扫查  │ │ 语音控制  │ │ 视觉跟随  │ │  Web控制台  │ │
│  │ AutoScan │ │  Voice   │ │  Follow  │ │  WebCtrl   │ │
│  └────┬─────┘ └────┬─────┘ └────┬─────┘ └─────┬──────┘ │
├───────┴────────────┴────────────┴──────────────┴────────┤
│                    服务层 (Services)                      │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────────┐ │
│  │ 探头服务  │ │ 底盘服务  │ │ 视觉服务  │ │  相机服务   │ │
│  │  Probe   │ │ Chassis  │ │  Vision  │ │   Camera   │ │
│  └────┬─────┘ └────┬─────┘ └────┬─────┘ └─────┬──────┘ │
├───────┴────────────┴────────────┴──────────────┴────────┤
│               ZeroMQ 通信总线 (ZMQ Bus)                   │
├─────────────────────────────────────────────────────────┤
│                   硬件抽象层 (HAL)                        │
│  ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌────────────┐ │
│  │ 探头臂   │ │ 力传感器  │ │ 底盘驱动  │ │  超声采集   │ │
│  │ ProbeArm │ │  Force   │ │ Chassis  │ │ Ultrasound │ │
│  └──────────┘ └──────────┘ └──────────┘ └────────────┘ │
└─────────────────────────────────────────────────────────┘
```

---

## 功能特性 / Features

- **6 个标准超声心动图切面** - 胸骨旁长轴(PLAX)、胸骨旁短轴(PSAX)、心尖四腔心(A4C)、心尖五腔心(A5C)、心尖三腔心(A3C)、剑突下切面(Subcostal)
- **力控探头** - 6-DOF 机械臂搭配力/力矩传感器，实时力控反馈，确保安全接触压力
- **全向移动底盘** - 麦克纳姆轮四轮全向移动底盘，灵活定位
- **语音控制** - 中文 ASR（FunASR/Paraformer）+ TTS（Edge TTS），唤醒词"超声助手"
- **视觉跟随** - 基于 YOLO 的患者/检查床视觉跟随与自主导航
- **Web 控制台** - Flask 实时 Web 界面，状态监控与远程操作
- **PicoClaw AI 集成** - 通过小龙虾 AI 助手自然语言操控全部功能
- **自动化扫查流程** - 按照中国成人超声心动图检查操作指南自动完成标准检查

---

## 快速开始 / Quick Start

### 环境要求

- Python >= 3.10
- ZeroMQ
- USB 连接：探头臂(`/dev/ttyUSB0`)、力传感器(`/dev/ttyUSB1`)、底盘(`/dev/ttyUSB2`)

### 安装

```bash
# 克隆仓库
git clone https://github.com/echogao2023/cardiac-echo-robot.git
cd cardiac-echo-robot

# 创建虚拟环境
python -m venv venv
source venv/bin/activate

# 安装依赖
pip install -r requirements.txt

# 或者使用 pyproject.toml
pip install -e .
```

### 启动系统

```bash
# 启动完整系统（含所有服务）
python software/start_system.py

# 仅启动自动扫查
python software/start_auto_scan.py

# 启动移动底盘系统（含视觉跟随）
python software/start_mobile_system.py
```

### PicoClaw 技能安装

```bash
# 将技能目录复制到 PicoClaw 技能目录
cp -r skills/cardiac-echo-robot ~/.picoclaw/skills/
```

---

## 项目结构 / Project Structure

```
cardiac_echo_robot/
├── software/
│   ├── start_system.py              # 系统启动入口
│   ├── start_auto_scan.py           # 自动扫查启动
│   ├── start_mobile_system.py       # 移动系统启动
│   └── src/
│       ├── hal/                     # 硬件抽象层
│       │   ├── probe_arm/           #   探头机械臂驱动
│       │   ├── force_sensor/        #   力传感器驱动
│       │   ├── chassis/             #   底盘驱动
│       │   ├── ultrasound/          #   超声设备接口
│       │   └── camera/              #   外部摄像头驱动
│       ├── services/                # 服务层
│       │   ├── probe_service/       #   探头运动控制服务
│       │   ├── chassis_service/     #   底盘运动服务
│       │   ├── vision_service/      #   视觉处理服务
│       │   └── camera_service/      #   相机采集服务
│       ├── applications/            # 应用层
│       │   ├── auto_scan/           #   自动扫查流程
│       │   ├── voice_control/       #   语音控制
│       │   ├── patient_follow/      #   患者视觉跟随
│       │   ├── quality_assess/      #   图像质量评估
│       │   └── web_control/         #   Web控制台
│       ├── views/                   # 超声切面定义
│       ├── configs/                 # 系统配置
│       └── common/                  # 公共模块 (ZMQ总线, 安全模块)
├── skills/
│   └── cardiac-echo-robot/          # PicoClaw AI 技能
│       ├── SKILL.md
│       └── scripts/
├── hardware/
│   └── structure/STL/               # 机械结构 3D 模型
├── tests/                           # 测试用例
├── docs/                            # 文档
├── pyproject.toml
├── requirements.txt
├── LICENSE
├── CONTRIBUTING.md
├── COMMUNITY.md
└── README.md
```

---

## 端口分配 / Port Assignments

| 端口 Port | 服务 Service | 协议 Protocol | 说明 Description |
|-----------|-------------|---------------|-----------------|
| 5556 | 探头控制 Probe Control | ZMQ REQ/REP | 探头运动指令 |
| 5557 | 力传感器 Force Sensor | ZMQ PUB/SUB | 力数据实时发布 |
| 5560 | 超声图像 Ultrasound Image | ZMQ PUB/SUB | 超声图像流 |
| 5561 | 外部相机 Camera | ZMQ PUB/SUB | 外部摄像头视频流 |
| 5562 | 系统状态 System State | ZMQ PUB/SUB | 系统状态广播 |
| 5563 | 底盘控制 Chassis Control | ZMQ REQ/REP | 底盘运动指令 |
| 5564 | 语音指令 Voice Command | ZMQ PUB/SUB | 语音控制通道 |
| 5000 | Web 控制台 Web Dashboard | HTTP (Flask) | Web 监控与操作 |

---

## 参与贡献 / Contributing

欢迎参与本项目！请查阅 [CONTRIBUTING.md](CONTRIBUTING.md) 了解贡献指南。

We welcome contributions! Please see [CONTRIBUTING.md](CONTRIBUTING.md) for guidelines.

加入我们的社区了解更多: [COMMUNITY.md](COMMUNITY.md)

---

## 许可证 / License

本项目基于 [Apache License 2.0](LICENSE) 开源协议发布。

This project is licensed under the [Apache License 2.0](LICENSE).

---

## 作者 / Author

**高春恒**

---

## 致谢 / Acknowledgments

- 系统架构移植自 choco-robot/HomeBot 项目
- 超声扫查流程参照《中国成人超声心动图检查操作指南》
- PicoClaw (小龙虾) AI 助手集成支持
