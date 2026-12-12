SUMMARY = "Aplicacao RT hibrida (Core 1 FIFO + Core 0 telemetria via Ring Buffer lock-free)"
LICENSE = "MIT"
LIC_FILES_CHKSUM = "file://${COMMON_LICENSE_DIR}/MIT;md5=0835ade698e0bcf8506ecda2f7b4f302"

SRC_URI = " \
    file://rt_template.c \
    file://rt-template.service \
"

S = "${WORKDIR}"

inherit systemd

SYSTEMD_PACKAGES = "${PN}"
SYSTEMD_SERVICE:${PN} = "rt-template.service"
SYSTEMD_AUTO_ENABLE:${PN} = "disable"

do_compile() {
    ${CC} ${CFLAGS} -O2 -Wall -Wextra -std=c11 \
        ${S}/rt_template.c -o ${B}/rt-template \
        ${LDFLAGS} -pthread
}

do_install() {
    install -d ${D}${bindir}
    install -m 0755 ${B}/rt-template ${D}${bindir}/rt-template

    if ${@bb.utils.contains('DISTRO_FEATURES', 'systemd', 'true', 'false', d)}; then
        install -d ${D}${systemd_system_unitdir}
        install -m 0644 ${S}/rt-template.service ${D}${systemd_system_unitdir}/rt-template.service
    fi
}

