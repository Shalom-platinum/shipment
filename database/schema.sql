/*
  Offshore AI Troubleshooting System – SQL Server 2025 Schema
  ============================================================
  Uses SQL Server 2025 native VECTOR data type for embedding storage
  and VECTOR_DISTANCE() for similarity search.

  Run this script once against the target SQL Server instance to
  create the database and required tables.
*/

-- Create database if it does not exist
IF NOT EXISTS (SELECT name FROM sys.databases WHERE name = N'ShipmentAI')
BEGIN
    CREATE DATABASE [ShipmentAI];
END
GO

USE [ShipmentAI];
GO

-- =============================================================================
-- documents: one row per ingested PDF / manual
-- =============================================================================
IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'documents')
BEGIN
    CREATE TABLE documents (
        id          INT IDENTITY(1,1) PRIMARY KEY,
        filename    NVARCHAR(500)   NOT NULL,
        title       NVARCHAR(1000)  NULL,
        ingested_at DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),
        page_count  INT             NULL,
        file_hash   NVARCHAR(64)    NULL,          -- SHA-256 to skip re-ingestion
        CONSTRAINT UQ_documents_hash UNIQUE (file_hash)
    );
END
GO

-- =============================================================================
-- chunks: text chunks with their vector embeddings
-- =============================================================================
IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'chunks')
BEGIN
    CREATE TABLE chunks (
        id              INT IDENTITY(1,1) PRIMARY KEY,
        document_id     INT             NOT NULL,
        chunk_index     INT             NOT NULL,      -- ordering within document
        content         NVARCHAR(MAX)   NOT NULL,      -- raw chunk text
        page_numbers    NVARCHAR(200)   NULL,          -- e.g. "12-14"
        embedding       VECTOR(768)     NOT NULL,      -- nomic-embed-text = 768 dims
        created_at      DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME(),

        CONSTRAINT FK_chunks_document FOREIGN KEY (document_id)
            REFERENCES documents(id) ON DELETE CASCADE
    );

    -- Index for fast vector similarity search
    CREATE INDEX IX_chunks_embedding
        ON chunks(embedding)
        WITH (ONLINE = ON);
END
GO

-- =============================================================================
-- sync_log: tracks synchronisation events for port-side updates
-- =============================================================================
IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'sync_log')
BEGIN
    CREATE TABLE sync_log (
        id          INT IDENTITY(1,1) PRIMARY KEY,
        sync_type   NVARCHAR(50)  NOT NULL,     -- 'INBOUND' | 'OUTBOUND'
        status      NVARCHAR(50)  NOT NULL,     -- 'SUCCESS' | 'FAILED'
        details     NVARCHAR(MAX) NULL,
        synced_at   DATETIME2     NOT NULL DEFAULT SYSUTCDATETIME()
    );
END
GO

-- =============================================================================
-- chat_history: optional – keeps conversation logs for analysis at port
-- =============================================================================
IF NOT EXISTS (SELECT * FROM sys.tables WHERE name = 'chat_history')
BEGIN
    CREATE TABLE chat_history (
        id              INT IDENTITY(1,1) PRIMARY KEY,
        session_id      NVARCHAR(100)   NOT NULL,
        role            NVARCHAR(20)    NOT NULL,   -- 'user' | 'assistant'
        content         NVARCHAR(MAX)   NOT NULL,
        created_at      DATETIME2       NOT NULL DEFAULT SYSUTCDATETIME()
    );
END
GO

PRINT 'Schema creation complete.';
GO
