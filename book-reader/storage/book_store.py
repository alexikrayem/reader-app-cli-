"""
Local persistence layer using SQLite for metadata and file storage for content.
"""
import sqlite3
import json
import shutil
import logging
from pathlib import Path
from typing import Optional
import uuid


logger = logging.getLogger(__name__)


class BookStore:
    def __init__(self, data_dir: str = "data"):
        self.data_dir = Path(data_dir)
        self.db_path = self.data_dir / "books.db"
        self.books_dir = self.data_dir / "books"
        self.audio_dir = self.data_dir / "audio"
        
        # Ensure directories exist
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.books_dir.mkdir(parents=True, exist_ok=True)
        self.audio_dir.mkdir(parents=True, exist_ok=True)
        
        self._init_db()
    
    def _init_db(self):
        """Initialize SQLite database with schema."""
        conn = sqlite3.connect(self.db_path)
        cursor = conn.cursor()
        
        # Books table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS books (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                author TEXT,
                file_path TEXT NOT NULL,
                file_type TEXT NOT NULL,
                total_chapters INTEGER DEFAULT 0,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
            )
        """)
        
        # Chapters table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS chapters (
                id TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                chapter_number INTEGER NOT NULL,
                title TEXT,
                word_count INTEGER DEFAULT 0,
                audio_path TEXT,
                FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
            )
        """)
        
        # Chat history table
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS chat_history (
                id TEXT PRIMARY KEY,
                book_id TEXT NOT NULL,
                role TEXT NOT NULL,
                message TEXT NOT NULL,
                created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                FOREIGN KEY (book_id) REFERENCES books(id) ON DELETE CASCADE
            )
        """)
        
        # API usage tracking
        cursor.execute("""
            CREATE TABLE IF NOT EXISTS api_usage (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                model_name TEXT NOT NULL,
                tokens INTEGER DEFAULT 0,
                created_at DATE DEFAULT (date('now'))
            )
        """)
        
        # Create indexes
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_chapters_book ON chapters(book_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_chat_book ON chat_history(book_id)")
        cursor.execute("CREATE INDEX IF NOT EXISTS idx_api_usage_date ON api_usage(created_at)")
        
        conn.commit()
        conn.close()
    
    def _get_conn(self) -> sqlite3.Connection:
        """Get a database connection with row factory."""
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn
    
    # ---- Book Operations ----
    
    def add_book(
        self,
        title: str,
        file_path: str,
        file_type: str,
        author: Optional[str] = None,
        chapters: Optional[list[dict]] = None
    ) -> str:
        """Add a new book to the store."""
        book_id = str(uuid.uuid4())[:8]
        
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("""
            INSERT INTO books (id, title, author, file_path, file_type, total_chapters)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (book_id, title, author, file_path, file_type, len(chapters) if chapters else 0))
        
        # Store chapters
        if chapters:
            for i, chapter in enumerate(chapters):
                chapter_id = f"{book_id}-ch{i+1}"
                cursor.execute("""
                    INSERT INTO chapters (id, book_id, chapter_number, title, word_count)
                    VALUES (?, ?, ?, ?, ?)
                """, (
                    chapter_id,
                    book_id,
                    i + 1,
                    chapter.get("title", f"Chapter {i+1}"),
                    chapter.get("word_count", 0)
                ))
            
            # Save chapter content to JSON file
            content_path = self.books_dir / f"{book_id}.json"
            with open(content_path, "w", encoding="utf-8") as f:
                json.dump({
                    "book_id": book_id,
                    "title": title,
                    "chapters": chapters
                }, f, ensure_ascii=False, indent=2)
        
        conn.commit()
        conn.close()
        
        return book_id
    
    def get_book(self, book_id: str) -> Optional[dict]:
        """Get book metadata by ID."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM books WHERE id = ?", (book_id,))
        row = cursor.fetchone()
        conn.close()
        
        if row:
            return dict(row)
        return None
    
    def get_all_books(self) -> list[dict]:
        """Get all books."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT * FROM books ORDER BY created_at DESC")
        rows = cursor.fetchall()
        conn.close()
        
        return [dict(row) for row in rows]
    
    def delete_book(self, book_id: str) -> bool:
        """Delete a book and its associated data."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        # Delete from database (cascades to chapters and chat)
        cursor.execute("DELETE FROM books WHERE id = ?", (book_id,))
        deleted = cursor.rowcount > 0
        
        conn.commit()
        conn.close()
        
        if deleted:
            # Delete content file
            content_path = self.books_dir / f"{book_id}.json"
            if content_path.exists():
                content_path.unlink()
            
            # Delete audio files
            audio_book_dir = self.audio_dir / book_id
            if audio_book_dir.exists():
                shutil.rmtree(audio_book_dir)
        
        return deleted
    
    # ---- Chapter Operations ----
    
    def get_chapters(self, book_id: str) -> list[dict]:
        """Get all chapters for a book."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT * FROM chapters WHERE book_id = ? ORDER BY chapter_number
        """, (book_id,))
        rows = cursor.fetchall()
        conn.close()
        
        return [dict(row) for row in rows]
    
    def get_chapter_content(self, book_id: str, chapter_number: int) -> Optional[str]:
        """Get the text content of a specific chapter."""
        content_path = self.books_dir / f"{book_id}.json"
        
        if not content_path.exists():
            return None
        
        with open(content_path, "r", encoding="utf-8") as f:
            data = json.load(f)
        
        chapters = data.get("chapters", [])
        if 0 < chapter_number <= len(chapters):
            return chapters[chapter_number - 1].get("content", "")
        
        return None
    
    def get_book_content(self, book_id: str) -> Optional[dict]:
        """Get full book content from JSON file."""
        content_path = self.books_dir / f"{book_id}.json"
        
        if not content_path.exists():
            return None
        
        with open(content_path, "r", encoding="utf-8") as f:
            return json.load(f)
    
    def update_chapter_audio(self, book_id: str, chapter_number: int, audio_path: str):
        """Update the audio path for a chapter."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("""
            UPDATE chapters SET audio_path = ?
            WHERE book_id = ? AND chapter_number = ?
        """, (audio_path, book_id, chapter_number))
        
        conn.commit()
        conn.close()
    
    # ---- Chat Operations ----
    
    def add_chat_message(self, book_id: str, role: str, message: str) -> str:
        """Add a chat message to history."""
        message_id = str(uuid.uuid4())[:8]
        
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("""
            INSERT INTO chat_history (id, book_id, role, message)
            VALUES (?, ?, ?, ?)
        """, (message_id, book_id, role, message))
        
        conn.commit()
        conn.close()
        
        return message_id
    
    def get_chat_history(self, book_id: str, limit: int = 50) -> list[dict]:
        """Get chat history for a book."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT * FROM chat_history
            WHERE book_id = ?
            ORDER BY created_at DESC
            LIMIT ?
        """, (book_id, limit))
        rows = cursor.fetchall()
        conn.close()
        
        # Return in chronological order
        return [dict(row) for row in reversed(rows)]
    
    def clear_chat_history(self, book_id: str):
        """Clear chat history for a book."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("DELETE FROM chat_history WHERE book_id = ?", (book_id,))
        
        conn.commit()
        conn.close()
    
    # ---- Audio Storage ----
    
    def get_audio_path(self, book_id: str, chapter_number: int) -> Path:
        """Get the path where audio should be stored for a chapter."""
        book_audio_dir = self.audio_dir / book_id
        book_audio_dir.mkdir(parents=True, exist_ok=True)
        return book_audio_dir / f"chapter_{chapter_number:03d}.wav"
    
    def audio_exists(self, book_id: str, chapter_number: int) -> bool:
        """Check if audio already exists for a chapter."""
        audio_path = self.get_audio_path(book_id, chapter_number)
        return audio_path.exists()
    
    # ---- Search and Query ----
    
    def search_books(self, query: str) -> list[dict]:
        """
        Search books by title or author.
        
        Args:
            query: Search query string
        
        Returns:
            List of matching books
        """
        conn = self._get_conn()
        cursor = conn.cursor()
        
        # Case-insensitive search with LIKE
        search_pattern = f"%{query}%"
        cursor.execute("""
            SELECT * FROM books 
            WHERE title LIKE ? OR author LIKE ?
            ORDER BY created_at DESC
        """, (search_pattern, search_pattern))
        
        rows = cursor.fetchall()
        conn.close()
        
        return [dict(row) for row in rows]
    
    def get_book_stats(self, book_id: str) -> Optional[dict]:
        """
        Get statistics for a book.
        
        Args:
            book_id: The book ID
        
        Returns:
            Dictionary with stats or None if book not found
        """
        book = self.get_book(book_id)
        if not book:
            return None
        
        chapters = self.get_chapters(book_id)
        chat_history = self.get_chat_history(book_id)
        
        total_words = sum(ch.get("word_count", 0) for ch in chapters)
        chapters_with_audio = sum(1 for ch in chapters if ch.get("audio_path"))
        
        return {
            "book_id": book_id,
            "title": book["title"],
            "total_chapters": len(chapters),
            "total_words": total_words,
            "chapters_with_audio": chapters_with_audio,
            "chat_messages": len(chat_history),
            "estimated_reading_time_minutes": total_words // 200,  # ~200 wpm average
        }
    
    def book_exists(self, book_id: str) -> bool:
        """Check if a book exists."""
        return self.get_book(book_id) is not None
    
    def get_total_library_stats(self) -> dict:
        """Get statistics for the entire library."""
        books = self.get_all_books()
        
        total_books = len(books)
        total_chapters = 0
        total_words = 0
        total_audio_chapters = 0
        
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("SELECT COUNT(*) FROM chapters")
        total_chapters = cursor.fetchone()[0]
        
        cursor.execute("SELECT SUM(word_count) FROM chapters")
        result = cursor.fetchone()[0]
        total_words = result if result else 0
        
        cursor.execute("SELECT COUNT(*) FROM chapters WHERE audio_path IS NOT NULL")
        total_audio_chapters = cursor.fetchone()[0]
        
        conn.close()
        
        return {
            "total_books": total_books,
            "total_chapters": total_chapters,
            "total_words": total_words,
            "total_audio_chapters": total_audio_chapters,
        }
    
    # ---- API Usage Operations ----
    
    def log_api_usage(self, model_name: str, tokens: int = 0):
        """Log an API call for quota tracking."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("""
            INSERT INTO api_usage (model_name, tokens)
            VALUES (?, ?)
        """, (model_name, tokens))
        
        conn.commit()
        conn.close()
        
    def get_daily_api_usage(self) -> list[dict]:
        """Get API usage for the current day."""
        conn = self._get_conn()
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT model_name, COUNT(*) as request_count, SUM(tokens) as total_tokens
            FROM api_usage
            WHERE created_at = date('now')
            GROUP BY model_name
        """)
        
        rows = cursor.fetchall()
        conn.close()
        
        return [dict(row) for row in rows]
    
    # ---- Backup and Restore ----
    
    def export_library(self, export_path: str | Path) -> Path:
        """
        Export the entire library to a directory.
        
        Args:
            export_path: Directory to export to
        
        Returns:
            Path to export directory
        """
        export_path = Path(export_path)
        export_path.mkdir(parents=True, exist_ok=True)
        
        # Copy database
        shutil.copy2(self.db_path, export_path / "books.db")
        
        # Copy book content files
        books_export = export_path / "books"
        if self.books_dir.exists():
            shutil.copytree(self.books_dir, books_export, dirs_exist_ok=True)
        
        # Copy audio files
        audio_export = export_path / "audio"
        if self.audio_dir.exists():
            shutil.copytree(self.audio_dir, audio_export, dirs_exist_ok=True)
        
        logger.info(f"Library exported to {export_path}")
        return export_path
