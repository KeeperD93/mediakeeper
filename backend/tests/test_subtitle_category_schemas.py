"""Schema-level guard: the category and subtitle mutation endpoints reject
unknown body fields (``ConfigDict(extra="forbid")``) so a probing payload on
these destructive mutations (write/delete .srt, remove embedded streams,
create a category) is rejected with 422 instead of being silently ignored.

Only the top-level fields are checked here: ``test_subtitle_batch_submodels``
covers the inner objects of the batch payloads.
"""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from api.media._categories import CategoryRequest
from api.subtitles._schemas import (
    BatchDownloadRequest,
    BatchRemoveStreamsRequest,
    DeleteRequest,
    DownloadRequest,
    FixEncodingRequest,
    ProfileRequest,
    RemoveStreamsOperation,
    ShiftSrtRequest,
)

OPERATION = {
    "item_id": "i",
    "file_size": 9,
    "streams": [{"index": 1, "type": "audio", "language": "eng", "title": ""}],
}


@pytest.mark.parametrize("model, valid", [
    (CategoryRequest, {"label": "Films", "path": "/m"}),
    (DownloadRequest, {"file_id": 1, "destination": "/x.srt"}),
    (DeleteRequest, {"path": "/x.srt"}),
    (RemoveStreamsOperation, OPERATION),
    (BatchRemoveStreamsRequest, {"operations": [OPERATION]}),
    (BatchDownloadRequest, {"items": [{"imdb_id": "tt1"}]}),
    (ShiftSrtRequest, {"path": "/x.srt", "offset_ms": 100}),
    (FixEncodingRequest, {"path": "/x.srt"}),
    (ProfileRequest, {"name": "Default"}),
])
def test_category_subtitle_mutation_schemas_reject_extra_field(model, valid):
    model(**valid)
    with pytest.raises(ValidationError):
        model(**valid, unexpected="x")
