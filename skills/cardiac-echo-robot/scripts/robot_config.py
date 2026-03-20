"""
心超机器人连接配置
使用前修改为你的机器人实际IP
"""
ROBOT_IP = "192.168.1.100"

# ZeroMQ 端口 (与 configs/config.py 对应)
PROBE_CMD_PORT = 5556       # 探头运动指令
FORCE_PUB_PORT = 5557       # 力传感器数据
US_IMAGE_PORT = 5560        # 超声图像流
CAMERA_PORT = 5561          # 外部相机流
STATE_PORT = 5562           # 系统状态
CHASSIS_CMD_PORT = 5563     # 底盘运动指令

# 超时设置
COMMAND_TIMEOUT = 5000      # ms
CAPTURE_TIMEOUT = 10.0      # s
OUTPUT_DIR = "."
