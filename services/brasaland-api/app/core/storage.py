"""Utilidades comunes de TinyDB, que desde el PR 6 solo usa la autenticación.

Usuarios, perfiles y enlaces de restablecimiento viven en `storage/auth-db.json` (directiva de AUTH-01 y
del Hito 5: "deja intacta la configuración TinyDB de auth"). Proveedores e incidencias pasaron a
Supabase con la migración 009; su antiguo archivo, `storage/brasaland-db.json`, ya no lo lee la API
(`uv run copy-tinydb` lo copia una vez).
"""

from tinydb.table import Document, Table


def insert_with_file_id(table: Table, record: dict) -> int:
    """Inserta `record` con un doc_id calculado a partir de lo que hay en el archivo.

    TinyDB recuerda en memoria el siguiente doc_id de cada tabla. Si otro proceso insertó después
    (por ejemplo, `uv run create-admin` con la API arrancada), la siguiente inserción de la API
    reutilizaría un ID ocupado y fallaría con ValueError (500). Leer el archivo lo evita. Quien llama
    debe tener tomado el bloqueo de la tabla.
    """
    next_id = max((document.doc_id for document in table.all()), default=0) + 1
    table.insert(Document(record, doc_id=next_id))
    return next_id
