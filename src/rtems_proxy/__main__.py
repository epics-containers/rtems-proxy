import os
from datetime import datetime
from pathlib import Path
from time import sleep

import typer
from jinja2 import Template
from ruamel.yaml import YAML

from rtems_proxy.trace import parse_stack_trace
from rtems_proxy.utils import run_command

from . import __version__
from .configure import Configure, check_boot_settings
from .connect import ioc_connect, motboot_connect, report
from .copy import check_new_version, copy_rtems, save_current_version
from .globals import GLOBALS, reload_globals
from .hybrid import hybrid_prepare
from .macros import check_release_convention, check_support_yamls

__all__ = ["main"]

cli = typer.Typer()


def version_callback(value: bool):
    if value:
        typer.echo(__version__)
        raise typer.Exit()


@cli.callback()
def main(
    version: bool | None = typer.Option(
        None,
        "--version",
        callback=version_callback,
        is_eager=True,
        help="Print the version of ibek and exit",
    ),
):
    """
    Proxy for RTEMS IOCs controlling and monitoring
    """


def _load_instance_env(instance_path: Path) -> tuple[dict[str, str], str]:
    """
    Extract environment variables from a services repo IOC instance folder.
    Sets them in os.environ and returns (env_vars, domain).

    Expects:
      instance_path/values.yaml        (instance-level env vars)
      instance_path/../values.yaml     (global env vars and domain)
    """
    global_values = instance_path.parent / "values.yaml"
    instance_values = instance_path / "values.yaml"

    if not global_values.exists():
        typer.echo(f"Global settings file {global_values} not found")
        raise typer.Exit(1)
    if not instance_values.exists():
        typer.echo(f"Instance settings file {instance_values} not found")
        raise typer.Exit(1)

    env_vars: dict[str, str] = {}

    with open(global_values) as fp:
        yaml = YAML(typ="safe").load(fp)
    try:
        domain = yaml["global"]["domain"]
    except KeyError:
        typer.echo(f"{global_values} global.domain key missing")
        raise typer.Exit(1) from None
    try:
        for item in yaml["global"]["env"]:
            env_vars[item["name"]] = str(item["value"])
    except KeyError:
        typer.echo(f"{global_values} global.env key missing")
        raise typer.Exit(1) from None

    with open(instance_values) as fp:
        yaml = YAML(typ="safe").load(fp)
    try:
        for item in yaml["ioc-instance"]["env"]:
            env_vars[item["name"]] = str(item["value"])
    except KeyError:
        typer.echo(f"{instance_values} ioc-instance.env key missing")
        raise typer.Exit(1) from None

    env_vars["IOC_DOMAIN"] = domain

    # IOC_NAME is the deployment/instance name, i.e. the services instance
    # folder name (and the helm release / k8s service name). It must NOT be
    # derived from IOC_ORIGINAL_LOCATION: that points at the legacy build
    # folder, whose basename can differ from the instance name (e.g.
    # bl-va-ioc-01 vs bl19i-va-ioc-01). Using the build folder name produced
    # the wrong TFTP boot path (/iocs/bl-va-ioc-01/rtems.ioc.bin), NFS mount
    # and rtems-client-name. The instance folder name is the authoritative
    # source, matching the $(IOC_NAME) subPathExpr volume mounts.
    env_vars["IOC_NAME"] = instance_path.name

    for name, value in env_vars.items():
        os.environ[name] = value

    return env_vars, domain


@cli.command()
def start(
    copy: bool = typer.Option(
        True, "--copy/--no-copy", help="copy binaries before connecting"
    ),
    connect: bool = typer.Option(
        True, "--connect/--no-connect", help="connect to the IOC console"
    ),
    reboot: bool = typer.Option(
        True,
        "--reboot/--no-reboot",
        help="always reboot the IOC (default), or never reboot it; a crate "
        "at the MOTBoot prompt has no IOC running and is booted either way",
    ),
    reboot_on_changes: bool = typer.Option(
        False,
        "--reboot-on-changes",
        help="reboot only if IOC_ORIGINAL_LOCATION differs from the one the "
        "IOC last booted; overrides --reboot/--no-reboot",
    ),
    configure: bool = typer.Option(
        True, "--configure/--no-configure", help="configure motBoot when rebooting"
    ),
    raise_errors: bool = typer.Option(
        True, "--raise-errors/--no-raise-errors", help="raise errors instead of exiting"
    ),
    hybrid: bool = typer.Option(
        False,
        "--hybrid/--no-hybrid",
        help="hybrid mode: generate runtime from ibek+msi before copying",
    ),
    instance: Path | None = typer.Option(
        None,
        help="path to IOC instance folder in a services repo "
        "(e.g. .../services/bl19i-va-ioc-01); "
        "extracts env vars from values.yaml so you don't have to export them",
        exists=True,
        file_okay=False,
    ),
    use_console: bool | None = typer.Option(
        None,
        "--use-console/--no-use-console",
        help="connect via conserver instead of telnet "
        "(defaults to the RTEMS_USE_CONSOLE env var)",
    ),
):
    """
    Starts an RTEMS IOC. Places the IOC binaries in the expected location,
    restarts the IOC and connects stdio to the IOC console.

    This should be called inside of a runtime IOC container after ibek
    has generated the runtime assets for the IOC.

    The standard 'start.sh' in the runtime IOC will call this entry point if
    it detects that EPICS_HOST_ARCH==RTEMS-beatnik

    args:
    copy:    Copy the RTEMS binaries to the IOCs TFTP and NFS directories first
    connect: Connect to the IOC console after rebooting
    reboot:  Reboot the IOC once the binaries are copied and the connection is
             made, or with --no-reboot never reboot it. Ignored if connect is
             False. A crate found at the MOTBoot prompt has no IOC running
             and is booted either way; with --no-reboot a crate in an unknown
             state is attached to as it is.
    reboot_on_changes: Reboot only if IOC_ORIGINAL_LOCATION differs from the
             version saved when the IOC last booted. Overrides reboot.
             The version is saved when the IOC reboots, or when it was
             already current, so a change skipped by --no-reboot is still
             seen by a later --reboot-on-changes.
    use_console: Connect via conserver ('console RTEMS_CONSOLE') instead of
             telnet. RTEMS_CONSOLE must then hold the console name, not
             host:port.
    """
    if instance:
        _load_instance_env(instance)
        reload_globals()

    report(
        f"Remote control startup of RTEMS IOC {GLOBALS.IOC_NAME}"
        f" at {GLOBALS.RTEMS_IOC_IP}"
    )
    if hybrid:
        hybrid_prepare(instance_path=instance)
    elif copy:
        copy_rtems()

    changed = check_new_version()
    if reboot_on_changes:
        reboot = changed
        report(
            "IOC definition has changed, rebooting to pick up changes"
            if changed
            else "IOC definition unchanged, not rebooting"
        )

    if connect:
        assert GLOBALS.RTEMS_CONSOLE, "No RTEMS console defined"
        rebooted = ioc_connect(
            GLOBALS.RTEMS_CONSOLE,
            reboot=reboot,
            attach=True,
            raise_errors=raise_errors,
            configure=configure,
            use_console=(
                GLOBALS.RTEMS_USE_CONSOLE if use_console is None else use_console
            ),
        )
        # the version records what the IOC is running: save it only when the
        # IOC booted this version, or was already running it
        if rebooted or not changed:
            save_current_version()
    else:
        report("IOC console connection disabled. ")


@cli.command()
def dev(
    ioc_repo: Path = typer.Argument(
        ...,
        help="The beamline/accelerator repo holding the IOC instance",
        file_okay=False,
        exists=True,
    ),
    ioc_name: str = typer.Argument(
        ...,
        help="The name of the IOC instance to work on",
    ),
):
    """
    Sets up a devcontainer to work on an IOC instance. Must be run from within
    the developer container for the generic IOC that the instance uses.

    args:
    ioc_repo: The path to the IOC repository that holds the instance
    ioc_name: The name of the IOC instance to work on
    """

    ioc_path = ioc_repo / "services" / ioc_name
    env_vars, domain = _load_instance_env(ioc_path)

    this_dir = Path(__file__).parent
    template = Path(this_dir / "rsync.sh.jinja").read_text()

    script = Template(template).render(
        env_vars=env_vars,
        domain=domain,
        ioc_name=ioc_name,
        ioc_path=ioc_path,
    )

    script_file = Path("/tmp/dev_proxy.sh")
    script_file.write_text(script)

    typer.echo(f"\nIOC {ioc_name} dev environment prepared for {ioc_repo}")
    typer.echo("You can now change and compile support module or iocs.")
    typer.echo("Then start the ioc with '/epics/ioc/start.sh'")
    typer.echo(f"\n\nPlease first source {script_file} to set up the dev environment.")


@cli.command()
def configure(
    debug: bool = typer.Option(False, help="use debug ioc binary"),
    attach: bool = typer.Option(
        False, help="attach to the IOC console after configuration"
    ),
    dry_run: bool = typer.Option(
        False, help="print the configuration commands without applying them"
    ),
    use_console: bool | None = typer.Option(
        None,
        "--use-console/--no-use-console",
        help="use conserver console instead of telnet "
        "(defaults to the RTEMS_USE_CONSOLE env var)",
    ),
):
    """
    Configure the RTEMS IOC boot parameters
    """

    if dry_run:
        config = Configure(None, debug=debug, dry_run=True)
        config.apply_settings()
    else:
        assert GLOBALS.RTEMS_CONSOLE, "No RTEMS console defined"
        check_boot_settings()

        if use_console is None:
            use_console = GLOBALS.RTEMS_USE_CONSOLE
        telnet = motboot_connect(GLOBALS.RTEMS_CONSOLE, use_console=use_console)
        config = Configure(telnet, debug=debug, dry_run=False)
        config.apply_settings()
        telnet.close()
        if attach:
            run_command(telnet.command)


@cli.command()
def stress(
    use_console: bool | None = typer.Option(
        None,
        "--use-console/--no-use-console",
        help="connect via conserver instead of telnet "
        "(defaults to the RTEMS_USE_CONSOLE env var)",
    ),
):
    """
    Stress test the IOC by constantly rebooting and checking for failed boot

    Aborts and prints the time when a failed boot is detected
    """
    if not GLOBALS.RTEMS_CONSOLE:
        raise ValueError("RTEMS_CONSOLE must be set")

    if use_console is None:
        use_console = GLOBALS.RTEMS_USE_CONSOLE

    tries = 0
    try:
        while True:
            tries += 1
            print(f">>>>>> REBOOT ATTEMPT {tries} <<<<<<<")
            ioc_connect(
                GLOBALS.RTEMS_CONSOLE,
                reboot=True,
                attach=False,
                raise_errors=True,
                use_console=use_console,
            )
            sleep(5)
    except Exception as e:
        msg = f"\n\nIOC boot number {tries} failed at {datetime.now()}.\n\n"
        raise RuntimeError(msg) from e


@cli.command()
def trace(
    trace_file: Path = typer.Argument(
        ...,
        help="The path to the file containing the stack trace",
        file_okay=True,
        exists=True,
    ),
):
    """
    Parse a stack trace from a RTEMS failure
    """
    trace = trace_file.read_text()
    parse_stack_trace(trace)


@cli.command()
def check(
    instance: Path | None = typer.Option(
        None,
        help="path to IOC instance folder in a services repo "
        "(e.g. .../services/bl19i-va-ioc-01); "
        "extracts env vars from values.yaml so you don't have to export them",
        exists=True,
        file_okay=False,
    ),
    convention: bool = typer.Option(
        True,
        "--convention/--no-convention",
        help="also audit configure/RELEASE macro naming",
    ),
):
    """
    Check the generic IOC for support-module macro problems, without running
    the hybrid pipeline.

    Reports support YAMLs whose $(MACRO) is defined under a different name in
    the build (which fails at msi time if the entity is ever instantiated), and
    optionally audits configure/RELEASE against the convention that a macro is
    its module directory name uppercased.
    """
    if not instance and not os.getenv("IOC_ORIGINAL_LOCATION"):
        typer.echo(
            "Nothing to check: no --instance given and IOC_ORIGINAL_LOCATION is"
            " not set.\n\n"
            "This command needs the generic IOC build tree. Supply it either by\n"
            "  --instance <services instance folder>   (reads it from values.yaml), or\n"
            "  export IOC_ORIGINAL_LOCATION=<build tree>"
            "  (as the Helm environment does in a cluster).\n\n"
            f"Without either, it defaults to {GLOBALS.EPICS_ROOT / 'ioc'}, which is"
            " the in-container\nibek build layout and has no data/msi.vars to"
            " check against."
        )
        raise typer.Exit(2)

    if instance:
        _load_instance_env(instance)
        reload_globals()

    ioc_root = GLOBALS.IOC_ORIGINAL_LOCATION
    msi_vars = ioc_root / "data" / "msi.vars"
    if not msi_vars.exists():
        typer.echo(
            f"msi.vars not found at {msi_vars}\n"
            f"IOC_ORIGINAL_LOCATION is {ioc_root} — is that the right build tree,"
            " and has the IOC been built?"
        )
        raise typer.Exit(1)

    failed = False

    mismatches = check_support_yamls(ioc_root, msi_vars)
    if mismatches:
        failed = True
        typer.echo(f"{len(mismatches)} macro mismatch(es):\n")
        for mismatch in mismatches:
            typer.echo(mismatch.describe(msi_vars) + "\n")
    else:
        typer.echo("No macro mismatches found.")

    if convention:
        release = ioc_root / "configure" / "RELEASE"
        if not release.exists():
            typer.echo(f"\nNo configure/RELEASE at {release}, skipping audit.")
        else:
            violations = check_release_convention(release)
            if violations:
                typer.echo(
                    f"\n{len(violations)} RELEASE macro(s) do not follow the"
                    " module-name-uppercased convention:\n"
                )
                for macro, module, expected in violations:
                    typer.echo(f"  {macro:<18} -> {module:<22} expected {expected}")
                typer.echo(
                    "\nThese only break once a support YAML references the"
                    " expected name, but are a latent trap until renamed."
                )
            else:
                typer.echo("\nAll RELEASE macros follow the naming convention.")

    if failed:
        raise typer.Exit(1)


if __name__ == "__main__":
    cli()
