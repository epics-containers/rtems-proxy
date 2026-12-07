"""
Tests for copy mode: picking the binary and startup script from
bin/RTEMS-beatnik, placing them for the crate, and the crate boot settings.
"""

import shutil
from pathlib import Path

import pytest

from rtems_proxy import copy as copy_mod
from rtems_proxy.configure import Configure
from rtems_proxy.copy import copy_rtems, ioc_binary_name
from rtems_proxy.globals import GLOBALS, reload_globals

LEGACY = ["BL06I-MO-IOC-02", "BL06I-MO-IOC-02.boot", "stBL06I-MO-IOC-02.boot"]
# a multi-IOC build folder, e.g. BL21I/PS, with a stray st*-gui file
MULTI = [
    f"{prefix}BL21I-PS-IOC-0{n}{suffix}"
    for n in (1, 2)
    for prefix, suffix in (("", ""), ("", ".boot"), ("st", ".boot"))
] + ["stmain-gui"]
GENERIC = ["ioc", "ioc.boot"]


@pytest.fixture
def make_tree(tmp_path, monkeypatch):
    """Return a function that builds an IOC tree and points GLOBALS at it."""
    monkeypatch.chdir(tmp_path)  # copy_rtems chdirs; restore cwd afterwards

    def make(ioc_name: str, files: list[str]) -> Path:
        tree = tmp_path / "build"
        bin_dir = tree / "bin" / "RTEMS-beatnik"
        bin_dir.mkdir(parents=True)
        for name in files:
            (bin_dir / name).write_text(name)
        monkeypatch.setenv("IOC_ORIGINAL_LOCATION", str(tree))
        monkeypatch.setenv("IOC_NAME", ioc_name)
        monkeypatch.delenv("RTEMS_EPICS_SCRIPT", raising=False)
        reload_globals()
        GLOBALS.RTEMS_NFS_ROOT_PATH = tmp_path / "nfs"
        GLOBALS.RTEMS_TFTP_ROOT_PATH = tmp_path / "tftp"
        GLOBALS.RTEMS_NFS_ROOT_PATH.mkdir()
        GLOBALS.RTEMS_TFTP_ROOT_PATH.mkdir()
        return tree

    yield make
    monkeypatch.undo()
    reload_globals()


@pytest.fixture
def fake_rsync(monkeypatch):
    """Replace rsync with a copy of the plain files named on its command line."""

    def run(cmd, check):
        dest = Path(cmd[-1])
        for src in cmd[1:-1]:
            if Path(src).is_file():
                shutil.copy(src, dest / Path(src).name)

    monkeypatch.setattr(copy_mod.subprocess, "run", run)


@pytest.mark.parametrize(
    "debug, expected", [(False, "BL06I-MO-IOC-02.boot"), (True, "BL06I-MO-IOC-02")]
)
def test_legacy_binary(make_tree, debug, expected):
    make_tree("bl06i-mo-ioc-02", LEGACY)
    assert ioc_binary_name(debug) == expected


def test_mismatched_name_lists_boot_files(make_tree):
    make_tree("bl06i-mo-ioc-99", LEGACY)
    with pytest.raises(FileNotFoundError, match="BL06I-MO-IOC-02.boot"):
        ioc_binary_name()


@pytest.mark.parametrize(
    "ioc_name, files", [("bl06i-mo-ioc-02", LEGACY), ("bl21i-ps-ioc-02", MULTI)]
)
def test_copy_legacy(make_tree, fake_rsync, ioc_name, files):
    make_tree(ioc_name, files)
    copy_rtems()

    name = ioc_name.upper()
    st_cmd = GLOBALS.RTEMS_NFS_ROOT_PATH / "st.cmd"
    # relative, so it also resolves on the crate's NFS mount
    assert st_cmd.readlink() == Path(f"st{name}.boot")
    assert st_cmd.read_text() == f"st{name}.boot"
    tftp_bin = GLOBALS.RTEMS_TFTP_ROOT_PATH / "rtems.ioc.bin"
    assert tftp_bin.read_text() == f"{name}.boot"


def test_copy_legacy_missing_script(make_tree, fake_rsync):
    make_tree("bl06i-mo-ioc-02", LEGACY[:2])
    with pytest.raises(FileNotFoundError, match="stBL06I-MO-IOC-02.boot"):
        copy_rtems()


def test_copy_generic_needs_hybrid(make_tree, fake_rsync):
    make_tree("bl19i-va-ioc-01", GENERIC)
    with pytest.raises(RuntimeError, match="--hybrid"):
        copy_rtems()


def test_copy_missing_tree(make_tree):
    make_tree("bl21i-ps-ioc-02", [])
    shutil.rmtree(GLOBALS.IOC_BIN_PATH)
    with pytest.raises(FileNotFoundError, match="RTEMS-beatnik does not exist"):
        copy_rtems()


def boot_settings(capsys) -> dict[str, str]:
    Configure(None, dry_run=True).apply_settings()
    lines = capsys.readouterr().out.splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line)


def test_configure_legacy(make_tree, capsys):
    make_tree("bl06i-mo-ioc-02", LEGACY)
    nvm = boot_settings(capsys)
    assert nvm["epics-nfsmount"].endswith("/bl06i-mo-ioc-02:/iocs/BL06I-MO-IOC-02")
    assert nvm["epics-script"] == "/iocs/BL06I-MO-IOC-02/st.cmd"


def test_configure_generic(make_tree, capsys):
    make_tree("bl19i-va-ioc-01", GENERIC)
    nvm = boot_settings(capsys)
    assert nvm["epics-nfsmount"].endswith("/bl19i-va-ioc-01:/epics")
    assert nvm["epics-script"] == "/epics/runtime/st.cmd"


def test_configure_script_override(make_tree, capsys, monkeypatch):
    tree = make_tree("bl19i-va-ioc-01", GENERIC)
    shutil.rmtree(tree / "bin")
    monkeypatch.setenv("RTEMS_EPICS_SCRIPT", "/somewhere/st.cmd")
    reload_globals()
    assert boot_settings(capsys)["epics-script"] == "/somewhere/st.cmd"


def test_configure_refuses_missing_tree(make_tree, capsys):
    tree = make_tree("bl19i-va-ioc-01", GENERIC)
    shutil.rmtree(tree / "bin")
    reload_globals()
    with pytest.raises(ValueError, match="does not exist"):
        boot_settings(capsys)
