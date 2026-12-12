FILESEXTRAPATHS:prepend := "${THISDIR}/files:"
SRC_URI += "file://defconfig"
KBUILD_DEFCONFIG = ""
INSANE_SKIP:${PN}-src += "buildpaths"

