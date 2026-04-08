"""
Audio file handling and playback service.
"""
import io
import wave
import subprocess
import platform
import logging
from pathlib import Path
from typing import Optional, Generator


logger = logging.getLogger(__name__)

# Audio format constants (Gemini TTS output format)
SAMPLE_RATE = 24000
SAMPLE_WIDTH = 2  # 16-bit
CHANNELS = 1

# Minimum valid audio data size (WAV header is 44 bytes)
MIN_AUDIO_SIZE = 100


class AudioError(Exception):
    """Custom exception for audio processing errors."""
    pass


def validate_audio_data(audio_data: bytes) -> bool:
    """
    Validate that audio data is usable.
    
    Args:
        audio_data: Raw audio bytes
    
    Returns:
        True if valid, False otherwise
    """
    if not audio_data:
        return False
    
    if len(audio_data) < MIN_AUDIO_SIZE:
        return False
    
    # Check for WAV header
    if audio_data[:4] == b'RIFF':
        # Verify it's a WAVE file
        if len(audio_data) > 12 and audio_data[8:12] == b'WAVE':
            return True
    
    # Assume raw PCM is valid if it has reasonable size
    return len(audio_data) >= MIN_AUDIO_SIZE


def save_audio(audio_data: bytes, output_path: str | Path) -> Path:
    """
    Save raw audio data to a WAV file.
    
    Args:
        audio_data: Raw PCM audio bytes from Gemini TTS
        output_path: Path to save the WAV file
    
    Returns:
        Path to saved file
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    # If data is already a valid WAV, just write it
    if audio_data[:4] == b'RIFF':
        with open(output_path, 'wb') as f:
            f.write(audio_data)
        return output_path
    
    # Otherwise, wrap raw PCM in WAV container
    with wave.open(str(output_path), 'wb') as wav_file:
        wav_file.setnchannels(CHANNELS)
        wav_file.setsampwidth(SAMPLE_WIDTH)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(audio_data)
    
    return output_path


def concatenate_audio_files(
    audio_paths: list[Path],
    output_path: str | Path,
    silence_duration_ms: int = 500
) -> Path:
    """
    Concatenate multiple audio files into one.
    
    Args:
        audio_paths: List of paths to audio files
        output_path: Path for the output file
        silence_duration_ms: Milliseconds of silence between clips
    
    Returns:
        Path to concatenated file
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Calculate silence samples
    silence_samples = int(SAMPLE_RATE * silence_duration_ms / 1000)
    silence_bytes = b'\x00' * (silence_samples * SAMPLE_WIDTH * CHANNELS)
    
    all_frames = []
    
    for audio_path in audio_paths:
        if not audio_path.exists():
            continue
        
        try:
            with wave.open(str(audio_path), 'rb') as wav:
                frames = wav.readframes(wav.getnframes())
                all_frames.append(frames)
                all_frames.append(silence_bytes)
        except wave.Error:
            # Try reading as raw PCM
            with open(audio_path, 'rb') as f:
                data = f.read()
                if data[:4] != b'RIFF':
                    all_frames.append(data)
                    all_frames.append(silence_bytes)
    
    # Remove trailing silence
    if all_frames:
        all_frames.pop()
    
    # Write combined audio
    with wave.open(str(output_path), 'wb') as wav_file:
        wav_file.setnchannels(CHANNELS)
        wav_file.setsampwidth(SAMPLE_WIDTH)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(b''.join(all_frames))
    
    return output_path


def concatenate_audio_chunks(
    audio_chunks: Generator[bytes, None, None],
    output_path: str | Path,
    silence_duration_ms: int = 300
) -> Path:
    """
    Concatenate audio chunks (from generator) into a single file.
    
    Args:
        audio_chunks: Generator yielding audio bytes
        output_path: Path for the output file
        silence_duration_ms: Milliseconds of silence between chunks
    
    Returns:
        Path to concatenated file
    
    Raises:
        AudioError: If no valid audio data received
    """
    output_path = Path(output_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    
    # Calculate silence
    silence_samples = int(SAMPLE_RATE * silence_duration_ms / 1000)
    silence_bytes = b'\x00' * (silence_samples * SAMPLE_WIDTH * CHANNELS)
    
    all_frames = []
    chunks_processed = 0
    
    for chunk in audio_chunks:
        # Skip invalid chunks
        if not validate_audio_data(chunk):
            logger.warning(f"Skipping invalid audio chunk (size: {len(chunk) if chunk else 0})")
            continue
        
        chunks_processed += 1
        
        # Extract frames from chunk
        if chunk[:4] == b'RIFF':
            # It's a WAV file, extract the data
            try:
                wav_io = io.BytesIO(chunk)
                with wave.open(wav_io, 'rb') as wav:
                    frames = wav.readframes(wav.getnframes())
                    if frames:
                        all_frames.append(frames)
            except wave.Error as e:
                logger.warning(f"WAV parse error, using raw data: {e}")
                # Skip WAV header (44 bytes) and use rest as raw PCM
                if len(chunk) > 44:
                    all_frames.append(chunk[44:])
        else:
            all_frames.append(chunk)
        
        if all_frames:
            all_frames.append(silence_bytes)
    
    # Remove trailing silence
    if all_frames and all_frames[-1] == silence_bytes:
        all_frames.pop()
    
    if not all_frames:
        raise AudioError("No valid audio data received from TTS API")
    
    # Write combined audio
    with wave.open(str(output_path), 'wb') as wav_file:
        wav_file.setnchannels(CHANNELS)
        wav_file.setsampwidth(SAMPLE_WIDTH)
        wav_file.setframerate(SAMPLE_RATE)
        wav_file.writeframes(b''.join(all_frames))
    
    logger.info(f"Concatenated {chunks_processed} chunks to {output_path}")
    return output_path


def get_audio_duration(audio_path: str | Path) -> float:
    """
    Get the duration of an audio file in seconds.
    
    Args:
        audio_path: Path to the audio file
    
    Returns:
        Duration in seconds
    """
    audio_path = Path(audio_path)
    
    if not audio_path.exists():
        return 0.0
    
    try:
        with wave.open(str(audio_path), 'rb') as wav:
            frames = wav.getnframes()
            rate = wav.getframerate()
            return frames / rate
    except wave.Error:
        return 0.0


def format_duration(seconds: float) -> str:
    """Format duration as HH:MM:SS or MM:SS."""
    hours = int(seconds // 3600)
    minutes = int((seconds % 3600) // 60)
    secs = int(seconds % 60)
    
    if hours > 0:
        return f"{hours}:{minutes:02d}:{secs:02d}"
    return f"{minutes}:{secs:02d}"


def play_audio(audio_path: str | Path) -> bool:
    """
    Play an audio file using system audio player.
    
    Args:
        audio_path: Path to the audio file
    
    Returns:
        True if playback started successfully
    """
    audio_path = Path(audio_path)
    
    if not audio_path.exists():
        return False
    
    system = platform.system()
    
    try:
        if system == "Darwin":  # macOS
            subprocess.Popen(
                ["afplay", str(audio_path)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
        elif system == "Windows":
            # Use Windows Media Player or PowerShell
            subprocess.Popen(
                ["powershell", "-c", f"(New-Object Media.SoundPlayer '{audio_path}').PlaySync()"],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
        else:  # Linux and others
            # Try common players
            for player in ["aplay", "paplay", "ffplay", "mpv"]:
                try:
                    subprocess.Popen(
                        [player, str(audio_path)],
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                    return True
                except FileNotFoundError:
                    continue
            return False
        
        return True
    
    except Exception:
        return False


def play_audio_blocking(audio_path: str | Path) -> bool:
    """
    Play an audio file and wait for it to finish.
    
    Args:
        audio_path: Path to the audio file
    
    Returns:
        True if playback completed successfully
    """
    audio_path = Path(audio_path)
    
    if not audio_path.exists():
        return False
    
    system = platform.system()
    
    try:
        if system == "Darwin":  # macOS
            subprocess.run(
                ["afplay", str(audio_path)],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
        elif system == "Windows":
            subprocess.run(
                ["powershell", "-c", f"(New-Object Media.SoundPlayer '{audio_path}').PlaySync()"],
                check=True,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
        else:  # Linux
            for player in ["aplay", "paplay", "ffplay -autoexit", "mpv"]:
                try:
                    cmd = player.split() + [str(audio_path)]
                    subprocess.run(
                        cmd,
                        check=True,
                        stdout=subprocess.DEVNULL,
                        stderr=subprocess.DEVNULL
                    )
                    return True
                except (FileNotFoundError, subprocess.CalledProcessError):
                    continue
            return False
        
        return True
    
    except Exception:
        return False
