"""
Tests for the start command's reboot flags and when it saves the version.
"""

import pytest
from typer.testing import CliRunner

import rtems_proxy.__main__ as main_mod
from rtems_proxy.globals import reload_globals


@pytest.fixture
def start(monkeypatch):
    """Return a function that runs 'start' with the crate mocked out."""
    monkeypatch.setenv("RTEMS_CONSOLE", "host:7000")
    reload_globals()
    calls: dict = {"saved": False}

    def run(args: list[str], changed: bool, rebooted: bool | None) -> dict:
        def fake_ioc_connect(host_and_port, **kwargs):
            calls.update(kwargs)
            # the crate reboots when asked, unless the test says otherwise
            return kwargs["reboot"] if rebooted is None else rebooted

        def save():
            calls["saved"] = True

        monkeypatch.setattr(main_mod, "ioc_connect", fake_ioc_connect)
        monkeypatch.setattr(main_mod, "check_new_version", lambda: changed)
        monkeypatch.setattr(main_mod, "save_current_version", save)
        result = CliRunner().invoke(main_mod.cli, ["start", "--no-copy", *args])
        assert result.exit_code == 0, result.output
        return calls

    yield run
    monkeypatch.undo()
    reload_globals()


@pytest.mark.parametrize(
    "args, changed, reboot, saved, rebooted",
    [
        ([], False, True, True, None),
        ([], True, True, True, None),
        (["--reboot"], True, True, True, None),
        (["--no-reboot"], False, False, True, None),
        # never reboot; keep the change for a later --reboot-on-changes
        (["--no-reboot"], True, False, False, None),
        # a crate at MOTBoot is booted anyway, so the new version is saved
        (["--no-reboot"], True, False, True, True),
        (["--reboot-on-changes"], False, False, True, None),
        (["--reboot-on-changes"], True, True, True, None),
        (["--no-reboot", "--reboot-on-changes"], True, True, True, None),
        (["--reboot", "--reboot-on-changes"], False, False, True, None),
    ],
)
def test_start_reboot(start, args, changed, reboot, saved, rebooted):
    calls = start(args, changed, rebooted)
    assert calls["reboot"] is reboot
    assert calls["saved"] is saved
