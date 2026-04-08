"""
Services for AI text generation, TTS, and audio handling.
"""
from .gemini_service import (
    GeminiService,
    GeminiConfig,
    create_service,
    TTS_VOICES,
    DEFAULT_VOICE
)
from .audio_service import (
    save_audio,
    concatenate_audio_files,
    concatenate_audio_chunks,
    get_audio_duration,
    format_duration,
    play_audio,
    play_audio_blocking,
    validate_audio_data,
    AudioError
)
from .gemini_service import RateLimitError


__all__ = [
    # Gemini
    "GeminiService",
    "GeminiConfig", 
    "create_service",
    "TTS_VOICES",
    "DEFAULT_VOICE",
    "RateLimitError",
    # Audio
    "save_audio",
    "concatenate_audio_files",
    "concatenate_audio_chunks",
    "get_audio_duration",
    "format_duration",
    "play_audio",
    "play_audio_blocking",
    "validate_audio_data",
    "AudioError",
]
