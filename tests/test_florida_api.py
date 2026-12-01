"""Automated test suite for florida_api endpoints, county configs, pipeline engine, and runner."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError
from selenium.common.exceptions import InvalidSessionIdException

import florida_api  # noqa: F401 - ensures _vendor is on sys.path
from core.SearchResult import SearchResult
from florida_api.config import settings
from florida_api.counties import COUNTY_KEY_MAP, get_supported_counties, resolve_county_config
from florida_api.driver_pool import DummyDriverPool, close_driver
from florida_api.runner import _prepare_environment, run_florida_scrape
from florida_api.schemas import ScrapeRequest, ScrapeResponse
from florida_api.server import app
from pipeline.base import BlockSignal, BlockStatus, FloridaPipelineContext, PipelineBlock
from pipeline.orchestrator import PipelineOrchestrator

client = TestClient(app)


# ── 1. FastAPI Endpoints & Schemas ────────────────────────────────────────────


def test_health_endpoint():
    resp = client.get("/health")
    assert resp.status_code == 200
    data = resp.json()
    assert data["status"] == "ok"
    assert data["service"] == "florida-scraper-api"
    assert data["version"] == settings.API_VERSION


def test_counties_endpoint():
    resp = client.get("/api/counties")
    assert resp.status_code == 200
    data = resp.json()
    assert data["total"] == len(data["counties"])
    assert data["total"] == len(COUNTY_KEY_MAP)
    assert "palmbeach" in data["counties"]


def test_scrape_invalid_county_returns_400():
    resp = client.post(
        "/api/scrape/florida",
        json={"case_id": "2024-CA-001", "county": "nonexistent_county"},
    )
    assert resp.status_code == 400
    assert "Unsupported county" in resp.json()["detail"]


def test_scrape_missing_required_fields_returns_422():
    resp = client.post("/api/scrape/florida", json={"county": "palmbeach"})
    assert resp.status_code == 422


def test_scrape_valid_request_with_mocked_runner(tmp_path):
    mock_result = {
        "success": True,
        "case_id": "50-2023-CA-001234",
        "county": "pb",
        "county_key": "pb",
        "files_dir": str(tmp_path),
        "downloaded_files": ["Complaint.pdf"],
        "file_count": 1,
        "block_statuses": {"Navigate to URL": "success"},
        "duration_seconds": 1.25,
        "error": None,
    }
    with patch("florida_api.server.run_florida_scrape", return_value=mock_result) as mocked:
        resp = client.post(
            "/api/scrape/florida",
            json={"case_id": "50-2023-CA-001234", "county": "palm beach", "headless": True},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["downloaded_files"] == ["Complaint.pdf"]
    mocked.assert_called_once()


def test_schemas_validation():
    req = ScrapeRequest(case_id="123", county="bay")
    assert req.headless is True
    with pytest.raises(ValidationError):
        ScrapeRequest(case_id="123")  # missing county

    resp = ScrapeResponse(success=True, case_id="123", county="bay")
    assert resp.downloaded_files == []
    assert resp.file_count == 0


# ── 2. County Registry & Config Consistency ───────────────────────────────────


@pytest.mark.parametrize("alias", list(COUNTY_KEY_MAP.keys()))
def test_all_county_aliases_resolve_to_valid_config(alias):
    canonical, cfg = resolve_county_config(alias)
    assert canonical == COUNTY_KEY_MAP[alias]
    assert isinstance(cfg, dict)
    assert "url" in cfg and cfg["url"]
    assert "county_name" in cfg


def test_county_resolution_whitespace_and_case_insensitive():
    canonical, cfg = resolve_county_config("  PaLm BeAcH  ")
    assert canonical == "pb"
    assert cfg["county_name"] == "pb"


def test_get_supported_counties_sorted():
    counties = get_supported_counties()
    assert counties == sorted(counties)


# ── 3. Pipeline Base & Orchestrator State Machine ─────────────────────────────


class _StubBlock(PipelineBlock):
    def __init__(self, name: str, signals: list[BlockSignal] | list[Exception]):
        super().__init__(name)
        self._outcomes = list(signals)
        self.calls = 0

    def execute(self, ctx) -> BlockSignal:
        self.calls += 1
        outcome = self._outcomes.pop(0) if self._outcomes else BlockSignal.OK
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


def _make_ctx(tmp_path: Path) -> FloridaPipelineContext:
    driver = MagicMock()
    pool = MagicMock()
    pool.close_and_refill.side_effect = lambda d: MagicMock()
    return FloridaPipelineContext(
        case_id="CASE-1",
        config={"county_name": "pb"},
        driver=driver,
        driver_pool=pool,
        files_dir=str(tmp_path),
    )


def test_florida_context_mutable_defaults_isolated(tmp_path):
    c1 = _make_ctx(tmp_path)
    c2 = _make_ctx(tmp_path)
    c1.block_statuses["A"] = BlockStatus.SUCCESS
    assert "A" not in c2.block_statuses


def test_orchestrator_happy_path(tmp_path):
    ctx = _make_ctx(tmp_path)
    blocks = [_StubBlock(f"B{i}", [BlockSignal.OK]) for i in range(5)]
    events = []
    orch = PipelineOrchestrator(
        blocks=blocks,
        on_status_change=lambda cid, name, st, reason=None: events.append((name, st)),
    )
    result = orch.run(ctx)
    assert result == SearchResult.SUCCESS
    assert all(ctx.block_statuses[f"B{i}"] == BlockStatus.SUCCESS for i in range(5))
    ctx.driver_pool.release_driver.assert_called_once()


def test_orchestrator_not_found_skips_remaining(tmp_path):
    ctx = _make_ctx(tmp_path)
    blocks = [
        _StubBlock("B0", [BlockSignal.OK]),
        _StubBlock("B1", [BlockSignal.OK]),
        _StubBlock("B2", [BlockSignal.NOT_FOUND]),
        _StubBlock("B3", [BlockSignal.OK]),
        _StubBlock("B4", [BlockSignal.OK]),
    ]
    result = PipelineOrchestrator(blocks=blocks).run(ctx)
    assert result == SearchResult.NOT_FOUND
    assert ctx.block_statuses["B2"] == BlockStatus.SKIPPED
    assert ctx.block_statuses["B3"] == BlockStatus.SKIPPED
    assert ctx.block_statuses["B4"] == BlockStatus.SKIPPED
    assert blocks[3].calls == 0


def test_orchestrator_stop_marks_failed_and_skips_remaining(tmp_path):
    ctx = _make_ctx(tmp_path)
    blocks = [
        _StubBlock("B0", [BlockSignal.OK]),
        _StubBlock("B1", [BlockSignal.STOP]),
        _StubBlock("B2", [BlockSignal.OK]),
    ]
    result = PipelineOrchestrator(blocks=blocks).run(ctx)
    assert result == SearchResult.ERROR
    assert ctx.block_statuses["B1"] == BlockStatus.FAILED
    assert ctx.block_statuses["B2"] == BlockStatus.SKIPPED


def test_orchestrator_retry_from_nav_rewinds_to_index_1(tmp_path):
    ctx = _make_ctx(tmp_path)
    b0 = _StubBlock("B0", [BlockSignal.OK])
    b1 = _StubBlock("B1", [BlockSignal.OK, BlockSignal.OK])
    b2 = _StubBlock("B2", [BlockSignal.RETRY_FROM_NAV, BlockSignal.OK])
    result = PipelineOrchestrator(blocks=[b0, b1, b2]).run(ctx)
    assert result == SearchResult.SUCCESS
    assert b0.calls == 1  # did not re-run B0
    assert b1.calls == 2  # rewound to B1
    assert b2.calls == 2


def test_orchestrator_driver_crash_recovers_and_rewinds_to_index_1(tmp_path):
    ctx = _make_ctx(tmp_path)
    b0 = _StubBlock("B0", [BlockSignal.OK])
    b1 = _StubBlock("B1", [BlockSignal.OK, BlockSignal.OK])
    b2 = _StubBlock("B2", [InvalidSessionIdException("dead session"), BlockSignal.OK])
    result = PipelineOrchestrator(blocks=[b0, b1, b2]).run(ctx)
    assert result == SearchResult.SUCCESS
    ctx.driver_pool.reset_vpn_pool.assert_called_once()
    ctx.driver_pool.close_and_refill.assert_called_once()
    assert b1.calls == 2


def test_orchestrator_exceeding_max_driver_retries_aborts(tmp_path):
    ctx = _make_ctx(tmp_path)
    b0 = _StubBlock("B0", [BlockSignal.OK])
    b1 = _StubBlock("B1", [InvalidSessionIdException("dead")] * 15)
    result = PipelineOrchestrator(blocks=[b0, b1]).run(ctx)
    assert result == SearchResult.ERROR
    assert ctx.block_statuses["B1"] == BlockStatus.FAILED


# ── 4. Runner & Driver Pool ───────────────────────────────────────────────────


def test_prepare_environment_sanitizes_and_sets_keywords(tmp_path):
    from state import state

    out_dir = _prepare_environment(
        case_id="50/2023:CA*001",
        county_name="pb",
        canonical_key="pb",
        output_dir=str(tmp_path),
        custom_keywords=None,
        custom_unwanted=None,
    )
    assert out_dir.exists()
    assert out_dir.name == "pb_50_2023_CA_001"
    assert "affidavit" not in state.keyword_list


def test_run_florida_scrape_filters_temp_files(tmp_path):
    mock_driver = MagicMock()

    def fake_orchestrator_run(ctx):
        target = Path(ctx.files_dir)
        (target / "Complaint.pdf").write_bytes(b"%PDF")
        (target / "partial.crdownload").write_bytes(b"tmp")
        (target / "debug.log").write_text("log")
        (target / "temp.tmp").write_text("tmp")
        ctx.block_statuses["Navigate to URL"] = BlockStatus.SUCCESS
        return SearchResult.SUCCESS

    with (
        patch("florida_api.runner.create_driver", return_value=mock_driver),
        patch("florida_api.runner.close_driver") as mock_close,
        patch("florida_api.runner.PipelineOrchestrator.run", side_effect=fake_orchestrator_run),
    ):
        res = run_florida_scrape(
            case_id="50-2023-CA-001",
            county="palmbeach",
            output_dir=str(tmp_path),
        )

    assert res["success"] is True
    assert res["downloaded_files"] == ["Complaint.pdf"]
    assert res["file_count"] == 1
    mock_close.assert_called_once_with(mock_driver)


def test_dummy_driver_pool_and_close_driver_safe():
    pool = DummyDriverPool("drv")
    assert pool.close_and_refill("drv") == "drv"
    pool.release_driver("drv")
    pool.reset_vpn_pool("drv")
    close_driver(None)  # should not raise


def test_dummy_driver_pool_refills_new_driver_when_configured(tmp_path):
    old_driver = MagicMock()
    new_driver = MagicMock()
    pool = DummyDriverPool(
        old_driver,
        config={"county_name": "pb"},
        headless=True,
        files_dir=str(tmp_path),
    )
    with patch("florida_api.driver_pool.create_driver", return_value=new_driver) as mock_create:
        refilled = pool.close_and_refill(old_driver)

    old_driver.quit.assert_called_once()
    mock_create.assert_called_once_with({"county_name": "pb"}, headless=True)
    assert refilled is new_driver
    assert pool.driver is new_driver


@pytest.mark.parametrize(
    "fl_county",
    [
        "dv", "oc", "lee", "seminole", "sarasota", "manatee", "pb", "bw", "md",
        "osceola", "volusia", "polk", "brevard", "pasco", "marion", "hillsborough",
        "clay", "stjohns", "lake", "okaloosa", "charlotte", "bay", "indian_river",
        "citrus", "flagler",
    ],
)
def test_scrape_endpoint_accepts_all_25_florida_counties(fl_county, tmp_path):
    mock_driver = MagicMock()
    with (
        patch("florida_api.runner.create_driver", return_value=mock_driver),
        patch("florida_api.runner.close_driver"),
        patch("florida_api.runner.PipelineOrchestrator.run", return_value=SearchResult.SUCCESS),
    ):
        resp = client.post(
            "/api/scrape/florida",
            json={"case_id": "2024-CA-000001", "county": fl_county, "output_dir": str(tmp_path)},
        )
    assert resp.status_code == 200
    body = resp.json()
    assert body["success"] is True
    assert body["county_key"] == fl_county

