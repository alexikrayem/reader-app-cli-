"""
Google Gemini API service for text generation and TTS.
"""
import os
import time
import random
import logging
from typing import Optional, Generator, Callable
from dataclasses import dataclass

from google import genai
from google.genai import types


# Configure logging
logger = logging.getLogger(__name__)

# Available TTS voices
TTS_VOICES = [
    "Zephyr", "Puck", "Charon", "Kore", "Fenrir", "Leda", "Orus", "Aoede",
    "Callirrhoe", "Autonoe", "Enceladus", "Iapetus", "Umbriel", "Algieba",
    "Despina", "Erinome", "Algenib", "Rasalgethi", "Laomedeia", "Achernar",
    "Alnilam", "Schedar", "Gacrux", "Pulcherrima", "Achird", "Zubenelgenubi",
    "Vindemiatrix", "Sadachbia", "Sadaltager", "Sulafat"
]

# Default voice
DEFAULT_VOICE = "Kore"

# Rate limiting and retry config
FLASH_RPM = 15
FLASH_TPM = 1_000_000
PRO_RPM = 2
PRO_TPM = 32_000

MAX_RETRIES = 5
INITIAL_BACKOFF = 10.0      # More conservative for Pro models
MAX_BACKOFF = 300.0     # Cap at 5 minutes


@dataclass
class GeminiConfig:
    """Configuration for Gemini API."""
    api_key: str
    text_model: str = "gemini-2.5-flash"
    tts_model: str = "gemini-2.5-flash-preview-tts"  # High-quality 2.5 model for Free Tier
    max_retries: int = MAX_RETRIES
    timeout: float = 300.0  # Pro models take longer
    rpm: Optional[int] = None  # Auto-detected if None
    tpm: Optional[int] = None  # Auto-detected if None
    usage_callback: Optional[Callable[[str, int], None]] = None  # For usage tracking


class RateLimitError(Exception):
    """Raised when API rate limit is exceeded."""
    pass


class RateLimiter:
    """Tracks and enforces API rate limits (RPM and TPM)."""
    
    def __init__(self, rpm: int, tpm: int):
        self.rpm = rpm
        self.tpm = tpm
        self.requests = []  # timestamps of recent requests
        self.tokens = []    # (timestamp, count) tuples
        self._last_request_time = 0.0
    
    def wait_if_needed(self, estimated_tokens: int = 1000):
        """
        Calculates and waits for the required time to stay within limits.
        
        Args:
            estimated_tokens: Rough estimate of tokens in this request
        """
        now = time.time()
        
        # 1. Enforcement of simple interval (RPM safety)
        elapsed = now - self._last_request_time
        safe_interval = 60.0 / self.rpm
        if elapsed < safe_interval:
            sleep_time = safe_interval - elapsed
            time.sleep(sleep_time)
            now = time.time()
        
        # 2. Cleanup old entries beyond 60s
        self.requests = [t for t in self.requests if now - t < 60]
        self.tokens = [t for t in self.tokens if now - t[0] < 60]
        
        # 3. Check RPM
        if len(self.requests) >= self.rpm:
            # Wait until the oldest request is older than 60s
            wait_time = 60.0 - (now - self.requests[0])
            if wait_time > 0:
                logger.info(f"Rate limiting: RPM limit ({self.rpm}) reached. Waiting {wait_time:.1f}s")
                time.sleep(wait_time)
                now = time.time()
        
        # 4. Check TPM
        current_tpm = sum(t[1] for t in self.tokens)
        if current_tpm + estimated_tokens > self.tpm:
            # Wait until we have enough token budget
            # This is a simple approximation: wait until the oldest token entry expires
            # Or just wait a few seconds if it's very tight
            wait_time = 60.0 - (now - self.tokens[0][0])
            if wait_time > 0:
                logger.info(f"Rate limiting: TPM limit ({self.tpm}) reaching. Waiting {wait_time:.1f}s")
                time.sleep(wait_time)
                now = time.time()

        # Record this request
        self.requests.append(now)
        self.tokens.append((now, estimated_tokens))
        self._last_request_time = now


class GeminiService:
    """Service for interacting with Google Gemini API."""
    
    def __init__(self, config: Optional[GeminiConfig] = None):
        """
        Initialize Gemini service.
        
        Args:
            config: GeminiConfig or None to use env variable
        """
        if config:
            self.config = config
        else:
            api_key = os.environ.get("GEMINI_API_KEY")
            if not api_key:
                raise ValueError(
                    "GEMINI_API_KEY environment variable is required. "
                    "Get a free API key at: https://aistudio.google.com/apikey"
                )
            self.config = GeminiConfig(api_key=api_key)
        
        # Initialize client
        self.client = genai.Client(api_key=self.config.api_key)
        
        # Determine limits based on model (preferring TTS model for overall throttling)
        rpm, tpm = self._get_model_limits(self.config.tts_model)
        
        # Override with config if provided
        final_rpm = self.config.rpm or rpm
        final_tpm = self.config.tpm or tpm
        
        # Initialize rate limiter
        self.limiter = RateLimiter(rpm=final_rpm, tpm=final_tpm)
    
    def _get_model_limits(self, model_name: str) -> tuple[int, int]:
        """Get RPM and TPM limits based on model name."""
        if "pro" in model_name.lower():
            return PRO_RPM, PRO_TPM
        return FLASH_RPM, FLASH_TPM
    
    def _rate_limit(self, estimated_tokens: int = 1000):
        """Ensure we don't exceed rate limits."""
        self.limiter.wait_if_needed(estimated_tokens)
    
    def _retry_with_backoff(
        self,
        operation: Callable,
        operation_name: str = "API call",
        estimated_tokens: int = 1000
    ):
        """
        Execute operation with exponential backoff on failure.
        
        Args:
            operation: Callable to execute
            operation_name: Name for logging
            estimated_tokens: Tokens to account for in rate limiting
        
        Returns:
            Result of operation
        
        Raises:
            RuntimeError: If all retries fail
        """
        last_error = None
        backoff = INITIAL_BACKOFF
        
        for attempt in range(self.config.max_retries + 1):
            try:
                self._rate_limit(estimated_tokens)
                return operation()
            
            except Exception as e:
                last_error = e
                error_msg = str(e).lower()

                is_quota_exhausted = (
                    ("quota" in error_msg or "resource_exhausted" in error_msg)
                    and ("per day" in error_msg or "daily" in error_msg or "requests per day" in error_msg or "free_tier" in error_msg)
                )

                if is_quota_exhausted:
                    raise RuntimeError(
                        f"Daily quota exhausted for {operation_name}. "
                        "No further retries possible until quota resets (next day). "
                        f"Original error: {last_error}"
                    )

                # Check if it's a transient rate limit error (RPM/TPM, not daily quota)
                is_retryable = any(x in error_msg for x in [
                    "rate limit", "429", "503", "500",
                    "temporarily unavailable", "overloaded", "timeout"
                ])

                if not is_retryable or attempt == self.config.max_retries:
                    break
                
                # Add jitter to backoff
                sleep_time = backoff + random.uniform(0, 1)
                logger.warning(
                    f"{operation_name} failed (attempt {attempt + 1}), "
                    f"retrying in {sleep_time:.1f}s: {e}"
                )
                time.sleep(sleep_time)
                
                # Exponential backoff with cap
                backoff = min(backoff * 2, MAX_BACKOFF)
        
        raise RuntimeError(f"{operation_name} failed after {self.config.max_retries + 1} attempts: {last_error}")
    
    # ---- Text Generation ----
    
    def summarize(self, text: str, style: str = "concise") -> str:
        """
        Generate a summary of the provided text.
        
        Args:
            text: The text to summarize
            style: Summary style - "concise", "detailed", or "bullet"
        
        Returns:
            Summary text
        """
        style_prompts = {
            "concise": "Provide a concise summary in 2-3 paragraphs.",
            "detailed": "Provide a detailed summary covering all main points.",
            "bullet": "Provide a summary as bullet points of key ideas."
        }
        
        prompt = f"""Please summarize the following text. {style_prompts.get(style, style_prompts['concise'])}

TEXT:
{text}

SUMMARY:"""
        
        return self._generate_text(prompt)
    
    def chat(self, question: str, context: str, chat_history: list[dict] = None) -> str:
        """
        Answer a question about the book content.
        
        Args:
            question: The user's question
            context: Relevant book content for context
            chat_history: Previous messages in the conversation
        
        Returns:
            AI response
        """
        system_prompt = """You are a helpful assistant that answers questions about books. 
Use the provided book content to answer questions accurately. 
If the answer isn't in the provided content, say so honestly.
Be concise but thorough in your responses."""
        
        # Build conversation
        messages = [
            {"role": "user", "content": f"Here is the book content for context:\n\n{context}"}
        ]
        
        if chat_history:
            for msg in chat_history[-10:]:  # Last 10 messages for context
                messages.append({
                    "role": msg.get("role", "user"),
                    "content": msg.get("message", "")
                })
        
        messages.append({"role": "user", "content": question})
        
        # For simplicity, flatten to a single prompt
        full_prompt = f"{system_prompt}\n\n"
        for msg in messages:
            role = "User" if msg["role"] == "user" else "Assistant"
            full_prompt += f"{role}: {msg['content']}\n\n"
        full_prompt += "Assistant:"
        
        return self._generate_text(full_prompt)
    
    def extract_insights(self, text: str) -> str:
        """
        Extract key insights, themes, and quotes from text.
        
        Args:
            text: The book text to analyze
        
        Returns:
            Extracted insights
        """
        prompt = f"""Analyze the following text and extract:
1. Key Themes: Main ideas and recurring themes
2. Important Quotes: Notable or meaningful passages (with brief context)
3. Key Insights: Main takeaways and lessons
4. Characters/People: Important figures mentioned (if any)

TEXT:
{text}

ANALYSIS:"""
        
        return self._generate_text(prompt)
    
    def _generate_text(self, prompt: str) -> str:
        """Generate text using Gemini with retry logic."""
        # Conservative estimate: 1 token per 2 characters
        tokens = len(prompt) // 2
        
        def _call():
            response = self.client.models.generate_content(
                model=self.config.text_model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    temperature=0.7,
                    max_output_tokens=4096,
                )
            )
            if not response.text:
                raise RuntimeError("Empty response from API")
            return response.text
        
        result = self._retry_with_backoff(_call, "Text generation", estimated_tokens=tokens)
        
        # Log successful usage
        if self.config.usage_callback:
            self.config.usage_callback(self.config.text_model, tokens)
            
        return result
    
    # ---- TTS Generation ----
    
    def generate_speech(
        self,
        text: str,
        voice: str = DEFAULT_VOICE,
        style_prompt: Optional[str] = None
    ) -> bytes:
        """
        Generate speech audio from text with retry logic.
        
        Args:
            text: The text to convert to speech
            voice: Voice name (see TTS_VOICES)
            style_prompt: Optional natural language style instruction
        
        Returns:
            Audio data as bytes (WAV format, 24kHz, 16-bit PCM)
        """
        if voice not in TTS_VOICES:
            voice = DEFAULT_VOICE
        
        # Clean text for TTS
        from utils.chunker import clean_text_for_tts
        text = clean_text_for_tts(text)
        
        # Build the content
        if style_prompt:
            content = f"{style_prompt}\n\n{text}"
        else:
            content = text
        
        # Conservative estimate for audio tokens
        tokens = len(content) // 2
        
        def _call():
            response = self.client.models.generate_content(
                model=self.config.tts_model,
                contents=content,
                config=types.GenerateContentConfig(
                    response_modalities=["AUDIO"],
                    speech_config=types.SpeechConfig(
                        voice_config=types.VoiceConfig(
                            prebuilt_voice_config=types.PrebuiltVoiceConfig(
                                voice_name=voice
                            )
                        )
                    )
                )
            )
            
            # Extract audio data
            if response.candidates and response.candidates[0].content.parts:
                audio_part = response.candidates[0].content.parts[0]
                if hasattr(audio_part, 'inline_data') and audio_part.inline_data:
                    data = audio_part.inline_data.data
                    if data and len(data) > 0:
                        return data
            
            raise RuntimeError("No audio data in response")
        
        result = self._retry_with_backoff(_call, "TTS generation", estimated_tokens=tokens)
        
        # Log successful usage
        if self.config.usage_callback:
            self.config.usage_callback(self.config.tts_model, tokens)
            
        return result
    
    def estimate_chunk_count(self, text: str, max_chunk_chars: int = 30000) -> int:
        """Estimate number of API requests needed to process the given text."""
        from utils.chunker import chunk_text, clean_text_for_tts
        cleaned = clean_text_for_tts(text)
        return len(list(chunk_text(cleaned, max_chunk_chars)))

    def generate_speech_chunked(
        self,
        text: str,
        voice: str = DEFAULT_VOICE,
        max_chunk_chars: int = 30000,
        progress_callback: Optional[callable] = None,
        daily_quota: int = 10,
        requests_used_today: int = 0
    ) -> Generator[bytes, None, None]:
        """
        Generate speech for long text in chunks.

        Args:
            text: The text to convert to speech
            voice: Voice name
            max_chunk_chars: Maximum characters per chunk
            progress_callback: Optional callback(current, total) for progress
            daily_quota: Daily request quota for this model (default 10 for free tier)
            requests_used_today: Requests already consumed today (for budget check)

        Yields:
            Audio data chunks as bytes

        Raises:
            RuntimeError: If estimated requests would exceed the daily quota
        """
        from utils.chunker import chunk_text

        chunks = list(chunk_text(text, max_chunk_chars))
        total = len(chunks)

        remaining_quota = daily_quota - requests_used_today
        if total > remaining_quota:
            raise RuntimeError(
                f"Request budget exceeded: this chapter requires ~{total} API requests "
                f"but only {remaining_quota} remain today (daily quota: {daily_quota}). "
                "Try processing fewer chapters or use --force on a single chapter to proceed anyway."
            )

        for i, chunk in enumerate(chunks):
            if progress_callback:
                progress_callback(i + 1, total)

            audio_data = self.generate_speech(chunk, voice)
            yield audio_data
    
    @staticmethod
    def list_voices() -> list[str]:
        """Get list of available TTS voices."""
        return TTS_VOICES.copy()


def create_service(api_key: Optional[str] = None) -> GeminiService:
    """
    Create a GeminiService instance.
    
    Args:
        api_key: Optional API key, uses env var if not provided
    
    Returns:
        Configured GeminiService
    """
    if api_key:
        config = GeminiConfig(api_key=api_key)
        return GeminiService(config)
    return GeminiService()
