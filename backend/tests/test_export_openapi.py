"""The schema the interface is checked against comes out alone, without a server."""
import json

from scripts import export_openapi


def test_the_schema_is_alone_on_the_standard_output(capsys):
    export_openapi.main()

    schema = json.loads(capsys.readouterr().out)
    assert "get" in schema["paths"]["/api/health"]
