"""
A few global definitions
"""

import os
from pathlib import Path


class _Globals:
    """Helper class for accessing global constants."""

    def __init__(self) -> None:
        ########################################################################
        ## Constants
        ########################################################################

        self.RTEMS_BINARY_DEFAULT_NAME = "rtems.ioc.bin"
        self.RTEMS_SCRIPT_DEFAULT_NAME = "st.cmd"

        self.RTEMS_TFTP_ROOT_PATH = Path("/ioc_tftp")
        """ root folder of a mounted PVC in which to place IOC binaries """
        self.RTEMS_NFS_ROOT_PATH = Path("/ioc_nfs")
        """ root folder of a mounted NFS folder in which to place IOC runtime files """

        ########################################################################
        ## Values relating to IOCs built inside containers using ioc-template
        ########################################################################

        self.EPICS_ROOT = Path(os.getenv("EPICS_ROOT", "/epics/"))
        """Root of epics directory tree"""

        self.SUPPORT = Path(os.getenv("SUPPORT", self.EPICS_ROOT / "support"))
        """ The root folder for support modules """

        self.RUNTIME = self.EPICS_ROOT / "runtime"

        self.IBEK_DEFS_PATH = Path(
            os.getenv("IBEK_DEFS_PATH", self.EPICS_ROOT / "ibek-defs")
        )
        """ The folder where ibek support YAML definitions are symlinked """

        self.IOC_CONFIG_PATH = Path(
            os.getenv("IOC_CONFIG_PATH", self.EPICS_ROOT / "ioc" / "config")
        )
        """ The folder containing the ioc.yaml instance definition """

        self.EPICS_HOST_ARCH = os.getenv("EPICS_HOST_ARCH", "linux-x86_64")
        """ Host architecture """

        self.EPICS_TARGET_ARCH = os.getenv("EPICS_TARGET_ARCH", "RTEMS-beatnik")
        """ Cross compilation target architecture """

        ########################################################################
        ## Beamline level config from global.env in services/values.yaml
        ########################################################################

        self.RTEMS_IOC_GATEWAY = os.getenv("RTEMS_IOC_GATEWAY")
        """ gateway address for the RTEMS IOC hardware """

        self.RTEMS_IOC_NETMASK = os.getenv("RTEMS_IOC_NETMASK")
        """ netmask for the real RTEMS IOC hardware """

        self.RTEMS_NFS_IP = os.getenv("RTEMS_NFS_IP")
        """ address of an NFS server that the RTEMS IOC can access """

        self.RTEMS_TFTP_IP = os.getenv("RTEMS_TFTP_IP")
        """ address of a TFTP server that the RTEMS IOC can access """

        self.RTEMS_EPICS_NTP_SERVER = os.getenv("RTEMS_EPICS_NTP_SERVER")
        """ ip address for the ntp server """

        self.RTEMS_EPICS_NFS_MOUNT = os.getenv("RTEMS_EPICS_NFS_MOUNT")
        """ NFS mount point for the EPICS IOC """

        ########################################################################
        ## IOC instance config from globals.env in
        ## services/ioc_name/values.yaml
        ## these MUST be set for each RTEMS IOC instance
        ########################################################################

        self.RTEMS_IOC_IP = os.getenv("RTEMS_IOC_IP")
        """ address of the real RTEMS IOC  hardware """

        self.RTEMS_CONSOLE = os.getenv("RTEMS_CONSOLE")
        """ address:port to connect to the IOC console, or just the conserver
            console name (e.g. BL19I-VA-IOC-01) when RTEMS_USE_CONSOLE is set """

        self.RTEMS_USE_CONSOLE = os.getenv("RTEMS_USE_CONSOLE", "").lower() in (
            "1",
            "true",
            "yes",
            "on",
        )
        """ connect via conserver ('console RTEMS_CONSOLE') instead of telnet """

        self.RTEMS_CONSOLE_COMMAND = os.getenv(
            "RTEMS_CONSOLE_COMMAND", "/usr/bin/console"
        )
        """ conserver client command used when RTEMS_USE_CONSOLE is set; the
            console name is appended. An absolute path by default because the
            stdio-socket package installs an unrelated 'console' script into
            the venv, which is earlier on PATH. Add options here as needed,
            e.g. '/usr/bin/console -M <conserver-master>' """

        self.IOC_ORIGINAL_LOCATION = Path(
            os.getenv("IOC_ORIGINAL_LOCATION", self.EPICS_ROOT / "ioc")
        )
        """ The root folder to get IOC source and binaries from
            for legacy built IOCs, set to an IOC folder in prod or work
            for in-container (ibek) built IOCs /epics/ioc is the default
        """

        self.IOC_BUILD_NAME = self.IOC_ORIGINAL_LOCATION.name
        """ the basename of the legacy build folder (IOC_ORIGINAL_LOCATION),
            which can differ from IOC_NAME (the deployment/instance name), e.g.
            build folder 'bl-va-ioc-01' deployed as instance 'bl19i-va-ioc-01'.
            Boot binaries are not named after this: see IOC_GENERIC_BUILD. """

        self.IOC_DOMAIN = os.getenv("IOC_DOMAIN")
        """ The EPICS domain to use for this IOC, e.g. i19 """

        ########################################################################
        ## IOC instance config (defaults are normally sufficient)
        ########################################################################

        self.IOC_NAME = os.getenv("IOC_NAME", "NO_IOC_NAME")
        """ the lowercase name of this IOC (derived from the instance folder name) """

        self.IOC_BIN_PATH = self.IOC_ORIGINAL_LOCATION / "bin" / "RTEMS-beatnik"
        """ folder holding the IOC binaries and, for a legacy build, its
            startup script """

        self.IOC_GENERIC_BUILD = (self.IOC_BIN_PATH / "ioc.boot").exists()
        """ True for a build from the generic-IOC project, which has the fixed
            binary names 'ioc' / 'ioc.boot'. False for a legacy build from the
            DLS build server, whose binaries and startup script are named after
            the IOC in upper case: X, X.boot and stX.boot """

        self.RTEMS_NFS_MOUNT_POINT = (
            "/epics" if self.IOC_GENERIC_BUILD else f"/iocs/{self.IOC_NAME.upper()}"
        )
        """ where the crate mounts the NFS export. A legacy startup script runs
            'cd "/iocs/<IOC-NAME>"' or relies on its own folder, then loads
            dbd/ and db/ relative to it, so a legacy build mounts there """

        self.RTEMS_EPICS_SCRIPT = os.getenv(
            "RTEMS_EPICS_SCRIPT",
            f"{self.RUNTIME}/st.cmd"
            if self.IOC_GENERIC_BUILD
            else f"{self.RTEMS_NFS_MOUNT_POINT}/{self.RTEMS_SCRIPT_DEFAULT_NAME}",
        )
        """ override for the standard EPICS startup script filename """

        self.RTEMS_EPICS_BINARY = os.getenv(
            "RTEMS_EPICS_BINARY",
            f"/iocs/{self.IOC_NAME.lower()}/{self.RTEMS_BINARY_DEFAULT_NAME}",
        )
        """ override for the standard EPICS RTEMS binary TFTP file path """


GLOBALS = _Globals()


def reload_globals():
    """Re-initialize GLOBALS from current os.environ."""
    GLOBALS.__init__()
