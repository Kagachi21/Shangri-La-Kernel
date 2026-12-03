/* ------------------------------------------------------------------
 * Dipasang oleh toolkit/lib/ksu_nova_419.py.
 *
 * `path_mount()` dan `path_umount()` adalah hasil pemecahan do_mount()/
 * ksys_umount() yang baru ada di 5.9. SukiSU-Nova memanggil keduanya, dan di
 * 4.19 keduanya tidak ada sama sekali di tree ini (sudah dicek: tidak ada di
 * fs/namespace.c maupun diekspor di mana pun).
 *
 * Menambal fs/namespace.c tidak perlu. Di 4.19 masih ada `set_fs()`, jadi
 * jalur syscall bisa dipakai dari kernel space dengan string kernel:
 *
 *     set_fs(KERNEL_DS); ksys_mount(...); set_fs(old);
 *
 * Yang dibutuhkan hanya string path, dan itu didapat dari `d_path()` atas
 * `struct path` yang sudah dipegang pemanggil. Jadi semantiknya setara:
 * mount/umount pada titik yang sudah di-resolve, bukan pada nama dari
 * userland.
 *
 * Catatan: kedua fungsi ini hanya dipanggil dari dalam vmlinux (CONFIG_KSU
 * built-in), jadi tidak perlu EXPORT_SYMBOL.
 * ------------------------------------------------------------------ */
#include <linux/kernel.h>
#include <linux/fs.h>
#include <linux/mount.h>
#include <linux/dcache.h>
#include <linux/namei.h>
#include <linux/syscalls.h>
#include <linux/uaccess.h>
#include <linux/err.h>
#include <linux/printk.h>

/* Ubah struct path -> string path di buffer pemanggil.
 * d_path() mengembalikan pointer di tengah buffer, bukan awal buffer. */
static char *ksu_path_str(const struct path *path, char *buf, int buflen)
{
	char *s = d_path(path, buf, buflen);

	if (IS_ERR(s))
		return NULL;
	return s;
}

int path_mount(const char *dev_name, struct path *path, const char *type_page,
	       unsigned long flags, void *data_page)
{
	char *buf, *dir;
	mm_segment_t old_fs;
	long ret;

	buf = (char *)__getname();
	if (!buf)
		return -ENOMEM;

	dir = ksu_path_str(path, buf, PATH_MAX);
	if (!dir) {
		__putname(buf);
		return -EINVAL;
	}

	old_fs = get_fs();
	set_fs(KERNEL_DS);
	ret = ksys_mount((char __user *)dev_name, (char __user *)dir,
			 (char __user *)type_page, flags, (void __user *)data_page);
	set_fs(old_fs);

	__putname(buf);
	return (int)ret;
}

int path_umount(struct path *path, int flags)
{
	char *buf, *dir;
	mm_segment_t old_fs;
	int ret;

	if (!path || !path->mnt || !path->dentry)
		return -EINVAL;

	/* path_umount() di mainline menolak kalau path bukan root mountpoint. */
	if (path->dentry != path->mnt->mnt_root)
		return -EINVAL;

	buf = (char *)__getname();
	if (!buf)
		return -ENOMEM;

	dir = ksu_path_str(path, buf, PATH_MAX);
	if (!dir) {
		__putname(buf);
		return -EINVAL;
	}

	old_fs = get_fs();
	set_fs(KERNEL_DS);
	ret = ksys_umount((char __user *)dir, flags);
	set_fs(old_fs);

	__putname(buf);
	return ret;
}
