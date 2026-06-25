/**
 * api.js — Camada de comunicação com o backend FastAPI.
 * Substitui completamente o localStorage + objeto `data`.
 *
 * Configure a variável abaixo com a URL do seu backend em produção.
 * Em desenvolvimento local use http://localhost:8000
 */
const API_BASE = window.API_BASE || 'http://localhost:8000';

// ─── Utilitários ──────────────────────────────────────────────────────────────

async function apiFetch(path, options = {}) {
    const url = `${API_BASE}${path}`;
    const defaults = {
        headers: { 'Content-Type': 'application/json' },
    };
    const merged = { ...defaults, ...options };
    if (merged.body && typeof merged.body === 'object' && !(merged.body instanceof FormData)) {
        merged.body = JSON.stringify(merged.body);
    }
    if (merged.body instanceof FormData) {
        delete merged.headers['Content-Type']; // deixar o browser setar multipart
    }
    const res = await fetch(url, merged);
    if (!res.ok) {
        let msg = `Erro ${res.status}`;
        try { const j = await res.json(); msg = j.detail || JSON.stringify(j); } catch (_) {}
        throw new Error(msg);
    }
    if (res.status === 204) return null;
    return res.json();
}

// ─── Cache local (evita re-fetch desnecessário) ───────────────────────────────

const cache = {
    materials: null,
    stock: null,
    movements: null,
    pepAllocations: null,
    expedicao: null,
    sucataEntries: null,
    sucataCertificates: null,
    transformadores: null,
};

function invalidate(...keys) {
    keys.forEach(k => { cache[k] = null; });
}

// ═════════════════════════════════════════════════════════════════════════════
// MATERIAIS
// ═════════════════════════════════════════════════════════════════════════════

const Materials = {
    async list() {
        if (!cache.materials) cache.materials = await apiFetch('/materials');
        return cache.materials;
    },
    async create(payload) {
        const mat = await apiFetch('/materials', { method: 'POST', body: payload });
        invalidate('materials', 'stock');
        return mat;
    },
    async update(id, payload) {
        const mat = await apiFetch(`/materials/${id}`, { method: 'PUT', body: payload });
        invalidate('materials', 'stock');
        return mat;
    },
    async delete(id) {
        await apiFetch(`/materials/${id}`, { method: 'DELETE' });
        invalidate('materials', 'stock', 'movements', 'pepAllocations');
    },
    async uploadImage(id, file) {
        const fd = new FormData();
        fd.append('file', file);
        const res = await apiFetch(`/materials/${id}/image`, { method: 'POST', body: fd });
        invalidate('materials', 'stock');
        return res.image_url;
    },
};

// ═════════════════════════════════════════════════════════════════════════════
// ESTOQUE E MOVIMENTAÇÕES
// ═════════════════════════════════════════════════════════════════════════════

const Stock = {
    async list() {
        if (!cache.stock) cache.stock = await apiFetch('/stock');
        return cache.stock;
    },
    /** Retorna o saldo de um material específico a partir do cache de estoque */
    async get(materialId) {
        const all = await this.list();
        const row = all.find(s => s.id === materialId);
        return row ? Number(row.stock) : 0;
    },
};

const Movements = {
    async list(params = {}) {
        const qs = new URLSearchParams(
            Object.fromEntries(Object.entries(params).filter(([, v]) => v != null))
        ).toString();
        return apiFetch(`/movements${qs ? '?' + qs : ''}`);
    },
    async create(payload) {
        const mov = await apiFetch('/movements', { method: 'POST', body: payload });
        invalidate('stock', 'movements', 'pepAllocations');
        return mov;
    },
    async delete(id) {
        await apiFetch(`/movements/${id}`, { method: 'DELETE' });
        invalidate('stock', 'movements', 'pepAllocations');
    },
};

const PepAllocations = {
    async list() {
        if (!cache.pepAllocations) cache.pepAllocations = await apiFetch('/pep-allocations');
        return cache.pepAllocations;
    },
    /** Retorna os PEPs únicos que têm saldo */
    async peps() {
        const all = await this.list();
        return [...new Set(all.map(a => a.pep))].sort();
    },
    /** Saldo de um material em um PEP específico */
    async getForPep(pep) {
        return apiFetch(`/pep-allocations/${encodeURIComponent(pep)}`);
    },
};

// ═════════════════════════════════════════════════════════════════════════════
// EXPEDIÇÃO
// ═════════════════════════════════════════════════════════════════════════════

const Expedicao = {
    async list(status) {
        const qs = status ? `?status=${encodeURIComponent(status)}` : '';
        return apiFetch(`/expedicao${qs}`);
    },
    async create(payload) {
        const e = await apiFetch('/expedicao', { method: 'POST', body: payload });
        invalidate('expedicao');
        return e;
    },
    async update(id, payload) {
        const e = await apiFetch(`/expedicao/${id}`, { method: 'PUT', body: payload });
        invalidate('expedicao');
        return e;
    },
    async delete(id) {
        await apiFetch(`/expedicao/${id}`, { method: 'DELETE' });
        invalidate('expedicao');
    },
};

// ═════════════════════════════════════════════════════════════════════════════
// SUCATA
// ═════════════════════════════════════════════════════════════════════════════

const Sucata = {
    entries: {
        async list() {
            return apiFetch('/sucata/entries');
        },
        async create(payload) {
            const e = await apiFetch('/sucata/entries', { method: 'POST', body: payload });
            invalidate('sucataEntries');
            return e;
        },
        async delete(id) {
            await apiFetch(`/sucata/entries/${id}`, { method: 'DELETE' });
            invalidate('sucataEntries');
        },
    },
    certificates: {
        async list() {
            return apiFetch('/sucata/certificates');
        },
        async create(payload) {
            const c = await apiFetch('/sucata/certificates', { method: 'POST', body: payload });
            invalidate('sucataEntries', 'sucataCertificates');
            return c;
        },
        async delete(id) {
            await apiFetch(`/sucata/certificates/${id}`, { method: 'DELETE' });
            invalidate('sucataEntries', 'sucataCertificates');
        },
    },
};

// ═════════════════════════════════════════════════════════════════════════════
// TRANSFORMADORES
// ═════════════════════════════════════════════════════════════════════════════

const Transformadores = {
    async list() {
        return apiFetch('/transformadores');
    },
    async create(payload) {
        const t = await apiFetch('/transformadores', { method: 'POST', body: payload });
        invalidate('transformadores');
        return t;
    },
    async update(id, payload) {
        const t = await apiFetch(`/transformadores/${id}`, { method: 'PUT', body: payload });
        invalidate('transformadores');
        return t;
    },
    async delete(id) {
        await apiFetch(`/transformadores/${id}`, { method: 'DELETE' });
        invalidate('transformadores');
    },
    async uploadImage(id, file) {
        const fd = new FormData();
        fd.append('file', file);
        const res = await apiFetch(`/transformadores/${id}/image`, { method: 'POST', body: fd });
        invalidate('transformadores');
        return res.image_url;
    },
    movimentos: {
        async list(transformadorId) {
            return apiFetch(`/transformadores/${transformadorId}/movimentos`);
        },
        async create(transformadorId, payload) {
            return apiFetch(`/transformadores/${transformadorId}/movimentos`, {
                method: 'POST', body: payload,
            });
        },
        async delete(transformadorId, movimentoId) {
            return apiFetch(`/transformadores/${transformadorId}/movimentos/${movimentoId}`, {
                method: 'DELETE',
            });
        },
    },
};
