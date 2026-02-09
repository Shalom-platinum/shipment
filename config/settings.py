"""
Central configuration loader for the Offshore AI Troubleshooting System.

All model IDs and connection settings are loaded from environment variables
so you can switch LLM or embedding models by simply editing the .env file.
"""

import os
from dotenv import load_dotenv

load_dotenv()


# =============================================================================
# Ollama / LLM Settings
# =============================================================================
OLLAMA_HOST: str = os.getenv("OLLAMA_HOST", "http://localhost:11434")
OLLAMA_MODEL_ID: str = os.getenv("OLLAMA_MODEL_ID", "llama3.2:3b")

# =============================================================================
# Embedding Model Settings
# =============================================================================
EMBEDDING_MODEL_ID: str = os.getenv("EMBEDDING_MODEL_ID", "nomic-embed-text")

# =============================================================================
# SQL Server Database Settings
# =============================================================================
DB_SERVER: str = os.getenv("DB_SERVER", "localhost")
DB_NAME: str = os.getenv("DB_NAME", "ShipmentAI")
DB_DRIVER: str = os.getenv("DB_DRIVER", "{ODBC Driver 18 for SQL Server}")
DB_TRUSTED_CONNECTION: str = os.getenv("DB_TRUSTED_CONNECTION", "yes")
DB_USERNAME: str = os.getenv("DB_USERNAME", "")
DB_PASSWORD: str = os.getenv("DB_PASSWORD", "")


def get_connection_string() -> str:
    """Build a pyodbc connection string from environment variables."""
    if DB_TRUSTED_CONNECTION.lower() == "yes":
        return (
            f"DRIVER={DB_DRIVER};"
            f"SERVER={DB_SERVER};"
            f"DATABASE={DB_NAME};"
            f"Trusted_Connection=yes;"
            f"TrustServerCertificate=yes;"
        )
    return (
        f"DRIVER={DB_DRIVER};"
        f"SERVER={DB_SERVER};"
        f"DATABASE={DB_NAME};"
        f"UID={DB_USERNAME};"
        f"PWD={DB_PASSWORD};"
        f"TrustServerCertificate=yes;"
    )


# =============================================================================
# RAG Settings
# =============================================================================
CHUNK_SIZE: int = int(os.getenv("CHUNK_SIZE", "500"))
CHUNK_OVERLAP: int = int(os.getenv("CHUNK_OVERLAP", "50"))
TOP_K_RESULTS: int = int(os.getenv("TOP_K_RESULTS", "5"))

# =============================================================================
# Application Settings
# =============================================================================
APP_HOST: str = os.getenv("APP_HOST", "0.0.0.0")
APP_PORT: int = int(os.getenv("APP_PORT", "8000"))
