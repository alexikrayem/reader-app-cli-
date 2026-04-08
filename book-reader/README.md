# Book Reader CLI

A command-line tool for reading EPUB and PDF books with AI-powered features using Google's Gemini API. Get summaries, chat about your books, extract insights, and generate high-quality text-to-speech narration.

## Features

- **Multi-format support**: Import EPUB and PDF files with automatic chapter detection
- **AI-powered chat**: Ask questions about your books and get contextual answers
- **Smart summaries**: Generate concise or detailed summaries of chapters or entire books
- **Key insights extraction**: Pull out themes, memorable quotes, and main ideas
- **Text-to-speech**: Convert chapters to audio with 30 different voice options
- **Local storage**: All books, audio, and chat history saved locally
- **Search**: Find books by title or author

## Requirements

- Python 3.11+
- [uv](https://docs.astral.sh/uv/) package manager
- Google AI Studio API key (free tier available)

## Installation

1. **Clone or download** this project to your machine

2. **Navigate to the book-reader directory**:
   ```bash
   cd scripts/book-reader
   ```

3. **Get a free Google AI API key**:
   - Visit [Google AI Studio](https://aistudio.google.com/apikey)
   - Click "Create API Key"
   - Copy the key

4. **Set the environment variable**:
   ```bash
   # Linux/macOS
   export GEMINI_API_KEY="your-api-key-here"
   
   # Windows (PowerShell)
   $env:GEMINI_API_KEY="your-api-key-here"
   
   # Windows (Command Prompt)
   set GEMINI_API_KEY=your-api-key-here
   ```

   For permanent setup, add to your shell profile (`~/.bashrc`, `~/.zshrc`, etc.):
   ```bash
   export GEMINI_API_KEY="your-api-key-here"
   ```

5. **Run any command** - dependencies install automatically:
   ```bash
   uv run reader.py list
   ```

## Commands

### Library Management

#### Add a book
```bash
uv run reader.py add /path/to/book.epub
uv run reader.py add /path/to/book.pdf
```
Imports a book, extracts chapters, and assigns a unique ID.

#### List all books
```bash
uv run reader.py list
```
Shows all books in your library with IDs, titles, authors, and chapter counts.

#### Search books
```bash
uv run reader.py search "search term"
```
Search by title or author name.

#### Book details
```bash
uv run reader.py info <book_id>
```
Shows detailed information about a book including all chapters.

#### Library statistics
```bash
uv run reader.py stats
```
Shows total books, chapters, words, and audio coverage.

#### Delete a book
```bash
uv run reader.py delete <book_id>
```
Removes a book and all associated data (with confirmation).

### AI Features

#### Chat with a book
```bash
# Chat about the entire book
uv run reader.py chat <book_id>

# Chat about a specific chapter
uv run reader.py chat <book_id> --chapter 3
```
Interactive Q&A session. Type your questions and get AI-powered answers based on the book content. Type `quit` or `exit` to end.

#### Summarize
```bash
# Summarize entire book
uv run reader.py summarize <book_id>

# Summarize specific chapter
uv run reader.py summarize <book_id> --chapter 5

# Different summary styles
uv run reader.py summarize <book_id> --style brief      # Short summary
uv run reader.py summarize <book_id> --style detailed   # Comprehensive
uv run reader.py summarize <book_id> --style bullet     # Bullet points
```

#### Extract insights
```bash
# Insights from entire book
uv run reader.py insights <book_id>

# Insights from specific chapter
uv run reader.py insights <book_id> --chapter 2
```
Extracts key themes, memorable quotes, main arguments, and takeaways.

### Audio (Text-to-Speech)

#### List available voices
```bash
uv run reader.py voices
```
Shows all 30 available TTS voices.

#### Generate audio
```bash
# Generate audio for a specific chapter
uv run reader.py audio <book_id> --chapter 3

# Generate audio for all chapters
uv run reader.py audio <book_id> --all

# Use a specific voice
uv run reader.py audio <book_id> --chapter 1 --voice Zephyr

# Add style instructions
uv run reader.py audio <book_id> --chapter 1 --style "Read slowly and dramatically"
```

#### Play audio
```bash
# Play specific chapter
uv run reader.py play <book_id> --chapter 3

# Play all chapters sequentially
uv run reader.py play <book_id> --all
```

### Data Export

#### Export chat history
```bash
uv run reader.py export-chat <book_id>
uv run reader.py export-chat <book_id> --output my-notes.md
```
Exports all Q&A conversations to a Markdown file.

## Available TTS Voices

| Voice | Voice | Voice |
|-------|-------|-------|
| Zephyr | Puck | Charon |
| Kore (default) | Fenrir | Leda |
| Orus | Aoede | Callirrhoe |
| Autonoe | Enceladus | Iapetus |
| Umbriel | Algieba | Despina |
| Erinome | Algenib | Rasalgethi |
| Laomedeia | Achernar | Alnilam |
| Schedar | Gacrux | Pulcherrima |
| Achird | Zubenelgenubi | Vindemiatrix |
| Sadachbia | Sadaltager | Sulafat |

## Data Storage

All data is stored locally in `~/.book-reader/`:

```
~/.book-reader/
├── books.db          # SQLite database (metadata, chat history)
├── books/            # Extracted book content (JSON)
│   └── <book_id>.json
└── audio/            # Generated audio files (WAV)
    └── <book_id>/
        ├── chapter_1.wav
        ├── chapter_2.wav
        └── ...
```

## API Limits (Free Tier)

Google AI Studio free tier includes:
- **Gemini 2.5 Flash**: 500 requests/day, 1M tokens/day
- **Gemini TTS**: Limited requests (varies)

The tool includes automatic rate limiting and retry logic with exponential backoff. If you hit rate limits:
- Wait a few minutes and try again
- Consider processing fewer chapters at once
- Upgrade to paid tier for higher limits

## Examples

### Complete workflow example

```bash
# 1. Add a book
uv run reader.py add ~/Downloads/moby-dick.epub
# Output: Added: Moby Dick (ID: a1b2c3d4)

# 2. View book info
uv run reader.py info a1b2c3d4

# 3. Get a summary
uv run reader.py summarize a1b2c3d4 --style bullet

# 4. Chat about it
uv run reader.py chat a1b2c3d4
# > What is the main theme of the book?
# > Who is Captain Ahab?
# > quit

# 5. Generate audio for chapter 1
uv run reader.py audio a1b2c3d4 --chapter 1 --voice Charon

# 6. Listen to it
uv run reader.py play a1b2c3d4 --chapter 1
```

### Batch audio generation

```bash
# Generate audio for all chapters (with progress)
uv run reader.py audio a1b2c3d4 --all --voice Kore

# This may take a while for long books
# Progress is saved - you can resume if interrupted
```

## Troubleshooting

### "GEMINI_API_KEY environment variable is required"
Set your API key as described in the Installation section.

### "Rate limit exceeded" or "Quota exceeded"
- Wait a few minutes before retrying
- The free tier has daily limits
- Audio generation uses more quota than text

### "No chapters found" when adding a book
- Some PDFs don't have a table of contents - chapters are detected by page count
- Some EPUBs have non-standard structure

### Audio playback not working
- Linux: Install `aplay` (usually pre-installed)
- macOS: Uses built-in `afplay`
- Windows: Uses built-in audio player
- Alternative: Audio files are saved as WAV in `~/.book-reader/audio/`

### Book content not extracting properly
- Scanned PDFs (images) won't work - text must be selectable
- DRM-protected files cannot be processed
- Some complex layouts may lose formatting

## Technical Details

- **EPUB parsing**: Uses `ebooklib` with BeautifulSoup for HTML content
- **PDF parsing**: Uses `PyMuPDF` (fitz) for text extraction
- **AI model**: Gemini 2.5 Flash for text, Gemini 2.5 Flash Preview TTS for audio
- **Audio format**: WAV, 24kHz, 16-bit PCM, mono
- **Database**: SQLite with JSON content files

## License

MIT License - feel free to use and modify.
