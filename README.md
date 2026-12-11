# API de inundación en Córdoba

API REST y visor web sobre la creciente del río Sinú de febrero de 2026, construidos con FastAPI y PostGIS.

El visor muestra la mancha de inundación en tres fechas, el área inundada por municipio y la descarga del embalse de Urrá. Un clic en el mapa consulta si ese punto estuvo inundado en cada fecha.

![Visor de la inundación en Córdoba, monitoreo del 8 de febrero de 2026](visor.png)

| Producto Copernicus EMS | Fecha | Área inundada |
|---|---|---|
| Delimitación (PRODUCT_v2) | 2 de febrero de 2026 | 26.075,7 ha |
| Monitoreo 1 (MONIT01_v1) | 8 de febrero de 2026 | 35.175,0 ha |
| Monitoreo 2 (MONIT02_v1) | 14 de febrero de 2026 | 19.881,7 ha |

## Endpoints

| Ruta | Qué devuelve |
|---|---|
| `/` | Visor web (Leaflet) |
| `/docs` | Documentación interactiva |
| `/salud` | Estado de la conexión con la base |
| `/productos` | Productos CEMS y área inundada total |
| `/municipios/inundacion` | Área inundada por municipio |
| `/punto` | Si un punto estuvo inundado en cada fecha |
| `/municipios/{codigo}/lluvia` | Lluvia diaria sobre la cuenca aportante |
| `/urra` | Descarga diaria del embalse de Urrá |
| `/mapa/inundacion`, `/mapa/municipios` | Capas GeoJSON simplificadas para el visor |

## Qué contiene este repositorio

Solo la API y el visor. La base de datos y los procesos de carga no se publican, así que el código no corre sin una base PostGIS con las tablas `cems_inundacion`, `municipios`, `lluvia_cuenca` y `urra_diario`. La conexión se define con la variable de entorno `DSN`.

```bash
pip install -r requirements.txt
uvicorn main:app --port 8011
```

## Fuentes de datos

- Polígonos de área inundada: Copernicus Emergency Management Service, activación EMSR865.
- Lluvia: NASA GPM IMERG.
- Descarga del embalse de Urrá: XM.
- Municipios: DANE, Marco Geoestadístico Nacional 2025.

## Licencia

Todos los derechos reservados. El código se publica para consulta; su reutilización requiere autorización de la autora.
