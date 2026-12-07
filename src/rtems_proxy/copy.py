"""
functions for moving IOC assets into position for a remote IOC to access
"""

import os
import subprocess
from pathlib import Path

from .globals import GLOBALS


def save_current_version():
    """
    Save the current version string to a file in the NFS root so that the IOC
    can report its version on startup

    We use the env IOC_ORIGINAL_LOCATION as a proxy for the version string
    """
    version_file = (
        Path(GLOBALS.RTEMS_NFS_ROOT_PATH) / "runtime" / "rtems_proxy_version.txt"
    )
    version_file.parent.mkdir(parents=True, exist_ok=True)
    with open(version_file, "w") as vf:
        vf.write(str(GLOBALS.IOC_ORIGINAL_LOCATION) + "\n")


def check_new_version():
    """
    Check if the version string saved in the NFS root matches the current
    version string.

    We use the env IOC_ORIGINAL_LOCATION as a proxy for the version string
    """
    version_file = (
        Path(GLOBALS.RTEMS_NFS_ROOT_PATH) / "runtime" / "rtems_proxy_version.txt"
    )
    if not version_file.exists():
        return True

    with open(version_file) as vf:
        saved_version = vf.read().strip()

    return saved_version != str(GLOBALS.IOC_ORIGINAL_LOCATION)


def _legacy_file(name: str) -> str:
    """Return name if the legacy build has it, else raise listing what it has."""
    if not GLOBALS.IOC_BIN_PATH.is_dir():
        raise FileNotFoundError(f"{GLOBALS.IOC_BIN_PATH} does not exist")
    if not (GLOBALS.IOC_BIN_PATH / name).exists():
        present = sorted(p.name for p in GLOBALS.IOC_BIN_PATH.glob("*.boot"))
        raise FileNotFoundError(
            f"{name} not found in {GLOBALS.IOC_BIN_PATH}; it has {present}. "
            f"Legacy build files are named after IOC_NAME ({GLOBALS.IOC_NAME})."
        )
    return name


def ioc_binary_name(debug: bool = False) -> str:
    """
    Return the name of the legacy build's IOC binary in bin/RTEMS-beatnik to
    boot from: '<IOC_NAME>.boot' in upper case, or without '.boot' (the
    unstripped binary) for debug.
    """
    suffix = "" if debug else ".boot"
    return _legacy_file(f"{GLOBALS.IOC_NAME.upper()}{suffix}")


def copy_rtems(debug: bool = False):
    """
    Copy RTEMS IOC binary and startup assets to a location where the RTEMS IOC
    can access them.

    Copy mode is for legacy builds: data/, db/, dbd/ and the startup script
    st<IOC_NAME>.boot go flat into the NFS root, with st.cmd linking to the
    script. A generic-IOC build has no startup script and runs with --hybrid.
    """

    # these represent where the rtems-proxy container mounts the IOC NFS and TFTP
    # shares
    local_tftp_root = GLOBALS.RTEMS_TFTP_ROOT_PATH
    local_nfs_root = Path(GLOBALS.RTEMS_NFS_ROOT_PATH)

    if GLOBALS.IOC_GENERIC_BUILD:
        raise RuntimeError(
            f"{GLOBALS.IOC_ORIGINAL_LOCATION} is a generic-IOC build (it has"
            " ioc.boot), which has no startup script: start it with --hybrid"
        )

    ioc_bin = ioc_binary_name(debug)
    ioc_script_name = _legacy_file(f"st{GLOBALS.IOC_NAME.upper()}.boot")

    # copy the IOC runtime files to the NFS root
    os.chdir(GLOBALS.IOC_ORIGINAL_LOCATION)
    subprocess.run(
        [
            "rsync",
            "--delete",
            "--ignore-missing-args",
            "-r",
            "data",
            "db",
            "dbd",
            f"bin/RTEMS-beatnik/{ioc_script_name}",
            f"{local_nfs_root}",
        ],
        check=True,
    )

    # link the startup script to the fixed name 'st.cmd'; relative, so the
    # link resolves on the crate's NFS mount too
    ioc_script_path = local_nfs_root / GLOBALS.RTEMS_SCRIPT_DEFAULT_NAME
    ioc_script_path.unlink(missing_ok=True)
    ioc_script_path.symlink_to(ioc_script_name)

    # copy the .boot files to the TFTP root
    subprocess.run(
        [
            "rsync",
            f"bin/RTEMS-beatnik/{ioc_bin}",
            f"{local_tftp_root}",
        ],
        check=True,
    )

    # move the ioc_bin to a fixed name 'rtems.ioc.bin' in the TFTP root
    tftp_ioc_boot = Path(local_tftp_root) / GLOBALS.RTEMS_BINARY_DEFAULT_NAME
    tftp_ioc_boot.unlink(missing_ok=True)
    (Path(local_tftp_root) / ioc_bin).rename(tftp_ioc_boot)
