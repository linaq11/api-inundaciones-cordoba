"""API: inundación en Córdoba (febrero de 2026).

Lee la base PostGIS local (puerto 5440, base 'practica'), cargada con
cargar_inundaciones.py. Fuentes: Copernicus EMS EMSR865 (polígonos de área inundada),
IMERG de la NASA (lluvia por cuenca aportante), XM (descarga de Urrá), DANE MGN 2025.

Correr:   uvicorn main:app --reload --port 8011
Mapa:     http://localhost:8011/
Probar:   http://localhost:8011/docs
"""
import os
from datetime import date
from functools import lru_cache
from pathlib import Path

import psycopg2
import psycopg2.extras
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse

# En Docker la conexión llega por la variable DSN (ver docker-compose.yml).
DSN = os.environ.get("DSN", "host=localhost port=5440 dbname=practica user=lina")
PRODUCTOS = ("PRODUCT_v2", "MONIT01_v1", "MONIT02_v1")

app = FastAPI(
    title="API de inundación en Córdoba",
    description="Área inundada por municipio según Copernicus EMS (activación EMSR865, febrero de 2026), "
                "consulta de un punto, lluvia IMERG por cuenca aportante y descarga del embalse de Urrá.\n\n"
                "PostGIS + FastAPI. Datos: Copernicus EMS, NASA IMERG, XM y DANE. [Ver el mapa](/)",
    version="0.1.0",
    openapi_tags=[
        {"name": "Inundación", "description": "Área inundada por producto, municipio o punto"},
        {"name": "Hidrometeorología", "description": "Lluvia por cuenca aportante y descarga de Urrá"},
        {"name": "Mapa", "description": "Capas GeoJSON simplificadas para el visor web"},
        {"name": "Servicio", "description": "Estado de la conexión con la base"},
    ],
    swagger_ui_parameters={"defaultModelsExpandDepth": -1, "docExpansion": "list",
                           "syntaxHighlight.theme": "obsidian", "tryItOutEnabled": True},
)


@app.get("/", include_in_schema=False)
def mapa():
    return HTMLResponse((Path(__file__).parent / "mapa.html").read_text(encoding="utf-8"))


def consultar(sql: str, params: dict) -> list[dict]:
    with psycopg2.connect(DSN) as con, con.cursor(cursor_factory=psycopg2.extras.RealDictCursor) as cur:
        cur.execute(sql, params)
        return [dict(f) for f in cur.fetchall()]


def validar_producto(producto: str) -> None:
    if producto not in PRODUCTOS:
        raise HTTPException(status_code=422, detail=f"Producto desconocido. Opciones: {', '.join(PRODUCTOS)}")


def validar_fechas(desde: date, hasta: date) -> None:
    if hasta < desde:
        raise HTTPException(status_code=422, detail="'hasta' no puede ser anterior a 'desde'")


@app.get("/salud", tags=["Servicio"], summary="Comprobar la conexión")
def salud():
    return {"estado": "ok", **consultar(
        "SELECT (SELECT COUNT(*) FROM cems_inundacion) AS poligonos_cems, "
        "(SELECT COUNT(*) FROM municipios) AS municipios, "
        "(SELECT MAX(fecha) FROM lluvia_cuenca) AS ultima_lluvia", {})[0]}


@app.get("/productos", tags=["Inundación"], summary="Productos CEMS y área inundada total")
def productos():
    """Productos de Copernicus EMS cargados, con su hora de observación y el área inundada total."""
    return consultar(
        "SELECT producto, hora_observacion, COUNT(*) AS poligonos, "
        "ROUND((SUM(ST_Area(geom)) / 1e4)::numeric, 1) AS ha_inundadas "
        "FROM cems_inundacion GROUP BY producto, hora_observacion ORDER BY hora_observacion", {})


@app.get("/municipios/inundacion", tags=["Inundación"], summary="Área inundada por municipio")
def inundacion_por_municipio(producto: str = Query("MONIT01_v1", description="Producto CEMS")):
    """Hectáreas inundadas por municipio y porcentaje del municipio, para un producto."""
    validar_producto(producto)
    return {"producto": producto, "municipios": consultar("""
        SELECT m.codigo, m.nombre,
               ROUND((SUM(ST_Area(ST_Intersection(m.geom, c.geom))) / 1e4)::numeric, 1) AS ha_inundadas,
               ROUND((100 * SUM(ST_Area(ST_Intersection(m.geom, c.geom))) / ST_Area(m.geom))::numeric, 2)
                 AS pct_municipio
        FROM municipios m
        JOIN cems_inundacion c ON c.producto = %(producto)s AND ST_Intersects(m.geom, c.geom)
        GROUP BY m.codigo, m.nombre, m.geom
        ORDER BY ha_inundadas DESC""", {"producto": producto})}


@app.get("/punto", tags=["Inundación"], summary="¿Estuvo inundado este punto?")
def punto(
    lon: float = Query(..., ge=-180, le=180, description="Longitud WGS84"),
    lat: float = Query(..., ge=-90, le=90, description="Latitud WGS84"),
):
    """¿Estuvo inundado este punto? Responde para cada producto CEMS y dice en qué municipio cae."""
    params = {"lon": lon, "lat": lat}
    pt = "ST_Transform(ST_SetSRID(ST_MakePoint(%(lon)s, %(lat)s), 4326), 9377)"
    muni = consultar(f"SELECT codigo, nombre FROM municipios WHERE ST_Contains(geom, {pt})", params)
    estados = consultar(f"""
        SELECT p.producto, p.hora_observacion,
               EXISTS (SELECT 1 FROM cems_inundacion c
                       WHERE c.producto = p.producto AND ST_Contains(c.geom, {pt})) AS inundado,
               ROUND((SELECT MIN(ST_Distance(c.geom, {pt})) FROM cems_inundacion c
                      WHERE c.producto = p.producto AND ST_DWithin(c.geom, {pt}, 5000))::numeric) AS m_a_inundacion
        FROM (SELECT DISTINCT producto, hora_observacion FROM cems_inundacion) p
        ORDER BY p.hora_observacion""", params)
    return {"lon": lon, "lat": lat, "municipio": muni[0] if muni else None, "productos": estados}


@app.get("/municipios/{codigo}/lluvia", tags=["Hidrometeorología"], summary="Lluvia diaria sobre la cuenca aportante")
def lluvia(
    codigo: str,
    desde: date = Query(date(2026, 1, 20)),
    hasta: date = Query(date(2026, 2, 14)),
):
    """Lluvia diaria IMERG (mm) sobre la cuenca aportante del municipio, y el acumulado del periodo."""
    validar_fechas(desde, hasta)
    filas = consultar(
        "SELECT fecha, ROUND(mm::numeric, 1) AS mm FROM lluvia_cuenca "
        "WHERE codigo = %(codigo)s AND fecha BETWEEN %(desde)s AND %(hasta)s ORDER BY fecha",
        {"codigo": codigo, "desde": desde, "hasta": hasta})
    if not filas:
        raise HTTPException(status_code=404, detail=f"Sin lluvia para el municipio {codigo} en ese periodo")
    return {"codigo": codigo, "desde": desde, "hasta": hasta,
            "acumulado_mm": round(sum(float(f["mm"]) for f in filas), 1), "serie": filas}


@app.get("/urra", tags=["Hidrometeorología"], summary="Descarga diaria de Urrá")
def urra(
    desde: date = Query(date(2026, 1, 20)),
    hasta: date = Query(date(2026, 2, 14)),
):
    """Descarga diaria total del embalse de Urrá (m3/s), según XM."""
    validar_fechas(desde, hasta)
    filas = consultar(
        "SELECT fecha, total_m3s FROM urra_diario WHERE fecha BETWEEN %(desde)s AND %(hasta)s ORDER BY fecha",
        {"desde": desde, "hasta": hasta})
    maximo = max(filas, key=lambda f: f["total_m3s"] or 0) if filas else None
    return {"desde": desde, "hasta": hasta, "maximo": maximo, "serie": filas}


@lru_cache(maxsize=8)
def _capa_inundacion(producto: str) -> dict:
    fila = consultar(
        "SELECT ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology(ST_Union(geom), 25), 4326), 5)::json AS g "
        "FROM cems_inundacion WHERE producto = %(producto)s", {"producto": producto})[0]
    return {"type": "Feature", "properties": {"producto": producto}, "geometry": fila["g"]}


@app.get("/mapa/inundacion", tags=["Mapa"], summary="Mancha de inundación de un producto, simplificada")
def capa_inundacion(producto: str = Query("MONIT01_v1", description="Producto CEMS")):
    """Une los polígonos del producto y los simplifica a 25 m para pintarlos rápido en el navegador.
    Para calcular áreas usar /municipios/inundacion, que trabaja con la geometría completa."""
    validar_producto(producto)
    return _capa_inundacion(producto)


@app.get("/mapa/municipios", tags=["Mapa"], summary="Municipios con su área inundada, simplificados")
def capa_municipios(producto: str = Query("MONIT01_v1", description="Producto CEMS")):
    validar_producto(producto)
    return _capa_municipios(producto)


@lru_cache(maxsize=8)
def _capa_municipios(producto: str) -> dict:
    filas = consultar("""
        SELECT m.codigo, m.nombre,
               ROUND((COALESCE(SUM(ST_Area(ST_Intersection(m.geom, c.geom))), 0) / 1e4)::numeric, 1) AS ha_inundadas,
               ROUND((100 * COALESCE(SUM(ST_Area(ST_Intersection(m.geom, c.geom))), 0) / ST_Area(m.geom))::numeric, 2)
                 AS pct_municipio,
               ST_AsGeoJSON(ST_Transform(ST_SimplifyPreserveTopology(m.geom, 100), 4326), 5)::json AS g
        FROM municipios m
        LEFT JOIN cems_inundacion c ON c.producto = %(producto)s AND ST_Intersects(m.geom, c.geom)
        GROUP BY m.codigo, m.nombre, m.geom""", {"producto": producto})
    return {"type": "FeatureCollection", "producto": producto,
            "features": [{"type": "Feature", "geometry": f.pop("g"), "properties": f} for f in filas]}