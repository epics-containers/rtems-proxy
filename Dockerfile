# This container is bases on epics-base so that we have access to the msi tool
# and CA client tools for diagnostics.
FROM ghcr.io/epics-containers/epics-base-developer:7.0.10ec1 AS developer

# Add any system dependencies for the developer/build environment here
# conserver-client provides /usr/bin/console for RTEMS_USE_CONSOLE mode
RUN apt-get update -y && apt-get install -y --no-install-recommends \
    conserver-client \
    rsync \
    telnet \
    && apt-get dist-clean

# The build stage installs the context into the venv
FROM developer AS build

# Change the working directory to the `app` directory
# and copy in the project
WORKDIR /app
COPY . /app
RUN chmod o+wrX .

# Tell uv sync to install python in a known location so we can copy it out later
ENV UV_PYTHON_INSTALL_DIR=/python

# Sync the project without its dev dependencies
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-editable --no-dev

ENV PATH=/app/.venv/bin:$PATH

# Create directories for hybrid mode compatibility in devcontainers
RUN mkdir -p /epics/ioc /epics/runtime /ioc_tftp /ioc_nfs

# rtems-proxy rewrites the ibek-defs symlink farm and generates runtime assets
# at start time. In the cluster it runs as a non-root user, so these dirs must
# be writable+traversable by all (the symlink unlink/create needs w+x on the
# dir, not just r). Mounted volumes (/ioc_nfs, /ioc_tftp) get write access from
# the pod securityContext, not here.
RUN mkdir -p /epics/ibek-defs /epics/runtime /epics/autosave \
    && chmod a+rwx /epics/ibek-defs /epics/runtime /epics/autosave

# The runtime stage copies the built venv into a runtime container
FROM ghcr.io/epics-containers/epics-base-runtime:7.0.10ec6 AS runtime

# rtems-proxy runs rsync to place IOC assets, telnet to reach the IOC console
# and /usr/bin/console (conserver-client) for RTEMS_USE_CONSOLE mode
RUN apt-get update -y && apt-get install -y --no-install-recommends \
    conserver-client \
    rsync \
    telnet \
    && apt-get dist-clean

# Copy the python installation from the build stage
COPY --from=build /python /python

# Copy the environment, but not the source code
COPY --from=build /app/.venv /app/.venv
ENV PATH=/app/.venv/bin:$PATH

# rtems-proxy rewrites the ibek-defs symlink farm and generates runtime assets
# at start time as a non-root user in the cluster, so these dirs must be
# writable+traversable by all (symlink unlink/create needs w+x on the dir).
RUN mkdir -p /epics/ibek-defs /epics/runtime /epics/autosave \
    && chmod a+rwx /epics/ibek-defs /epics/runtime /epics/autosave

# change this entrypoint if it is not the same as the repo
ENTRYPOINT ["rtems-proxy"]
CMD ["--version"]
