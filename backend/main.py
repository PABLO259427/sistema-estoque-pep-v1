"""
Sistema de Controle de Estoque PEP — Backend FastAPI
Banco de dados: PostgreSQL via Supabase
Storage de imagens: Supabase Storage
"""

from fastapi import FastAPI, HTTPException, UploadFile, File, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from contextlib import asynccontextmanager
import os
import uuid
import httpx
from datetime import datetime
from typing import Optional
from pydantic import BaseModel
from dotenv import load_dotenv

# Carregar variáveis de ambiente do arquivo .env
load_dotenv()

from database import get_db, init_db
from models import (
    Material, MaterialCreate, MaterialUpdate,
    Movement, MovementCreate,
    ExpedicaoCreate, ExpedicaoUpdate,
    SucataEntryCreate,
    SucataCertificateCreate,
    Transformador, TransformadorCreate,
    MovTransformador, MovTransformadorCreate,
    PepAllocation,
)
from storage import upload_image, delete_image

# ─── Startup ──────────────────────────────────────────────────────────────────

@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    yield

app = FastAPI(
    title="Estoque PEP API",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],          # Em produção, use o domínio exato do frontend
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ─── Health ───────────────────────────────────────────────────────────────────

@app.get("/health")
async def health():
    return {"status": "ok", "ts": datetime.utcnow().isoformat()}

# ═════════════════════════════════════════════════════════════════════════════
# MATERIAIS
# ═════════════════════════════════════════════════════════════════════════════

@app.get("/materials")
async def list_materials(db=Depends(get_db)):
    rows = await db.fetch("SELECT * FROM materials ORDER BY code")
    return [dict(r) for r in rows]


@app.post("/materials", status_code=201)
async def create_material(body: MaterialCreate, db=Depends(get_db)):
    # Verificar duplicidade de código
    exists = await db.fetchrow("SELECT id FROM materials WHERE code = $1", body.code.upper())
    if exists:
        raise HTTPException(400, f"Código '{body.code}' já cadastrado.")
    row = await db.fetchrow(
        """
        INSERT INTO materials (id, code, description, unit, min_stock, image_url, created_at)
        VALUES ($1,$2,$3,$4,$5,$6,NOW())
        RETURNING *
        """,
        str(uuid.uuid4()), body.code.upper(), body.description,
        body.unit, body.min_stock, body.image_url,
    )
    return dict(row)


@app.put("/materials/{mid}")
async def update_material(mid: str, body: MaterialUpdate, db=Depends(get_db)):
    row = await db.fetchrow(
        """
        UPDATE materials
        SET description=$1, unit=$2, min_stock=$3, image_url=COALESCE($4, image_url)
        WHERE id=$5 RETURNING *
        """,
        body.description, body.unit, body.min_stock, body.image_url, mid,
    )
    if not row:
        raise HTTPException(404, "Material não encontrado.")
    return dict(row)


@app.delete("/materials/{mid}")
async def delete_material(mid: str, db=Depends(get_db)):
    row = await db.fetchrow("SELECT image_url FROM materials WHERE id=$1", mid)
    if not row:
        raise HTTPException(404, "Material não encontrado.")
    if row["image_url"]:
        await delete_image(row["image_url"])
    await db.execute("DELETE FROM materials WHERE id=$1", mid)
    return {"deleted": mid}


# ─── Upload de foto do material ───────────────────────────────────────────────

@app.post("/materials/{mid}/image")
async def upload_material_image(mid: str, file: UploadFile = File(...), db=Depends(get_db)):
    """Faz upload da foto para Supabase Storage e salva a URL no material."""
    row = await db.fetchrow("SELECT id, image_url FROM materials WHERE id=$1", mid)
    if not row:
        raise HTTPException(404, "Material não encontrado.")
    # Remover imagem antiga (se houver)
    if row["image_url"]:
        await delete_image(row["image_url"])
    content = await file.read()
    url = await upload_image(content, file.filename or "photo.jpg", folder="materials")
    await db.execute("UPDATE materials SET image_url=$1 WHERE id=$2", url, mid)
    return {"image_url": url}


# ═════════════════════════════════════════════════════════════════════════════
# MOVIMENTAÇÕES (Entrada / Saída / Devolução / Ajuste)
# ═════════════════════════════════════════════════════════════════════════════

@app.get("/movements")
async def list_movements(
    material_id: Optional[str] = None,
    pep: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    db=Depends(get_db),
):
    filters, params = [], []
    if material_id:
        params.append(material_id); filters.append(f"material_id=${len(params)}")
    if pep:
        params.append(pep); filters.append(f"pep=${len(params)}")
    if date_from:
        params.append(date_from); filters.append(f"created_at::date >= ${len(params)}::date")
    if date_to:
        params.append(date_to); filters.append(f"created_at::date <= ${len(params)}::date")
    where = ("WHERE " + " AND ".join(filters)) if filters else ""
    rows = await db.fetch(f"SELECT * FROM movements {where} ORDER BY created_at DESC", *params)
    return [dict(r) for r in rows]


@app.post("/movements", status_code=201)
async def create_movement(body: MovementCreate, db=Depends(get_db)):
    async with db.transaction():
        # Calcular estoque atual
        stock_row = await db.fetchrow(
            """
            SELECT COALESCE(SUM(CASE WHEN type IN ('entry','return') THEN quantity ELSE -quantity END), 0) AS stock
            FROM movements WHERE material_id=$1
            """,
            body.material_id,
        )
        current_stock = float(stock_row["stock"])

        if body.type == "exit":
            if body.quantity > current_stock:
                raise HTTPException(400, f"Estoque insuficiente ({current_stock} disponíveis).")
            # Atualizar alocação PEP
            if body.pep:
                await db.execute(
                    """
                    INSERT INTO pep_allocations (id, pep, material_id, quantity, updated_at)
                    VALUES ($1,$2,$3,$4,NOW())
                    ON CONFLICT (pep, material_id)
                    DO UPDATE SET quantity = pep_allocations.quantity + $4, updated_at=NOW()
                    """,
                    str(uuid.uuid4()), body.pep, body.material_id, body.quantity,
                )

        if body.type in ("return", "entry") and body.sub_type == "return" and body.pep:
            alloc = await db.fetchrow(
                "SELECT quantity FROM pep_allocations WHERE pep=$1 AND material_id=$2",
                body.pep, body.material_id,
            )
            if not alloc or body.quantity > float(alloc["quantity"]):
                raise HTTPException(400, "Quantidade superior à alocação do PEP.")
            new_qty = float(alloc["quantity"]) - body.quantity
            if new_qty <= 0:
                await db.execute(
                    "DELETE FROM pep_allocations WHERE pep=$1 AND material_id=$2",
                    body.pep, body.material_id,
                )
            else:
                await db.execute(
                    "UPDATE pep_allocations SET quantity=$1, updated_at=NOW() WHERE pep=$2 AND material_id=$3",
                    new_qty, body.pep, body.material_id,
                )

        row = await db.fetchrow(
            """
            INSERT INTO movements
              (id, type, sub_type, material_id, quantity, value, pep, supplier,
               requester, document_ref, obs, date_needed, condition, reason, created_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13,$14,NOW())
            RETURNING *
            """,
            str(uuid.uuid4()), body.type, body.sub_type, body.material_id,
            body.quantity, body.value, body.pep, body.supplier,
            body.requester, body.document_ref, body.obs,
            body.date_needed, body.condition, body.reason,
        )
    return dict(row)


@app.delete("/movements/{mid}")
async def delete_movement(mid: str, db=Depends(get_db)):
    mov = await db.fetchrow("SELECT * FROM movements WHERE id=$1", mid)
    if not mov:
        raise HTTPException(404, "Movimentação não encontrada.")
    async with db.transaction():
        # Reverter alocação PEP se necessário
        if mov["type"] == "exit" and mov["pep"]:
            await db.execute(
                """
                UPDATE pep_allocations SET quantity = quantity - $1, updated_at=NOW()
                WHERE pep=$2 AND material_id=$3
                """,
                mov["quantity"], mov["pep"], mov["material_id"],
            )
            await db.execute(
                "DELETE FROM pep_allocations WHERE pep=$1 AND material_id=$2 AND quantity <= 0",
                mov["pep"], mov["material_id"],
            )
        if mov["type"] in ("return",) and mov["pep"]:
            await db.execute(
                """
                INSERT INTO pep_allocations (id, pep, material_id, quantity, updated_at)
                VALUES ($1,$2,$3,$4,NOW())
                ON CONFLICT (pep, material_id)
                DO UPDATE SET quantity = pep_allocations.quantity + $4, updated_at=NOW()
                """,
                str(uuid.uuid4()), mov["pep"], mov["material_id"], mov["quantity"],
            )
        await db.execute("DELETE FROM movements WHERE id=$1", mid)
    return {"deleted": mid}


# ─── Estoque atual ────────────────────────────────────────────────────────────

@app.get("/stock")
async def get_stock(db=Depends(get_db)):
    """Retorna saldo físico de todos os materiais."""
    rows = await db.fetch(
        """
        SELECT m.id, m.code, m.description, m.unit, m.min_stock, m.image_url,
               COALESCE(SUM(CASE WHEN mv.type IN ('entry','return') THEN mv.quantity ELSE -mv.quantity END),0) AS stock
        FROM materials m
        LEFT JOIN movements mv ON mv.material_id = m.id
        GROUP BY m.id ORDER BY m.code
        """
    )
    return [dict(r) for r in rows]


# ─── Alocações PEP ───────────────────────────────────────────────────────────

@app.get("/pep-allocations")
async def list_pep_allocations(db=Depends(get_db)):
    rows = await db.fetch("SELECT * FROM pep_allocations WHERE quantity > 0 ORDER BY pep, material_id")
    return [dict(r) for r in rows]


@app.get("/pep-allocations/{pep}")
async def get_pep_allocation(pep: str, db=Depends(get_db)):
    rows = await db.fetch(
        "SELECT * FROM pep_allocations WHERE pep=$1 AND quantity > 0", pep
    )
    return [dict(r) for r in rows]


# ═════════════════════════════════════════════════════════════════════════════
# EXPEDIÇÃO
# ═════════════════════════════════════════════════════════════════════════════

@app.get("/expedicao")
async def list_expedicao(status: Optional[str] = None, db=Depends(get_db)):
    if status == "alerta":
        rows = await db.fetch(
            """
            SELECT * FROM expedicao
            WHERE status NOT IN ('expedido','devolvido')
              AND (dt_programacao IS NOT NULL OR criado_em IS NOT NULL)
              AND EXTRACT(EPOCH FROM (NOW() - COALESCE(dt_programacao, criado_em)))/86400 > 7
            ORDER BY criado_em DESC
            """
        )
    elif status:
        rows = await db.fetch("SELECT * FROM expedicao WHERE status=$1 ORDER BY criado_em DESC", status)
    else:
        rows = await db.fetch("SELECT * FROM expedicao ORDER BY criado_em DESC")
    return [dict(r) for r in rows]


@app.post("/expedicao", status_code=201)
async def create_expedicao(body: ExpedicaoCreate, db=Depends(get_db)):
    row = await db.fetchrow(
        """
        INSERT INTO expedicao
          (id, pep, solicitante, status, obs, dt_programacao, dt_separacao, dt_conferencia, dt_expedicao, criado_em)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,NOW())
        RETURNING *
        """,
        str(uuid.uuid4()), body.pep, body.solicitante, body.status or "programado",
        body.obs, body.dt_programacao, body.dt_separacao, body.dt_conferencia, body.dt_expedicao,
    )
    return dict(row)


@app.put("/expedicao/{eid}")
async def update_expedicao(eid: str, body: ExpedicaoUpdate, db=Depends(get_db)):
    row = await db.fetchrow(
        """
        UPDATE expedicao SET
          status=COALESCE($1,status), obs=COALESCE($2,obs),
          solicitante=COALESCE($3,solicitante),
          dt_programacao=COALESCE($4,dt_programacao),
          dt_separacao=COALESCE($5,dt_separacao),
          dt_conferencia=COALESCE($6,dt_conferencia),
          dt_expedicao=COALESCE($7,dt_expedicao)
        WHERE id=$8 RETURNING *
        """,
        body.status, body.obs, body.solicitante,
        body.dt_programacao, body.dt_separacao, body.dt_conferencia, body.dt_expedicao,
        eid,
    )
    if not row:
        raise HTTPException(404, "Expedição não encontrada.")
    return dict(row)


@app.delete("/expedicao/{eid}")
async def delete_expedicao(eid: str, db=Depends(get_db)):
    await db.execute("DELETE FROM expedicao WHERE id=$1", eid)
    return {"deleted": eid}


# ═════════════════════════════════════════════════════════════════════════════
# SUCATA
# ═════════════════════════════════════════════════════════════════════════════

@app.get("/sucata/entries")
async def list_sucata_entries(db=Depends(get_db)):
    rows = await db.fetch(
        "SELECT se.*, json_agg(si ORDER BY si.created_at) AS items FROM sucata_entries se LEFT JOIN sucata_items si ON si.entry_id = se.id GROUP BY se.id ORDER BY se.created_at DESC"
    )
    return [dict(r) for r in rows]


@app.post("/sucata/entries", status_code=201)
async def create_sucata_entry(body: SucataEntryCreate, db=Depends(get_db)):
    entry_id = str(uuid.uuid4())
    async with db.transaction():
        # Verificar se BEG já existe (sem certificado)
        existing = await db.fetchrow(
            "SELECT id FROM sucata_entries WHERE beg_code=$1 AND sold_certificate_id IS NULL",
            body.beg_code.upper(),
        )
        if existing:
            # Adicionar item ao BEG existente
            entry_id = existing["id"]
        else:
            await db.execute(
                """
                INSERT INTO sucata_entries (id, beg_code, origin, document_ref, obs, source_movement_type, source_pep, created_at)
                VALUES ($1,$2,$3,$4,$5,$6,$7,NOW())
                """,
                entry_id, body.beg_code.upper(), body.origin, body.document_ref,
                body.obs, body.source_movement_type, body.source_pep,
            )
        # Inserir item
        item_id = str(uuid.uuid4())
        await db.execute(
            """
            INSERT INTO sucata_items
              (id, entry_id, material_id, weight_kg, meters, measurement_mode, factor_kg_per_meter, obs, source_pep, source_quantity, created_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,NOW())
            """,
            item_id, entry_id, body.material_id, body.weight_kg, body.meters,
            body.measurement_mode, body.factor_kg_per_meter, body.obs,
            body.source_pep, body.source_quantity,
        )
    entry = await db.fetchrow("SELECT * FROM sucata_entries WHERE id=$1", entry_id)
    return dict(entry)


@app.delete("/sucata/entries/{eid}")
async def delete_sucata_entry(eid: str, db=Depends(get_db)):
    await db.execute("DELETE FROM sucata_entries WHERE id=$1", eid)
    return {"deleted": eid}


@app.get("/sucata/certificates")
async def list_sucata_certificates(db=Depends(get_db)):
    rows = await db.fetch("SELECT * FROM sucata_certificates ORDER BY created_at DESC")
    return [dict(r) for r in rows]


@app.post("/sucata/certificates", status_code=201)
async def create_sucata_certificate(body: SucataCertificateCreate, db=Depends(get_db)):
    cert_id = str(uuid.uuid4())
    async with db.transaction():
        # Calcular peso total e marcar BEGs como baixados
        total_weight = 0.0
        beg_codes = []
        for entry_id in body.entry_ids:
            row = await db.fetchrow("SELECT * FROM sucata_entries WHERE id=$1 AND sold_certificate_id IS NULL", entry_id)
            if not row:
                raise HTTPException(400, f"BEG {entry_id} não disponível ou já baixado.")
            weight_row = await db.fetchrow(
                "SELECT COALESCE(SUM(weight_kg),0) AS w FROM sucata_items WHERE entry_id=$1", entry_id
            )
            total_weight += float(weight_row["w"])
            beg_codes.append(row["beg_code"])
            await db.execute("UPDATE sucata_entries SET sold_certificate_id=$1 WHERE id=$2", cert_id, entry_id)

        await db.execute(
            """
            INSERT INTO sucata_certificates
              (id, buyer_name, buyer_document, buyer_company, driver_name, truck_plate,
               obs, report_unit_mode, total_weight_kg, beg_codes, entry_ids, created_at)
            VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,NOW())
            """,
            cert_id, body.buyer_name, body.buyer_document, body.buyer_company,
            body.driver_name, body.truck_plate, body.obs, body.report_unit_mode,
            total_weight, beg_codes, body.entry_ids,
        )
    row = await db.fetchrow("SELECT * FROM sucata_certificates WHERE id=$1", cert_id)
    return dict(row)


@app.delete("/sucata/certificates/{cid}")
async def delete_sucata_certificate(cid: str, db=Depends(get_db)):
    async with db.transaction():
        # Liberar BEGs vinculados
        await db.execute("UPDATE sucata_entries SET sold_certificate_id=NULL WHERE sold_certificate_id=$1", cid)
        await db.execute("DELETE FROM sucata_certificates WHERE id=$1", cid)
    return {"deleted": cid}


# ═════════════════════════════════════════════════════════════════════════════
# TRANSFORMADORES
# ═════════════════════════════════════════════════════════════════════════════

@app.get("/transformadores")
async def list_transformadores(db=Depends(get_db)):
    rows = await db.fetch("SELECT * FROM transformadores ORDER BY created_at DESC")
    return [dict(r) for r in rows]


@app.post("/transformadores", status_code=201)
async def create_transformador(body: TransformadorCreate, db=Depends(get_db)):
    row = await db.fetchrow(
        """
        INSERT INTO transformadores (id, codigo, serie, descricao, local, situacao, nota_fiscal, image_url, data_hora, created_at)
        VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,NOW())
        RETURNING *
        """,
        str(uuid.uuid4()), body.codigo, body.serie, body.descricao,
        body.local, body.situacao, body.nota_fiscal, body.image_url, body.data_hora,
    )
    return dict(row)


@app.put("/transformadores/{tid}")
async def update_transformador(tid: str, body: TransformadorCreate, db=Depends(get_db)):
    row = await db.fetchrow(
        """
        UPDATE transformadores SET codigo=$1, serie=$2, descricao=$3, local=$4,
          situacao=$5, nota_fiscal=$6, image_url=COALESCE($7,image_url), data_hora=$8
        WHERE id=$9 RETURNING *
        """,
        body.codigo, body.serie, body.descricao, body.local,
        body.situacao, body.nota_fiscal, body.image_url, body.data_hora, tid,
    )
    if not row:
        raise HTTPException(404, "Transformador não encontrado.")
    return dict(row)


@app.delete("/transformadores/{tid}")
async def delete_transformador(tid: str, db=Depends(get_db)):
    row = await db.fetchrow("SELECT image_url FROM transformadores WHERE id=$1", tid)
    if not row:
        raise HTTPException(404)
    if row["image_url"]:
        await delete_image(row["image_url"])
    await db.execute("DELETE FROM transformadores WHERE id=$1", tid)
    return {"deleted": tid}


@app.post("/transformadores/{tid}/image")
async def upload_transformador_image(tid: str, file: UploadFile = File(...), db=Depends(get_db)):
    row = await db.fetchrow("SELECT id, image_url FROM transformadores WHERE id=$1", tid)
    if not row:
        raise HTTPException(404)
    if row["image_url"]:
        await delete_image(row["image_url"])
    content = await file.read()
    url = await upload_image(content, file.filename or "photo.jpg", folder="transformadores")
    await db.execute("UPDATE transformadores SET image_url=$1 WHERE id=$2", url, tid)
    return {"image_url": url}


@app.get("/transformadores/{tid}/movimentos")
async def list_mov_transformador(tid: str, db=Depends(get_db)):
    rows = await db.fetch(
        "SELECT * FROM mov_transformadores WHERE transformador_id=$1 ORDER BY created_at DESC", tid
    )
    return [dict(r) for r in rows]


@app.post("/transformadores/{tid}/movimentos", status_code=201)
async def create_mov_transformador(tid: str, body: MovTransformadorCreate, db=Depends(get_db)):
    row = await db.fetchrow(
        """
        INSERT INTO mov_transformadores (id, transformador_id, tipo, de, para, obs, created_at)
        VALUES ($1,$2,$3,$4,$5,$6,NOW()) RETURNING *
        """,
        str(uuid.uuid4()), tid, body.tipo, body.de, body.para, body.obs,
    )
    # Atualizar local do transformador
    if body.para:
        await db.execute("UPDATE transformadores SET local=$1 WHERE id=$2", body.para, tid)
    return dict(row)


@app.delete("/transformadores/{tid}/movimentos/{mid}")
async def delete_mov_transformador(tid: str, mid: str, db=Depends(get_db)):
    await db.execute("DELETE FROM mov_transformadores WHERE id=$1 AND transformador_id=$2", mid, tid)
    return {"deleted": mid}
