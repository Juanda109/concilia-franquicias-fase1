"""Interfaz conversacional de terminal para la API del agente."""
import os
import sys
import httpx

HELP = """Comandos:
  /help   muestra esta ayuda
  /exit   cierra la sesión

Cada mensaje se envía como solicitud independiente; el backend de referencia no persiste historial entre turnos."""

def main() -> int:
    base_url=os.getenv("AGENT_BASE_URL","http://127.0.0.1:8080").rstrip("/")
    token=os.getenv("AGENT_ACCESS_TOKEN","")
    headers={"Authorization":f"Bearer {token}"} if token else {}
    print("Agente de Conciliación Franquicias — shell")
    print("Conectado a:",base_url)
    print("Escriba /help para ver comandos o /exit para cerrar.")
    trust_env=os.getenv("AGENT_TRUST_ENV_PROXY","false").lower()=="true"
    with httpx.Client(timeout=60.0,trust_env=trust_env) as client:
        while True:
            try:
                message=input("\nTú> ").strip()
            except (EOFError, KeyboardInterrupt):
                print("\nSesión cerrada.")
                return 0
            if not message:
                continue
            if message.lower() in {"/exit","/quit"}:
                print("Sesión cerrada.")
                return 0
            if message.lower()=="/help":
                print(HELP)
                continue
            try:
                response=client.post(base_url+"/chat",headers=headers,json={"message":message,"consent_memory":False})
                if response.status_code>=400:
                    detail=response.json().get("detail",response.text)
                    print(f"Agente [HTTP {response.status_code}]> {detail}")
                    continue
                result=response.json()
            except httpx.HTTPError as exc:
                print(f"No fue posible conectar con el agente: {exc}")
                continue
            print("\nAgente>",result.get("answer","Sin respuesta textual."))
            for source in result.get("sources",[]):
                print(f"Fuente: {source.get('title')} | versión {source.get('version')} | estado {source.get('status')} | {source.get('uri')}")
            usage=result.get("usage")
            if usage:
                print(f"Uso: {usage.get('total_tokens')} tokens; costo USD {usage.get('cost_usd')} ({usage.get('cost_status')})")
            if result.get("status") and result["status"]!="model_response_unverified":
                print("Estado:",result["status"])

if __name__=="__main__":
    sys.exit(main())
