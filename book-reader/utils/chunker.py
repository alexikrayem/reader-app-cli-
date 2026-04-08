"""
Text chunking utilities for handling large books with API limits.
"""
import re
from typing import Generator


def clean_text_for_tts(text: str) -> str:
    """
    Clean text for optimal TTS output.
    
    Removes artifacts, normalizes whitespace, and handles literal 
    control strings like '\\n' to prevent the AI from reading them.
    """
    if not text:
        return ""
        
    # 1. Handle literal control sequences (the characters '\' and 'n')
    # These often appear in raw data and can be 'read' by AI literally.
    # We replace literal '\\n' with actual newline, etc.
    text = text.replace('\\n', '\n').replace('\\r', '\r').replace('\\t', '\t')
    
    # 2. Normalize smart/curly quotes and other non-standard punctuation
    replacements = {
        '“': '"', '”': '"', '‘': "'", '’': "'", 
        '—': '-', '–': '-', '…': '...',
        '\u00A0': ' '  # non-breaking space
    }
    for old, new in replacements.items():
        text = text.replace(old, new)
        
    # 3. Handle decorative dividers (----, ****, ====)
    # These create strange robotic noises in some TTS engines
    text = re.sub(r'[-=*#]{3,}', ' ', text)
    
    # 4. Normalize newlines
    # Replace CRLF with LF
    text = text.replace('\r\n', '\n')
    # Replace single LFs inside paragraphs with space (handles fixed-width text)
    # This logic looks for a newline that isn't part of a \n\n block.
    text = re.sub(r'(?<!\n)\n(?!\n)', ' ', text)
    
    # 5. Collapse excessive whitespace
    # Replace triple+ newlines with double newlines
    text = re.sub(r'\n{3,}', '\n\n', text)
    # Replace multiple spaces with a single space
    text = re.sub(r' +', ' ', text)
    
    return text.strip()


def chunk_text(
    text: str,
    max_chars: int = 5000,
    overlap: int = 0
) -> Generator[str, None, None]:
    """
    Split text into chunks suitable for TTS API.
    
    Tries to split on paragraphs first, then sentences, while avoiding
    breaks in common abbreviations (Mr., Dr., etc.).
    
    Args:
        text: The full text to chunk
        max_chars: Maximum characters per chunk
        overlap: Character overlap (not used for TTS)
    
    Yields:
        Text chunks
    """
    if not text:
        return
    
    # Pre-clean text for TTS
    text = clean_text_for_tts(text)
    
    if len(text) <= max_chars:
        yield text
        return
    
    # 1. Split into paragraphs first for best flow
    paragraphs = re.split(r'\n\n+', text)
    current_chunk = ""
    
    for para in paragraphs:
        para = para.strip()
        if not para:
            continue
            
        # If adding this paragraph fits, do it
        if len(current_chunk) + len(para) + 2 <= max_chars:
            current_chunk += "\n\n" + para if current_chunk else para
        else:
            # Paragraph makes chunk too big. If current_chunk has data, yield it.
            if current_chunk:
                yield current_chunk.strip()
                current_chunk = ""
                
            # Now handle the current paragraph which might still be too long
            if len(para) > max_chars:
                # Need to split paragraph into sentences
                yield from _chunk_paragraph_by_sentences(para, max_chars)
            else:
                current_chunk = para
                
    if current_chunk:
        yield current_chunk.strip()


def _chunk_paragraph_by_sentences(para: str, max_chars: int) -> Generator[str, None, None]:
    """Split a single paragraph into sentences safely."""
    # Standard sentence split on punctuation + space
    # We use a capture group to keep the delimiters
    parts = re.split(r'([.!?]\s+)', para)
    
    # Merge delimiters back into sentences
    sentences = []
    for i in range(0, len(parts)-1, 2):
        sentences.append(parts[i] + parts[i+1])
    if len(parts) % 2 == 1:
        sentences.append(parts[-1])
        
    # Merge sentences that were incorrectly split on abbreviations
    abbrev = {"Mr.", "Ms.", "Mrs.", "Dr.", "St.", "Jr.", "Sr.", "vs.", "Prof.", "Inc.", "Ltd.", "Co.", "approx.", "i.e.", "e.g."}
    merged_sentences = []
    
    for s in sentences:
        s = s.strip()
        if not s:
            continue
            
        # Check if previous sentence ended with an abbreviation
        if merged_sentences:
            last_word = merged_sentences[-1].split()[-1] if merged_sentences[-1].split() else ""
            if last_word in abbrev:
                merged_sentences[-1] += " " + s
                continue
        
        merged_sentences.append(s)
    
    current_chunk = ""
    for sentence in merged_sentences:
        if len(sentence) > max_chars:
            if current_chunk:
                yield current_chunk.strip()
                current_chunk = ""
            yield from _chunk_by_words(sentence, max_chars)
        elif len(current_chunk) + len(sentence) + 1 <= max_chars:
            current_chunk += " " + sentence if current_chunk else sentence
        else:
            yield current_chunk.strip()
            current_chunk = sentence
            
    if current_chunk:
        yield current_chunk.strip()


def _chunk_by_words(text: str, max_chars: int) -> Generator[str, None, None]:
    """
    Split text by words when sentence splitting isn't possible.
    
    Args:
        text: Text to split
        max_chars: Maximum characters per chunk
    
    Yields:
        Word-based chunks
    """
    words = text.split()
    if not words:
        return
    
    current_chunk = ""
    
    for word in words:
        # Handle words longer than max_chars (rare but possible)
        if len(word) > max_chars:
            if current_chunk:
                yield current_chunk.strip()
                current_chunk = ""
            # Split very long word (e.g., URLs)
            for i in range(0, len(word), max_chars):
                chunk = word[i:i + max_chars]
                if chunk:
                    yield chunk
        elif len(current_chunk) + len(word) + 1 > max_chars:
            if current_chunk.strip():
                yield current_chunk.strip()
            current_chunk = word
        else:
            current_chunk += " " + word if current_chunk else word
    
    if current_chunk.strip():
        yield current_chunk.strip()


def chunk_for_context(
    text: str,
    max_tokens: int = 50000,
    chars_per_token: float = 4.0
) -> list[str]:
    """
    Split text into chunks suitable for LLM context windows.
    
    Args:
        text: The full text to chunk
        max_tokens: Maximum tokens per chunk (estimated)
        chars_per_token: Estimated characters per token
    
    Returns:
        List of text chunks
    """
    max_chars = int(max_tokens * chars_per_token)
    
    if len(text) <= max_chars:
        return [text]
    
    chunks = []
    paragraphs = text.split('\n\n')
    current_chunk = ""
    
    for para in paragraphs:
        if len(current_chunk) + len(para) + 2 <= max_chars:
            current_chunk += "\n\n" + para if current_chunk else para
        else:
            if current_chunk:
                chunks.append(current_chunk.strip())
            
            # Handle paragraphs longer than max_chars
            if len(para) > max_chars:
                # Use the smaller chunker
                for sub_chunk in chunk_text(para, max_chars):
                    chunks.append(sub_chunk)
                current_chunk = ""
            else:
                current_chunk = para
    
    if current_chunk.strip():
        chunks.append(current_chunk.strip())
    
    return chunks


def estimate_tokens(text: str, chars_per_token: float = 4.0) -> int:
    """Estimate token count for a text."""
    return int(len(text) / chars_per_token)


def word_count(text: str) -> int:
    """Count words in text."""
    return len(text.split())
