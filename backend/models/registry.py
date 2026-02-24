"""Model registry — discovers and holds all ASR/TTS plugins."""

from __future__ import annotations

from backend.models.base import BaseASRModel, BaseTTSModel
from backend.logger import get_logger

log = get_logger(__name__)


class ModelRegistry:
    """Singleton registry for all model plugins."""

    _instance: ModelRegistry | None = None

    def __new__(cls) -> ModelRegistry:
        if cls._instance is None:
            cls._instance = super().__new__(cls)
            cls._instance._asr: dict[str, BaseASRModel] = {}
            cls._instance._tts: dict[str, BaseTTSModel] = {}
        return cls._instance

    def register_asr(self, plugin: BaseASRModel) -> None:
        model_id = plugin.get_info().id
        self._asr[model_id] = plugin
        log.info("Registered ASR model: %s", model_id)

    def register_tts(self, plugin: BaseTTSModel) -> None:
        model_id = plugin.get_info().id
        self._tts[model_id] = plugin
        log.info("Registered TTS model: %s", model_id)

    def get_asr_models(self) -> list[BaseASRModel]:
        return list(self._asr.values())

    def get_tts_models(self) -> list[BaseTTSModel]:
        return list(self._tts.values())

    def get_model(self, model_id: str) -> BaseASRModel | BaseTTSModel | None:
        return self._asr.get(model_id) or self._tts.get(model_id)

    def get_all_models_info(self) -> list[dict]:
        infos = []
        for plugin in list(self._asr.values()) + list(self._tts.values()):
            info = plugin.get_info()
            d = info.to_dict()
            d["is_installed"] = plugin.is_installed()
            d["disk_usage"] = plugin.get_disk_usage()
            infos.append(d)
        return infos


def init_registry() -> ModelRegistry:
    """Import all plugins and register them. Called once at startup."""
    registry = ModelRegistry()

    # ASR plugins
    from backend.models.asr.whisper_plugin import WhisperPlugin
    from backend.models.asr.whisper_v3_plugin import WhisperV3Plugin
    from backend.models.asr.qwen3_asr_plugin import Qwen3ASRPlugin
    from backend.models.asr.sensevoice_plugin import SenseVoicePlugin

    registry.register_asr(WhisperPlugin())
    registry.register_asr(WhisperV3Plugin())
    registry.register_asr(Qwen3ASRPlugin())
    registry.register_asr(SenseVoicePlugin())

    # TTS plugins
    from backend.models.tts.kokoro_plugin import KokoroPlugin
    from backend.models.tts.spark_tts_plugin import SparkTTSPlugin
    from backend.models.tts.outetts_plugin import OuteTTSPlugin

    registry.register_tts(KokoroPlugin())
    registry.register_tts(SparkTTSPlugin())
    registry.register_tts(OuteTTSPlugin())

    log.info(
        "Registry initialized: %d ASR, %d TTS models",
        len(registry.get_asr_models()),
        len(registry.get_tts_models()),
    )
    return registry
