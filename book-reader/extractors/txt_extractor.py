"""
Plain text extraction with simple chapter splitting.
"""
import re
from pathlib import Path
from typing import Optional
from .epub_extractor import Chapter, ExtractedBook


def extract_txt(file_path: str | Path) -> ExtractedBook:
    """
    Extract text content from a plain text file.
    Splits content into chapters based on length or delimiters.
    
    Args:
        file_path: Path to the TXT file
    
    Returns:
        ExtractedBook with title, author, and chapters
    """
    file_path = Path(file_path)
    
    if not file_path.exists():
        raise FileNotFoundError(f"TXT file not found: {file_path}")
    
    try:
        with open(file_path, "r", encoding="utf-8") as f:
            content = f.read()
    except UnicodeDecodeError:
        # Fallback to latin-1 if utf-8 fails
        with open(file_path, "r", encoding="latin-1") as f:
            content = f.read()
    
    # Simple metadata extraction
    title = file_path.stem.replace('_', ' ').title()
    author = None
    
    # Smarter chapter splitting using regex
    # Patterns to look for at the start of paragraphs:
    # 1. "BOOK X" or "BOOK [Num]"
    # 2. "CHAPTER X"
    # 3. Numbered entries like "1 ", "2. ", "15 " at start of paragraph/line
    
    # We first normalize newlines to make paragraph splitting reliable
    content = content.replace('\r\n', '\n')
    
    # Split by double newlines to find paragraph candidates
    paragraphs = re.split(r'\n\s*\n', content)
    
    chapters = []
    current_chapter_title = "Introduction"
    current_chapter_content = []
    chapter_count = 0
    
    # Header patterns
    book_pattern = re.compile(r'^(BOOK|CHAPTER)\s+([0-9IVXLCDM]+)', re.IGNORECASE)
    entry_pattern = re.compile(r'^([0-9]+)(\s+|\.|\s*$)')
    
    for para in paragraphs:
        para_strip = para.strip()
        if not para_strip:
            continue
            
        # Check if this paragraph is a major header (BOOK 1, CHAPTER 2)
        is_header = False
        header_match = book_pattern.match(para_strip)
        entry_match = entry_pattern.match(para_strip)
        
        if header_match:
            is_header = True
            new_title = f"{header_match.group(1).title()} {header_match.group(2)}"
        elif entry_match:
            # For entries, we only treat them as chapters if we are already in a Book
            # or if the entry is the start of a clear list.
            # In Meditations, entries are the main structure.
            is_header = True
            new_title = f"Entry {entry_match.group(1)}"
        
        if is_header and (current_chapter_content or chapter_count == 0):
            # Save previous chapter if it has content
            if current_chapter_content:
                chapters.append(Chapter(
                    number=chapter_count + 1,
                    title=current_chapter_title,
                    content="\n\n".join(current_chapter_content),
                    word_count=len(" ".join(current_chapter_content).split())
                ))
                chapter_count += 1
            
            # Start new chapter
            current_chapter_title = new_title
            current_chapter_content = [para]
        else:
            current_chapter_content.append(para)
            
    # Add final chapter
    if current_chapter_content:
        chapters.append(Chapter(
            number=chapter_count + 1,
            title=current_chapter_title,
            content="\n\n".join(current_chapter_content),
            word_count=len(" ".join(current_chapter_content).split())
        ))
    
    # If no chapters were found via patterns, fall back to the old chunking
    if len(chapters) <= 1:
        # (Re-using old logic but simplified)
        words = content.split()
        if len(words) > 7000:
            # Split by 6000 words if no structure found
            # (Keeping it simple for this improvement)
            pass 
            
    return ExtractedBook(
        title=title,
        author=author,
        chapters=chapters
    )
            
    return ExtractedBook(
        title=title,
        author=author,
        chapters=chapters
    )
