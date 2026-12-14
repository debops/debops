# Set up an Ansible Controller with DebOps support as a Docker container
#
# Copyright (C) 2017-2026 Maciej Delmanowski <drybjed@gmail.com>
# Copyright (C) 2017-2026 DebOps <https://debops.org/>
# SPDX-License-Identifier: GPL-3.0-or-later


# Basic usage:
#
#     docker build -t debops .
#     docker run --name <container> -h controller.example.org -i -t debops
#
# On the first start, the entry script creates a modern DebOps project
# directory in the 'src/controller' path of the container, with the
# controller host active in the inventory.
#
#     cd src/controller
#     debops run bootstrap
#     debops run common --diff
#
# To keep the project directory between container runs, mount a Docker
# volume over the 'src' path of the container:
#
#     docker volume create controller-project
#     docker run -v controller-project:/home/ansible/src \
#                --name <container> -h controller.example.org -i -t debops
#
# An existing project directory in the volume is used as it is; an
# empty volume is left untouched, so that a project can be initialized
# by hand:
#
#     debops project init --type modern src/controller
#
# To skip building the manual pages (faster, useful for testing):
#
#     docker build --build-arg WITH_MANPAGES=0 -t debops .


FROM debian:trixie-slim AS builder

ARG WITH_MANPAGES=1

LABEL maintainer="Maciej Delmanowski <drybjed@gmail.com>" \
      org.opencontainers.image.title="debops" \
      org.opencontainers.image.description="Ansible Controller host with DebOps support" \
      org.opencontainers.image.url="https://debops.org/" \
      org.opencontainers.image.documentation="https://docs.debops.org/" \
      org.opencontainers.image.source="https://github.com/debops/debops" \
      org.opencontainers.image.licenses="GPL-3.0-or-later" \
      org.opencontainers.image.authors="DebOps <https://debops.org/>"

RUN apt-get -q update \
    && DEBIAN_FRONTEND=noninteractive apt-get \
       --no-install-recommends -yq install \
       python3-pip \
       python3-setuptools \
       python3-toml \
       python3-wheel \
       python3-yaml \
       make \
       git \
    && if [ "${WITH_MANPAGES}" = "1" ] ; then \
         DEBIAN_FRONTEND=noninteractive apt-get \
           --no-install-recommends -yq install \
           python3-pypandoc \
           python3-sphinx \
           python3-sphinx-rtd-theme \
           pandoc ; \
       fi \
    && rm -rf /var/lib/apt/lists/*

COPY . /root/src/debops
WORKDIR /root/src/debops
RUN if [ "${WITH_MANPAGES}" = "1" ] ; then make man wheel-quiet ; else make wheel-quiet ; fi \
    && cp lib/docker/docker-entrypoint /usr/local/bin/

FROM debian:trixie-slim

LABEL maintainer="Maciej Delmanowski <drybjed@gmail.com>" \
      org.opencontainers.image.title="debops" \
      org.opencontainers.image.description="Ansible Controller host with DebOps support" \
      org.opencontainers.image.url="https://debops.org/" \
      org.opencontainers.image.documentation="https://docs.debops.org/" \
      org.opencontainers.image.source="https://github.com/debops/debops" \
      org.opencontainers.image.licenses="GPL-3.0-or-later" \
      org.opencontainers.image.authors="DebOps <https://debops.org/>"

RUN apt-get -q update \
    && DEBIAN_FRONTEND=noninteractive apt-get \
       --no-install-recommends -yq install \
       iproute2 \
       iputils-ping \
       vim \
       openssh-client \
       python3-apt \
       python3-cryptography \
       python3-distro \
       python3-dnspython \
       python3-ldap \
       python3-netaddr \
       python3-pip \
       python3-setuptools \
       python3-toml \
       python3-wheel \
       procps \
       sudo \
       tree \
       sshpass \
       make \
       git \
       man-db \
    && pip3 install --no-cache-dir --break-system-packages ansible \
    && echo "Cleaning up cache directories..." \
    && rm -rf /var/lib/apt/lists/* /var/cache/apt/archives/*.deb /root/.cache/* \
    && echo "Etc/UTC" > /etc/timezone

COPY --from=builder /root/src/debops/dist /root/src/debops/dist
COPY --from=builder /usr/local/bin/docker-entrypoint /usr/local/bin/docker-entrypoint
COPY lib/docker/controller.yml /usr/local/share/debops/controller.yml

RUN pip3 install --no-cache-dir --break-system-packages /root/src/debops/dist/pypi/debops-*.whl \
    && chmod +x /usr/local/bin/docker-entrypoint \
    && rm -rf /root/src /root/.cache/*

RUN groupadd --system admins \
    && echo "%admins ALL = (ALL:ALL) NOPASSWD: SETENV: ALL" > /etc/sudoers.d/admins \
    && chmod 0440 /etc/sudoers.d/admins \
    && useradd --user-group --create-home --shell /bin/bash \
       --home-dir /home/ansible --groups admins ansible \
    && install -d -o ansible -g ansible /home/ansible/src

# Switch to the unprivileged user
USER ansible
WORKDIR /home/ansible

# Docker does not set expected environment variables by default
# Ref: https://stackoverflow.com/questions/54411218/
ENV USER=ansible

ENTRYPOINT ["/usr/local/bin/docker-entrypoint"]
CMD ["/bin/bash"]
