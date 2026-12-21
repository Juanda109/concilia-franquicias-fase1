"""Local QA storage: explicit root takes precedence; never infer from DB paths."""
import os
from pathlib import Path
import hashlib

def raiz_autorizada():
    root = os.getenv('CONCILIA_ARCHIVOS_ROOT')
    if not root and os.getenv('APP_ENV') == 'local':
        root = os.getenv('UPLOAD_DIR', 'data/uploads')
    if not root:
        return None
    p = Path(root).resolve()
    return str(p) if p.is_dir() else None

def leer_carta_original(fuente):
    root = raiz_autorizada()
    if not root:
        raise ValueError('ALMACENAMIENTO_NO_CONFIGURADO')
    path = Path(fuente['ruta_archivo']).resolve(strict=True)
    if not path.is_relative_to(Path(root)):
        raise PermissionError('Carta fuera de almacenamiento autorizado')
    with path.open('rb') as f:
        data = f.read(20 * 1024 * 1024 + 1)
    if len(data) > 20 * 1024 * 1024 or hashlib.sha256(data).hexdigest() != str(fuente['checksum_sha256']).strip().lower():
        raise ValueError('Carta: tamano o SHA256 incompatible')
    return data
