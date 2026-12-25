"""Every body the server accepts refuses the fields it does not know.

Ignored in silence, a misspelt or forbidden field looks accepted to whoever sent it. A route
added without ``model_config = ConfigDict(extra="forbid")`` fails here."""
import typing
from collections.abc import Iterable, Iterator

from fastapi import APIRouter, Depends, FastAPI
from fastapi.dependencies.models import Dependant
from fastapi.routing import iter_route_contexts
from pydantic import BaseModel, ConfigDict

import main

# Older than this check, and why each is still open. The list only shrinks: close a schema,
# then drop its line.
_NO_REASON = "none, it writes: to be closed"
_READS_ONLY = "it saves nothing"
_STILL_OPEN = {
    "api.portal.achievements.PinRequest": _NO_REASON,
    "api.portal.social.RateMedia": _NO_REASON,
    "api.subtitles._schemas.AuditRequest": _READS_ONLY,
    "api.subtitles._schemas.AvailableCountRequest": _READS_ONLY,
    "api.subtitles._schemas.CompareRequest": _READS_ONLY,
    "api.subtitles._schemas.ScanRequest": _READS_ONLY,
    "api.subtitles._schemas.SearchRequest": _READS_ONLY,
}


def _annotations(dependant: Dependant) -> Iterator[object]:
    """The type of each body a route reads, those of its dependencies included."""
    for parameter in dependant.body_params:
        yield parameter.field_info.annotation
    for dependency in dependant.dependencies:
        yield from _annotations(dependency)


def _collect(annotation: object, found: set[type[BaseModel]]) -> None:
    """Adds the schemas an annotation names, at any depth: ``list[Item] | None``, then its fields."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        if annotation in found:
            return
        found.add(annotation)
        for field in annotation.model_fields.values():
            _collect(field.annotation, found)
    for argument in typing.get_args(annotation):
        _collect(argument, found)


def _schemas(app: FastAPI) -> set[type[BaseModel]]:
    found: set[type[BaseModel]] = set()
    for route in iter_route_contexts(app.routes):
        dependant = getattr(route, "dependant", None)  # none for the files of the interface
        for annotation in _annotations(dependant) if dependant else ():
            _collect(annotation, found)
    return found


def _open(schemas: Iterable[type[BaseModel]]) -> set[str]:
    return {f"{each.__module__}.{each.__name__}" for each in schemas if each.model_config.get("extra") != "forbid"}


def test_no_other_schema_lets_an_unknown_field_through():
    schemas = _schemas(main.app)
    assert len(schemas) > 150  # or the search no longer reaches the routes, and proves nothing
    assert _open(schemas) == _STILL_OPEN.keys()


class _Closed(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str


class _Inherits(_Closed):
    year: int


class _Open(BaseModel):
    title: str


class _HoldsAnOpenOne(BaseModel):
    model_config = ConfigDict(extra="forbid")
    items: list[_Open] | None = None


def _app_reading(schema: type[BaseModel], *, by_dependency: bool = False) -> FastAPI:
    def read(body: schema):
        return body

    router = APIRouter()
    if by_dependency:
        router.post("/example", dependencies=[Depends(read)])(lambda: None)
    else:
        router.post("/example")(read)
    app = FastAPI()
    app.include_router(router, prefix="/api")
    return app


def test_an_open_schema_is_found_wherever_it_is():
    here = {f"{__name__}._Open"}
    assert _open(_schemas(_app_reading(_Open))) == here
    assert _open(_schemas(_app_reading(_Open, by_dependency=True))) == here
    assert _open(_schemas(_app_reading(_HoldsAnOpenOne))) == here


def test_a_closed_schema_passes_and_so_does_what_extends_it():
    assert _open(_schemas(_app_reading(_Closed))) == set()
    assert _open(_schemas(_app_reading(_Inherits))) == set()
