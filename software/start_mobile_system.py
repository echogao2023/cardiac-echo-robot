"""
心脏超声检查机器人 - 完整移动系统启动器
启动所有服务: 底盘 + 相机 + 探头 + 超声图像 + Web控制端
"""
import sys
import os
import time
import socket
import logging
import subprocess
from typing import List

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("MobileSystemLauncher")


def check_port(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def start_service(module: str, args: List[str] = None) -> subprocess.Popen:
    cmd = [sys.executable, "-m", module]
    if args:
        cmd.extend(args)
    logger.info(f"启动: {' '.join(cmd)}")
    return subprocess.Popen(
        cmd,
        cwd=os.path.join(os.path.dirname(__file__), "src"),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )


def main():
    print("=" * 65)
    print("  心脏超声检查机器人 - 完整移动系统")
    print("  Cardiac Echo Robot - Full Mobile System")
    print("  基于 HomeBot + PicoClaw 架构")
    print("=" * 65)

    ports = {
        "探头服务":     5556,
        "力传感器":     5557,
        "超声图像流":   5560,
        "外部相机流":   5561,
        "系统状态":     5562,
        "底盘服务":     5563,
        "语音通道":     5564,
        "Web控制端":    5000,
    }

    for name, port in ports.items():
        status = "可用" if check_port(port) else "已占用!"
        logger.info(f"  端口 {port} ({name}): {status}")

    processes: List[subprocess.Popen] = []

    try:
        # 1. 底盘服务
        logger.info("--- [1/5] 启动底盘服务 ---")
        p1 = start_service("services.chassis_service.chassis_service")
        processes.append(p1)
        time.sleep(0.5)

        # 2. 探头定位服务
        logger.info("--- [2/5] 启动探头定位服务 ---")
        p2 = start_service("services.probe_service.probe_service")
        processes.append(p2)
        time.sleep(0.5)

        # 3. 超声图像服务
        logger.info("--- [3/5] 启动超声图像服务 ---")
        p3 = start_service("services.vision_service.vision_service")
        processes.append(p3)
        time.sleep(0.5)

        # 4. 外部相机服务
        logger.info("--- [4/5] 启动外部相机服务 ---")
        p4 = start_service("services.camera_service.camera_service")
        processes.append(p4)
        time.sleep(0.5)

        # 5. Web控制端
        logger.info("--- [5/5] 启动Web控制端 ---")
        p5 = start_service("applications.web_control.app")
        processes.append(p5)
        time.sleep(0.5)

        print("\n" + "=" * 65)
        print("  所有服务已启动!")
        print()
        print("  服务端口:")
        for name, port in ports.items():
            print(f"    {name:12s} → tcp://0.0.0.0:{port}")
        print()
        print("  PicoClaw 技能安装:")
        print("    install_skill url=\".../skills/cardiac-echo-robot\"")
        print()
        print("  可用应用:")
        print("    python start_auto_scan.py --patient-id P001")
        print("    python -m applications.patient_follow.patient_follow")
        print("    python -m applications.voice_control.voice_control")
        print("=" * 65)
        print("\n按 Ctrl+C 停止所有服务\n")

        while True:
            for p in processes:
                if p.poll() is not None:
                    logger.warning(f"子进程退出: PID={p.pid}, code={p.returncode}")
            time.sleep(1)

    except KeyboardInterrupt:
        logger.info("正在停止所有服务...")
    finally:
        for p in processes:
            p.terminate()
        for p in processes:
            p.wait(timeout=5)
        logger.info("所有服务已停止")


if __name__ == "__main__":
    main()
