import asyncio
import os
import asyncpg
from dotenv import load_dotenv

async def create_tables():
    load_dotenv()
    url = os.getenv("DATABASE_URL")
    print(f"Conectando ao banco...")
    try:
        conn = await asyncpg.connect(url)
        print("Conectado com sucesso!")
        
        ddl = """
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

        -- Movimentações
        CREATE TABLE IF NOT EXISTS movements (
            id            TEXT PRIMARY KEY,
            type          TEXT NOT NULL CHECK (type IN ('entry','exit','return')),
            sub_type      TEXT,
            material_id   TEXT NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
            quantity      NUMERIC NOT NULL,
            value         NUMERIC DEFAULT 0,
            pep           TEXT,
            supplier      TEXT,
            requester     TEXT,
            document_ref  TEXT,
            obs           TEXT,
            date_needed   DATE,
            condition     TEXT,
            reason        TEXT,
            created_at    TIMESTAMPTZ NOT NULL DEFAULT NOW()
        );
        CREATE INDEX IF NOT EXISTS idx_movements_material ON movements(material_id);
        CREATE INDEX IF NOT EXISTS idx_movements_pep ON movements(pep);

        -- Alocações PEP
        CREATE TABLE IF NOT EXISTS pep_allocations (
            id          TEXT PRIMARY KEY,
            pep         TEXT NOT NULL,
            material_id TEXT NOT NULL REFERENCES materials(id) ON DELETE CASCADE,
            quantity    NUMERIC NOT NULL DEFAULT 0,
            updated_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
            UNIQUE (pep, material_id)
        );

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

        -- Sucata: BEGs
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

        -- Sucata: itens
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

        -- Sucata: certificados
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
        
        await conn.execute(ddl)
        print("Tabelas criadas com sucesso!")
        await conn.close()
    except Exception as e:
        print(f"Erro ao criar tabelas: {e}")

if __name__ == "__main__":
    asyncio.run(create_tables())
