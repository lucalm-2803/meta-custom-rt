do_install:append() {
    install -d ${D}${sysconfdir}/sysctl.d
    echo "kernel.sched_rt_runtime_us = -1" > ${D}${sysconfdir}/sysctl.d/99-rt.conf
    echo "vm.compact_unevictable_allowed = 0" >> ${D}${sysconfdir}/sysctl.d/99-rt.conf
    echo "kernel.sched_rt_runtime_us = -1" >> ${D}${sysconfdir}/sysctl.conf
    echo "vm.compact_unevictable_allowed = 0" >> ${D}${sysconfdir}/sysctl.conf
}
