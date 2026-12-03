/* ------------------------------------------------------------------
 * Dipasang oleh toolkit/lib/ksu_nova_419.py.
 *
 * Stub untuk feature/selinux_hide.c, yang dikeluarkan dari build di 4.19.
 *
 * Alasannya bukan nama field yang beda, tapi mekanismenya: selinux_hide
 * bekerja dengan menyalin policy, menyuntikkan aturan, lalu menukar pointer
 * `selinux_state.policy` di bawah RCU supaya pembacaan policy oleh proses
 * lain tetap melihat policy asli. Di 4.19 policy-nya TUNGGAL di
 * `selinux_state.ss->policydb` dan tidak bisa ditukar; `struct selinux_policy`
 * bahkan tidak ada. Selain itu ia memakai `selinux_state.status_page` /
 * `status_lock` yang di 4.19 berupa variabel statis di dalam status.c.
 *
 * Jadi fungsi-fungsi ini sengaja kosong: hook tetap terpasang, fitur
 * penyamaran tidak aktif. Root, supercall, mount, dan penulisan aturan
 * policy tidak terpengaruh.
 * ------------------------------------------------------------------ */
#include <linux/kernel.h>
#include <linux/printk.h>

#include "selinux_hide.h"

void ksu_selinux_hide_init(void)
{
	pr_info("ksu: selinux_hide tidak tersedia di 4.19 (butuh policy swap 6.x)\n");
}

void ksu_selinux_hide_exit(void)
{
}

void ksu_selinux_hide_drop_backup_if_unused(void)
{
}

void ksu_selinux_hide_handle_second_stage(void)
{
}

void ksu_selinux_hide_handle_post_fs_data(void)
{
}
