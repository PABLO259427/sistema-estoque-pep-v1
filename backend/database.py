"""
Conexão com PostgreSQL via asyncpg.
A URL de conexão vem da variável de ambiente DATABASE_URL.

Exemplo (Supabase):
  DATABASE_URL=postgresql://postgres:<senha>@db.<project>.supabase.co:5432/postgres
"""

import os
import asyncpg
from typing import AsyncGenerator

_pool: asyncpg.Pool | None = None


async def get_pool() -> asyncpg.Pool:
    global _pool
    if _pool is None:
        url = os.environ["DATABASE_URL"]
        _pool = await asyncpg.create_pool(url, min_size=2, max_size=10, command_timeout=30)
    return _pool


async def get_db() -> AsyncGenerator[asyncpg.Connection, None]:
    pool = await get_pool()
    async with pool.acquire() as conn:
        yield conn


async def init_db():
    """Cria as tabelas se não existirem."""
    pool = await get_pool()
    async with pool.acquire() as conn:
        await conn.execute(DDL)


# ─── DDL ──────────────────────────────────────────────────────────────────────

DDL = """
-- Materiais
CREATE TABLE IF NOT EXISTS materials (
    id          TEXT PRIMARY KEY,
    code        TEXT NOT NULL UNIQUE,
    description TEXT NOT NULL,
    unit        TEXT NOT NULL DEFAULT 'UN',
    min_stock   NUMERIC NOT NULL DEFAULT 0,
    image_url   TEXT,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Movimentações (entradas, saídas, devoluções, ajustes)
CREATE TABLE IF NOT EXISTS movements (
    id            TEXT PRIMARY KEY,
    type          TEXT NOT NULL CHECK (type IN ('entry','exit','return')),
    sub_type      TEXT,   -- 'supplier', 'return', 'adjustment'
    material_id   TEXT NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
    quantity      NUMERIC NOT NULL,
    value         NUMERIC DEFAULT 0,
    pep           TEXT,
    supplier      TEXT,
    requester     TEXT,
    document_ref  TEXT,
    obs           TEXT,
    date_needed   DATE,
    condition     TEXT,   -- 'novo','usado','danificado'
    reason        TEXT,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_movements_material ON movements(material_id);
CREATE INDEX IF NOT EXISTS idx_movements_pep ON movements(pep);
CREATE INDEX IF NOT EXISTS idx_movements_date ON movements(created_at);

-- Alocações PEP (saldo por PEP×material)
CREATE TABLE IF NOT EXISTS pep_allocations (
    id          TEXT PRIMARY KEY,
    pep         TEXT NOT NULL,
    material_id TEXT NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
    quantity    NUMERIC NOT NULL DEFAULT 0,
    updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (pep, material_id)
);
CREATE INDEX IF NOT EXISTS idx_pep_alloc_pep ON pep_allocations(pep);

-- Controle de Expedição
CREATE TABLE IF NOT EXISTS expedicao (
    id              TEXT PRIMARY KEY,
    pep             TEXT NOT NULL,
    solicitante     TEXT,
    status          TEXT NOT NULL DEFAULT 'programado'
                    CHECK (status IN ('programado','separado','conferido','expedido','devolvido')),
    obs             TEXT,
    dt_programacao  TIMESTAMPTZ,
    dt_separacao    TIMESTAMPTZ,
    dt_conferencia  TIMESTAMPTZ,
    dt_expedicao    TIMESTAMPTZ,
    criado_em       TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_exp_status ON expedicao(status);

-- Sucata: BEGs (lotes)
CREATE TABLE IF NOT EXISTS sucata_entries (
    id                  TEXT PRIMARY KEY,
    beg_code            TEXT NOT NULL,
    origin              TEXT,
    document_ref        TEXT,
    obs                 TEXT,
    source_movement_type TEXT,
    source_pep          TEXT,
    sold_certificate_id TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Sucata: itens dentro de cada BEG
CREATE TABLE IF NOT EXISTS sucata_items (
    id                  TEXT PRIMARY KEY,
    entry_id            TEXT NOT NULL REFERENCES sucata_entries(id) ON DELETE CASCADE,
    material_id         TEXT REFERENCES materials(id) ON DELETE SET NULL,
    weight_kg           NUMERIC NOT NULL,
    meters              NUMERIC,
    measurement_mode    TEXT DEFAULT 'kg',
    factor_kg_per_meter NUMERIC,
    obs                 TEXT,
    source_pep          TEXT,
    source_quantity     NUMERIC,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Sucata: certificados de baixa
CREATE TABLE IF NOT EXISTS sucata_certificates (
    id              TEXT PRIMARY KEY,
    buyer_name      TEXT NOT NULL,
    buyer_document  TEXT,
    buyer_company   TEXT,
    driver_name     TEXT NOT NULL,
    truck_plate     TEXT NOT NULL,
    obs             TEXT,
    report_unit_mode TEXT DEFAULT 'both',
    total_weight_kg NUMERIC NOT NULL,
    beg_codes       TEXT[],
    entry_ids       TEXT[],
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Transformadores
CREATE TABLE IF NOT EXISTS transformadores (
    id          TEXT PRIMARY KEY,
    codigo      TEXT NOT NULL,
    serie       TEXT NOT NULL,
    descricao   TEXT NOT NULL,
    local       TEXT,
    situacao    TEXT DEFAULT 'intacto',
    nota_fiscal TEXT,
    image_url   TEXT,
    data_hora   TIMESTAMPTZ,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- Movimentações de transformadores
CREATE TABLE IF NOT EXISTS mov_transformadores (
    id                TEXT PRIMARY KEY,
    transformador_id  TEXT NOT NULL REFERENCES transformadores(id) ON DELETE CASCADE,
    tipo              TEXT NOT NULL CHECK (tipo IN ('entrada','saida','retorno')),
    de                TEXT,
    para              TEXT,
    obs               TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""
