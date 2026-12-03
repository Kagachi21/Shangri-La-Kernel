#!/usr/bin/env python3
"""Backport SukiSU-Nova ke kernel 4.19 (kona / r8q).

Dipakai build.sh HANYA kalau KSU_SOURCE=sukisu-nova. Setiap transformasi
memakai pencocokan teks persis; kalau sumber upstream berubah sehingga pola
tidak ketemu, skrip keluar dengan status 1. Lebih baik build berhenti daripada
menghasilkan kernel yang diam-diam tidak sesuai maksud.

Celah API 4.19 vs SukiSU-Nova — semuanya diverifikasi dari log CI
(run 47153084361, probe drivers/kernelsu):

  hook/setuid_hook.c
      __NR_reboot                 -> hanya ada lewat <asm/unistd.h>
      current->seccomp.*          -> `struct seccomp` KOSONG bila CONFIG_SECCOMP=n
  infra/seccomp_cache.c
      SECCOMP_ARCH_NATIVE_NR,     -> belum ada di 4.19 (baru di 5.0); layout
      struct action_cache            `struct seccomp_filter` 6.x berbeda, menyalin
                                     mentah akan menulis di offset salah
  policy/app_profile.c
      seccomp.filter_count        -> tidak ada di 4.19
      seccomp_filter_release()    -> 4.19: put_seccomp_filter()
  hook/syscall_hook_manager.c
      register_trace_prio_sys_enter -> 4.19: register_trace_sys_enter
  policy/allowlist.c, supercall/supercall.c
      TWA_RESUME                  -> enum baru (>= 5.8); 4.19 masih bool notify

Yang SENGAJA tidak diperbaiki (dan tercatat di docs/04-feature-audit.md):
cache syscall seccomp dimatikan di 4.19, jadi `reboot` dari shell yang mewarisi
filter seccomp zygote bisa tertolak. Root, mount, dan supercall tetap normal.
"""

import os
import re
import sys

MARKER = ".ksu_nova_419_applied"


class PatchError(Exception):
    pass


def read(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def write(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write(text)


def sub_once(path, old, new, what):
    """Ganti `old` -> `new` tepat satu kali. Gagal keras kalau tidak ketemu."""
    text = read(path)
    n = text.count(old)
    if n == 0:
        raise PatchError("%s: pola tidak ditemukan — %s" % (what, path))
    if n > 1:
        raise PatchError("%s: pola muncul %d kali, harus unik — %s" % (what, n, path))
    write(path, text.replace(old, new, 1))


def check_kernel_419(kernel_dir):
    """Pastikan tree benar-benar 4.19 sebelum menambal hal khusus 4.19."""
    mk = os.path.join(kernel_dir, "Makefile")
    if not os.path.isfile(mk):
        raise PatchError("Makefile kernel tidak ada: %s" % mk)
    head = read(mk)[:4000]
    ver = re.search(r"^VERSION\s*=\s*(\d+)", head, re.M)
    pat = re.search(r"^PATCHLEVEL\s*=\s*(\d+)", head, re.M)
    if not ver or not pat:
        raise PatchError("tidak bisa membaca VERSION/PATCHLEVEL dari %s" % mk)
    major, minor = int(ver.group(1)), int(pat.group(1))
    if (major, minor) != (4, 19):
        raise PatchError(
            "patcher ini khusus 4.19, tree yang diberikan %d.%d — "
            "jangan pakai untuk versi lain" % (major, minor))


def patch_setuid_hook(ksu):
    p = os.path.join(ksu, "hook", "setuid_hook.c")

    # 1) __NR_reboot tidak ikut ditarik oleh <linux/seccomp.h> di 4.19.
    sub_once(
        p,
        "#include <linux/compiler.h>\n#include <linux/version.h>\n",
        "#include <linux/compiler.h>\n#include <linux/version.h>\n"
        "/* 4.19: __NR_reboot hanya tersedia lewat asm-generic/unistd.h dan\n"
        " * <linux/seccomp.h> tidak menariknya. */\n"
        "#include <asm/unistd.h>\n",
        "include asm/unistd.h",
    )

    # 2) current->seccomp hanya punya member kalau CONFIG_SECCOMP=y.
    sub_once(
        p,
        "        spin_lock_irq(&current->sighand->siglock);\n"
        "        ksu_seccomp_allow_cache(current->seccomp.filter, __NR_reboot);\n"
        "        ksu_set_task_tracepoint_flag(current);\n",
        "        spin_lock_irq(&current->sighand->siglock);\n"
        "#ifdef CONFIG_SECCOMP\n"
        "        ksu_seccomp_allow_cache(current->seccomp.filter, __NR_reboot);\n"
        "#endif\n"
        "        ksu_set_task_tracepoint_flag(current);\n",
        "guard seccomp manager",
    )
    sub_once(
        p,
        "        if (current->seccomp.mode == SECCOMP_MODE_FILTER && current->seccomp.filter) {\n"
        "            spin_lock_irq(&current->sighand->siglock);\n"
        "            ksu_seccomp_allow_cache(current->seccomp.filter, __NR_reboot);\n"
        "            spin_unlock_irq(&current->sighand->siglock);\n"
        "        }\n",
        "#ifdef CONFIG_SECCOMP\n"
        "        if (current->seccomp.mode == SECCOMP_MODE_FILTER && current->seccomp.filter) {\n"
        "            spin_lock_irq(&current->sighand->siglock);\n"
        "            ksu_seccomp_allow_cache(current->seccomp.filter, __NR_reboot);\n"
        "            spin_unlock_irq(&current->sighand->siglock);\n"
        "        }\n"
        "#endif\n",
        "guard seccomp allowlist",
    )


def patch_seccomp_cache(ksu):
    p = os.path.join(ksu, "infra", "seccomp_cache.c")
    sub_once(
        p,
        '#include "klog.h" // IWYU pragma: keep\n'
        '#include "infra/seccomp_cache.h"\n'
        "\n"
        "struct action_cache {\n",
        '#include "klog.h" // IWYU pragma: keep\n'
        '#include "infra/seccomp_cache.h"\n'
        "\n"
        "/* 4.19: struct seccomp_filter belum punya `cache` (action_cache) dan\n"
        " * SECCOMP_ARCH_NATIVE_NR belum ada — keduanya baru muncul di 5.0.\n"
        " * Menyalin layout 6.x ke sini akan menulis di offset yang salah dan\n"
        " * merusak memori, jadi seluruh mekanisme cache dimatikan. Efeknya hanya\n"
        " * satu: `reboot` dari shell yang mewarisi filter seccomp zygote bisa\n"
        " * tertolak. Root, mount, dan supercall tidak terpengaruh. */\n"
        "#if LINUX_VERSION_CODE >= KERNEL_VERSION(5, 0, 0)\n"
        "\n"
        "struct action_cache {\n",
        "buka guard seccomp_cache",
    )

    text = read(p)
    stub = (
        "\n#else /* < 5.0: cache syscall seccomp tidak tersedia */\n"
        "\n"
        "void ksu_seccomp_clear_cache(struct seccomp_filter *filter, int nr)\n"
        "{\n"
        "    (void)filter;\n"
        "    (void)nr;\n"
        "}\n"
        "\n"
        "void ksu_seccomp_allow_cache(struct seccomp_filter *filter, int nr)\n"
        "{\n"
        "    (void)filter;\n"
        "    (void)nr;\n"
        "}\n"
        "\n"
        "#endif /* LINUX_VERSION_CODE >= 5.0 */\n"
    )
    write(p, text.rstrip("\n") + "\n" + stub)


def patch_app_profile(ksu):
    p = os.path.join(ksu, "policy", "app_profile.c")

    sub_once(
        p,
        "void seccomp_filter_release(struct task_struct *tsk);\n",
        "void seccomp_filter_release(struct task_struct *tsk);\n"
        "/* 4.19 belum punya seccomp_filter_release(). Padanannya\n"
        " * put_seccomp_filter(), yang melakukan __put_seccomp_filter(tsk->seccomp.filter). */\n"
        "void put_seccomp_filter(struct task_struct *tsk);\n",
        "deklarasi put_seccomp_filter",
    )

    # `struct seccomp` kosong kalau CONFIG_SECCOMP=n -> seluruh body di-guard.
    sub_once(
        p,
        "static void disable_seccomp(void)\n"
        "{\n"
        "    struct task_struct *fake;\n",
        "static void disable_seccomp(void)\n"
        "{\n"
        "#ifdef CONFIG_SECCOMP\n"
        "    struct task_struct *fake;\n",
        "buka guard disable_seccomp",
    )

    # filter_count tidak ada di 4.19.
    sub_once(
        p,
        "    current->seccomp.filter = NULL;\n"
        "    atomic_set(&current->seccomp.filter_count, 0);\n",
        "    current->seccomp.filter = NULL;\n"
        "    /* 4.19 tidak punya seccomp.filter_count; tidak ada yang perlu direset. */\n",
        "hapus filter_count",
    )

    # Release filter: salinan `fake` dibuat SEBELUM filter di-NULL-kan, jadi
    # fake->seccomp.filter masih menunjuk filter lama.
    sub_once(
        p,
        "    seccomp_filter_release(fake);\n"
        "    kfree(fake);\n"
        "}\n",
        "    put_seccomp_filter(fake);\n"
        "    kfree(fake);\n"
        "#endif /* CONFIG_SECCOMP */\n"
        "}\n",
        "tutup guard disable_seccomp",
    )


def patch_syscall_hook_manager(ksu):
    p = os.path.join(ksu, "hook", "syscall_hook_manager.c")
    sub_once(
        p,
        "    ret = register_trace_prio_sys_enter(ksu_sys_enter_handler, NULL, INT_MIN);\n",
        "    /* 4.19 belum punya varian _prio_ (baru ada di 5.5). Tanpa prioritas,\n"
        "     * handler bisa berjalan setelah probe sys_enter lain; KSU tidak\n"
        "     * bergantung pada urutan itu. */\n"
        "    ret = register_trace_sys_enter(ksu_sys_enter_handler, NULL);\n",
        "register_trace_prio_sys_enter",
    )


def patch_twa_resume(ksu):
    shim = (
        "#include <linux/version.h>\n"
        "#if LINUX_VERSION_CODE < KERNEL_VERSION(5, 8, 0) && !defined(TWA_RESUME)\n"
        "/* 4.19: task_work_add() masih memakai bool notify, belum enum TWA_*. */\n"
        "#define TWA_RESUME true\n"
        "#endif\n"
    )
    for rel in ("policy/allowlist.c", "supercall/supercall.c"):
        p = os.path.join(ksu, rel)
        sub_once(
            p,
            "#include <linux/version.h>\n",
            shim,
            "TWA_RESUME shim",
        )


def patch_su_mount_ns(ksu):
    p = os.path.join(ksu, "infra", "su_mount_ns.c")
    sub_once(
        p,
        "#include <uapi/linux/mount.h>\n",
        "/* 4.19: include/uapi/linux/mount.h belum ada (baru muncul di 5.2).\n"
        " * Flag MS_* masih di uapi/linux/fs.h, yang sudah ditarik <linux/fs.h>\n"
        " * di atas — MS_PRIVATE dan MS_REC ada di sana. */\n",
        "uapi/linux/mount.h",
    )


def main(argv):
    if len(argv) != 3:
        print("pakai: ksu_nova_419.py <dir KernelSU/kernel> <dir kernel>", file=sys.stderr)
        return 2
    ksu = argv[1]
    kernel_dir = argv[2]

    if not os.path.isdir(os.path.join(ksu, "hook")):
        print("[!] bukan direktori KernelSU: %s" % ksu, file=sys.stderr)
        return 2

    marker = os.path.join(ksu, MARKER)
    if os.path.exists(marker):
        print("  backport 4.19: sudah diterapkan (%s)" % MARKER)
        return 0

    try:
        check_kernel_419(kernel_dir)
        patch_setuid_hook(ksu)
        patch_seccomp_cache(ksu)
        patch_app_profile(ksu)
        patch_syscall_hook_manager(ksu)
        patch_twa_resume(ksu)
        patch_su_mount_ns(ksu)
    except PatchError as e:
        print("[!] backport 4.19 gagal: %s" % e, file=sys.stderr)
        return 1

    with open(marker, "w", encoding="utf-8", newline="\n") as f:
        f.write("SukiSU-Nova backport untuk kernel 4.19 (lihat ksu_nova_419.py)\n")
    print("  backport 4.19: 7 berkas ditambal")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
