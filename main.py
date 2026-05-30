"""
FarmaFlow API — backend mínimo para conectar el app (cajera) con el panel (dueño).
Flujo: la cajera cierra venta -> POST /api/expedientes -> SQLite
       el dueño abre el panel -> GET /api/expedientes -> agrupado por ARS

Correr local:
    pip install fastapi "uvicorn[standard]" pydantic
    uvicorn main:app --reload --port 8000

En Render: el start command sería  uvicorn main:app --host 0.0.0.0 --port $PORT
"""
import sqlite3, json, uuid, os, datetime
from typing import Optional
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

DB = os.path.join(os.path.dirname(__file__), "farmaflow.db")


def conectar():
    con = sqlite3.connect(DB)
    con.row_factory = sqlite3.Row
    return con


def init_db():
    con = conectar()
    con.execute("""
        CREATE TABLE IF NOT EXISTS expedientes (
            id          TEXT PRIMARY KEY,
            venta_id    TEXT,
            fecha       TEXT,
            cajera      TEXT,
            ars         TEXT,
            afiliado    TEXT,
            cedula      TEXT,
            ncf         TEXT,
            medico      TEXT,
            medicamento TEXT,
            monto       REAL,
            copago      REAL,
            cubre_ars   REAL,
            docs        TEXT,
            completo    INTEGER
        )
    """)
    con.commit()
    con.close()


init_db()

app = FastAPI(title="FarmaFlow API")

# DEMO: abierto a todos los orígenes. En PROD limita a tus dominios:
#   allow_origins=["https://app.farmaflow.com.do", "https://panel.farmaflow.com.do"]
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)


class Docs(BaseModel):
    receta: bool = False
    cedula: bool = False
    ncf: bool = False
    validacion: bool = False
    carne: bool = False
    firma: bool = False


class ExpedienteIn(BaseModel):
    venta_id: str
    cajera: str = ""
    ars: str
    afiliado: str
    cedula: str = ""
    ncf: str = ""
    medico: str = ""
    medicamento: str = ""
    monto: float = 0
    copago: float = 0
    cubre_ars: float = 0
    docs: Docs = Docs()


@app.get("/")
def salud():
    return {"ok": True, "servicio": "FarmaFlow API"}


@app.post("/api/expedientes")
def crear_expediente(e: ExpedienteIn):
    # Completo = tiene los 4 documentos base que toda ARS exige
    completo = e.docs.receta and e.docs.cedula and e.docs.ncf and e.docs.validacion
    eid = str(uuid.uuid4())
    con = conectar()
    con.execute(
        """INSERT INTO expedientes
        (id, venta_id, fecha, cajera, ars, afiliado, cedula, ncf, medico,
         medicamento, monto, copago, cubre_ars, docs, completo)
        VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (eid, e.venta_id, datetime.datetime.utcnow().isoformat(), e.cajera, e.ars,
         e.afiliado, e.cedula, e.ncf, e.medico, e.medicamento, e.monto, e.copago,
         e.cubre_ars, json.dumps(e.docs.dict()), 1 if completo else 0),
    )
    con.commit()
    con.close()
    return {"id": eid, "completo": completo}


def _fila(r):
    d = dict(r)
    d["docs"] = json.loads(d["docs"])
    d["completo"] = bool(d["completo"])
    return d


@app.get("/api/expedientes")
def listar_expedientes(group: Optional[str] = None):
    con = conectar()
    filas = [_fila(r) for r in con.execute(
        "SELECT * FROM expedientes ORDER BY fecha DESC")]
    con.close()

    if group == "ars":
        grupos = {}
        for f in filas:
            g = grupos.setdefault(f["ars"], {
                "ars": f["ars"], "recetas": 0, "monto": 0.0,
                "cubre_ars": 0.0, "completos": 0, "revisar": 0, "items": []})
            g["recetas"] += 1
            g["monto"] += f["monto"]
            g["cubre_ars"] += f["cubre_ars"]
            g["completos" if f["completo"] else "revisar"] += 1
            g["items"].append(f)
        return {"grupos": list(grupos.values())}

    return filas


@app.get("/api/resumen")
def resumen():
    con = conectar()
    filas = [_fila(r) for r in con.execute("SELECT * FROM expedientes")]
    con.close()
    total = sum(f["cubre_ars"] for f in filas)
    revisar = sum(1 for f in filas if not f["completo"])
    return {
        "total_por_cobrar": total,
        "expedientes": len(filas),
        "a_revisar": revisar,
        "completos": len(filas) - revisar,
    }
