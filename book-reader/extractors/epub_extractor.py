"""
EPUB text extraction with chapter detection.
"""
import re
from pathlib import Path
from typing import Optional
from dataclasses import dataclass

import ebooklib
from ebooklib import epub
from bs4 import BeautifulSoup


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


def extract_epub(file_path: str | Path) -> ExtractedBook:
    """
    Extract text content from an EPUB file.
    
    Args:
        file_path: Path to the EPUB file
    
    Returns:
        ExtractedBook with title, author, and chapters
    
    Raises:
        FileNotFoundError: If file doesn't exist
        ValueError: If file cannot be parsed as EPUB
    """
    file_path = Path(file_path)
    
    if not file_path.exists():
        raise FileNotFoundError(f"EPUB file not found: {file_path}")
    
    try:
        book = epub.read_epub(str(file_path))
    except Exception as e:
        raise ValueError(f"Failed to parse EPUB file: {e}")
    
    # Extract metadata
    title = _get_metadata(book, "title") or file_path.stem
    author = _get_metadata(book, "creator")
    
    # Extract chapters
    chapters = _extract_chapters(book)
    
    return ExtractedBook(
        title=title,
        author=author,
        chapters=chapters
    )


def _get_metadata(book: epub.EpubBook, field: str) -> Optional[str]:
    """Extract metadata field from EPUB."""
    try:
        metadata = book.get_metadata("DC", field)
        if metadata:
            return metadata[0][0]
    except (IndexError, KeyError):
        pass
    return None


def _extract_chapters(book: epub.EpubBook) -> list[Chapter]:
    """Extract chapters from EPUB book."""
    chapters = []
    chapter_number = 0
    
    # Get items in reading order from spine
    for item in book.get_items():
        if item.get_type() == ebooklib.ITEM_DOCUMENT:
            content = item.get_content()
            
            # Parse HTML
            soup = BeautifulSoup(content, "lxml")
            
            # Skip empty documents
            text = _clean_html(soup)
            if not text or len(text.strip()) < 100:
                continue
            
            # Try to detect chapter title
            title = _detect_chapter_title(soup, chapter_number + 1)
            
            chapter_number += 1
            word_count = len(text.split())
            
            chapters.append(Chapter(
                number=chapter_number,
                title=title,
                content=text,
                word_count=word_count
            ))
    
    # If no chapters found through spine, try another approach
    if not chapters:
        chapters = _extract_chapters_fallback(book)
    
    return chapters


def _extract_chapters_fallback(book: epub.EpubBook) -> list[Chapter]:
    """Fallback chapter extraction using all HTML items."""
    chapters = []
    chapter_number = 0
    
    for item in book.get_items_of_type(ebooklib.ITEM_DOCUMENT):
        content = item.get_content()
        soup = BeautifulSoup(content, "lxml")
        text = _clean_html(soup)
        
        if not text or len(text.strip()) < 50:
            continue
        
        chapter_number += 1
        title = _detect_chapter_title(soup, chapter_number)
        
        chapters.append(Chapter(
            number=chapter_number,
            title=title,
            content=text,
            word_count=len(text.split())
        ))
    
    return chapters


def _clean_html(soup: BeautifulSoup) -> str:
    """Extract clean text from HTML soup."""
    # Remove script and style elements
    for element in soup(["script", "style", "head", "meta", "link"]):
        element.decompose()
    
    # Get text
    text = soup.get_text(separator="\n")
    
    # Clean up whitespace
    lines = []
    for line in text.split("\n"):
        line = line.strip()
        if line:
            lines.append(line)
    
    # Join with proper paragraph breaks
    text = "\n\n".join(_merge_short_lines(lines))
    
    return text


def _merge_short_lines(lines: list[str], min_length: int = 50) -> list[str]:
    """Merge very short consecutive lines into paragraphs."""
    merged = []
    current = ""
    
    for line in lines:
        # Check if this looks like a heading (short, possibly numbered)
        is_heading = (
            len(line) < min_length and 
            (line.isupper() or 
             re.match(r'^(chapter|part|section|\d+[.:])', line.lower()))
        )
        
        if is_heading:
            if current:
                merged.append(current)
                current = ""
            merged.append(line)
        elif len(line) < min_length and current:
            current += " " + line
        else:
            if current:
                merged.append(current)
            current = line
    
    if current:
        merged.append(current)
    
    return merged


def _detect_chapter_title(soup: BeautifulSoup, default_number: int) -> str:
    """Try to detect the chapter title from HTML."""
    # Look for heading tags
    for tag in ["h1", "h2", "h3", "title"]:
        heading = soup.find(tag)
        if heading:
            text = heading.get_text().strip()
            # Filter out very short or generic headings
            if text and len(text) > 1 and len(text) < 200:
                return text
    
    # Look for elements with chapter-like classes
    for class_pattern in ["chapter", "title", "heading"]:
        element = soup.find(class_=re.compile(class_pattern, re.I))
        if element:
            text = element.get_text().strip()
            if text and len(text) < 200:
                return text
    
    # Look for bold/strong text at the beginning
    first_strong = soup.find(["strong", "b"])
    if first_strong:
        text = first_strong.get_text().strip()
        if text and len(text) < 100:
            return text
    
    # Default
    return f"Chapter {default_number}"
