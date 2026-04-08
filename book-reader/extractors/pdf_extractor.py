"""
PDF text extraction with chapter detection.
"""
import re
from pathlib import Path
from typing import Optional
from dataclasses import dataclass

import fitz  # PyMuPDF


@dataclass
class Chapter:
    """Represents an extracted chapter."""
    number: int
    title: str
    content: str
    word_count: int


@dataclass
class ExtractedBook:
    """Represents a fully extracted book."""
    title: str
    author: Optional[str]
    chapters: list[Chapter]
    
    def to_dict(self) -> dict:
        """Convert to dictionary for storage."""
        return {
            "title": self.title,
            "author": self.author,
            "chapters": [
                {
                    "number": ch.number,
                    "title": ch.title,
                    "content": ch.content,
                    "word_count": ch.word_count
                }
                for ch in self.chapters
            ]
        }


def extract_pdf(file_path: str | Path) -> ExtractedBook:
    """
    Extract text content from a PDF file.
    
    Args:
        file_path: Path to the PDF file
    
    Returns:
        ExtractedBook with title, author, and chapters
    
    Raises:
        FileNotFoundError: If file doesn't exist
        ValueError: If file cannot be parsed as PDF
    """
    file_path = Path(file_path)
    
    if not file_path.exists():
        raise FileNotFoundError(f"PDF file not found: {file_path}")
    
    try:
        doc = fitz.open(str(file_path))
    except Exception as e:
        raise ValueError(f"Failed to parse PDF file: {e}")
    
    # Extract metadata
    metadata = doc.metadata
    title = metadata.get("title") or file_path.stem
    author = metadata.get("author")
    
    # Try to extract chapters using TOC
    chapters = _extract_chapters_from_toc(doc)
    
    # If no TOC, fall back to page-based extraction
    if not chapters:
        chapters = _extract_chapters_by_pages(doc)
    
    doc.close()
    
    return ExtractedBook(
        title=title,
        author=author,
        chapters=chapters
    )


def _extract_chapters_from_toc(doc: fitz.Document) -> list[Chapter]:
    """Extract chapters using PDF table of contents."""
    toc = doc.get_toc()
    
    if not toc:
        return []
    
    chapters = []
    
    # TOC entries: [level, title, page_number]
    # Filter to top-level entries (chapters)
    chapter_entries = [(title, page) for level, title, page in toc if level <= 2]
    
    if len(chapter_entries) < 2:
        return []
    
    for i, (title, start_page) in enumerate(chapter_entries):
        # Determine end page
        if i + 1 < len(chapter_entries):
            end_page = chapter_entries[i + 1][1] - 1
        else:
            end_page = doc.page_count - 1
        
        # Extract text from page range
        content = _extract_page_range(doc, start_page - 1, end_page)
        
        if content and len(content.strip()) > 50:
            chapters.append(Chapter(
                number=i + 1,
                title=_clean_title(title),
                content=content,
                word_count=len(content.split())
            ))
    
    return chapters


def _extract_chapters_by_pages(doc: fitz.Document, pages_per_chapter: int = 20) -> list[Chapter]:
    """
    Extract chapters by grouping pages when no TOC is available.
    
    Also attempts to detect chapter headings in the text.
    """
    # First, try to detect chapter breaks in text
    all_text = ""
    page_boundaries = [0]
    
    for page_num in range(doc.page_count):
        page = doc[page_num]
        text = page.get_text()
        page_boundaries.append(len(all_text) + len(text))
        all_text += text + "\n\n"
    
    # Try to find chapter markers
    chapter_pattern = re.compile(
        r'\n\s*(chapter\s+\d+|part\s+\d+|section\s+\d+|\d+\.\s+[A-Z])',
        re.IGNORECASE
    )
    
    matches = list(chapter_pattern.finditer(all_text))
    
    if len(matches) >= 3:
        # Use detected chapter markers
        chapters = []
        for i, match in enumerate(matches):
            start = match.start()
            end = matches[i + 1].start() if i + 1 < len(matches) else len(all_text)
            
            content = all_text[start:end].strip()
            title = _extract_title_from_text(content)
            
            chapters.append(Chapter(
                number=i + 1,
                title=title,
                content=content,
                word_count=len(content.split())
            ))
        
        return chapters
    
    # Fall back to page-based chunking
    chapters = []
    chapter_number = 0
    
    total_pages = doc.page_count
    
    for start_page in range(0, total_pages, pages_per_chapter):
        end_page = min(start_page + pages_per_chapter - 1, total_pages - 1)
        
        content = _extract_page_range(doc, start_page, end_page)
        
        if content and len(content.strip()) > 100:
            chapter_number += 1
            title = _extract_title_from_text(content) or f"Section {chapter_number}"
            
            chapters.append(Chapter(
                number=chapter_number,
                title=title,
                content=content,
                word_count=len(content.split())
            ))
    
    return chapters


def _extract_page_range(doc: fitz.Document, start: int, end: int) -> str:
    """Extract text from a range of pages."""
    text_parts = []
    
    for page_num in range(max(0, start), min(end + 1, doc.page_count)):
        page = doc[page_num]
        text = page.get_text()
        
        if text.strip():
            text_parts.append(text)
    
    # Clean and join
    full_text = "\n\n".join(text_parts)
    return _clean_text(full_text)


def _clean_text(text: str) -> str:
    """Clean extracted PDF text."""
    # Remove excessive whitespace
    text = re.sub(r'\n{3,}', '\n\n', text)
    text = re.sub(r' {2,}', ' ', text)
    
    # Remove page numbers (common patterns)
    text = re.sub(r'\n\s*\d+\s*\n', '\n', text)
    text = re.sub(r'\n\s*-\s*\d+\s*-\s*\n', '\n', text)
    
    # Clean up hyphenated line breaks
    text = re.sub(r'-\n(\w)', r'\1', text)
    
    return text.strip()


def _clean_title(title: str) -> str:
    """Clean a chapter title."""
    # Remove excessive whitespace
    title = " ".join(title.split())
    
    # Truncate if too long
    if len(title) > 100:
        title = title[:97] + "..."
    
    return title


def _extract_title_from_text(content: str) -> str:
    """Try to extract a title from the beginning of text content."""
    lines = content.strip().split('\n')
    
    for line in lines[:5]:  # Check first 5 lines
        line = line.strip()
        
        # Skip empty lines
        if not line:
            continue
        
        # Check for chapter-like patterns
        if re.match(r'^(chapter|part|section)\s+\d+', line, re.I):
            return _clean_title(line)
        
        # Check for numbered headings
        if re.match(r'^\d+\.\s+', line):
            return _clean_title(line)
        
        # If it's a short line (likely a heading), use it
        if 3 < len(line) < 80:
            return _clean_title(line)
    
    return "Untitled Section"
