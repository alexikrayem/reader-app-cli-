"""
Book text extractors for EPUB and PDF formats.
"""
from pathlib import Path
from typing import Union

from .epub_extractor import extract_epub, ExtractedBook as EpubBook
from .pdf_extractor import extract_pdf, ExtractedBook as PdfBook
from .txt_extractor import extract_txt


# Re-export common types
ExtractedBook = Union[EpubBook, PdfBook]


def extract_book(file_path: str | Path) -> ExtractedBook:
    """
    Extract text from a book file (EPUB, PDF, or TXT).
    
    Automatically detects file type based on extension.
    
    Args:
        file_path: Path to the book file
    
    Returns:
        ExtractedBook with title, author, and chapters
    
    Raises:
        ValueError: If file type is not supported
        FileNotFoundError: If file doesn't exist
    """
    file_path = Path(file_path)
    
    if not file_path.exists():
        raise FileNotFoundError(f"File not found: {file_path}")
    
    extension = file_path.suffix.lower()
    
    if extension == ".epub":
        return extract_epub(file_path)
    elif extension == ".pdf":
        return extract_pdf(file_path)
    elif extension == ".txt":
        return extract_txt(file_path)
    else:
        raise ValueError(
            f"Unsupported file type: {extension}. "
            "Supported formats: .epub, .pdf, .txt"
        )


__all__ = [
    "extract_book",
    "extract_epub",
    "extract_pdf",
    "ExtractedBook",
]
