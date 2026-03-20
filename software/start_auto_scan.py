"""
自动扫查启动脚本
"""
import sys
import os
import argparse
import logging

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))

from applications.auto_scan.auto_scan import AutoScanWorkflow
from configs.config import DEFAULT_CONFIG

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s: %(message)s",
)


def main():
    parser = argparse.ArgumentParser(description="心脏超声自动扫查")
    parser.add_argument("--patient-id", required=True, help="患者ID")
    parser.add_argument("--views", nargs="+", default=None,
                        help="指定切面 (默认全部): PLAX PSAX A4C A5C A3C SUBCOSTAL")
    args = parser.parse_args()

    workflow = AutoScanWorkflow(DEFAULT_CONFIG)

    if not workflow.initialize():
        print("初始化失败!")
        sys.exit(1)

    # 患者标定 (实际使用时需通过视觉或手动输入)
    print("请进行患者体表标定...")
    print("(当前使用默认标定值, 实际需通过外部相机或手动示教)")
    landmarks = {
        "sternal_notch": (0, 0, 200),
        "xiphoid": (0, 0, 50),
        "apex_beat": (-80, 0, 30),
    }

    if not workflow.calibrate_patient(landmarks):
        print("标定失败!")
        sys.exit(1)

    if args.views:
        # 自定义切面
        config = DEFAULT_CONFIG
        config.auto_scan.scan_sequence = args.views

    try:
        report = workflow.run_full_scan(args.patient_id)
        print("\n" + report.summary())
    except KeyboardInterrupt:
        workflow.emergency_stop()
    finally:
        workflow.shutdown()


if __name__ == "__main__":
    main()
