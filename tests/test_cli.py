"""Tests for the `binance-assistant` CLI entrypoint."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from binance_bot_assistant.cli import build_parser, main


def test_cli_defaults_to_agy_provider() -> None:
    parser = build_parser()
    args = parser.parse_args(["Audit risk manager"])
    assert args.provider == "agy"
    assert args.mode == "full"
    assert args.max_iterations == 2


def test_cli_show_graph_prints_mermaid(capsys) -> None:
    code = main(["--show-graph"])
    captured = capsys.readouterr()
    assert code == 0
    assert "architecture" in captured.out
    assert "reviewer" in captured.out


def test_cli_check_passes_for_valid_repo(tmp_path: Path, capsys) -> None:
    with patch("binance_bot_assistant.cli.shutil.which", return_value="/usr/local/bin/agy"):
        code = main(["--check", "--repo", str(tmp_path)])
    captured = capsys.readouterr()
    assert code == 0
    assert "LangGraph StateGraph terkompilasi" in captured.out


def test_cli_rejects_missing_repo_and_invalid_iterations(tmp_path: Path, capsys) -> None:
    missing = tmp_path / "does-not-exist"
    assert main(["--repo", str(missing), "do something"]) == 2
    assert main(["--repo", str(tmp_path), "--max-iterations", "0", "do something"]) == 2
