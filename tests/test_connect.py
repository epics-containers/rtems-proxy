"""
Tests for ioc_connect's reboot and configure decisions, with a fake crate in
place of the telnet session. Nothing contacts a crate.
"""

import pytest

from rtems_proxy import connect as connect_mod
from rtems_proxy import telnet as telnet_mod
from rtems_proxy.connect import ioc_connect
from rtems_proxy.globals import reload_globals
from rtems_proxy.telnet import RtemsState, TelnetRTEMS

MOT, IOC, UNKNOWN = RtemsState.MOT, RtemsState.IOC, RtemsState.UNKNOWN


class FakeChild:
    def sendline(self, *args):
        pass

    def send(self, *args):
        pass

    def expect(self, *args, **kwargs):
        pass

    def close(self):
        pass


class FakeCrate(TelnetRTEMS):
    """TelnetRTEMS with the crate's state and reboots faked."""

    initial = IOC
    instances: list["FakeCrate"] = []

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.state = self.initial
        self.reboots: list[tuple[RtemsState, RtemsState]] = []
        FakeCrate.instances.append(self)

    def connect(self):
        self._child = FakeChild()  # type: ignore[assignment]

    def check_prompt(self, retries, timeout=15):
        return self.state

    def reboot(self, into):
        self.reboots.append((self.state, into))
        self.state = into
        self.ioc_rebooted = True


@pytest.fixture
def crate(monkeypatch):
    """Return a function that runs ioc_connect against a fake crate."""
    FakeCrate.instances = []
    configured: list[bool] = []

    class FakeConfigure:
        def __init__(self, telnet):
            pass

        def apply_settings(self):
            configured.append(True)

    monkeypatch.setattr(connect_mod, "TelnetRTEMS", FakeCrate)
    monkeypatch.setattr(connect_mod, "Configure", FakeConfigure)
    monkeypatch.setattr(connect_mod, "check_boot_settings", lambda: None)
    monkeypatch.setattr(connect_mod, "sleep", lambda _: None)
    monkeypatch.setattr(telnet_mod, "sleep", lambda _: None)

    def run(state, reboot, configure):
        FakeCrate.initial = state
        rebooted = ioc_connect(
            "host:7000",
            reboot=reboot,
            configure=configure,
            attach=False,
            raise_errors=True,
        )
        fake = FakeCrate.instances[-1]
        return rebooted, fake.reboots, bool(configured)

    return run


@pytest.mark.parametrize(
    "state, reboot, configure, reboots, configured",
    [
        # no IOC running: always boot it
        (MOT, False, True, [(MOT, IOC)], True),
        (MOT, False, False, [(MOT, IOC)], False),
        (MOT, True, True, [(MOT, IOC)], True),
        # unknown state: only reboot when asked
        (UNKNOWN, False, True, [], False),
        (UNKNOWN, False, False, [], False),
        (UNKNOWN, True, True, [(UNKNOWN, MOT), (MOT, IOC)], True),
        (UNKNOWN, True, False, [(UNKNOWN, IOC)], False),
        # running IOC: only reboot when asked
        (IOC, False, True, [], False),
        (IOC, False, False, [], False),
        (IOC, True, True, [(IOC, MOT), (MOT, IOC)], True),
        (IOC, True, False, [(IOC, IOC)], False),
    ],
)
def test_ioc_connect(crate, state, reboot, configure, reboots, configured):
    result = crate(state, reboot, configure)
    assert result == (bool(reboots), reboots, configured)


def test_missing_tree_checked_before_connecting(monkeypatch, tmp_path):
    monkeypatch.setenv("IOC_ORIGINAL_LOCATION", str(tmp_path / "missing"))
    monkeypatch.delenv("RTEMS_EPICS_SCRIPT", raising=False)
    reload_globals()
    FakeCrate.instances = []
    monkeypatch.setattr(connect_mod, "TelnetRTEMS", FakeCrate)
    try:
        with pytest.raises(ValueError, match="does not exist"):
            ioc_connect("host:7000", reboot=True, configure=True, attach=False)
        assert FakeCrate.instances == []
    finally:
        monkeypatch.undo()
        reload_globals()
