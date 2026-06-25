"""
Upload e remoção de imagens no Supabase Storage.

Variáveis de ambiente necessárias:
  SUPABASE_URL      → ex: https://<project>.supabase.co
  SUPABASE_KEY      → service_role key (nunca exponha no frontend)
  SUPABASE_BUCKET   → nome do bucket (ex: estoque-fotos)
"""

import os
import uuid
import mimetypes
import httpx
from pathlib import Path

SUPABASE_URL    = os.environ.get("SUPABASE_URL", "")
SUPABASE_KEY    = os.environ.get("SUPABASE_KEY", "")
SUPABASE_BUCKET = os.environ.get("SUPABASE_BUCKET", "estoque-fotos")

_HEADERS = lambda: {
    "Authorization": f"Bearer {SUPABASE_KEY}",
    "apikey": SUPABASE_KEY,
}


async def upload_image(content: bytes, original_filename: str, folder: str = "misc") -> str:
    """
    Faz upload de bytes para o Supabase Storage.
    Retorna a URL pública do arquivo.
    """
    if not SUPABASE_URL or not SUPABASE_KEY:
        raise RuntimeError("SUPABASE_URL e SUPABASE_KEY devem estar configurados.")

    ext = Path(original_filename).suffix or ".jpg"
    object_name = f"{folder}/{uuid.uuid4()}{ext}"
    mime_type, _ = mimetypes.guess_type(original_filename)
    mime_type = mime_type or "image/jpeg"

    upload_url = f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{object_name}"

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(
            upload_url,
            content=content,
            headers={**_HEADERS(), "Content-Type": mime_type},
        )
        resp.raise_for_status()

    public_url = f"{SUPABASE_URL}/storage/v1/object/public/{SUPABASE_BUCKET}/{object_name}"
    return public_url


async def delete_image(public_url: str) -> None:
    """
    Remove um arquivo do Supabase Storage a partir da sua URL pública.
    Ignora erros silenciosamente (arquivo pode já ter sido removido).
    """
    if not SUPABASE_URL or not SUPABASE_KEY:
        return
    try:
        # Extrair caminho relativo do bucket
        marker = f"/object/public/{SUPABASE_BUCKET}/"
        if marker not in public_url:
            return
        object_name = public_url.split(marker, 1)[1]
        delete_url = f"{SUPABASE_URL}/storage/v1/object/{SUPABASE_BUCKET}/{object_name}"
        async with httpx.AsyncClient(timeout=10) as client:
            await client.delete(delete_url, headers=_HEADERS())
    except Exception:
        pass  # Logar em produção se necessário
