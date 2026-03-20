# 心脏超声检查机器人 - PicoClaw 技能

> 通过 PicoClaw (小龙虾) AI 助手用自然语言控制心超机器人

## 技能列表

| 技能 | 功能 |
|------|------|
| **chassis_control** | 四轮底盘移动控制 (前进/后退/旋转/横移) |
| **probe_control** | 超声探头机械臂控制 (定位/微调/力控) |
| **ultrasound_capture** | 超声图像实时捕获与保存 |
| **scan_workflow** | 完整心脏超声扫查工作流 |

## 安装

```bash
# 方式一: 通过 GitHub 链接安装
install_skill url="https://github.com/<repo>/skills/cardiac-echo-robot"

# 方式二: 本地安装
cp -r skills/cardiac-echo-robot ~/.picoclaw/skills/
```

## 配置

修改 `scripts/robot_config.py` 中的IP地址:
```python
ROBOT_IP = "192.168.1.100"  # 改为你的机器人IP
```

## 自然语言指令示例

### 底盘控制
```
"前进20厘米"
"右转90度"
"机器人过来" / "靠近检查床"
"停车"
```

### 超声操作
```
"开始全面心超检查"
"扫描胸骨旁长轴切面"
"获取A4C切面"
"探头回位"
"保存当前图像"
```

### 复合操作
```
"对患者001执行完整心脏超声检查"
"移动到患者旁边然后开始扫查"
```

## 通信端口

| 服务 | 端口 | 协议 |
|------|------|------|
| 探头控制 | 5556 | ZMQ REQ/REP |
| 力传感器 | 5557 | ZMQ PUB/SUB |
| 超声图像 | 5560 | ZMQ PUB/SUB |
| 外部相机 | 5561 | ZMQ PUB/SUB |
| 系统状态 | 5562 | ZMQ PUB/SUB |
| 底盘控制 | 5563 | ZMQ REQ/REP |
