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


def ioc_binary_name(debug: bool = False) -> str:
    """
    Return the name of the IOC binary in bin/RTEMS-beatnik to boot from.

    An IOC built from the generic-IOC project has the fixed PROD name 'ioc',
    giving the binary 'ioc' (unstripped, used for debug) and the boot image
    'ioc.boot'. A legacy IOC built on the DLS build server names them after
    the IOC instance in upper case, e.g. 'BL06I-MO-IOC-02' and
    'BL06I-MO-IOC-02.boot'. The generic name wins when both exist.
    """
    bin_dir = GLOBALS.IOC_ORIGINAL_LOCATION / "bin" / "RTEMS-beatnik"
    suffix = "" if debug else ".boot"
    generic = f"ioc{suffix}"
    if (bin_dir / generic).exists():
        return generic
    return f"{GLOBALS.IOC_NAME.upper()}{suffix}"


def copy_rtems(debug: bool = False):
    """
    Copy RTEMS IOC binary and startup assets to a location where the RTEMS IOC
    can access them
    """

    # these represent where the rtems-proxy container mounts the IOC NFS and TFTP
    # shares
    local_tftp_root = GLOBALS.RTEMS_TFTP_ROOT_PATH
    local_nfs_root = f"{GLOBALS.RTEMS_NFS_ROOT_PATH}"

    sts = list(Path(GLOBALS.IOC_ORIGINAL_LOCATION).glob("bin/RTEMS-beatnik/st*"))
    if len(sts) == 0:
        ioc_script_name = "st.cmd"
    else:
        ioc_script_name = sts[0].name

    # copy the IOC runtime files to the NFS root
    # Note --ignore-missing-args as the 'Hybrid' IOC wont have /db or startup script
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

    # symlink the ioc startup script to a fixed name 'st.cmd'
    ioc_script_path = Path(local_nfs_root) / GLOBALS.RTEMS_SCRIPT_DEFAULT_NAME
    ioc_script_path.unlink(missing_ok=True)
    ioc_script_path.symlink_to(Path(local_nfs_root) / ioc_script_name)

    ioc_bin = ioc_binary_name(debug)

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
