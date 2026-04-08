#!/usr/bin/env python3
"""
Book Reader CLI - Read books with AI-powered analysis and TTS.

Commands:
    add <file>              Add an EPUB or PDF to your library
    list                    List all books in library
    search <query>          Search books by title or author
    info <book_id>          Show book details and chapters
    stats                   Show library statistics
    
    chat <book_id>          Interactive Q&A about the book
    summarize <book_id>     Generate AI summary
    insights <book_id>      Extract themes, quotes, and insights
    
    audio <book_id>         Generate TTS narration
    play <book_id>          Play generated audio
    voices                  List available TTS voices
    
    delete <book_id>        Remove book from library
    export-chat <book_id>   Export chat history

Examples:
    uv run reader.py add ~/books/novel.epub
    uv run reader.py chat abc123 --chapter 3
    uv run reader.py audio abc123 --all --voice Zephyr
    uv run reader.py summarize abc123 --style bullet
"""
import sys
import os
from pathlib import Path

from dotenv import load_dotenv

# Load environment variables from .env file
load_dotenv()

import click
from rich.console import Console
from rich.table import Table
from rich.panel import Panel
from rich.progress import Progress, SpinnerColumn, TextColumn, BarColumn
from rich.prompt import Prompt
from rich.markdown import Markdown

# Add parent to path for imports
sys.path.insert(0, str(Path(__file__).parent))

from storage.book_store import BookStore
from extractors import extract_book
from services.gemini_service import GeminiService, TTS_VOICES, DEFAULT_VOICE
from services.audio_service import (
    save_audio,
    concatenate_audio_chunks,
    get_audio_duration,
    format_duration,
    play_audio_blocking,
    AudioError
)
from utils.chunker import chunk_for_context


# Initialize console and store
console = Console()
store = BookStore(data_dir=str(Path(__file__).parent / "data"))


def get_gemini() -> GeminiService:
    """Get Gemini service, with helpful error if key missing."""
    try:
        from services.gemini_service import GeminiConfig
        api_key = os.environ.get("GEMINI_API_KEY")
        if not api_key:
            raise ValueError("GEMINI_API_KEY not found in environment")
            
        config = GeminiConfig(api_key=api_key)
        config.usage_callback = store.log_api_usage
        return GeminiService(config=config)
    except ValueError as e:
        console.print(f"[red]Error:[/red] {e}")
        console.print("\n[yellow]To set your API key:[/yellow]")
        console.print("  export GEMINI_API_KEY='your-key-here'")
        console.print("\nGet a free key at: [link]https://aistudio.google.com/apikey[/link]")
        sys.exit(1)


@click.group()
@click.version_option(version="1.0.0")
def cli():
    """Book Reader - Read books with AI-powered analysis and TTS."""
    pass


# ---- Add Book ----

@cli.command()
@click.argument("file_path", type=click.Path(exists=True))
def add(file_path: str):
    """Add a book (EPUB or PDF) to your library."""
    file_path = Path(file_path).resolve()
    
    console.print(f"\n[cyan]Adding book:[/cyan] {file_path.name}")
    
    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        console=console
    ) as progress:
        task = progress.add_task("Extracting text...", total=None)
        
        try:
            book = extract_book(file_path)
        except Exception as e:
            console.print(f"\n[red]Error extracting book:[/red] {e}")
            return
        
        progress.update(task, description="Saving to library...")
        
        # Prepare chapters for storage
        chapters = [
            {
                "title": ch.title,
                "content": ch.content,
                "word_count": ch.word_count
            }
            for ch in book.chapters
        ]
        
        book_id = store.add_book(
            title=book.title,
            author=book.author,
            file_path=str(file_path),
            file_type=file_path.suffix.lower().strip('.'),
            chapters=chapters
        )
    
    # Display result
    console.print(f"\n[green]Book added successfully![/green]")
    console.print(Panel(
        f"[bold]{book.title}[/bold]\n"
        f"Author: {book.author or 'Unknown'}\n"
        f"Chapters: {len(book.chapters)}\n"
        f"Book ID: [cyan]{book_id}[/cyan]",
        title="Added"
    ))


# ---- List Books ----

@cli.command("list")
def list_books():
    """List all books in your library."""
    books = store.get_all_books()
    
    if not books:
        console.print("\n[yellow]No books in library yet.[/yellow]")
        console.print("Add a book with: [cyan]uv run reader.py add /path/to/book.epub[/cyan]")
        return
    
    table = Table(title="Your Library")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Title", style="bold")
    table.add_column("Author")
    table.add_column("Chapters", justify="right")
    table.add_column("Type", justify="center")
    
    for book in books:
        table.add_row(
            book["id"],
            book["title"][:40] + ("..." if len(book["title"]) > 40 else ""),
            book["author"] or "-",
            str(book["total_chapters"]),
            book["file_type"].upper()
        )
    
    console.print()
    console.print(table)


# ---- Search Books ----

@cli.command()
@click.argument("query")
def search(query: str):
    """Search books by title or author."""
    books = store.search_books(query)
    
    if not books:
        console.print(f"\n[yellow]No books found matching '{query}'[/yellow]")
        return
    
    table = Table(title=f"Search Results: '{query}'")
    table.add_column("ID", style="cyan", no_wrap=True)
    table.add_column("Title", style="bold")
    table.add_column("Author")
    table.add_column("Chapters", justify="right")
    
    for book in books:
        table.add_row(
            book["id"],
            book["title"][:40] + ("..." if len(book["title"]) > 40 else ""),
            book["author"] or "-",
            str(book["total_chapters"]),
        )
    
    console.print()
    console.print(table)


# ---- Library Stats ----

@cli.command()
def stats():
    """Show library statistics and API usage."""
    lib_stats = store.get_total_library_stats()
    api_usage = store.get_daily_api_usage()
    
    # Library Stats Panel
    console.print(Panel(
        f"[bold]Total Books:[/bold] {lib_stats['total_books']}\n"
        f"[bold]Total Chapters:[/bold] {lib_stats['total_chapters']}\n"
        f"[bold]Total Words:[/bold] {lib_stats['total_words']:,}\n"
        f"[bold]Chapters with Audio:[/bold] {lib_stats['total_audio_chapters']}\n"
        f"[bold]Est. Reading Time:[/bold] {lib_stats['total_words'] // 200} minutes",
        title="Library Statistics"
    ))
    
    # API Usage Table
    if api_usage:
        table = Table(title="Today's API Usage (Free Tier Quotas)")
        table.add_column("Model", style="cyan")
        table.add_column("Requests", justify="right")
        table.add_column("Quota", justify="right")
        table.add_column("Status", justify="center")
        
        for usage in api_usage:
            model = usage["model_name"]
            count = usage["request_count"]
            
            # Determine quota based on model type
            if "pro" in model.lower():
                quota = 50
            else:
                quota = 1500
                
            percent = (count / quota) * 100
            if percent >= 100:
                status = "[bold red]Exhausted[/bold red]"
            elif percent >= 80:
                status = "[yellow]Near Limit[/yellow]"
            else:
                status = "[green]Healthy[/green]"
                
            table.add_row(
                model,
                str(count),
                str(quota),
                status
            )
        
        console.print()
        console.print(table)
    else:
        console.print("\n[dim]No API usage recorded for today yet.[/dim]")


# ---- Book Info ----

@cli.command()
@click.argument("book_id")
def info(book_id: str):
    """Show detailed information about a book."""
    book = store.get_book(book_id)
    
    if not book:
        console.print(f"[red]Book not found:[/red] {book_id}")
        return
    
    chapters = store.get_chapters(book_id)
    
    # Book info panel
    console.print(Panel(
        f"[bold]{book['title']}[/bold]\n\n"
        f"Author: {book['author'] or 'Unknown'}\n"
        f"Type: {book['file_type'].upper()}\n"
        f"Chapters: {book['total_chapters']}\n"
        f"Source: {book['file_path']}",
        title=f"Book: {book_id}"
    ))
    
    # Chapters table
    if chapters:
        table = Table(title="Chapters")
        table.add_column("#", style="cyan", justify="right")
        table.add_column("Title")
        table.add_column("Words", justify="right")
        table.add_column("Audio", justify="center")
        
        for ch in chapters:
            has_audio = "Yes" if ch["audio_path"] else "-"
            table.add_row(
                str(ch["chapter_number"]),
                ch["title"][:50] + ("..." if len(ch["title"]) > 50 else ""),
                f"{ch['word_count']:,}",
                has_audio
            )
        
        console.print()
        console.print(table)


# ---- Chat ----

@cli.command()
@click.argument("book_id")
@click.option("--chapter", "-c", type=int, help="Focus on specific chapter")
def chat(book_id: str, chapter: int = None):
    """Interactive chat about a book."""
    book = store.get_book(book_id)
    
    if not book:
        console.print(f"[red]Book not found:[/red] {book_id}")
        return
    
    gemini = get_gemini()
    
    # Load book content
    book_content = store.get_book_content(book_id)
    if not book_content:
        console.print("[red]Book content not found[/red]")
        return
    
    # Build context
    if chapter:
        content = store.get_chapter_content(book_id, chapter)
        if not content:
            console.print(f"[red]Chapter {chapter} not found[/red]")
            return
        context_label = f"Chapter {chapter}"
    else:
        # Use first chunk of full book for context
        all_text = "\n\n".join(
            ch["content"] for ch in book_content.get("chapters", [])
        )
        chunks = chunk_for_context(all_text, max_tokens=50000)
        content = chunks[0] if chunks else ""
        context_label = "Full book"
    
    # Load chat history
    history = store.get_chat_history(book_id)
    
    console.print(Panel(
        f"[bold]{book['title']}[/bold]\n"
        f"Context: {context_label}\n\n"
        "[dim]Type your questions. Use 'quit' or 'exit' to leave.[/dim]",
        title="Chat Mode"
    ))
    
    while True:
        try:
            question = Prompt.ask("\n[cyan]You[/cyan]")
        except (KeyboardInterrupt, EOFError):
            break
        
        if question.lower() in ("quit", "exit", "q"):
            break
        
        if not question.strip():
            continue
        
        # Save user message
        store.add_chat_message(book_id, "user", question)
        
        with console.status("[bold green]Thinking..."):
            try:
                response = gemini.chat(question, content, history)
            except Exception as e:
                console.print(f"[red]Error:[/red] {e}")
                continue
        
        # Save and display response
        store.add_chat_message(book_id, "assistant", response)
        history.append({"role": "user", "message": question})
        history.append({"role": "assistant", "message": response})
        
        console.print(f"\n[green]Assistant:[/green]")
        console.print(Markdown(response))
    
    console.print("\n[dim]Chat ended[/dim]")


# ---- Summarize ----

@cli.command()
@click.argument("book_id")
@click.option("--chapter", "-c", type=int, help="Summarize specific chapter")
@click.option("--style", "-s", type=click.Choice(["concise", "detailed", "bullet"]), default="concise")
def summarize(book_id: str, chapter: int = None, style: str = "concise"):
    """Generate AI summary of a book or chapter."""
    book = store.get_book(book_id)
    
    if not book:
        console.print(f"[red]Book not found:[/red] {book_id}")
        return
    
    gemini = get_gemini()
    
    if chapter:
        content = store.get_chapter_content(book_id, chapter)
        if not content:
            console.print(f"[red]Chapter {chapter} not found[/red]")
            return
        title = f"{book['title']} - Chapter {chapter}"
    else:
        book_content = store.get_book_content(book_id)
        if not book_content:
            console.print("[red]Book content not found[/red]")
            return
        
        # Summarize first portion for long books
        all_text = "\n\n".join(
            ch["content"] for ch in book_content.get("chapters", [])
        )
        chunks = chunk_for_context(all_text, max_tokens=50000)
        content = chunks[0] if chunks else ""
        title = book["title"]
    
    with console.status("[bold green]Generating summary..."):
        try:
            summary = gemini.summarize(content, style)
        except Exception as e:
            console.print(f"[red]Error:[/red] {e}")
            return
    
    console.print(Panel(
        Markdown(summary),
        title=f"Summary: {title}"
    ))


# ---- Extract Insights ----

@cli.command()
@click.argument("book_id")
@click.option("--chapter", "-c", type=int, help="Analyze specific chapter")
def insights(book_id: str, chapter: int = None):
    """Extract key themes, quotes, and insights from a book."""
    book = store.get_book(book_id)
    
    if not book:
        console.print(f"[red]Book not found:[/red] {book_id}")
        return
    
    gemini = get_gemini()
    
    if chapter:
        content = store.get_chapter_content(book_id, chapter)
        if not content:
            console.print(f"[red]Chapter {chapter} not found[/red]")
            return
        title = f"{book['title']} - Chapter {chapter}"
    else:
        book_content = store.get_book_content(book_id)
        if not book_content:
            console.print("[red]Book content not found[/red]")
            return
        
        all_text = "\n\n".join(
            ch["content"] for ch in book_content.get("chapters", [])
        )
        chunks = chunk_for_context(all_text, max_tokens=50000)
        content = chunks[0] if chunks else ""
        title = book["title"]
    
    with console.status("[bold green]Analyzing book..."):
        try:
            result = gemini.extract_insights(content)
        except Exception as e:
            console.print(f"[red]Error:[/red] {e}")
            return
    
    console.print(Panel(
        Markdown(result),
        title=f"Insights: {title}"
    ))


# ---- Audio Generation ----

@cli.command()
@click.argument("book_id")
@click.option("--chapter", "-c", type=int, help="Generate audio for specific chapter")
@click.option("--chapters", type=str, help="Chapter range (e.g., 1-5)")
@click.option("--all", "all_chapters", is_flag=True, help="Generate for all chapters")
@click.option("--voice", "-v", type=click.Choice(TTS_VOICES), default=DEFAULT_VOICE)
@click.option("--force", "-f", is_flag=True, help="Regenerate even if audio exists")
def audio(book_id: str, chapter: int, chapters: str, all_chapters: bool, voice: str, force: bool):
    """Generate audio narration for book chapters."""
    book = store.get_book(book_id)
    
    if not book:
        console.print(f"[red]Book not found:[/red] {book_id}")
        return
    
    gemini = get_gemini()
    book_chapters = store.get_chapters(book_id)
    
    # Determine which chapters to process
    if chapter:
        chapter_nums = [chapter]
    elif chapters:
        try:
            start, end = map(int, chapters.split("-"))
            chapter_nums = list(range(start, end + 1))
        except ValueError:
            console.print("[red]Invalid chapter range. Use format: 1-5[/red]")
            return
    elif all_chapters:
        chapter_nums = [ch["chapter_number"] for ch in book_chapters]
    else:
        console.print("[yellow]Specify --chapter, --chapters, or --all[/yellow]")
        return
    
    DAILY_TTS_QUOTA = 10

    # Look up how many TTS requests have been made today
    api_usage = store.get_daily_api_usage()
    tts_used_today = next(
        (u["request_count"] for u in api_usage if gemini.config.tts_model in u["model_name"]),
        0
    )
    remaining_quota = DAILY_TTS_QUOTA - tts_used_today

    console.print(f"\n[cyan]Generating audio for {len(chapter_nums)} chapter(s)[/cyan]")
    console.print(f"Voice: {voice}")
    console.print(f"[dim]Daily TTS quota: {tts_used_today}/{DAILY_TTS_QUOTA} requests used today ({remaining_quota} remaining)[/dim]")

    if remaining_quota <= 0:
        console.print("[bold red]Daily TTS quota already exhausted.[/bold red]")
        console.print("    [yellow]The free tier allows 10 TTS requests per day. Quota resets tomorrow.[/yellow]")
        return

    # Inform user about Pro model trade-offs
    if "pro" in gemini.config.tts_model.lower():
        console.print("[bold yellow]High-Quality Mode (Pro Model) Active[/bold yellow]")
        console.print("[dim]Each audio chunk will take ~30s to process due to Free Tier limits.[/dim]")

    requests_used_this_run = 0

    for ch_num in chapter_nums:
        # Check if audio exists
        if store.audio_exists(book_id, ch_num) and not force:
            console.print(f"  Chapter {ch_num}: [yellow]Audio exists (use --force to regenerate)[/yellow]")
            continue

        # Get chapter content
        content = store.get_chapter_content(book_id, ch_num)
        if not content:
            console.print(f"  Chapter {ch_num}: [red]Not found[/red]")
            continue

        # Pre-flight budget check
        estimated = gemini.estimate_chunk_count(content)
        current_remaining = remaining_quota - requests_used_this_run
        if estimated > current_remaining:
            console.print(
                f"  Chapter {ch_num}: [bold red]Skipped[/bold red] - needs ~{estimated} requests "
                f"but only {current_remaining} remain today."
            )
            console.print("    [yellow]Process fewer chapters per day or enable billing for higher limits.[/yellow]")
            return

        audio_path = store.get_audio_path(book_id, ch_num)

        with Progress(
            SpinnerColumn(),
            TextColumn("[progress.description]{task.description}"),
            BarColumn(),
            TextColumn("[progress.percentage]{task.percentage:>3.0f}%"),
            console=console
        ) as progress:
            task = progress.add_task(f"Chapter {ch_num}", total=100)

            def update_progress(current, total):
                progress.update(task, completed=int(current / total * 100))

            try:
                audio_chunks = gemini.generate_speech_chunked(
                    content,
                    voice=voice,
                    progress_callback=update_progress,
                    daily_quota=DAILY_TTS_QUOTA,
                    requests_used_today=tts_used_today + requests_used_this_run
                )

                concatenate_audio_chunks(audio_chunks, audio_path)

                requests_used_this_run += estimated
                store.update_chapter_audio(book_id, ch_num, str(audio_path))

                duration = get_audio_duration(audio_path)
                console.print(f"  Chapter {ch_num}: [green]Done[/green] ({format_duration(duration)})")

            except AudioError as e:
                console.print(f"  Chapter {ch_num}: [red]Audio Error - {e}[/red]")
                console.print("    [dim]Tip: Try a shorter chapter or check your connection.[/dim]")

            except RuntimeError as e:
                error_msg = str(e).lower()
                is_daily_quota = (
                    "daily quota exhausted" in error_msg
                    or ("quota" in error_msg and ("per day" in error_msg or "daily" in error_msg or "free_tier" in error_msg))
                )
                if is_daily_quota:
                    console.print(f"  Chapter {ch_num}: [bold red]Daily quota exhausted[/bold red]")
                    console.print("    [yellow]The free tier allows 10 TTS requests per day. Quota resets tomorrow.[/yellow]")
                    console.print("    [dim]Enable billing in Google AI Studio for higher limits.[/dim]")
                    return
                elif "request budget exceeded" in error_msg:
                    console.print(f"  Chapter {ch_num}: [bold red]Skipped - insufficient quota[/bold red]")
                    console.print(f"    [yellow]{e}[/yellow]")
                    return
                else:
                    console.print(f"  Chapter {ch_num}: [red]Error - {e}[/red]")

            except Exception as e:
                console.print(f"  Chapter {ch_num}: [red]Unexpected error - {e}[/red]")


# ---- Play Audio ----

@cli.command()
@click.argument("book_id")
@click.option("--chapter", "-c", type=int, required=True, help="Chapter to play")
def play(book_id: str, chapter: int):
    """Play generated audio for a chapter."""
    book = store.get_book(book_id)
    
    if not book:
        console.print(f"[red]Book not found:[/red] {book_id}")
        return
    
    audio_path = store.get_audio_path(book_id, chapter)
    
    if not audio_path.exists():
        console.print(f"[yellow]No audio for chapter {chapter}.[/yellow]")
        console.print(f"Generate with: [cyan]uv run reader.py audio {book_id} --chapter {chapter}[/cyan]")
        return
    
    duration = get_audio_duration(audio_path)
    
    console.print(Panel(
        f"[bold]{book['title']}[/bold] - Chapter {chapter}\n"
        f"Duration: {format_duration(duration)}",
        title="Now Playing"
    ))
    
    console.print("[dim]Press Ctrl+C to stop[/dim]\n")
    
    try:
        play_audio_blocking(audio_path)
    except KeyboardInterrupt:
        console.print("\n[dim]Playback stopped[/dim]")


# ---- Voices List ----

@cli.command()
def voices():
    """List available TTS voices."""
    console.print("\n[bold]Available TTS Voices:[/bold]\n")
    
    # Display in columns
    cols = 5
    rows = (len(TTS_VOICES) + cols - 1) // cols
    
    for i in range(rows):
        row_voices = TTS_VOICES[i * cols:(i + 1) * cols]
        line = "  ".join(f"{v:15}" for v in row_voices)
        console.print(f"  {line}")
    
    console.print(f"\n[dim]Default voice: {DEFAULT_VOICE}[/dim]")


# ---- Delete Book ----

@cli.command()
@click.argument("book_id")
@click.option("--yes", "-y", is_flag=True, help="Skip confirmation")
def delete(book_id: str, yes: bool):
    """Delete a book from your library."""
    book = store.get_book(book_id)
    
    if not book:
        console.print(f"[red]Book not found:[/red] {book_id}")
        return
    
    if not yes:
        confirm = Prompt.ask(
            f"Delete '[bold]{book['title']}[/bold]'?",
            choices=["y", "n"],
            default="n"
        )
        if confirm != "y":
            console.print("[dim]Cancelled[/dim]")
            return
    
    store.delete_book(book_id)
    console.print(f"[green]Deleted:[/green] {book['title']}")


# ---- Export Chat ----

@cli.command("export-chat")
@click.argument("book_id")
@click.option("--output", "-o", type=click.Path(), help="Output file path")
def export_chat(book_id: str, output: str = None):
    """Export chat history for a book."""
    book = store.get_book(book_id)
    
    if not book:
        console.print(f"[red]Book not found:[/red] {book_id}")
        return
    
    history = store.get_chat_history(book_id)
    
    if not history:
        console.print("[yellow]No chat history for this book[/yellow]")
        return
    
    # Format chat
    lines = [f"Chat History: {book['title']}", "=" * 50, ""]
    
    for msg in history:
        role = "You" if msg["role"] == "user" else "Assistant"
        lines.append(f"{role}:")
        lines.append(msg["message"])
        lines.append("")
    
    content = "\n".join(lines)
    
    if output:
        output_path = Path(output)
        output_path.write_text(content)
        console.print(f"[green]Exported to:[/green] {output_path}")
    else:
        console.print(content)


if __name__ == "__main__":
    cli()
