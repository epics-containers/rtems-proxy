"""
Tests for picking the IOC binary to boot from bin/RTEMS-beatnik.
"""

import pytest

from rtems_proxy.copy import ioc_binary_name
from rtems_proxy.globals import reload_globals


@pytest.fixture
def ioc_bin_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("IOC_ORIGINAL_LOCATION", str(tmp_path))
    monkeypatch.setenv("IOC_NAME", "bl06i-mo-ioc-02")
    reload_globals()
    bin_dir = tmp_path / "bin" / "RTEMS-beatnik"
    bin_dir.mkdir(parents=True)
    yield bin_dir
    monkeypatch.undo()
    reload_globals()


@pytest.mark.parametrize("debug, expected", [(False, "ioc.boot"), (True, "ioc")])
def test_generic_ioc_binary(ioc_bin_dir, debug, expected):
    for name in ("ioc", "ioc.boot", "BL06I-MO-IOC-02", "BL06I-MO-IOC-02.boot"):
        (ioc_bin_dir / name).touch()
    assert ioc_binary_name(debug) == expected


@pytest.mark.parametrize(
    "debug, expected", [(False, "BL06I-MO-IOC-02.boot"), (True, "BL06I-MO-IOC-02")]
)
def test_legacy_ioc_binary(ioc_bin_dir, debug, expected):
    for name in ("BL06I-MO-IOC-02", "BL06I-MO-IOC-02.boot", "stBL06I-MO-IOC-02.boot"):
        (ioc_bin_dir / name).touch()
    assert ioc_binary_name(debug) == expected
