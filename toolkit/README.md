# Shangri-La Kernel — toolkit build r8q

Repo: **`github.com/Kagachi21/Shangri-La-Kernel`**
Source tree: **root repo** (tree 4.19.325 yang ditambahkan user, dari
`github.com/notkernel-oss/not_samsung.sm8250-4.19` branch `staging`). Karena source
2,4 GB / 151rb file tidak di-commit, GitHub Actions tetap clone tree yang **identik**
ke `kernel/` lewat env `KERNEL_DIR=kernel`. Build lokal memakai tree di root.

`build.sh` otomatis memulihkan `drivers/kernelsu` yang jadi file teks saat diekstrak
di Windows dan meng-clone sKernelSU bila folder submodulnya kosong.

Target perangkat: **hanya Galaxy S20 FE 5G (r8q / SM-G781B, SM8250 "kona")**.
`r8s` adalah S20 FE 4G (SM-G780F) berbasis **Exynos 990** — platform yang berbeda
total, dan tree ini **tidak punya satu pun DTS maupun defconfig `r8s`**. Karena itu
`build.sh` menolak `DEVICE` selain `r8q`, dan `package.sh` hanya mendaftarkan
`device.name1=r8q`.

## Ini kernel, bukan tweaker

Yang dihasilkan repo ini adalah **kernel utuh hasil kompilasi dari source**:

| | Tweaker / modul Magisk | Kernel di repo ini |
|---|---|---|
| Bentuk | `.zip` kecil, skrip shell + `setprop` | `Image` ±35 MB hasil `clang` mengompilasi ~50 ribu file `.c` |
| Yang berubah | properti/sysfs saat runtime | kode scheduler, mm, filesystem, driver |
| Hilang saat update ROM | ya | tidak (kecuali `boot` ditimpa) |
| Butuh root | ya | tidak (root opsional lewat KernelSU) |

KernelSU hanya **salah satu fitur** di dalam kernel ini (root opsional), bukan
"kernel-nya". Kalau tidak mau root, build dengan `--no-ksu` — hasilnya tetap kernel
custom dengan semua optimasi, hanya tanpa manajer root.

## Tidak punya Linux? Pakai GitHub Actions

Kamu **tidak perlu** Linux sama sekali. Repo ini sudah punya workflow yang membangun
kernel di runner Linux milik GitHub (gratis untuk repo publik), lalu memberi zip siap-flash.

```bash
# 1. buat repo kosong di GitHub, lalu dari folder ini:
git remote add origin https://github.com/<username>/<repo>.git
git push -u origin main

# 2. buka tab Actions -> "Build kernel r8q" -> Run workflow
# 3. pilih opt: gaming / safe / extra / off, lalu tunggu
# 4. unduh zip dari bagian Artifacts
```

Yang dilakukan workflow: clone source → pasang dependensi → cache Neutron clang →
`build.sh` → `verify.sh` → `package.sh` → unggah zip.

Kalau repo-mu **private**, jatah menit gratisnya terbatas (±2000 menit/bulan) dan satu
build bisa 40–90 menit. Repo publik tidak kena batas menit.

## Struktur

```
.github/workflows/build-kernel.yml   ← build di CI
ak3/template-ak3.zip                 ← template AnyKernel3 (2,9 MB, tanpa kernel)
(root)                               ← source tree kanonik (build lokal)
kernel/                              ← clone CI, identik (tidak di-commit)
out/                                 ← hasil build
dist/                                ← zip flashable
toolkit/
  build.sh                  compile (resep upstream + overlay optimasi)
  package.sh                bungkus jadi zip AK3 (hardened)
  verify.sh                 cek hasil build sebelum flash
  lib/audit_zip.py          audit zip hasil CI (config + tabel GPU dari DTB)
  configs/
    optimize-safe.fragment  optimasi risiko rendah (default)
    optimize-extra.fragment optimasi tambahan
    optimize-gaming.fragment profil gaming (schedutil, uclamp, boost, BBR+CAKE)
    optimize-features.fragment fitur wajib dari pembanding Shadow (selalu dipakai)
    susfs.fragment          flag KSU_SUSFS_* (eksperimental, lihat catatan)
    kona-r8q_defconfig      snapshot config dari kernel Astral (referensi saja)
  susfs/
    50_add_susfs_in_kernel-4.19-samsung.patch   port SUSFS v1.5.5 untuk tree ini
  patches/
    0100-mm-swappiness-188.patch                default swappiness 188
  lib/
    extract.py              baca UTS / IKCONFIG / DTB dari binary
    patch_anykernel.py      edit anykernel.sh secara bedah
    gpu_oc.py               tuning OC/UV GPU lewat device-tree (opt-in)
```

Audit lengkap semua permintaan fitur ada di `docs/04-feature-audit.md` —
termasuk mana yang benar-benar masuk kernel dan mana yang tidak bisa
dibuktikan dari sumber yang diberikan.

## Setup (kalau punya Linux)

```bash
# 1. source tree — sudah ada di root repo (dipakai build.sh apa adanya).
#    Kalau tree root belum ada, clone ke kernel/ dan set env:
#    git clone --depth=1 --single-branch -b staging \
#      https://github.com/notkernel-oss/not_samsung.sm8250-4.19.git kernel
#    KERNEL_DIR=kernel ./toolkit/build.sh

# 2. dependensi (Ubuntu/Debian)
sudo apt install -y build-essential bc bison flex libssl-dev libelf-dev \
  zip unzip git curl jq zstd python3 cpio rsync device-tree-compiler \
  gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu
```

## Alur pakai

```bash
./toolkit/build.sh                     # resep upstream + optimasi safe
./toolkit/build.sh --opt gaming        # profil gaming (default di CI)
./toolkit/build.sh --opt extra         # optimasi tambahan
./toolkit/build.sh --opt off           # persis upstream, tanpa optimasi
./toolkit/build.sh --no-ksu            # buang KernelSU (sekaligus SUSFS)
./toolkit/build.sh --no-susfs          # KernelSU tanpa SUSFS (default)
./toolkit/build.sh --no-swappiness     # tanpa patch swappiness=188
./toolkit/build.sh --gpu-tuned          # OC+UV sekaligus, satu set angka (dianjurkan)
./toolkit/build.sh --gpu-oc             # OC GPU satu tingkat saja (ekperimental)
./toolkit/build.sh --gpu-uv             # UV 2 OPP GPU saja (ekperimental)
./toolkit/build.sh --cfi               # CFI clang + permissive (ekperimental)
KSU_SHA=d3bc4dbcfadff6b4799ea0486ed318d3ed7d5a31 ./toolkit/build.sh  # opsional: sKernelSU v3.3.1+63
./toolkit/build.sh --localversion ":Lycaon"

### GPU tuned: OC dan UV jadi satu

`--gpu-tuned` (atau input `gpu_tuned` di CI) menggabungkan keduanya dengan
pasangan frekuensi/tegangan yang sudah dihitung, bukan dua operasi ditumpuk:

| speed-bin | asal | hasil tuned |
|---|---|---|
| 0 | 840 @ 278 | 840 @ 278 (puncak tabel, tidak di-UV) |
| 1 / 2 / 4 | 670 @ 262 | **840 @ 262** (+170 MHz, tegangan sama) |
| 3 | 525 @ 192 | **670 @ 230** (+145 MHz, +1 corner) |

Bus DDR untuk 840 dan 670 sama-sama level 11, jadi tidak ada corner bus baru.
Kalau butuh kontrol terpisah, `--gpu-oc` dan `--gpu-uv` masih ada.

## Audit zip hasil CI sebelum di-flash

`verify.sh` memeriksa direktori `out/` (butuh source). Kalau yang di tangan hanya
zip dari tab Artifacts, pakai ini — tidak perlu clone kernel 2,4 GB:

```bash
python toolkit/lib/audit_zip.py kernel-r8q-67.zip                 # varian stock
python toolkit/lib/audit_zip.py kernel-r8q-67.zip --expect-tuned  # varian OC+UV
```

Yang dibaca bukan file config di repo, tapi **IKCONFIG di dalam `Image`** dan
**tabel GPU di `dtb` hasil compile**. Jadi yang dilaporkan benar-benar isi binary
yang akan di-flash. Keluar dengan kode 1 kalau ada satu cek gagal — cocok dipakai
sebagai gate sebelum rilis.

./toolkit/verify.sh
./toolkit/package.sh --dtb auto --out dist/v1.zip --label "Lycaon r8q v1"
```

`--opt` menerima `off | safe | extra | gaming`. `gaming` menjalankan `safe` → `extra` →
`gaming` berturut-turut, jadi isinya superset keduanya. `optimize-features.fragment`
selalu dipasang **paling akhir** di semua level (termasuk `safe`), karena isinya
bukan tuning melainkan syarat: `SECCOMP`, `KALLSYMS_ALL`, WBT, `CPU_BOOST`, dan
`BFQ_GROUP_IOSCHED` — yang terakhir butuh `IOSCHED_BFQ` dari fragment `gaming`
sudah menyala lebih dulu.

## Overlay optimasi

Semua berbasis fakta dari `kona-perf_defconfig` di HEAD, bukan tebakan.

| Fragment | Isi | Dampak |
|---|---|---|
| `optimize-safe` | `INIT_ON_ALLOC_DEFAULT_ON` off, `KFENCE` off, BBR + `fq`, governor `schedutil`, ZRAM zstd | +beberapa % throughput, baterai lebih baik, jaringan lebih responsif |
| `optimize-extra` | + `SCHEDSTATS` off, `DEBUG_INFO` off, `FUNCTION_TRACER` off | build jauh lebih cepat, vmlinux kecil, sedikit lebih ringan |
| `optimize-gaming` | + `UCLAMP_TASK`/`UCLAMP_GROUP` (`BUCKETS_COUNT=5`), `CPU_BOOST`, `MSM_PERFORMANCE`, PSI, `IOSCHED_BFQ`, `NET_SCH_CAKE`/`FQ_CODEL`, `ZRAM_DEF_COMP_ZSTD` | respons sentuh & frame pacing lebih stabil, I/O tidak menahan frame, kompresi zram lebih efisien |

Profil `gaming` adalah yang dipakai default di workflow. Isinya **hanya** simbol yang
sudah diverifikasi ada di tree ini — tidak ada overclock, tidak ada `CONFIG_HZ_300`.

**Tidak disertakan dengan sengaja:** overclock CPU/GPU, `CONFIG_HZ_300`, patch
`zygoto_pid`/ddr-boost dari kernel lain (tidak ada di tree ini, dan menambahkannya tanpa
bisa boot-test = risiko brick). Alasannya ada di komentar dalam file fragment.

> Catatan: `optimize-extra` (dan karenanya `gaming`) mematikan `DEBUG_INFO`, jadi kernel-mu
> tidak bisa dipakai untuk analisis crash dengan addr2line. Kalau mau debug, pakai
> `--opt safe`.

## Resep yang dipakai `build.sh`

Diambil langsung dari `build.sh` milik repo, bukan tebakan:

| Tahap | Isi |
|---|---|
| Defconfig | `vendor/kona-perf_defconfig` |
| Fragment | `vendor/samsung/kona-sec-common.config`, `vendor/samsung/$SEC_DEVICE.config`, `vendor/not/ksu.config`, `vendor/not/localversion.config` |
| Toolchain | Neutron clang (`tc/clang`), diunduh otomatis kalau belum ada |
| Flags | `LLVM=1 LLVM_IAS=1`, `CROSS_COMPILE=aarch64-linux-gnu-` |
| Target | `dtbo.img` lalu `Image` |
| dtb | `kona.dtb` + `kona-v2.dtb` + `kona-v2.1.dtb` digabung berurutan (3 varian SoC) |

`DEVICE` default `r8q`; fragment per-device tersedia untuk `r8q`, `y2q`, `z3q`, `c1q`, `c2q`, `x1q`, `f2q`, `bloomxq`, `gts7*`.

**Hanya `r8q` yang punya fragment.** `build.sh` menolak codename lain:

```bash
case "$DEVICE" in
  r8q) SEC_DEVICE="r8q" ;;
  *)   die "device tidak didukung (hanya r8q / SM-G781B, kona)" ;;
esac
```

Ini disengaja. `r8s` bukan varian kona: S20 FE 4G memakai Exynos 990, sehingga
`Image` hasil build ini tidak akan boot di sana. Untuk `r8q`, overlay `dtbo`
justru ikut ditimpa dari hasil build.

### Syarat host: glibc ≥ 2.38

Neutron clang rilis terbaru **menolak jalan** di distro lama. Di `ubuntu-22.04`
(glibc 2.35) hasilnya:

```
clang: /lib/x86_64-linux-gnu/libc.so.6: version `GLIBC_2.36' not found
clang: /lib/x86_64-linux-gnu/libc.so.6: version `GLIBC_2.38' not found
clang: /lib/x86_64-linux-gnu/libc.so.6: version `GLIBC_ABI_DT_RELR' not found
```

Karena `LLVM=1` juga memakai clang untuk **host tools** (`fixdep`, `modpost`), build
mati di `scripts/basic/fixdep` — pesan errornya menyesatkan, seolah masalah kernel.
Karena itu workflow memakai `ubuntu-24.04` (glibc 2.39). `build.sh` sekarang
memverifikasi `clang --version` benar-benar berjalan, bukan cuma ada di `PATH`.

Kalau punya distro lama, tunjuk toolchain yang cocok: `CLANG_DIR=/path/to/clang build.sh`.

## Yang dilakukan `package.sh`

Default-nya **memperbaiki tiga kelemahan** paket aslinya:

| Asli | Di toolkit ini |
|---|---|
| `do.devicecheck=0` | `do.devicecheck=1` + `device.name1=r8q` |
| `dd` mentah ke `dtbo` | **dipertahankan**, pakai `dtbo.img` hasil build |
| `dd` mentah ke `vbmeta` | **dipertahankan** (wajib, lihat bawah) |

Perilaku asli: `./toolkit/package.sh --keep-dtbo`
(`--keep-dtbo` memakai `dtbo.img` hasil build, bukan dari template).
`--no-vbmeta` mematikan penulisan vbmeta — hanya kalau kamu tahu device sudah
punya vbmeta dengan verification disabled.

### Daftar device di `anykernel.sh`

`--device` menerima daftar dipisah koma, dan itu yang dipakai CI:

```bash
./toolkit/package.sh --device "r8q"
```

Hasilnya di `anykernel.sh`:

```
do.devicecheck=1
device.name1=r8q
```

Baris device lain di template dikomentari, bukan dihapus, supaya kelihatan apa yang
sengaja dimatikan. Menambahkan codename lain hanya akan membuat zip ter-flash di
device yang tidak didukung kernel ini — jadi daftarnya sengaja satu.

Kenapa `vbmeta` **wajib** ikut ditulis: `boot.img` hasil repack magiskboot tidak lagi
punya tanda tangan AVB yang sah. Kalau `vbmeta` di device masih stock (verification
aktif), bootloader menolak boot dan melempar device ke **download mode** — persis
gejala "flash sukses tapi tidak mau boot". Karena itu zip membawa
`toolkit/vbmeta/r8q-avb-disabled.img` (header AVB, `flags=3` = hashtree + verification
disabled), file yang sama yang dipakai paket r8q yang sudah terbukti boot, dan menulisnya
ke partisi `vbmeta`.

Kenapa `dtbo` **ikut** ditulis: `dtbo.img` hasil build berasal dari DTS tree yang sama
dengan kernel (`kona-sec-r8q-*-overlay*.dtbo`, string `SM-G781B ...`) dan membawa
overlay panel/touch/charging r8q yang sesuai dengan kernel ini. Paket yang tidak
menimpa dtbo berisiko memakai overlay lama yang tidak cocok. `--no-dtbo` tersedia
kalau ROM memang tidak memakai overlay ini.

## KernelSU: pakai pin asli notKernel

`KernelSU/`, `NoMount/`, `Baseband-guard/` di tree hasil ekstrak Windows **kosong**
(gitlink tidak ikut ter-copy). `build.sh` mengisinya dari URL di `.gitmodules` pada SHA
yang benar-benar dipin notKernel `staging`:

| Submodule | URL | SHA pinned |
|---|---|---|
| KernelSU | `doubledashdot/sKernelSU` | `7d46da2a` = `v3.3.0-25` |
| NoMount | `maxsteeel/nomount` | `9122a0bf` |
| Baseband-guard | `vc-teahouse/Baseband-guard` | `a54e0dc6` |

`drivers/kernelsu` yang jadi file teks juga dikembalikan jadi symlink ke
`../KernelSU/kernel`. Tidak ada versi KernelSU "buatan sendiri".

Manager yang cocok dengan pin ini: **`KernelSU_v3.3.0-25_32626-release.apk`**
dari https://github.com/doubledashdot/sKernelSU/releases/tag/v3.3.0-25.
Manager KernelSU official tidak akan dikenali karena signature-nya beda.
Kalau ingin versi `v3.3.1+63`: `KSU_SHA=d3bc4dbcfadff6b4799ea0486ed318d3ed7d5a31 ./toolkit/build.sh`,
dan pakai APK `KernelSU_v3.3.1+63_32743-release.apk`.

### SukiSU-Nova — backport 4.19 sudah jalan sebagian, BELUM bisa dipakai

`KSU_SOURCE=sukisu-nova` sekarang membawa backport nyata, bukan lagi gagal di
baris pertama. Semua baris di bawah diverifikasi dari log CI lewat probe
`drivers/kernelsu` (`.github/workflows/ksu-probe.yml`, `KSU_PROBE=1`) yang
mengompilasi hanya direktori KernelSU — beberapa menit, bukan build penuh.
Patcher: `toolkit/lib/ksu_nova_419.py` (menolak jalan kalau tree bukan 4.19).

| Berkas | Celah API 4.19 | Perbaikan |
|---|---|---|
| `core/init.c` | `MODULE_IMPORT_NS` belum ada | dibatasi ke ≥ 5.3 |
| `hook/setuid_hook.c` | `__NR_reboot`; `struct seccomp` kosong bila `CONFIG_SECCOMP=n` | `<asm/unistd.h>` + guard `#ifdef CONFIG_SECCOMP` |
| `infra/seccomp_cache.c` | `SECCOMP_ARCH_NATIVE_NR`, `struct action_cache` (5.0) | seluruh cache jadi no-op |
| `policy/app_profile.c` | `seccomp.filter_count`, `seccomp_filter_release()` | dibuang / `put_seccomp_filter()` |
| `hook/syscall_hook_manager.c` | `register_trace_prio_sys_enter` (5.5) | `register_trace_sys_enter` |
| `policy/allowlist.c`, `supercall/supercall.c` | `TWA_RESUME` (5.8) | `#define TWA_RESUME true` |
| `infra/su_mount_ns.c` | `uapi/linux/mount.h` (5.2) | flag `MS_*` dari `uapi/linux/fs.h` |
| `infra/file_wrapper.c` | `->iopoll` (5.1); `->remap_file_range` + `REMAP_FILE_DEDUP` (4.20) | di-guard per versi |
| `manager/pkg_observer.c` | `fsnotify_ops->handle_inode_event` (5.9) | `->handle_event` + nama berkas string |
| `extension/cpu_spoof.c` | `clocksource->vdso_clock_mode` (5.2) | di-guard |

**Blocker terakhir: lapisan SELinux.** `selinux/rules.c` dan
`selinux/sepolicy.c` ditulis untuk internal `policydb` 6.x:

```
selinux/rules.c:54      selinux_state.policy_mutex      -> tidak ada di 4.19
selinux/rules.c:62      struct selinux_policy           -> tidak ada; 4.19
                                                           pakai selinux_state.ss->policydb
selinux/sepolicy.c:574  struct filename_trans_key       -> beda total
selinux/sepolicy.c:702  policydb.type_val_to_struct
selinux/sepolicy.c:170  avtab_node vs struct flex_array
```

Ini bukan tambalan beberapa baris. `apply_kernelsu_rules()` — yang menulis
aturan `ksu`/`ksu_file` ke policy — justru yang membuat root benar-benar
berjalan; kalau dinetralkan, root rusak. Karena itu varian ini **tidak
dipublikasikan sebagai siap pakai**.

Jalan keluarnya terukur, bukan riset: **sKernelSU (pin notKernel) sudah punya
`selinux/rules.c` + `sepolicy.c` yang 4.19-native** — `rules.c`-nya bahkan punya
cabang `static struct policydb *get_policydb(void) { return
&selinux_state.ss->policydb; }`. API `ksu_*` kedua fork nyaris identik
(`ksu_allow`, `ksu_type`, `ksu_permissive`, `ksu_typeattribute`, ...), jadi
menyalin lapisan SELinux dari sKernelSU ke SukiSU-Nova adalah pekerjaan yang
jelas batasnya. Sampai itu selesai, pakai APK sKernelSU dengan kernel default —
backport di atas tidak mengubah build default (`KSU_SOURCE=skernel`).

> Catatan temuan: probe menunjukkan `# CONFIG_SECCOMP is not set` di `.config`
> hasil resep `kona-perf_defconfig` + fragment. Artinya kode seccomp KernelSU
> memang inert di build ini, dan guard `#ifdef CONFIG_SECCOMP` di atas wajib.
> Nilai ini berbeda dari config yang tertanam di `Image` rilis r4
> (`CONFIG_SECCOMP=y`) — perlu dikonfirmasi ulang di build penuh berikutnya.


## Status SUSFS: eksperimental, default OFF

Kernel ini bisa membawa SUSFS, tapi **belum dinyalakan** karena satu alasan teknis yang
tidak bisa diakali dari sisi config:

| Komponen | Versi | ABI |
|---|---|---|
| `susfs4ksu` (simonpunk, branch `kernel-4.19`) | **v1.5.5** | v1 |
| sKernelSU `v3.3.0-25` (pin notKernel, default) / `v3.3.1+63` (opsional) | — | **v2** |

Supercall di sKernelSU memanggil `SUSFS_MAGIC`, `CMD_SUSFS_ADD_SUS_PATH_LOOP`,
`susfs_add_sus_path_loop()`, `susfs_show_variant()`, `susfs_get_enabled_features()`,
`susfs_set_avc_log_spoofing()`, `susfs_is_current_proc_umounted()`,
`susfs_start_sdcard_monitor_fn()` — **tidak satu pun** ada di v1.5.5. Run
`46931734475` membuktikannya:

```
supercall/supercall.c:96: error: use of undeclared identifier 'SUSFS_MAGIC'
supercall/dispatch.c:102: error: use of undeclared identifier 'susfs_start_sdcard_monitor_fn'
fatal error: too many errors emitted
```

Yang sudah dikerjakan dan disimpan di repo ini (siap dipakai begitu port v2 untuk 4.19 ada):

* `toolkit/susfs/50_add_susfs_in_kernel-4.19-samsung.patch` — 85 KB, 22 file, **lolos
  `git apply --check`** di tree ini. Bukan patch upstream mentah: `vfs_create_mount()`,
  `clone_mnt()`/`alloc_vfsmnt()` 3-arg, dan slot `ANDROID_KABI_USE(8, ...)` di
  `task_struct` sudah disesuaikan dengan bentuk tree Samsung ini.
* `susfs_init()` diubah jadi `int` + didaftarkan lewat `late_initcall()` — di fork ini
  tidak ada pemanggil `susfs_init()` dari KernelSU.
* `toolkit/configs/susfs.fragment` — flag `CONFIG_KSU_SUSFS_*` (sus_path, sus_mount,
  sus_kstat, spoof_uname, open_redirect, hide symbols, spoof cmdline), `SUS_MAP` dan
  `SUS_MEMFD` sengaja off karena butuh hook yang belum ada di 4.19.
* Workaround bug Makefile sKernelSU (`$(info ... found!)` menyisakan ` found!` di awal
  baris → `missing separator`) sudah otomatis di `build.sh`.

Cara mencoba kalau kamu punya patch v2: `./toolkit/build.sh --opt gaming --susfs`.
Kalau ROM tidak mau boot, balik ke default (`--no-susfs`).

## Soal `Image` vs `Image.gz-dtb`

Upstream menghasilkan `Image` **tidak dikompres**; zip Astral berisi `Image.gz-dtb`.
`package.sh` mendeteksi magic gzip dan menamai file sesuai isinya — AK3 menerima keduanya.

## Catatan Windows (penting)

Tree ini **tidak bisa di-build di Windows**, dan clone-nya pun tidak mulus. Tiga hal yang
kami temui saat mencoba:

| Masalah | Penyebab | Solusi |
|---|---|---|
| `error: invalid path 'drivers/gpu/drm/nouveau/nvkm/subdev/i2c/aux.c'` | `AUX` nama device terlarang di Windows | sparse-checkout: `'/*' '!/drivers/gpu/drm/nouveau'` |
| `drivers/kernelsu` jadi file 18 byte | di repo aslinya ini **symlink** ke `../KernelSU/kernel`; Windows tanpa privilege tidak bisa bikin symlink | build di Linux |
| Semua file ber-CRLF | `core.autocrlf=true` bawaan Git for Windows | `git config core.autocrlf false && git config core.eol lf` lalu re-checkout |
| 13 file selalu "modified" | repo punya pasangan nama beda kapitalisasi (`xt_DSCP.h` **dan** `xt_dscp.h`); NTFS tidak case-sensitive | abaikan, atau build di Linux |

Kesimpulan: **build di runner Linux (CI) atau mesin Linux.** Tree lokal di Windows
hanya untuk dibaca/direferensikan.

## Status uji

| Skrip | Diuji pada | Hasil |
|---|---|---|
| `build.sh` | GitHub Actions `ubuntu-24.04` | **BERHASIL** (run `46691516233`, 14/14 job hijau): `Image` 35.176.472 B, `dtb` 3 blob, `dtbo.img` 4.786.669 B, ~9–12 menit |
| `build.sh --opt gaming` | GitHub Actions `ubuntu-24.04` | config terverifikasi lokal: `DEFAULT_BBR=y`, `DEFAULT_TCP_CONG="bbr"`, `CPU_BOOST=y`, `MSM_PERFORMANCE=y`, `IOSCHED_BFQ=y`, `NET_SCH_CAKE=y`, `ZRAM_DEF_COMP_ZSTD=y`, uclamp on, debug off |
| `build.sh --susfs` | GitHub Actions run `46931734475` | **GAGAL** — ABI SUSFS v1.5.5 vs supercall v2 (lihat bagian di atas) |
| `verify.sh` | hasil build CI + `Image.gz-dtb` Astral | 7 opsi wajib OK, gabungan dtb 3 blob terkonfirmasi |
| `package.sh` | lokal (fixture Astral) + CI | zip 17 MB, `sh -n` lolos, `vbmeta.img` + `dtbo.img` ikut |
| `package.sh --device "r8q"` | dry-run lokal + CI | `device.name1=r8q`, `name2..` dikomentari, dua blok `dd` hilang |
| `package.sh` (tanpa dtb) | template slim | berhenti dengan pesan jelas, tidak menghasilkan zip rusak |
| `extract.py version` | `Image.gz-dtb` Astral | `4.19.325:FusionX/259b2bca` + host & compiler benar |
| `extract.py config` | `Image.gz-dtb` Astral | 6.489 baris config terekstrak |
| `extract.py dtb` | `dtb` Astral | 3 blob, msm_id 356, soc_rev 0x10000 / 0x20000 / 0x20001 |
| `build-kernel.yml` | parser YAML + run nyata | valid, input `opt`/`susfs`/`ksu_ref`/`localversion` |

Hasil build kita vs paket Astral: `dtb` 1.370.536 B vs 1.369.200 B (+1.336 B),
`dtbo.img` 4.786.669 B vs 4.786.536 B (+133 B). Selisih sekecil itu menunjukkan
resep build-nya setara dengan pembuat paket aslinya.

> Pelajaran dari run yang gagal: runner harus `ubuntu-24.04` (glibc ≥ 2.38), dan
> `api.github.com` tanpa token mudah kena 403 — karena itu ada rilis tetap sebagai
> cadangan. Keduanya sudah ditangani otomatis, tidak perlu kamu setel manual.

## Jebakan IKCONFIG (sudah ditangani)

Dulu `/proc/config.gz` di kernel ini **bukan** config hasil build-mu. Di
`kernel/kernel/Makefile:132`:

```make
$(obj)/config_data.gz: arch/arm64/configs/stock-defconfig FORCE
```

Jadi Image menyimpan defconfig tetap (`CONFIG_LOCALVERSION="-perf"`,
`CONFIG_KFENCE=y`, `DEFAULT_TCP_CONG="cubic"`) walaupun build sebenarnya memakai
`:ShangriLa`, KFENCE off, dan BBR. `syncconfig` tidak menyelesaikan ini karena
yang digzip adalah file defconfig tetap, bukan `.config`.

Sejak r4, `build.sh` menjalankan `syncconfig` lalu menyalin `$OUT_DIR/.config`
ke `arch/arm64/configs/stock-defconfig` sebelum `Image` dikompilasi. Dengan itu
IKCONFIG di `Image` mengikuti config akhir. `verify.sh` tetap mengutamakan
`out/.config`; `extract.py check/config` juga menerima file `.config` polos.

> Catatan jujur: kernel ini **belum pernah di-boot di perangkat sungguhan** — mesin
> pengembangnya Windows dan WSL diblokir kebijakan keamanan, jadi semua verifikasi
> dilakukan di runner CI (compile + cek binary). Yang sudah terverifikasi: alur config,
> nama fragment, target make, cara penggabungan dtb, dan isi `anykernel.sh`. Yang belum:
> apakah ia boot di OneUI/LineageOS versi tertentu. Selalu simpan boot image asli sebelum
> flash.
