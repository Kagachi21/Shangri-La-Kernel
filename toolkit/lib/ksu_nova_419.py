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

Lapisan SELinux — ini bukan tambalan kecil, jadi ditangani terpisah:

  selinux/rules.c     memakai `struct selinux_policy` + `selinux_state.policy`
                      + swap pointer di bawah RCU. Di 4.19 policy-nya TUNGGAL
                      (`selinux_state.ss->policydb`) dan dimutasi di tempat di
                      bawah `selinux_state.ss->policy_rwlock`. Strukturnya beda,
                      bukan cuma nama field — jadi berkasnya DIGANTI UTUH dengan
                      versi sKernelSU yang sudah 4.19-ready.
  selinux/sepolicy.c  add_type() versi Nova memakai `kvrealloc` pada array
                      biasa; di 4.19 type_val_to_struct_array /
                      type_attr_map_array / sym_val_to_name[SYM_TYPES] adalah
                      `struct flex_array` yang tidak bisa di-resize, harus
                      dialokasikan ulang lalu disalin. Diganti utuh juga.
  sulog/event.c       `linux/minmax.h` baru ada di 5.6.

Konsekuensi yang harus jujur disebut: karena policy tidak lagi di-dup,
`backup_sepolicy` dan fungsi restore-nya tidak ada di 4.19. Aturan KernelSU
ditulis langsung ke policy yang sedang aktif. Itu model yang dipakai semua
KernelSU 4.x, dan root tetap berjalan.
"""

import os
import re
import shutil
import sys

MARKER = ".ksu_nova_419_applied"

# toolkit/patches/sukisu-nova-419/ — berisi berkas SELinux hasil transplant
# dari sKernelSU (bukan SukiSU-Nova), plus preamble yang dipasang di atasnya.
HERE = os.path.dirname(os.path.abspath(__file__))
PATCH_DIR = os.path.normpath(os.path.join(HERE, os.pardir, "patches",
                                          "sukisu-nova-419"))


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


def patch_file_wrapper(ksu):
    """4.19 punya clone_file_range/dedupe_file_range, bukan remap_file_range,
    dan belum punya ->iopoll sama sekali."""
    p = os.path.join(ksu, "infra", "file_wrapper.c")

    # --- iopoll: baru ada di 5.1 -------------------------------------------
    sub_once(
        p,
        "#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 1, 0)\n"
        "static int ksu_wrapper_iopoll(struct kiocb *kiocb, struct io_comp_batch *icb, unsigned int v)\n",
        "/* 4.19: struct file_operations belum punya ->iopoll (baru ada di 5.1). */\n"
        "#if LINUX_VERSION_CODE >= KERNEL_VERSION(5, 1, 0)\n"
        "#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 1, 0)\n"
        "static int ksu_wrapper_iopoll(struct kiocb *kiocb, struct io_comp_batch *icb, unsigned int v)\n",
        "buka guard iopoll",
    )
    sub_once(
        p,
        "    return orig->f_op->iopoll(kiocb, spin);\n"
        "}\n"
        "#endif\n",
        "    return orig->f_op->iopoll(kiocb, spin);\n"
        "}\n"
        "#endif\n"
        "#endif /* LINUX_VERSION_CODE >= 5.1 */\n",
        "tutup guard iopoll",
    )
    sub_once(
        p,
        "    p->ops.iopoll = fp->f_op->iopoll ? ksu_wrapper_iopoll : NULL;\n",
        "#if LINUX_VERSION_CODE >= KERNEL_VERSION(5, 1, 0)\n"
        "    p->ops.iopoll = fp->f_op->iopoll ? ksu_wrapper_iopoll : NULL;\n"
        "#endif\n",
        "assign iopoll",
    )

    # --- remap_file_range: baru ada di 4.20 ---------------------------------
    sub_once(
        p,
        "static loff_t ksu_wrapper_remap_file_range(struct file *file_in, loff_t pos_in, struct file *file_out, loff_t pos_out,\n"
        "                                           loff_t len, unsigned int remap_flags)\n"
        "{\n",
        "/* 4.20 baru mengganti clone_file_range/dedupe_file_range dengan\n"
        " * remap_file_range (+ REMAP_FILE_DEDUP). Di 4.19 keduanya tidak ada,\n"
        " * jadi wrapper ini dilewati: clone/dedupe pada berkas yang di-wrap\n"
        " * mengembalikan EOPNOTSUPP, bukan crash. */\n"
        "#if LINUX_VERSION_CODE >= KERNEL_VERSION(4, 20, 0)\n"
        "static loff_t ksu_wrapper_remap_file_range(struct file *file_in, loff_t pos_in, struct file *file_out, loff_t pos_out,\n"
        "                                           loff_t len, unsigned int remap_flags)\n"
        "{\n",
        "buka guard remap_file_range",
    )
    sub_once(
        p,
        "        return orig->f_op->remap_file_range(orig, pos_in, file_out, pos_out, len, remap_flags);\n"
        "    }\n"
        "}\n",
        "        return orig->f_op->remap_file_range(orig, pos_in, file_out, pos_out, len, remap_flags);\n"
        "    }\n"
        "}\n"
        "#endif /* LINUX_VERSION_CODE >= 4.20 */\n",
        "tutup guard remap_file_range",
    )
    sub_once(
        p,
        "    p->ops.remap_file_range = fp->f_op->remap_file_range ? ksu_wrapper_remap_file_range : NULL;\n",
        "#if LINUX_VERSION_CODE >= KERNEL_VERSION(4, 20, 0)\n"
        "    p->ops.remap_file_range = fp->f_op->remap_file_range ? ksu_wrapper_remap_file_range : NULL;\n"
        "#endif\n",
        "assign remap_file_range",
    )


def patch_pkg_observer(ksu):
    """5.9 memecah fsnotify_ops->handle_event menjadi handle_inode_event.
    4.19 hanya punya handle_event, dan nama berkas datang sebagai string
    NUL-terminated, bukan struct qstr."""
    p = os.path.join(ksu, "manager", "pkg_observer.c")
    sub_once(
        p,
        "static const struct fsnotify_ops ksu_ops = {\n"
        "    .handle_inode_event = ksu_handle_inode_event,\n"
        "};\n",
        "#if LINUX_VERSION_CODE >= KERNEL_VERSION(5, 9, 0)\n"
        "static const struct fsnotify_ops ksu_ops = {\n"
        "    .handle_inode_event = ksu_handle_inode_event,\n"
        "};\n"
        "#else\n"
        "/* 4.19: fsnotify_ops hanya punya ->handle_event, dan nama berkas\n"
        " * datang sebagai string NUL-terminated, bukan struct qstr. */\n"
        "static int ksu_handle_event_compat(struct fsnotify_group *group, struct inode *inode, u32 mask,\n"
        "                                   const void *data, int data_type, const unsigned char *file_name,\n"
        "                                   u32 cookie, struct fsnotify_iter_info *iter_info)\n"
        "{\n"
        "    if (!file_name)\n"
        "        return 0;\n"
        "    if (mask & FS_ISDIR)\n"
        "        return 0;\n"
        "    if (!strcmp((const char *)file_name, \"packages.list\")) {\n"
        "        pr_info(\"packages.list detected: %d\\n\", mask);\n"
        "        ksu_defer_track_throne();\n"
        "    }\n"
        "    return 0;\n"
        "}\n"
        "\n"
        "static const struct fsnotify_ops ksu_ops = {\n"
        "    .handle_event = ksu_handle_event_compat,\n"
        "};\n"
        "#endif\n",
        "fsnotify_ops handle_event",
    )


def patch_cpu_spoof(ksu):
    """struct clocksource->vdso_clock_mode baru ada di 5.2."""
    p = os.path.join(ksu, "extension", "cpu_spoof.c")
    sub_once(
        p,
        "                {\n"
        "                    struct clocksource **curr_cs_ptr =\n"
        "                        (struct clocksource **)find_kernel_symbol_exact(\n"
        "                            \"curr_clocksource\");\n"
        "                    if (curr_cs_ptr && *curr_cs_ptr) {\n"
        "                        (*curr_cs_ptr)->vdso_clock_mode =\n"
        "                            VDSO_CLOCKMODE_ARCHTIMER;\n"
        "                    } else {\n"
        "                        pr_warn(\"ksu: set_spoof_cpu failed to resolve 'curr_clocksource'\\n\");\n"
        "                        ++missing;\n"
        "                    }\n"
        "                }\n",
        "                /* 4.19: struct clocksource belum punya vdso_clock_mode (baru di 5.2).\n"
        "                 * Tanpa blok ini, spoof CPU tetap melaporkan gagal lewat\n"
        "                 * simbol 'vdso_default' yang juga tidak ada di 4.19. */\n"
        "#if LINUX_VERSION_CODE >= KERNEL_VERSION(5, 2, 0)\n"
        "                {\n"
        "                    struct clocksource **curr_cs_ptr =\n"
        "                        (struct clocksource **)find_kernel_symbol_exact(\n"
        "                            \"curr_clocksource\");\n"
        "                    if (curr_cs_ptr && *curr_cs_ptr) {\n"
        "                        (*curr_cs_ptr)->vdso_clock_mode =\n"
        "                            VDSO_CLOCKMODE_ARCHTIMER;\n"
        "                    } else {\n"
        "                        pr_warn(\"ksu: set_spoof_cpu failed to resolve 'curr_clocksource'\\n\");\n"
        "                        ++missing;\n"
        "                    }\n"
        "                }\n"
        "#endif\n",
        "clocksource vdso_clock_mode",
    )


def install_selinux_engine(ksu):
    """Ganti selinux/rules.c + sepolicy.c dengan versi yang jalan di 4.19.

    Ini transplant, bukan tambalan: kedua berkas diambil dari sKernelSU yang
    sudah lama dipakai di 4.19 (dan sudah terbukti build di proyek ini), lalu
    diberi preamble include + `KSU_COMPAT_USE_SELINUX_STATE`.

    Yang TIDAK diganti: selinux.h, sepolicy.h, selinux.c, inode.c, uapi, hook,
    sulog, dan seluruh protokol manager. Jadi yang dipakai tetap SukiSU-Nova —
    hanya mesin penulis policy-nya yang dipinjam.
    """
    dst_dir = os.path.join(ksu, "selinux")
    if not os.path.isdir(dst_dir):
        raise PatchError("selinux/ tidak ada di %s" % ksu)

    for name in ("rules.c", "sepolicy.c"):
        src = os.path.join(PATCH_DIR, name)
        if not os.path.isfile(src):
            raise PatchError("berkas transplant tidak ada: %s" % src)
        dst = os.path.join(dst_dir, name)
        if os.path.exists(dst):
            shutil.copyfile(dst, dst + ".nova-orig")
        shutil.copyfile(src, dst)
        # Pastikan berkas benar-benar terganti, bukan tertinggal versi lama.
        if os.path.getsize(dst) != os.path.getsize(src):
            raise PatchError("%s tidak tersalin utuh" % dst)


def patch_sulog_minmax(ksu):
    """`linux/minmax.h` baru ada di 5.6. Di 4.19 minmax ada di linux/kernel.h."""
    sulog = os.path.join(ksu, "sulog")
    if not os.path.isdir(sulog):
        return
    for name in sorted(os.listdir(sulog)):
        if not name.endswith(".c"):
            continue
        p = os.path.join(sulog, name)
        text = read(p)
        if "<linux/minmax.h>" not in text:
            continue
        write(p, text.replace("#include <linux/minmax.h>",
                              "/* 4.19: minmax.h baru ada di 5.6; di sini ada di kernel.h */\n"
                              "#include <linux/kernel.h>"))


def drop_selinux_hide(ksu):
    """Ganti feature/selinux_hide.c dengan stub kosong.

    Berkas aslinya memakai `selinux_state.status_page` / `status_lock` (di 4.19
    keduanya variabel statis di dalam status.c, bukan anggota selinux_state)
    dan `struct selinux_policy` (tidak ada di 4.19). Yang lebih menentukan:
    ia bekerja dengan menyalin policy lalu menukar `selinux_state.policy` di
    bawah RCU, dan model itu tidak ada di 4.19.

    Jadi yang hilang hanya penyamaran perubahan SELinux dari aplikasi
    pendeteksi. Root, supercall, mount, dan penulisan aturan policy tetap.
    Stub tetap diperlukan karena init/exit masih memanggil kelima fungsinya.
    """
    src = os.path.join(PATCH_DIR, "selinux_hide_stub.c")
    if not os.path.isfile(src):
        raise PatchError("stub selinux_hide tidak ada: %s" % src)
    shutil.copyfile(src, os.path.join(ksu, "feature", "selinux_hide_stub.c"))

    kb = os.path.join(ksu, "Kbuild")
    text = read(kb)
    old = "kernelsu-objs += feature/selinux_hide.o"
    if old not in text:
        raise PatchError("Kbuild: baris selinux_hide.o tidak ditemukan")
    write(kb, text.replace(
        old,
        "# 4.19: selinux_hide asli butuh selinux_state.status_page +\n"
        "# struct selinux_policy (tidak ada di 4.19). Dipakai stub kosong.\n"
        "# " + old + "\n"
        "kernelsu-objs += feature/selinux_hide_stub.o"))


def install_mount_compat(ksu):
    """Sediakan path_mount()/path_umount() yang baru ada di 5.9.

    Di 4.19 keduanya tidak ada di tree ini, dan memanggilnya menggagalkan link
    vmlinux (bukan compile — probe tidak menangkapnya karena probe cuma
    meng-compile drivers/kernelsu). Implementasinya memakai set_fs(KERNEL_DS)
    + ksys_mount()/ksys_umount(), yang masih tersedia di 4.19.
    """
    src = os.path.join(PATCH_DIR, "mount_419_compat.c")
    if not os.path.isfile(src):
        raise PatchError("mount compat tidak ada: %s" % src)
    shutil.copyfile(src, os.path.join(ksu, "infra", "mount_419_compat.c"))

    kb = os.path.join(ksu, "Kbuild")
    text = read(kb)
    if "infra/mount_419_compat.o" in text:
        return
    anchor = "kernelsu-objs += infra/su_mount_ns.o"
    if anchor not in text:
        raise PatchError("Kbuild: anchor su_mount_ns.o tidak ditemukan")
    write(kb, text.replace(
        anchor,
        anchor + "\n"
        "# 4.19: path_mount()/path_umount() baru ada di 5.9\n"
        "kernelsu-objs += infra/mount_419_compat.o"))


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
        patch_file_wrapper(ksu)
        patch_pkg_observer(ksu)
        patch_cpu_spoof(ksu)
        install_selinux_engine(ksu)
        patch_sulog_minmax(ksu)
        drop_selinux_hide(ksu)
        install_mount_compat(ksu)
    except PatchError as e:
        print("[!] backport 4.19 gagal: %s" % e, file=sys.stderr)
        return 1

    with open(marker, "w", encoding="utf-8", newline="\n") as f:
        f.write("SukiSU-Nova backport untuk kernel 4.19 (lihat ksu_nova_419.py)\n")
    print("  backport 4.19: 10 berkas ditambal + mesin SELinux sKernelSU dipasang")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
