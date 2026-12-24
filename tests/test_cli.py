"""Tests for the CLI entry point (offline, via --from-file)."""

import json
from pathlib import Path
from unittest.mock import MagicMock

import pytest
import requests

from patient_flag import cli

FIXTURE = Path(__file__).parent / "fixtures" / "nraf_bundle.json"


def test_from_file_converts_and_prints(capsys):
    rc = cli.main(["--from-file", str(FIXTURE)])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["nhsNumber"] == "9449306753"
    assert out["flag"]["present"] is True


EXAMPLE = Path(__file__).parents[1] / "examples" / "internal_to_fhir" / "output.fhir.json"


def test_from_file_reads_the_bundle_that_the_write_converter_builds(capsys):
    assert cli.main(["--from-file", str(EXAMPLE)]) == 0
    assert json.loads(capsys.readouterr().out)["flag"]["present"] is True


@pytest.mark.parametrize("extra", [["--code", "NRAF"], ["9449306753"]])
def test_from_file_with_a_search_value_needs_a_search_result(capsys, extra):
    assert cli.main(["--from-file", str(EXAMPLE), *extra]) == 1
    assert capsys.readouterr().out == ""


def test_from_file_does_not_assume_which_code_was_requested(monkeypatch):
    convert = MagicMock(return_value={})
    monkeypatch.setattr(cli, "fhir_bundle_to_internal", convert)
    cli.main(["--from-file", str(FIXTURE)])
    assert convert.call_args.kwargs == {"requested_code": None, "requested_nhs_number": None}


def test_raw_flag_prints_bundle_and_internal(capsys):
    rc = cli.main(["--from-file", str(FIXTURE), "--raw"])
    assert rc == 0
    captured = capsys.readouterr().out
    assert "Raw FHIR Bundle" in captured
    assert "Internal JSON" in captured


def test_operation_outcome_file_returns_1(tmp_path, capsys):
    bad = tmp_path / "outcome.json"
    bad.write_text(json.dumps({"resourceType": "OperationOutcome", "issue": []}))
    rc = cli.main(["--from-file", str(bad)])
    assert rc == 1
    assert "OperationOutcome" in capsys.readouterr().err


def test_no_args_errors():
    with pytest.raises(SystemExit):
        cli.main([])


def test_live_path_uses_client(monkeypatch, capsys):
    bundle = json.loads(FIXTURE.read_text(encoding="utf-8"))
    monkeypatch.setattr(
        cli.PatientFlagsClient, "get_patient_flags", lambda self, n, code=None: bundle
    )
    rc = cli.main(["9449306753"])
    assert rc == 0
    assert json.loads(capsys.readouterr().out)["nhsNumber"] == "9449306753"


@pytest.mark.parametrize("code", ["FGM", "CP-IS", "BOGUS"])
def test_refuses_codes_the_converter_cannot_read(monkeypatch, capsys, code):
    upstream = MagicMock()
    monkeypatch.setattr(cli.PatientFlagsClient, "get_patient_flags", upstream)

    with pytest.raises(SystemExit) as exc:
        cli.main(["9449306753", "--code", code])

    assert exc.value.code != 0
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "--code must be NRAF" in captured.err
    upstream.assert_not_called()


def test_from_file_refuses_bundle_for_another_flag_type(tmp_path, capsys):
    path = tmp_path / "fgm.json"
    path.write_text(
        json.dumps(
            {
                "resourceType": "Bundle",
                "type": "searchset",
                "link": [
                    {
                        "relation": "self",
                        "url": "https://x.test/PatientFlag?code=FGM&patient=9449306753",
                    }
                ],
                "entry": [],
            }
        )
    )
    rc = cli.main(["--from-file", str(path), "--raw"])

    assert rc == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert "another flag type" in captured.err
    assert "9449306753" not in captured.err


def _http_error() -> requests.HTTPError:
    response = requests.Response()
    response.status_code = 400
    return requests.HTTPError(
        "400 Client Error for url: https://x.test/PatientFlag?patient=9449306753",
        response=response,
    )


@pytest.mark.parametrize(
    ("error", "expected"),
    [
        (_http_error(), "HTTP status 400"),
        (requests.ConnectionError("https://x.test/PatientFlag?patient=9449306753"), "reach"),
        (requests.ReadTimeout("https://x.test/PatientFlag?patient=9449306753"), "timed out"),
        (requests.ConnectTimeout("https://x.test/PatientFlag?patient=9449306753"), "timed out"),
        (requests.RequestException("https://x.test/PatientFlag?patient=9449306753"), "failed"),
        # requests lets some errors through as they are, e.g. for a bad redirect address.
        (ValueError("netloc 'x\u21009449306753' at https://x.test/"), "failed (ValueError)"),
    ],
)
def test_failed_call_prints_short_error_without_nhs_number(monkeypatch, capsys, error, expected):
    monkeypatch.setattr(cli.PatientFlagsClient, "get_patient_flags", MagicMock(side_effect=error))

    rc = cli.main(["9449306753"])

    assert rc == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert expected in captured.err
    assert "9449306753" not in captured.err
    assert "https://" not in captured.err
    assert "Traceback" not in captured.err


@pytest.mark.parametrize("raw", [[], ["--raw"]])
def test_operation_outcome_body_is_never_printed(monkeypatch, capsys, raw):
    outcome = {
        "resourceType": "OperationOutcome",
        "issue": [
            {"diagnostics": "Patient 9449306753 at https://x.test/PatientFlag?patient=9449306753"}
        ],
    }
    monkeypatch.setattr(cli.PatientFlagsClient, "get_patient_flags", lambda *a, **k: outcome)

    assert cli.main(["9449306753", *raw]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert "9449306753" not in captured.err
    assert "https://" not in captured.err


@pytest.mark.parametrize(
    "body",
    [
        None,
        [],
        ["x"],
        "text",
        {"resourceType": "Patient"},
        {"resourceType": "Bundle"},
        {"resourceType": "Bundle", "type": "searchset", "entry": [None]},
        {"resourceType": "Bundle", "type": "searchset", "link": [None]},
        {
            "resourceType": "Bundle",
            "type": "searchset",
            "link": [{"relation": "self", "url": "http://[9449306753/PatientFlag"}],
        },
        {"resourceType": "Bundle", "type": "searchset", "id": "\ud800"},
    ],
)
def test_malformed_body_prints_one_line_error(monkeypatch, capsys, body):
    monkeypatch.setattr(cli.PatientFlagsClient, "get_patient_flags", lambda *a, **k: body)

    assert cli.main(["9449306753", "--raw"]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1
    assert "9449306753" not in captured.err


@pytest.mark.parametrize("content", [b"{not json", b"", b"\xff\xfe\xff"])
def test_from_file_with_invalid_json_prints_one_line_error(tmp_path, capsys, content):
    path = tmp_path / "bad.json"
    path.write_bytes(content)

    assert cli.main(["--from-file", str(path)]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert len(captured.err.splitlines()) == 1


@pytest.mark.parametrize("name", ["missing.json", "."])
def test_from_file_that_cannot_be_read_prints_one_line_error(tmp_path, capsys, name):
    rc = cli.main(["--from-file", str(tmp_path / name)])

    assert rc == 1
    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err.startswith("error: cannot read the file")
    assert captured.err.count("\n") == 1


def test_passes_requested_code_to_converter(monkeypatch):
    bundle = json.loads(FIXTURE.read_text(encoding="utf-8"))
    convert = MagicMock(return_value={})
    monkeypatch.setattr(cli.PatientFlagsClient, "get_patient_flags", lambda *a, **k: bundle)
    monkeypatch.setattr(cli, "fhir_bundle_to_internal", convert)
    cli.main(["9449306753"])
    assert convert.call_args.kwargs == {
        "requested_code": "NRAF",
        "requested_nhs_number": "9449306753",
    }


@pytest.mark.parametrize("from_file", [[], ["--from-file", str(FIXTURE)]])
def test_bundle_about_another_patient_prints_short_error(monkeypatch, capsys, from_file):
    bundle = json.loads(FIXTURE.read_text(encoding="utf-8"))
    monkeypatch.setattr(cli.PatientFlagsClient, "get_patient_flags", lambda *a, **k: bundle)

    assert cli.main(["9694201438", "--raw", *from_file]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert captured.err == "error: the Bundle is about another patient\n"
