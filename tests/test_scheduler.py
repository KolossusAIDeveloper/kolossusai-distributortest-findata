"""Tests for the in-process pipeline scheduler (offline — no live feeds)."""
from __future__ import annotations

import importlib
import sys
from unittest.mock import MagicMock, patch


def test_scheduler_module_imports():
    """Scheduler module must import without APScheduler installed."""
    # Remove cached module so we re-import
    for key in list(sys.modules.keys()):
        if "findata.scheduler" in key:
            del sys.modules[key]

    with patch.dict(sys.modules, {"apscheduler": None,
                                   "apscheduler.schedulers": None,
                                   "apscheduler.schedulers.background": None,
                                   "apscheduler.triggers": None,
                                   "apscheduler.triggers.cron": None}):
        import findata.scheduler as sched
        # With APScheduler unavailable, start_scheduler should be a no-op
        result = sched.start_scheduler()
        assert result is None


def test_start_scheduler_returns_scheduler_object():
    """With APScheduler mocked, start_scheduler returns a scheduler."""
    for key in list(sys.modules.keys()):
        if "findata.scheduler" in key:
            del sys.modules[key]

    mock_scheduler = MagicMock()
    mock_bg_cls = MagicMock(return_value=mock_scheduler)
    mock_cron = MagicMock()

    mock_apscheduler = MagicMock()
    mock_apscheduler.schedulers.background.BackgroundScheduler = mock_bg_cls
    mock_apscheduler.triggers.cron.CronTrigger = mock_cron

    with patch.dict(sys.modules, {
        "apscheduler": mock_apscheduler,
        "apscheduler.schedulers": mock_apscheduler.schedulers,
        "apscheduler.schedulers.background": mock_apscheduler.schedulers.background,
        "apscheduler.triggers": mock_apscheduler.triggers,
        "apscheduler.triggers.cron": mock_apscheduler.triggers.cron,
    }):
        with patch("findata.scheduler._seed_today_if_missing"):
            import findata.scheduler as sched
            sched.APSCHEDULER_AVAILABLE = True
            sched.BackgroundScheduler = mock_bg_cls
            sched.CronTrigger = mock_cron

            result = sched.start_scheduler()
            # Scheduler start() should have been called
            mock_scheduler.start.assert_called_once()


def test_run_morning_pipeline_skips_holiday():
    """Pipeline stage should skip on a market holiday."""
    mock_cal_instance = MagicMock()
    mock_cal_instance.day_status.return_value = "HALT_NO_PUBLISH"
    mock_cal_cls = MagicMock(return_value=mock_cal_instance)

    # HolidayCalendar is imported inside _run_morning_pipeline — patch at source
    with patch("findata.calendars.holiday_calendar.HolidayCalendar", mock_cal_cls):
        with patch("findata.shadow.morning_pipeline.circuit_breaker_check") as mock_cb:
            import findata.scheduler as sched
            # Reload to pick up the patch
            import importlib
            importlib.reload(sched)
            with patch.object(
                sys.modules["findata.calendars.holiday_calendar"],
                "HolidayCalendar",
                mock_cal_cls,
            ):
                sched._run_morning_pipeline("morning_run")
                mock_cb.assert_not_called()


def test_seed_skips_when_state_exists(tmp_path, monkeypatch):
    """Seed run must not fire when today's state file already exists."""
    from datetime import date
    import findata.scheduler as sched

    # Create a fake state directory with today's file
    state_dir = tmp_path / "state"
    state_dir.mkdir()
    state_file = state_dir / f"{date.today().isoformat()}.json"
    state_file.write_text("{}")

    monkeypatch.chdir(tmp_path)

    with patch("findata.scheduler._run_morning_pipeline") as mock_run:
        sched._seed_today_if_missing()
        mock_run.assert_not_called()
