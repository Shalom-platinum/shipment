# Offshore AI-Powered Troubleshooting System for Marine Vessels

A fully offline, local RAG (Retrieval-Augmented Generation) system that lets onboard engineers query technical PDF manuals using natural language — with **no internet required**.

## Architecture

```
┌──────────────┐     ┌──────────────┐     ┌─────────────────────┐
│  PDF Manuals │────▶│  Ingestion   │────▶│  SQL Server 2025    │
│  (Technical) │     │  Pipeline    │     │  (Vectors + Text)   │
└──────────────┘     └──────────────┘     └─────────┬───────────┘
                                                    │
                     ┌──────────────┐               │  vector search
                     │  Chainlit UI │◀──────────────┤
                     │  (Browser)   │               │
                     └──────┬───────┘     ┌─────────▼───────────┐
                            │             │  RAG Agent           │
                            └────────────▶│  (Agent Framework +  │
                                          │   Ollama LLM)        │
                                          └──────────────────────┘
```

| Component | Technology |
|---|---|
| LLM Runtime | Ollama (local) |
| LLM Model | Llama 3.2:3b (configurable) |
| Embeddings | nomic-embed-text (configurable) |
| Orchestration | Microsoft Agent Framework (`agent-framework-ollama`) |
| Vector DB | SQL Server 2025 (native `VECTOR` type) |
| Chat UI | Chainlit |
| Language | Python 3.11+ |

---

## Project Structure

```
shipment/
├── .env.example            # Configuration template
├── .env                    # Active configuration (git-ignored)
├── requirements.txt        # Python dependencies
├── app.py                  # Chainlit chat UI entry point
│
├── config/
│   └── settings.py         # Central config loader
│
├── database/
│   ├── schema.sql          # SQL Server 2025 table definitions
│   └── db_manager.py       # DB connection & vector search
│
├── ingestion/
│   ├── pdf_parser.py       # PDF text extraction (PyMuPDF)
│   ├── chunker.py          # Text chunking (RecursiveCharacterTextSplitter)
│   ├── embedder.py         # Embedding generation (Ollama)
│   └── ingest.py           # Orchestrator + CLI entry point
│
├── agent/
│   └── rag_agent.py        # RAG agent (Agent Framework + Ollama)
│
└── manuals/                # Drop PDF manuals here for ingestion
```

---

## Prerequisites

1. **Python 3.11+**
2. **Ollama** — Install from [ollama.com](https://ollama.com)
3. **SQL Server 2025** — With native vector support enabled
4. **ODBC Driver 18 for SQL Server**

---

## Setup

### 1. Clone & create virtual environment

```bash
cd shipment
python -m venv .venv
.venv\Scripts\activate        # Windows
# source .venv/bin/activate   # Linux/macOS

pip install -r requirements.txt
```

### 2. Pull Ollama models

```bash
ollama pull llama3.2:3b
ollama pull nomic-embed-text
```

### 3. Configure environment

Copy `.env.example` to `.env` and edit as needed:

```bash
copy .env.example .env
```

Key settings:
- `OLLAMA_MODEL_ID` — Switch LLM model (e.g. `mistral:7b`, `phi3:mini`)
- `EMBEDDING_MODEL_ID` — Switch embedding model (e.g. `all-minilm:l6-v2`)
- `DB_SERVER` — Your SQL Server instance name

### 4. Create the database

Run the schema script against your SQL Server instance:

```bash
sqlcmd -S localhost -i database/schema.sql
```

### 5. Ingest PDF manuals

Place your PDF files in the `manuals/` directory, then run:

```bash
# Ingest all PDFs in a directory
python -m ingestion.ingest --pdf-dir ./manuals

# Or ingest a single PDF
python -m ingestion.ingest --pdf ./manuals/engine_manual.pdf
```

The pipeline will:
- Extract text from each page
- Split into ~500-character overlapping chunks
- Generate embeddings via Ollama
- Store everything in SQL Server with vector indexing
- Skip files that have already been ingested (SHA-256 dedup)

### 6. Start the chat UI

```bash
chainlit run app.py --host 0.0.0.0 --port 8000
```

Open `http://localhost:8000` in a browser.

---

## Switching Models

All models are configured via environment variables — no code changes needed:

```ini
# .env — swap to Mistral 7B
OLLAMA_MODEL_ID=mistral:7b

# .env — swap to a different embedding model
EMBEDDING_MODEL_ID=all-minilm:l6-v2
```

After changing the embedding model, you'll need to **re-ingest** your PDFs so the new embeddings are stored. Delete existing data or use a fresh database.

---

## Port Synchronisation Cycle

When the vessel reaches port with internet access:

1. **Outbound sync** — Export chat logs and usage analytics for shore-side review
2. **Inbound sync** — Import updated PDF manuals, pull newer Ollama model weights, apply system updates
3. The `sync_log` table tracks all synchronisation events

---

## How It Works

1. **User asks a question** via the Chainlit chat interface
2. The question is **embedded** using the configured Ollama embedding model
3. SQL Server 2025 performs a **vector similarity search** (`VECTOR_DISTANCE`) against stored document chunks
4. The top-K most relevant passages are retrieved with source metadata
5. The passages + question are sent to the **local Ollama LLM** via the Microsoft Agent Framework
6. The LLM generates a **grounded answer** citing specific documents and page numbers
7. The answer streams back to the user with source citations displayed alongside

---

## License

Internal use — Reliance Info Systems.
