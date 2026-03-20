"""
语音控制模块
支持:
1. 本地 ASR (语音→文本) + 指令解析
2. PicoClaw 集成 (通过PicoClaw AI助手理解自然语言指令)
3. TTS 语音反馈
"""
import json
import time
import logging
import threading
from typing import Optional, Callable, Dict, List
from dataclasses import dataclass
from enum import Enum

from common.zmq_bus import CommandClient, MessageBus
from configs.config import RobotConfig, DEFAULT_CONFIG, VoiceConfig

logger = logging.getLogger(__name__)


# ─── 语音指令定义 ─────────────────────────────────────────
class CommandType(Enum):
    """语音指令类型"""
    # 底盘移动
    MOVE_FORWARD = "move_forward"
    MOVE_BACKWARD = "move_backward"
    TURN_LEFT = "turn_left"
    TURN_RIGHT = "turn_right"
    STOP = "stop"

    # 超声操作
    START_SCAN = "start_scan"
    SCAN_VIEW = "scan_view"        # 扫描特定切面
    PAUSE_SCAN = "pause_scan"
    SAVE_IMAGE = "save_image"

    # 探头控制
    PROBE_HOME = "probe_home"
    PROBE_ADJUST = "probe_adjust"

    # 系统
    EMERGENCY_STOP = "emergency_stop"
    STATUS = "status"
    FOLLOW_PATIENT = "follow_patient"
    STOP_FOLLOW = "stop_follow"

    # 未识别
    UNKNOWN = "unknown"


@dataclass
class VoiceCommand:
    """解析后的语音指令"""
    command_type: CommandType
    parameters: Dict = None
    raw_text: str = ""
    confidence: float = 0.0

    def __post_init__(self):
        if self.parameters is None:
            self.parameters = {}


# ─── 指令解析器 ──────────────────────────────────────────
class CommandParser:
    """中文语音指令解析器 (规则+关键词匹配)"""

    PATTERNS = {
        CommandType.MOVE_FORWARD: ["前进", "向前", "往前走"],
        CommandType.MOVE_BACKWARD: ["后退", "向后", "往后退"],
        CommandType.TURN_LEFT: ["左转", "向左转", "往左"],
        CommandType.TURN_RIGHT: ["右转", "向右转", "往右"],
        CommandType.EMERGENCY_STOP: ["紧急停止", "急停", "快停"],
        CommandType.STOP: ["停车", "停止", "刹车", "别动"],
        CommandType.START_SCAN: ["开始扫查", "开始检查", "开始超声", "全面扫查", "超声检查"],
        CommandType.SCAN_VIEW: [
            "长轴", "短轴", "四腔", "五腔", "三腔", "剑突下",
            "PLAX", "PSAX", "A4C", "A5C", "A3C",
        ],
        CommandType.PAUSE_SCAN: ["暂停扫查", "暂停检查", "先停一下"],
        CommandType.SAVE_IMAGE: ["保存图像", "截图", "保存图片", "存图"],
        CommandType.PROBE_HOME: ["探头回位", "探头归位", "复位探头"],
        CommandType.PROBE_ADJUST: ["调整探头", "微调", "优化图像"],
        CommandType.STATUS: ["状态", "报告", "怎么样了"],
        CommandType.FOLLOW_PATIENT: ["跟随患者", "过去", "靠近检查床", "移动到患者"],
        CommandType.STOP_FOLLOW: ["停止跟随", "到位了", "不用移动了"],
    }

    # 切面名称映射
    VIEW_MAP = {
        "长轴": "PLAX", "胸骨旁长轴": "PLAX", "PLAX": "PLAX",
        "短轴": "PSAX", "胸骨旁短轴": "PSAX", "PSAX": "PSAX",
        "四腔": "A4C", "四腔心": "A4C", "A4C": "A4C",
        "五腔": "A5C", "五腔心": "A5C", "A5C": "A5C",
        "三腔": "A3C", "三腔心": "A3C", "A3C": "A3C",
        "剑突下": "SUBCOSTAL", "剑突": "SUBCOSTAL",
    }

    def parse(self, text: str) -> VoiceCommand:
        """解析语音文本为指令"""
        text = text.strip()

        for cmd_type, keywords in self.PATTERNS.items():
            for kw in keywords:
                if kw in text:
                    params = self._extract_params(text, cmd_type)
                    return VoiceCommand(
                        command_type=cmd_type,
                        parameters=params,
                        raw_text=text,
                        confidence=0.9,
                    )

        return VoiceCommand(
            command_type=CommandType.UNKNOWN,
            raw_text=text,
            confidence=0.0,
        )

    def _extract_params(self, text: str, cmd_type: CommandType) -> Dict:
        params = {}

        # 提取数值
        import re
        numbers = re.findall(r'(\d+(?:\.\d+)?)', text)

        if cmd_type in (CommandType.MOVE_FORWARD, CommandType.MOVE_BACKWARD):
            if numbers:
                params["distance_cm"] = float(numbers[0])
            else:
                params["distance_cm"] = 20.0  # 默认20cm

        elif cmd_type in (CommandType.TURN_LEFT, CommandType.TURN_RIGHT):
            if numbers:
                params["degrees"] = float(numbers[0])
            else:
                params["degrees"] = 90.0

        elif cmd_type == CommandType.SCAN_VIEW:
            for view_kw, view_name in self.VIEW_MAP.items():
                if view_kw in text:
                    params["view"] = view_name
                    break

        return params


# ─── ASR 语音识别接口 ────────────────────────────────────
class ASREngine:
    """
    自动语音识别引擎
    支持后端:
    - paraformer: 阿里达摩院 FunASR (推荐中文, 离线)
    - whisper: OpenAI Whisper (多语种)
    """

    def __init__(self, model: str = "paraformer", language: str = "zh"):
        self.model = model
        self.language = language
        self._engine = None
        self._loaded = False

    def load(self) -> bool:
        logger.info(f"ASR引擎加载: {self.model}")
        try:
            if self.model == "paraformer":
                from funasr import AutoModel
                self._engine = AutoModel(
                    model="paraformer-zh",
                    vad_model="fsmn-vad",
                    punc_model="ct-punc",
                )
                self._loaded = True
                logger.info("FunASR Paraformer 已加载")
            elif self.model == "whisper":
                import whisper
                self._engine = whisper.load_model("base")
                self._loaded = True
                logger.info("Whisper base 已加载")
            else:
                logger.warning(f"未知ASR模型: {self.model}")
                return False
            return True
        except ImportError as e:
            logger.warning(f"ASR依赖未安装: {e}. 语音识别不可用.")
            logger.warning("安装: pip install funasr 或 pip install openai-whisper")
            return False
        except Exception as e:
            logger.error(f"ASR加载失败: {e}")
            return False

    def recognize(self, audio_data: bytes, sample_rate: int = 16000) -> str:
        """
        识别音频数据
        :param audio_data: PCM 16-bit 音频字节
        :param sample_rate: 采样率
        :return: 识别文本
        """
        if not self._loaded or self._engine is None:
            return ""

        try:
            import numpy as np
            # bytes → numpy int16 → float32
            audio_np = np.frombuffer(audio_data, dtype=np.int16).astype(np.float32) / 32768.0

            if self.model == "paraformer":
                result = self._engine.generate(
                    input=audio_np,
                    batch_size_s=300,
                    is_final=True,
                )
                if result and len(result) > 0:
                    text = result[0].get("text", "")
                    logger.info(f"ASR识别: {text}")
                    return text

            elif self.model == "whisper":
                # whisper 需要 float32 numpy, 16kHz
                result = self._engine.transcribe(
                    audio_np,
                    language=self.language,
                    fp16=False,
                )
                text = result.get("text", "").strip()
                logger.info(f"ASR识别: {text}")
                return text

        except Exception as e:
            logger.error(f"ASR识别错误: {e}")
        return ""

    def recognize_from_mic(self, duration: float = 5.0) -> str:
        """从麦克风录制并识别"""
        try:
            import sounddevice as sd
            logger.info(f"录音中 ({duration}s)...")
            audio = sd.rec(
                int(duration * 16000), samplerate=16000,
                channels=1, dtype='int16'
            )
            sd.wait()
            return self.recognize(audio.tobytes(), 16000)
        except ImportError:
            logger.warning("sounddevice未安装: pip install sounddevice")
            return ""
        except Exception as e:
            logger.error(f"麦克风录音失败: {e}")
            return ""


# ─── TTS 语音合成 ────────────────────────────────────────
class TTSEngine:
    """
    文字转语音反馈
    支持后端:
    - edge_tts: Microsoft Edge TTS (在线, 免费, 高质量)
    - pyttsx3: 本地离线 TTS
    """

    def __init__(self, model: str = "edge_tts"):
        self.model = model
        self._voice = "zh-CN-XiaoxiaoNeural"  # 中文女声
        self._output_dir = "/tmp/cardiac_echo_tts"
        os.makedirs(self._output_dir, exist_ok=True)

    def speak(self, text: str):
        """语音播报 (非阻塞)"""
        logger.info(f"TTS: {text}")
        thread = threading.Thread(target=self._speak_sync, args=(text,), daemon=True)
        thread.start()

    def _speak_sync(self, text: str):
        """同步语音播报"""
        try:
            if self.model == "edge_tts":
                self._speak_edge_tts(text)
            elif self.model == "pyttsx3":
                self._speak_pyttsx3(text)
            else:
                logger.warning(f"未知TTS模型: {self.model}")
        except ImportError as e:
            logger.warning(f"TTS依赖未安装: {e}")
        except Exception as e:
            logger.error(f"TTS播报失败: {e}")

    def _speak_edge_tts(self, text: str):
        """使用 edge_tts"""
        import asyncio
        import edge_tts

        output_file = os.path.join(self._output_dir, "tts_output.mp3")

        async def _generate():
            communicate = edge_tts.Communicate(text, self._voice)
            await communicate.save(output_file)

        # 运行异步任务
        loop = asyncio.new_event_loop()
        loop.run_until_complete(_generate())
        loop.close()

        # 播放 (尝试多种播放器)
        self._play_audio(output_file)

    def _speak_pyttsx3(self, text: str):
        """使用 pyttsx3 离线TTS"""
        import pyttsx3
        engine = pyttsx3.init()
        engine.setProperty('rate', 180)
        engine.setProperty('volume', 0.9)
        # 尝试设置中文语音
        for voice in engine.getProperty('voices'):
            if 'zh' in voice.id.lower() or 'chinese' in voice.name.lower():
                engine.setProperty('voice', voice.id)
                break
        engine.say(text)
        engine.runAndWait()

    @staticmethod
    def _play_audio(filepath: str):
        """播放音频文件"""
        import subprocess
        players = ['mpg123', 'ffplay -nodisp -autoexit', 'aplay', 'paplay']
        for player in players:
            try:
                cmd = player.split() + [filepath]
                subprocess.run(cmd, capture_output=True, timeout=30)
                return
            except (FileNotFoundError, subprocess.TimeoutExpired):
                continue
        logger.warning("未找到可用的音频播放器 (mpg123/ffplay/aplay)")
        #     voice = "zh-CN-XiaoxiaoNeural"
        #     communicate = edge_tts.Communicate(text, voice)
        #     asyncio.run(communicate.save("temp_tts.mp3"))
        #     os.system("mpg123 temp_tts.mp3")


# ─── PicoClaw 集成 ───────────────────────────────────────
class PicoClawBridge:
    """
    PicoClaw AI助手桥接
    当本地规则解析器无法理解指令时, 转交PicoClaw处理
    """

    def __init__(self, host: str = "127.0.0.1", port: int = 18789):
        self.host = host
        self.port = port
        self._connected = False

    def connect(self) -> bool:
        """连接PicoClaw服务"""
        # PicoClaw 提供 HTTP API
        try:
            import urllib.request
            url = f"http://{self.host}:{self.port}/api/health"
            req = urllib.request.Request(url, method="GET")
            resp = urllib.request.urlopen(req, timeout=3)
            if resp.status == 200:
                self._connected = True
                logger.info(f"PicoClaw已连接: {self.host}:{self.port}")
                return True
        except Exception as e:
            logger.warning(f"PicoClaw连接失败: {e}")
        return False

    def send_message(self, text: str) -> Optional[str]:
        """发送消息给PicoClaw, 获取AI回复"""
        if not self._connected:
            return None
        try:
            import urllib.request
            url = f"http://{self.host}:{self.port}/api/message"
            data = json.dumps({"message": text}).encode()
            req = urllib.request.Request(
                url, data=data, method="POST",
                headers={"Content-Type": "application/json"}
            )
            resp = urllib.request.urlopen(req, timeout=30)
            result = json.loads(resp.read().decode())
            return result.get("reply", "")
        except Exception as e:
            logger.error(f"PicoClaw通信错误: {e}")
            return None


# ─── 语音控制主应用 ───────────────────────────────────────
class VoiceControlApp:
    """
    语音控制应用
    整合 ASR + 指令解析 + PicoClaw + 执行器
    """

    def __init__(self, config: RobotConfig = DEFAULT_CONFIG):
        self.config = config
        self.voice_config = config.voice

        self.asr = ASREngine(self.voice_config.asr_model, self.voice_config.asr_language)
        self.tts = TTSEngine(self.voice_config.tts_model)
        self.parser = CommandParser()
        self.picoclaw = PicoClawBridge(
            self.voice_config.picoclaw_host,
            self.voice_config.picoclaw_port,
        )

        self._chassis_client: Optional[CommandClient] = None
        self._probe_client: Optional[CommandClient] = None
        self._running = False
        self._command_callbacks: Dict[CommandType, Callable] = {}

    def initialize(self):
        """初始化所有组件"""
        self.asr.load()
        self.picoclaw.connect()

        self._chassis_client = CommandClient(self.config.zmq.chassis_cmd_port)
        self._probe_client = CommandClient(self.config.zmq.probe_cmd_port)

        logger.info("语音控制应用已初始化")

    def register_callback(self, cmd_type: CommandType, callback: Callable):
        """注册自定义指令回调"""
        self._command_callbacks[cmd_type] = callback

    def process_text(self, text: str) -> str:
        """
        处理文本指令 (可从ASR或PicoClaw/Web输入)
        返回执行结果文本
        """
        cmd = self.parser.parse(text)

        if cmd.command_type == CommandType.UNKNOWN:
            # 本地无法解析, 转交PicoClaw
            reply = self.picoclaw.send_message(text)
            if reply:
                return f"PicoClaw: {reply}"
            return "无法理解指令, 请重新说明"

        return self._execute_command(cmd)

    def _execute_command(self, cmd: VoiceCommand) -> str:
        """执行解析后的指令"""
        ct = cmd.command_type
        params = cmd.parameters

        # 检查自定义回调
        if ct in self._command_callbacks:
            return self._command_callbacks[ct](cmd)

        # 底盘移动
        if ct == CommandType.MOVE_FORWARD:
            dist = params.get("distance_cm", 20)
            self._chassis_client.send_command({
                "action": "forward_cm", "source": "voice", "distance": dist
            })
            return f"前进{dist}厘米"

        elif ct == CommandType.MOVE_BACKWARD:
            dist = params.get("distance_cm", 20)
            self._chassis_client.send_command({
                "action": "forward_cm", "source": "voice", "distance": -dist
            })
            return f"后退{dist}厘米"

        elif ct == CommandType.TURN_LEFT:
            deg = params.get("degrees", 90)
            self._chassis_client.send_command({
                "action": "rotate_deg", "source": "voice", "degrees": deg
            })
            return f"左转{deg}度"

        elif ct == CommandType.TURN_RIGHT:
            deg = params.get("degrees", 90)
            self._chassis_client.send_command({
                "action": "rotate_deg", "source": "voice", "degrees": -deg
            })
            return f"右转{deg}度"

        elif ct == CommandType.STOP:
            self._chassis_client.send_command({"action": "stop", "source": "voice"})
            return "已停止"

        elif ct == CommandType.EMERGENCY_STOP:
            self._chassis_client.send_command({"action": "stop", "source": "emergency"})
            self._probe_client.send_command({"action": "stop", "source": "emergency"})
            return "紧急停止!"

        # 超声操作
        elif ct == CommandType.START_SCAN:
            return "开始全面超声扫查 (需通过auto_scan工作流执行)"

        elif ct == CommandType.SCAN_VIEW:
            view = params.get("view", "")
            return f"切换到{view}切面"

        elif ct == CommandType.PROBE_HOME:
            self._probe_client.send_command({"action": "home", "source": "voice"})
            return "探头回位"

        elif ct == CommandType.STATUS:
            resp = self._probe_client.send_command({"action": "get_state", "source": "voice"})
            if resp:
                return f"探头状态: {json.dumps(resp, ensure_ascii=False)}"
            return "获取状态失败"

        return "指令已收到"

    def process_audio(self, audio_data: bytes) -> str:
        """处理音频输入"""
        text = self.asr.recognize(audio_data)
        if not text:
            return "未识别到语音"
        result = self.process_text(text)
        if self.voice_config.tts_enabled:
            self.tts.speak(result)
        return result

    def shutdown(self):
        if self._chassis_client:
            self._chassis_client.close()
        if self._probe_client:
            self._probe_client.close()
