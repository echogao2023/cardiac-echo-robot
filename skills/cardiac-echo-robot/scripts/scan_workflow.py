"""
PicoClaw 技能: 完整扫查工作流
通过自然语言触发完整心脏超声检查流程
"""
import sys
import time
import json

try:
    from robot_config import ROBOT_IP
    from chassis_control import EchoRobotChassis
    from probe_control import EchoRobotProbe
    from ultrasound_capture import UltrasoundCapture
except ImportError:
    ROBOT_IP = "192.168.1.100"


# ─── 标准切面检查顺序 ────────────────────────────────────
STANDARD_SEQUENCE = [
    {"view": "PLAX", "name": "胸骨旁长轴", "description": "参考基准切面"},
    {"view": "PSAX", "name": "胸骨旁短轴", "description": "从PLAX旋转90°"},
    {"view": "A4C",  "name": "心尖四腔心", "description": "心尖搏动点"},
    {"view": "A5C",  "name": "心尖五腔心", "description": "从A4C前倾15°"},
    {"view": "A3C",  "name": "心尖三腔心", "description": "从A4C旋转60°"},
    {"view": "SUBCOSTAL", "name": "剑突下",  "description": "仰卧位剑突下方"},
]


def run_full_scan(patient_id: str = "default"):
    """
    执行完整心脏超声扫查
    可在PicoClaw中通过自然语言触发:
      "对患者001执行完整心超检查"
    """
    print(f"=== 心脏超声自动扫查 ===")
    print(f"患者ID: {patient_id}")
    print(f"切面数: {len(STANDARD_SEQUENCE)}")
    print()

    probe = EchoRobotProbe()
    capture = UltrasoundCapture()
    results = []

    try:
        # 1. 探头回原位
        print("[1/7] 探头回原位...")
        probe.home()
        time.sleep(2)

        # 2. 依次获取各切面
        for i, view_info in enumerate(STANDARD_SEQUENCE, 1):
            view = view_info["view"]
            name = view_info["name"]
            desc = view_info["description"]

            print(f"\n[{i+1}/7] 获取 {name} ({view}) - {desc}")

            # 移动探头到位
            resp = probe.move_to_view(view)
            print(f"  探头定位: {resp.get('status', 'unknown')}")
            time.sleep(2)

            # 开启力控
            probe.enable_force_control(True)
            time.sleep(1)

            # 捕获图像
            path = capture.save_latest_frame(prefix=f"{patient_id}_{view}")
            if path:
                print(f"  图像已保存: {path}")
                results.append({"view": view, "name": name, "image": path, "success": True})
            else:
                print(f"  图像捕获失败!")
                results.append({"view": view, "name": name, "image": "", "success": False})

            probe.enable_force_control(False)
            time.sleep(1)

        # 3. 完成
        probe.home()
        print("\n=== 扫查完成 ===")
        success = sum(1 for r in results if r["success"])
        print(f"成功: {success}/{len(results)}")
        for r in results:
            status = "✓" if r["success"] else "✗"
            print(f"  {status} {r['name']} ({r['view']})")

        return results

    finally:
        probe.close()
        capture.close()


def scan_single_view(view_name: str):
    """
    扫描单个切面
    PicoClaw指令: "扫描胸骨旁长轴" / "获取A4C切面"
    """
    probe = EchoRobotProbe()
    capture = UltrasoundCapture()

    try:
        probe.move_to_view(view_name)
        time.sleep(2)
        probe.enable_force_control(True)
        time.sleep(1)
        path = capture.save_latest_frame(prefix=f"single_{view_name}")
        probe.enable_force_control(False)

        if path:
            print(f"{view_name} 切面图像已保存: {path}")
            return path
        else:
            print(f"{view_name} 切面获取失败")
            return ""
    finally:
        probe.close()
        capture.close()


if __name__ == "__main__":
    if len(sys.argv) > 1:
        if sys.argv[1] == "full":
            pid = sys.argv[2] if len(sys.argv) > 2 else "test"
            run_full_scan(pid)
        elif sys.argv[1] == "view":
            view = sys.argv[2] if len(sys.argv) > 2 else "PLAX"
            scan_single_view(view)
    else:
        run_full_scan()
