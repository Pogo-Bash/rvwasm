# The image third-party native builds run in (shared/in-container.sh): rvwasm-build plus what KDE's CMake files look for on the host
# (gettext: KF6I18n's macros need msgfmt/msgmerge). Built once in the build VM: sudo docker build -t rvwasm-build-nq shared/container
FROM rvwasm-build:latest
USER root
RUN apt-get update && apt-get install -y --no-install-recommends gettext locales && rm -rf /var/lib/apt/lists/* && locale-gen C.UTF-8 || true
ENTRYPOINT []
