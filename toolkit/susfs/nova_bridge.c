// SPDX-License-Identifier: GPL-2.0
/*
 * SukiSU-Nova <-> SUSFS 4.19 protocol bridge.
 *
 * Nova (v3.x) talks to SuSFS through:
 *     syscall(SYS_reboot, 0xDEADBEEF, 0xFAFAFAFA, cmd, &payload)
 * while the only SUSFS implementation available for this 4.19 tree is the
 * v1.5.x non-GKI patch, whose kernel side exposes plain susfs_*() functions
 * and whose original glue used prctl().
 *
 * This file translates the v2 reboot ABI into calls to those v1.5.x
 * functions. Commands that do not exist in v1.5.x are left unanswered: the
 * userspace payload keeps ERR_CMD_NOT_SUPPORTED (126), which Nova treats as
 * "kernel does not implement this command" rather than as a failure.
 *
 * Nothing here touches a normal reboot: the magic pair is checked first.
 */

#include <linux/kernel.h>
#include <linux/cred.h>
#include <linux/sched.h>
#include <linux/errno.h>
#include <linux/mm.h>
#include <linux/slab.h>
#include <linux/string.h>
#include <linux/types.h>
#include <linux/uaccess.h>
#include <linux/namei.h>
#include <linux/dcache.h>
#include <linux/utsname.h>
#include <linux/susfs.h>
#include <linux/susfs_def.h>

#define SUSFS_N_MAGIC1		0xDEADBEEFu
#define SUSFS_N_MAGIC2		0xFAFAFAFAu
#define SUSFS_N_NOT_SUPPORTED	126u

/* SukiSU-Nova v2 command IDs not present in the 4.19 v1.5.x header. */
#define N_CMD_ADD_SUS_PATH_LOOP		0x55553u
#define N_CMD_SET_SUS_PATH_UID_FILTER	0x55554u
#define N_CMD_HIDE_SUS_MNTS		0x55561u
#define N_CMD_ENABLE_AVC_SPOOF	0x60010u
#define N_CMD_ADD_SUS_MAP		0x60020u
#define N_CMD_SET_PRIORITY_UID	0x60030u

/* Payload layouts: kept byte-compatible with ksud/src/susfs/abi/types.rs. */
#define N_PATH		256
#define N_UTS		65
#define N_VERSION	16
#define N_VARIANT	16
#define N_FEATURES	8192
#define N_CMDLINE	8192

struct n_version { char v[N_VERSION]; u32 err; };
struct n_variant { char v[N_VARIANT]; u32 err; };
struct n_features { char v[N_FEATURES]; u32 err; };
struct n_uname {
	char release[N_UTS];
	char version[N_UTS];
	u32 err;
};
struct n_log { u32 enabled; u32 err; };
struct n_path_payload { char path[N_PATH]; u32 err; };
struct n_redirect {
	char target[N_PATH];
	char redirected[N_PATH];
	u32 uid_scheme;
	u32 err;
};
struct n_kstat {
	u32 is_statically;
	u64 target_ino;
	char target_pathname[N_PATH];
	u64 spoofed_ino;
	u64 spoofed_dev;
	u32 spoofed_nlink;
	u64 spoofed_size;
	s64 spoofed_atime_tv_sec;
	u64 spoofed_atime_tv_nsec;
	s64 spoofed_mtime_tv_sec;
	u64 spoofed_mtime_tv_nsec;
	s64 spoofed_ctime_tv_sec;
	u64 spoofed_ctime_tv_nsec;
	u64 spoofed_blocks;
	s64 spoofed_blksize;
	u32 flags;
	u32 err;
};
struct n_cmdline { char cmdline[N_CMDLINE]; u32 err; };

/* The v1.5.5 namespace hooks expect these two predicates from the KernelSU
 * glue. Nova does not expose the same helpers, so use the kernel-visible
 * properties those hooks actually care about: a KSU-originated operation is
 * a root operation, and a zygote-domain operation is zygote itself or one of
 * its direct children before exec renames comm. */
bool susfs_is_current_ksu_domain(void)
{
	return current_uid().val == 0;
}

bool susfs_is_current_zygote_domain(void)
{
	if (strstr(current->comm, "zygote"))
		return true;
	if (current->real_parent && strstr(current->real_parent->comm, "zygote"))
		return true;
	return false;
}

/* Resolve the real inode number. v1.5.x hashes its lists by i_ino, so
 * inventing an ino here would make every lookup by the hide hooks miss. */
static unsigned long n_path_ino(const char *path)
{
	struct path p;
	unsigned long ino = 0;

	if (kern_path(path, LOOKUP_FOLLOW, &p))
		return 0;
	if (d_inode(p.dentry))
		ino = d_inode(p.dentry)->i_ino;
	path_put(&p);
	return ino;
}

/* v1.5.x functions are declared with __user pointers and call
 * copy_from_user(). get_fs()/set_fs() lets us hand them a kernel buffer
 * without weakening the functions themselves. 4.19 still has set_fs(). */
static int n_with_kernel_ds(int (*fn)(void *), void *arg)
{
	mm_segment_t oldfs;
	int ret;

	oldfs = get_fs();
	set_fs(KERNEL_DS);
	ret = fn(arg);
	set_fs(oldfs);
	return ret;
}

#ifdef CONFIG_KSU_SUSFS_SUS_PATH
static int n_add_sus_path(void *p)
{
	return susfs_add_sus_path((struct st_susfs_sus_path __user *)p);
}

static int n_do_add_sus_path(struct n_path_payload *payload)
{
	struct st_susfs_sus_path k;

	memset(&k, 0, sizeof(k));
	k.target_ino = n_path_ino(payload->path);
	strncpy(k.target_pathname, payload->path, sizeof(k.target_pathname) - 1);
	return n_with_kernel_ds(n_add_sus_path, &k);
}
#endif

#ifdef CONFIG_KSU_SUSFS_SUS_KSTAT
static int n_add_kstat(void *p)
{
	return susfs_add_sus_kstat((struct st_susfs_sus_kstat __user *)p);
}

static int n_update_kstat(void *p)
{
	return susfs_update_sus_kstat((struct st_susfs_sus_kstat __user *)p);
}

static void n_fill_kstat(struct st_susfs_sus_kstat *k,
			 struct n_kstat *p)
{
	memset(k, 0, sizeof(*k));
	k->is_statically = (int)p->is_statically;
	k->target_ino = (unsigned long)(p->target_ino ?: n_path_ino(p->target_pathname));
	strncpy(k->target_pathname, p->target_pathname,
		sizeof(k->target_pathname) - 1);
	k->spoofed_ino = (unsigned long)p->spoofed_ino;
	/* v1.5.x decodes the encoded dev itself. */
	k->spoofed_dev = (unsigned long)p->spoofed_dev;
	k->spoofed_nlink = p->spoofed_nlink;
	k->spoofed_size = p->spoofed_size;
	k->spoofed_atime_tv_sec = (long)p->spoofed_atime_tv_sec;
	k->spoofed_mtime_tv_sec = (long)p->spoofed_mtime_tv_sec;
	k->spoofed_ctime_tv_sec = (long)p->spoofed_ctime_tv_sec;
	k->spoofed_atime_tv_nsec = (long)p->spoofed_atime_tv_nsec;
	k->spoofed_mtime_tv_nsec = (long)p->spoofed_mtime_tv_nsec;
	k->spoofed_ctime_tv_nsec = (long)p->spoofed_ctime_tv_nsec;
	k->spoofed_blksize = (unsigned long)p->spoofed_blksize;
	k->spoofed_blocks = p->spoofed_blocks;
}

static int n_do_kstat(struct n_kstat *payload, bool update, bool statically)
{
	struct st_susfs_sus_kstat k;

	n_fill_kstat(&k, payload);
	if (statically)
		k.is_statically = 1;
	if (update)
		return n_with_kernel_ds(n_update_kstat, &k);
	return n_with_kernel_ds(n_add_kstat, &k);
}
#endif

#ifdef CONFIG_KSU_SUSFS_SPOOF_UNAME
static int n_set_uname(void *p)
{
	return susfs_set_uname((struct st_susfs_uname __user *)p);
}

static int n_do_set_uname(struct n_uname *payload)
{
	struct st_susfs_uname k;

	memset(&k, 0, sizeof(k));
	strncpy(k.release, payload->release, sizeof(k.release) - 1);
	strncpy(k.version, payload->version, sizeof(k.version) - 1);
	return n_with_kernel_ds(n_set_uname, &k);
}
#endif

#ifdef CONFIG_KSU_SUSFS_ENABLE_LOG
static int n_set_log(void *p)
{
	bool on = *(bool *)p;

	susfs_set_log(on);
	return 0;
}
#endif

#ifdef CONFIG_KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG
static int n_set_cmdline(void *p)
{
	return susfs_set_cmdline_or_bootconfig((char __user *)p);
}

static int n_do_set_cmdline(struct n_cmdline *payload)
{
	char k[SUSFS_FAKE_CMDLINE_OR_BOOTCONFIG_SIZE];

	memset(k, 0, sizeof(k));
	strncpy(k, payload->cmdline, sizeof(k) - 1);
	return n_with_kernel_ds(n_set_cmdline, k);
}
#endif

#ifdef CONFIG_KSU_SUSFS_OPEN_REDIRECT
static int n_add_redirect(void *p)
{
	return susfs_add_open_redirect((struct st_susfs_open_redirect __user *)p);
}

static int n_do_add_redirect(struct n_redirect *payload)
{
	struct st_susfs_open_redirect k;

	memset(&k, 0, sizeof(k));
	k.target_ino = n_path_ino(payload->target);
	strncpy(k.target_pathname, payload->target,
		sizeof(k.target_pathname) - 1);
	strncpy(k.redirected_pathname, payload->redirected,
		sizeof(k.redirected_pathname) - 1);
	return n_with_kernel_ds(n_add_redirect, &k);
}
#endif

#define N_REPLY(type) do { \
	if (copy_to_user(arg, buffer, sizeof(type))) return -EFAULT; \
} while (0)

int susfs_nova_bridge_dispatch(unsigned int cmd, void __user *arg)
{
	union {
		struct n_version version;
		struct n_variant variant;
		struct n_features features;
		struct n_uname uname;
		struct n_log log;
		struct n_path_payload path;
		struct n_redirect redirect;
		struct n_kstat kstat;
		struct n_cmdline cmdline;
	} local;
	void *buffer = &local;
	int ret;

	/* Only root may change hiding state. */
	if (current_uid().val)
		return -EPERM;
	if (!arg)
		return -EINVAL;

	switch (cmd) {
	case CMD_SUSFS_SHOW_VERSION:
		memset(&local.version, 0, sizeof(local.version));
		strncpy(local.version.v, "v1.5.5", sizeof(local.version.v) - 1);
		local.version.err = 0;
		N_REPLY(struct n_version);
		return 0;

	case CMD_SUSFS_SHOW_VARIANT:
		memset(&local.variant, 0, sizeof(local.variant));
		strncpy(local.variant.v, "non-gki", sizeof(local.variant.v) - 1);
		local.variant.err = 0;
		N_REPLY(struct n_variant);
		return 0;

	case CMD_SUSFS_SHOW_ENABLED_FEATURES: {
		char *features;

		features = kzalloc(N_FEATURES, GFP_KERNEL);
		if (!features)
			return -ENOMEM;
		strlcat(features, "SUSFS_LINUX_419_NON_GKI", N_FEATURES);
#ifdef CONFIG_KSU_SUSFS_SUS_PATH
		strlcat(features, ",SUS_PATH", N_FEATURES);
#endif
#ifdef CONFIG_KSU_SUSFS_SUS_MOUNT
		strlcat(features, ",SUS_MOUNT", N_FEATURES);
#endif
#ifdef CONFIG_KSU_SUSFS_SUS_KSTAT
		strlcat(features, ",SUS_KSTAT", N_FEATURES);
#endif
#ifdef CONFIG_KSU_SUSFS_SPOOF_UNAME
		strlcat(features, ",SPOOF_UNAME", N_FEATURES);
#endif
#ifdef CONFIG_KSU_SUSFS_OPEN_REDIRECT
		strlcat(features, ",OPEN_REDIRECT", N_FEATURES);
#endif
#ifdef CONFIG_KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG
		strlcat(features, ",SPOOF_CMDLINE", N_FEATURES);
#endif
#ifdef CONFIG_KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS
		strlcat(features, ",HIDE_KSU_SUSFS_SYMBOLS", N_FEATURES);
#endif
		if (copy_to_user(arg, features, N_FEATURES)) {
			kfree(features);
			return -EFAULT;
		}
		kfree(features);
		/* err is the last u32 of the payload; write it separately. */
		ret = N_FEATURES - sizeof(u32);
		if (put_user(0, (u32 __user *)((char __user *)arg + ret)))
			return -EFAULT;
		return 0;
	}

	case CMD_SUSFS_ADD_SUS_PATH:
#ifdef CONFIG_KSU_SUSFS_SUS_PATH
		if (copy_from_user(&local.path, arg, sizeof(local.path)))
			return -EFAULT;
		ret = n_do_add_sus_path(&local.path);
		local.path.err = ret ? (u32)-ret : 0;
		N_REPLY(struct n_path_payload);
#endif
		return 0;

	case CMD_SUSFS_ADD_SUS_KSTAT:
	case CMD_SUSFS_ADD_SUS_KSTAT_STATICALLY:
#ifdef CONFIG_KSU_SUSFS_SUS_KSTAT
		if (copy_from_user(&local.kstat, arg, sizeof(local.kstat)))
			return -EFAULT;
		ret = n_do_kstat(&local.kstat, false,
				 cmd == CMD_SUSFS_ADD_SUS_KSTAT_STATICALLY);
		local.kstat.err = ret ? (u32)-ret : 0;
		N_REPLY(struct n_kstat);
#endif
		return 0;

	case CMD_SUSFS_UPDATE_SUS_KSTAT:
#ifdef CONFIG_KSU_SUSFS_SUS_KSTAT
		if (copy_from_user(&local.kstat, arg, sizeof(local.kstat)))
			return -EFAULT;
		ret = n_do_kstat(&local.kstat, true, false);
		local.kstat.err = ret ? (u32)-ret : 0;
		N_REPLY(struct n_kstat);
#endif
		return 0;

	case CMD_SUSFS_SET_UNAME:
#ifdef CONFIG_KSU_SUSFS_SPOOF_UNAME
		if (copy_from_user(&local.uname, arg, sizeof(local.uname)))
			return -EFAULT;
		ret = n_do_set_uname(&local.uname);
		local.uname.err = ret ? (u32)-ret : 0;
		N_REPLY(struct n_uname);
#endif
		return 0;

	case CMD_SUSFS_ENABLE_LOG:
#ifdef CONFIG_KSU_SUSFS_ENABLE_LOG
		if (copy_from_user(&local.log, arg, sizeof(local.log)))
			return -EFAULT;
		{
			bool on = !!local.log.enabled;
			n_with_kernel_ds(n_set_log, &on);
		}
		local.log.err = 0;
		N_REPLY(struct n_log);
#endif
		return 0;

	case CMD_SUSFS_SET_CMDLINE_OR_BOOTCONFIG:
#ifdef CONFIG_KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG
		if (copy_from_user(&local.cmdline, arg, sizeof(local.cmdline)))
			return -EFAULT;
		ret = n_do_set_cmdline(&local.cmdline);
		local.cmdline.err = ret < 0 ? (u32)-ret : (u32)ret;
		N_REPLY(struct n_cmdline);
#endif
		return 0;

	case CMD_SUSFS_ADD_OPEN_REDIRECT:
#ifdef CONFIG_KSU_SUSFS_OPEN_REDIRECT
		if (copy_from_user(&local.redirect, arg, sizeof(local.redirect)))
			return -EFAULT;
		ret = n_do_add_redirect(&local.redirect);
		local.redirect.err = ret ? (u32)-ret : 0;
		N_REPLY(struct n_redirect);
#endif
		return 0;

	/* Present in Nova's ABI but absent from SUSFS v1.5.5. Leave the
	 * payload's initial 126 sentinel untouched. */
	case N_CMD_ADD_SUS_PATH_LOOP:
	case N_CMD_SET_SUS_PATH_UID_FILTER:
	case N_CMD_HIDE_SUS_MNTS:
	case N_CMD_ENABLE_AVC_SPOOF:
	case N_CMD_ADD_SUS_MAP:
	case N_CMD_SET_PRIORITY_UID:
	default:
		return 0;
	}
}
