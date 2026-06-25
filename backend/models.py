"""
Modelos Pydantic — validação de entrada das rotas.
"""

from pydantic import BaseModel
from typing import Optional, List
from datetime import datetime, date


# ═══════════════════════════════════════════════════════════
# MATERIAIS
# ═══════════════════════════════════════════════════════════

class MaterialCreate(BaseModel):
    code: str
    description: str
    unit: str = "UN"
    min_stock: float = 0
    image_url: Optional[str] = None


class MaterialUpdate(BaseModel):
    description: str
    unit: str
    min_stock: float
    image_url: Optional[str] = None


class Material(MaterialCreate):
    id: str
    created_at: datetime


# ═══════════════════════════════════════════════════════════
# MOVIMENTAÇÕES
# ═══════════════════════════════════════════════════════════

class MovementCreate(BaseModel):
    type: str                          # 'entry' | 'exit' | 'return'
    sub_type: Optional[str] = None    # 'supplier' | 'return' | 'adjustment'
    material_id: str
    quantity: float
    value: Optional[float] = 0
    pep: Optional[str] = None
    supplier: Optional[str] = None
    requester: Optional[str] = None
    document_ref: Optional[str] = None
    obs: Optional[str] = None
    date_needed: Optional[date] = None
    condition: Optional[str] = None   # 'novo' | 'usado' | 'danificado'
    reason: Optional[str] = None


class Movement(MovementCreate):
    id: str
    created_at: datetime


# ═══════════════════════════════════════════════════════════
# ALOCAÇÃO PEP
# ═══════════════════════════════════════════════════════════

class PepAllocation(BaseModel):
    id: str
    pep: str
    material_id: str
    quantity: float
    updated_at: datetime


# ═══════════════════════════════════════════════════════════
# EXPEDIÇÃO
# ═══════════════════════════════════════════════════════════

class ExpedicaoCreate(BaseModel):
    pep: str
    solicitante: Optional[str] = None
    status: Optional[str] = "programado"
    obs: Optional[str] = None
    dt_programacao: Optional[datetime] = None
    dt_separacao: Optional[datetime] = None
    dt_conferencia: Optional[datetime] = None
    dt_expedicao: Optional[datetime] = None


class ExpedicaoUpdate(BaseModel):
    status: Optional[str] = None
    obs: Optional[str] = None
    solicitante: Optional[str] = None
    dt_programacao: Optional[datetime] = None
    dt_separacao: Optional[datetime] = None
    dt_conferencia: Optional[datetime] = None
    dt_expedicao: Optional[datetime] = None


# ═══════════════════════════════════════════════════════════
# SUCATA
# ═══════════════════════════════════════════════════════════

class SucataEntryCreate(BaseModel):
    beg_code: str
    material_id: Optional[str] = None
    weight_kg: float
    meters: Optional[float] = None
    measurement_mode: str = "kg"         # 'kg' | 'metros'
    factor_kg_per_meter: Optional[float] = None
    origin: Optional[str] = None
    document_ref: Optional[str] = None
    obs: Optional[str] = None
    source_movement_type: Optional[str] = None
    source_pep: Optional[str] = None
    source_quantity: Optional[float] = None


class SucataCertificateCreate(BaseModel):
    entry_ids: List[str]
    buyer_name: str
    buyer_document: Optional[str] = None
    buyer_company: Optional[str] = None
    driver_name: str
    truck_plate: str
    obs: Optional[str] = None
    report_unit_mode: str = "both"       # 'kg' | 'metros' | 'both'


# ═══════════════════════════════════════════════════════════
# TRANSFORMADORES
# ═══════════════════════════════════════════════════════════

class TransformadorCreate(BaseModel):
    codigo: str
    serie: str
    descricao: str
    local: Optional[str] = None
    situacao: str = "intacto"
    nota_fiscal: Optional[str] = None
    image_url: Optional[str] = None
    data_hora: Optional[datetime] = None


class Transformador(TransformadorCreate):
    id: str
    created_at: datetime


class MovTransformadorCreate(BaseModel):
    tipo: str           # 'entrada' | 'saida' | 'retorno'
    de: Optional[str] = None
    para: Optional[str] = None
    obs: Optional[str] = None


class MovTransformador(MovTransformadorCreate):
    id: str
    transformador_id: str
    created_at: datetime
