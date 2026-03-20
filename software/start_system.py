"""
心脏超声检查机器人 - 系统启动器
(移植自HomeBot start_system.py)
"""
import sys
import os
import time
import signal
import logging
import subprocess
import socket
from typing import List, Optional

# 添加src到路径
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)
logger = logging.getLogger("SystemLauncher")


def check_port(port: int) -> bool:
    """检查端口是否可用"""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


def start_service(module: str, args: List[str] = None) -> subprocess.Popen:
    """启动服务子进程"""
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
    print("=" * 60)
    print("  心脏超声检查机器人 - 系统启动器")
    print("  Cardiac Echo Robot System Launcher")
    print("  基于 HomeBot 架构移植")
    print("=" * 60)

    # 检查端口
    ports = {
        "探头服务": 5556,
        "力传感器": 5557,
        "超声图像流": 5560,
        "系统状态": 5562,
        "Web控制端": 5000,
    }

    for name, port in ports.items():
        if not check_port(port):
            logger.warning(f"端口 {port} ({name}) 已被占用!")

    processes: List[subprocess.Popen] = []

    try:
        # 1. 启动探头定位服务
        logger.info("--- 启动探头定位服务 ---")
        p1 = start_service("services.probe_service.probe_service")
        processes.append(p1)
        time.sleep(1)

        # 2. 启动超声图像服务
        logger.info("--- 启动超声图像服务 ---")
        p2 = start_service("services.vision_service.vision_service")
        processes.append(p2)
        time.sleep(1)

        # 3. 启动Web控制端
        logger.info("--- 启动Web控制端 ---")
        p3 = start_service("applications.web_control.app")
        processes.append(p3)
        time.sleep(1)

        print("\n" + "=" * 60)
        print("  所有服务已启动!")
        print(f"  Web控制端: http://0.0.0.0:5000")
        print(f"  探头服务:  tcp://127.0.0.1:5556")
        print(f"  超声图像:  tcp://127.0.0.1:5560")
        print("=" * 60)
        print("\n按 Ctrl+C 停止所有服务\n")

        # 等待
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
