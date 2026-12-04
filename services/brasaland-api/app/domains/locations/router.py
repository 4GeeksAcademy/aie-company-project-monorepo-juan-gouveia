"""Endpoint del catálogo de locales, `GET /locations` (montado en `/api/v1`).

Exige token, como el inventario (se registra con `get_current_user` en `app/main.py`). Es de solo
lectura: los locales cambian solo con la migración 004. La respuesta sale de la cache del servicio
(`X-Cache`); el `response_model` documenta el contrato en OpenAPI.

Permisos por país (PR 10): solo los locales de los países que ve la cuenta. La cache guarda el catálogo
completo; se filtra después de leerla, así que nunca entrega a nadie locales de otro país.
"""

import json

from fastapi import APIRouter, Depends, Response
from sqlmodel import Session

from app.core.countries import COUNTRY_CODES, CountryCode
from app.core.database import get_db
from app.domains.auth.dependencies import get_visible_countries
from app.domains.locations.schemas import LocationRead
from app.domains.locations.service import LocationsUnavailable, list_locations_json, unavailable_response

router = APIRouter(prefix="/locations", tags=["locations"])


@router.get(
    "",
    response_model=list[LocationRead],
    summary="Catálogo de los 14 locales",
    description=(
        "Los locales de Brasaland ordenados por `id` (el `location_id` de las órdenes y de la telemetría), "
        "con su sede, ciudad, país y moneda: los 14 para un admin, y solo los de sus países para el resto. "
        "Se guarda 10 minutos (`X-Cache: HIT` o `MISS`)."
    ),
    responses={
        200: {"headers": {"X-Cache": {"description": "`HIT` si salió de la cache; `MISS` si se consultó la base"}}},
        503: {"description": "La base de datos no pudo responder (`locations_unavailable`)."},
    },
)
def get_locations(
    visible: list[CountryCode] = Depends(get_visible_countries), session: Session = Depends(get_db)
) -> Response:
    try:
        body, hit = list_locations_json(session)
    except LocationsUnavailable as error:
        raise unavailable_response(error) from error
    if not all(code in visible for code in COUNTRY_CODES):
        locations = [location for location in json.loads(body) if location["country"] in visible]
        body = json.dumps(locations, ensure_ascii=False, separators=(",", ":")).encode()
    return Response(content=body, media_type="application/json", headers={"X-Cache": "HIT" if hit else "MISS"})
