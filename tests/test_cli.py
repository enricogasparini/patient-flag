"""Tests for the CLI entry point (offline, via --from-file)."""

import json
from pathlib import Path

import pytest

from patient_flag import cli

FIXTURE = Path(__file__).parent / "fixtures" / "nraf_bundle.json"


def test_from_file_converts_and_prints(capsys):
    rc = cli.main(["--from-file", str(FIXTURE)])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["nhsNumber"] == "9449306753"
    assert out["flag"]["present"] is True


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
