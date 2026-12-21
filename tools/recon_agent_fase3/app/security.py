from fastapi import HTTPException, Request
from jwt import PyJWKClient, decode
from .config import settings

_jwks=None

def principal_from_request(request: Request) -> dict:
    if settings.app_env == "local":
        return {"sub":"local-user","roles":["conciliacion-analyst","conciliacion-auditor"]}
    auth=request.headers.get("authorization","")
    if not auth.lower().startswith("bearer "):
        raise HTTPException(401,"Token de acceso requerido")
    token=auth.split(None,1)[1]
    global _jwks
    try:
        if _jwks is None: _jwks=PyJWKClient(settings.jwks_url, cache_keys=True)
        key=_jwks.get_signing_key_from_jwt(token).key
        claims=decode(token,key,algorithms=["RS256","ES256"],issuer=settings.issuer,audience=settings.audience,options={"require":["exp","iss","aud","sub"]})
    except Exception:
        raise HTTPException(401,"Token inválido o vencido")
    roles=claims.get(settings.role_claim,[])
    if isinstance(roles,str): roles=[roles]
    if not set(roles).intersection(settings.approved_roles):
        raise HTTPException(403,"Rol sin acceso al agente")
    return {"sub":claims["sub"],"roles":roles}
