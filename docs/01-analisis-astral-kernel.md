# Bedah Paket `astral-kernel-r8q-2026-11-27_11-57`

> Analisis statis terhadap `astral-kernel-r8q-2026-11-27_11-57.zip` (26.087.483 byte).
> Semua angka di bawah diambil langsung dari binary, bukan dari dokumentasi/klaim pembuatnya.
> Target: Galaxy S20 FE 5G (SM-G781B, codename **r8q**, SoC **SM8250 / kona**).

---

## 0. TL;DR — 10 poin yang paling penting

| # | Temuan | Implikasi |
|---|---|---|
| 1 | **Ini bukan source code.** Ini paket flash siap-pakai (AnyKernel3), isinya kernel jadi + device tree + dtbo + vbmeta. | Kamu **tidak bisa** "membangun kernel sendiri" dari zip ini. Kamu butuh source tree terpisah. |
| 2 | Kernel **Linux 4.19.325**, `ARCH_KONA=y`, preemptible, HZ=250. | Basis yang benar untuk SM8250. 4.19 = versi yang dipakai Samsung untuk S20 series. |
| 3 | UTS release: `4.19.325:FusionX/259b2bca` | Ada tag git (`FusionX`, commit `259b2bca`) → tree-nya berbasis git, bukan tarball. |
| 4 | Source path terbaca dari debug string: `/home/codebymian/Downloads/Dreamer/not_samsung.sm8250-4.19/` | Tree bernama **"not_samsung"** → versi yang sudah "di-Samsung-kan sebagian" / de-Samsung. |
| 5 | Compiler: **Neutron clang 24.0.0git**, `LTO_CLANG=y` | Toolchain non-standar (bukan AOSP clang biasa). Ini yang bikin ukuran & performa beda. |
| 6 | **KernelSU + SUSFS sudah tertanam di dalam kernel** (bukan modul, bukan via Kconfig). | Kernel ini **root-by-default**. Tidak ada dokumentasi soal ini di `anykernel.sh`. |
| 7 | **Tidak ada stack keamanan Samsung**: DEFEX, RKP, PROCA, KNOX, DSM semuanya absen di config. | Wajar untuk kernel custom, tapi artinya proteksi Samsung memang dilepas, bukan cuma di-bypass. |
| 8 | `do.devicecheck=0` di `anykernel.sh` | **Tidak ada pengecekan device sama sekali.** Salah flash = brick. |
| 9 | `vbmeta.img` & `dtbo.img` ditulis **mentah** (`dd`) ke partisi. | Menimpa seluruh dtbo (11 entri) + mematikan verified boot. Risiko tinggi kalau ROM-mu beda versi. |
| 10 | Varian "efficient" **rusak**: `kona.dtb` dan `kona-eff.dtb` tidak ada di zip. | Blok `case "$ZIPFILE" in *-eff*)` tidak pernah berfungsi; selalu pakai `dtb` default. |

---

## 1. Anatomi paket

Total 27 entri, 8 di antaranya file nyata. Sisanya direktori kosong.

| Komponen | Ukuran | SHA-256 (awal) | Fungsi |
|---|---:|---|---|
| `Image.gz-dtb` | 23.162.718 | `ca07ded8…` | Kernel terkompresi gzip (+ 3 DTB di-append di belakang) |
| `dtbo.img` | 4.786.536 | `86fad5cd…` | Android DTBO image, 11 entri |
| `dtb` | 1.369.200 | `a3ee943e…` | 3 blob FDT (kona v1 / v2 / v2.1), ditanam ke `boot.img` |
| `vbmeta.img` | 65.536 | `71d6470c…` | Header AVB, `flags = 0x0` (verifikasi dimatikan) |
| `anykernel.sh` | 6.077 | `b477ceec…` | Logika installer (otak dari paket ini) |
| `tools/` | ~6,3 MB | — | `magiskboot`, `busybox`, `fec`, `lptools_static`, `httools_static`, `magiskpolicy`, `snapshotupdater_static`, `ak3-core.sh` |
| `META-INF/` | — | — | Scaffolding zip flashable, AK3 base `20240203` |
| `modules/`, `ramdisk/`, `patch/` | 0 | — | **Kosong** — tidak ada modul, tidak ada ramdisk patch |

**Kesimpulan anatomi:** ini murni *kernel swap*. Yang diganti hanya `kernel` + `dtb` di dalam `boot.img`, lalu `dtbo` dan `vbmeta` ditimpa penuh. Tidak ada sentuhan ke ramdisk, tidak ada modul vendor.

---

## 2. Sidik jari build (build fingerprint)

Diambil dari string `.rodata` kernel yang sudah didekompresi (54.728.728 byte):

```
Linux version 4.19.325:FusionX/259b2bca
  (codebymian@codebymian-HP-ProDesk-600-G1-TWR)
  (Neutron clang version 24.0.0git
   https://github.com/llvm/llvm-project.git f42c87ba2c7021...)
  #1 SMP PREEMPT Fri Nov 27 11:38:15 PKT 2026
```

| Properti | Nilai |
|---|---|
| Versi kernel | 4.19.325 |
| Local version | `:FusionX/259b2bca` (git describe) |
| Tipe | `SMP preempt mod_unload modversions aarch64` |
| Build host | `codebymian-HP-ProDesk-600-G1-TWR` |
| Waktu build | 27 Nov 2026, 11:38:15 PKT (UTC+5) |
| Compiler | Neutron clang 24.0.0git (LLVM `f42c87ba`) |
| Linker | LTO (`CONFIG_LTO_CLANG=y`) |
| Source path | `/home/codebymian/Downloads/Dreamer/not_samsung.sm8250-4.19/` |
| Jumlah opsi config | 1.934 (1.831 `=y`, 3 `=m`) |

> ⚠️ **Anomali:** `CONFIG_CC_VERSION_TEXT` di dalam config tertulis *"Android (13174946, +pgo, +bolt, +lto, +mlgo) clang version 20.0.0 (r547379)"*, padahal binary-nya jelas dibangun dengan **clang 24.0.0git**. Artinya `.config` yang di-embed **tidak di-regenerate** — kemungkinan besar config di-copy dari base kernel lalu di-`olddefconfig`. Ini penting: config yang kita baca mungkin tidak 100% mencerminkan source aslinya.

---

## 3. Analisis `Image.gz-dtb`

- Gzip stream mulai offset `0x0`, membengkak 23,16 MB → **54,73 MB** setelah dekompresi.
- Di belakang stream gzip ada **3 blob FDT** (offset `21.793.518`, `22.252.325`, `22.703.915`) — ini DTB yang di-append, bukan bagian dari `Image`.
- Kernel **tidak** memakai `IKCONFIG` dari file terpisah: config berhasil diekstrak dari `kernel/config_data.gz` di dalam Image (offset `46.260.166`, 173.593 byte).
- **KernelSU + SUSFS terkonfirmasi tertanam.** String yang ditemukan:
  - `KernelSU: nuke ext4 mnt path too long` / `KernelSU: nuke ext4 copy mnt failed`
  - `KernelSU: add_filename_trans: Failed to alloc new_key`
  - `KernelSU: %s: chibihash64 collision!`
  - `susfs_init`, `susfs_show_variant`, `susfs_handle_sdcard_inode_event`, `susfs_sus_kstat_spoof_proc_fd_seq_show`, `susfs_open_redirect_spoof_show_map_vma_srcu`
- Tapi **`CONFIG_KSU` tidak ada di config** → integrasi dilakukan manual (patch source), bukan lewat Kconfig. Konsekuensinya: tidak bisa di-on/off-kan dari defconfig, dan tidak terdeteksi oleh audit config biasa.
- Driver yang di-*built-in* (bukan modul): `qca_cld_wlan` (profil `qca6390`), `IPA3`, `RMNET`, `QCOM_KGSL` (Adreno), `DM_VERITY` + FEC, `EROFS`, `BinderFS`, `WireGuard`.

---

## 4. Analisis config (1.934 opsi)

### 4.1 Scheduler & CPU

| Opsi | Nilai | Catatan |
|---|---|---|
| `CONFIG_PREEMPT` | `y` | Fully preemptible (bukan `PREEMPT_NONE`) |
| `CONFIG_HZ` | 250 | Standar; 300 lebih responsif tapi lebih boros |
| `CONFIG_SCHED_WALT` | `y` | Window-Assisted Load Tracking (khas Qualcomm) |
| `CONFIG_SCHED_TUNE` / `SCHED_CORE_CTL` | `y` | Boost framework Qualcomm aktif |
| `CONFIG_ENERGY_MODEL` | `y` | EAS aktif |
| `CONFIG_UCLAMP_TASK` | **tidak diset** | Tidak ada util-clamp → kontrol perf ROM terbatas |
| `CONFIG_PSI` | `y` | Pressure Stall Information untuk LMKD modern |
| Default governor | **`performance`** | Agresif; bukan `schedutil`. Baterai jadi korban, respons maksimal. |

### 4.2 I/O

`noop`, `deadline`, `cfq`, `mq-deadline`, **`kyber`**, **`bfq`** semuanya aktif.

### 4.3 Networking

| Opsi | Nilai | Catatan |
|---|---|---|
| `DEFAULT_TCP_CONG` | `cubic` | **BBR tidak ada** (0 kemunculan string `bbr`) |
| `NET_SCH_FQ` | **tidak diset** | Aneh — BBR butuh fq; tanpa fq, BBR pun tak akan optimal |
| `NET_SCH_FQ_CODEL` | **tidak diset** | QoS/anti-bufferbloat tidak tersedia |
| `WIREGUARD` | `y` | Built-in, bagus |

> Ini salah satu titik lemah terbesar paket ini: stack jaringan dibiarkan default. Kalau kamu bikin kernel sendiri, ini quick win.

### 4.4 Storage & memori

`F2FS=y`, `EXT4=y`, **`EROFS=y`**, `EXFAT=y`, `FS_ENCRYPTION` + `INLINE_CRYPT=y`, `FS_VERITY=y`, `ZRAM=y` (zstd + lz4), `MEMCG_SWAP_ENABLED=y`. Tidak ada `zswap`/`frontswap`, tidak ada `ZRAM_WRITEBACK`.

### 4.5 Keamanan — inilah bagian yang paling "dibongkar"

| Fitur | Status |
|---|---|
| `SELINUX` | `y`, **`DEVELOP=y`** (bisa dipaksa permissive) |
| `SECURITY_DMESG_RESTRICT` | **tidak diset** (dmesg bebas dibaca) |
| `DEFEX`, `RKP`, `PROCA`, `KNOX`, `DSM`, `TIMA`, `FIVE` | **semuanya absen** |
| `MFD_SEC_CORE` | tidak diset |
| `MODULE_SIG_FORCE` | **`y`** + `MODVERSIONS=y` |
| `INIT_ON_ALLOC_DEFAULT_ON` | `y` (zeroing tiap alokasi → aman, tapi ada cost) |
| `KFENCE` | **`y`**, `SAMPLE_INTERVAL=500`, `NUM_OBJECTS=63` |
| `HARDENED_USERCOPY`, `VMAP_STACK`, `STACKPROTECTOR_STRONG`, `BUG_ON_DATA_CORRUPTION`, `SLAB_FREELIST_RANDOM/HARDENED` | `y` |
| `CFI`, `PTR_AUTH`, `BTI` | **tidak ada** (4.19 memang belum punya) |
| `SHADOW_CALL_STACK`, `RANDOMIZE_BASE` | `y` |

**Dua hal yang saling bertentangan di sini:**
1. `KFENCE=y` + `INIT_ON_ALLOC_DEFAULT_ON=y` adalah opsi *debugging* yang **memakan performa 3–8%**. Untuk kernel "harian", ini pilihan aneh — kemungkinan si pembuat lupa mematikannya sebelum rilis.
2. Sebaliknya `DMESG_RESTRICT` dimatikan + `SELINUX_DEVELOP=y` → postur keamanan longgar.

### 4.6 Modul

Hanya **3 modul** `=m`: `USB_GSPCA`, `RMNET_PERF`, `RMNET_SHS` — dan **tidak satu pun dikirim** di zip (`modules/` kosong, `do.modules=0`).
Karena `MODULE_SIG_FORCE=y`, modul dari ROM (yang ditandatangani kunci Samsung dengan vermagic berbeda) **tidak akan bisa di-load**. Ini by design (semua driver penting built-in), tapi `rmnet_perf`/`rmnet_shs` yang hilang bisa berpengaruh ke performa data seluler di beberapa ROM.

---

## 5. Device tree & DTBO

### 5.1 `dtb` (1.369.200 byte, 3 blob FDT)

| Blob | Model | `qcom,msm-id` | `qcom,board-id` |
|---|---|---|---|
| #0 | kona **v1** SoC | `0x164, 0x00010000` | `0x0` |
| #1 | kona **v2.1** SoC | `0x164, 0x00020001` | `0x0` |
| #2 | kona **v2** SoC | `0x164, 0x00020000` | `0x0` |

`msm-id 0x164 = 356` → SM8250. **`board-id` di-nol-kan semua** → bootloader tidak bisa membedakan varian board; ia hanya memilih berdasarkan revisi SoC. Untuk S20 FE 5G (biasanya kona v2), blob #2 yang dipakai.

### 5.2 Tabel frekuensi CPU — klaim "custom" ternyata **stock**

`anykernel.sh` menulis *"Using custom CPU frequency table"*. Isi sebenarnya di `qcom,cpufreq-table-{0,1,2}`:

| Domain | Inti | Rentang | Jumlah step |
|---|---|---|---|
| table-0 (silver) | cpu 0–3 | 883 → **1805 MHz** | 11 |
| table-1 (gold) | cpu 4–6 | 826 → **2419 MHz** | 17 |
| table-2 (prime) | cpu 7 | 845 → **2842 MHz** | 20 |

Angka ini **identik dengan tabel referensi SM8250**. Jadi tidak ada overclock CPU di paket ini — hanya branding. (Varian `kona-eff.dtb` yang disebut di script **tidak ada di zip**, jadi versi "efficient" tidak pernah terkirim.)

### 5.3 GPU OPP

- kona **v1**: 3 level → 480 / 381 / 290 MHz
- kona **v2 & v2.1**: 8 level → **840** / 670 / 587 / 525 / 490 / 441,6 / 400 / 305 MHz

Level 840 MHz itu di atas spesifikasi Adreno 650 publik (587–670 MHz). Artinya tabel ini disiapkan untuk varian SoC binned tinggi — **bukan** untuk S20 FE. Kalau kamu mau GPU OC, ini titik yang harus diubah hati-hati (butuh tegangan & thermal yang cocok).

### 5.4 `dtbo.img`

Header Android DTBO valid: `magic=0xd7b7ab1e`, `header_size=32`, `entry_size=32`, **`entry_count=11`**.
Semua 11 entri punya `id = 0x0` dan `rev = 0` → tidak ada *board-id matching*, semua entri valid untuk semua varian. Ukuran tiap entri 349–443 KB.

### 5.5 `vbmeta.img`

`magic = AVB0`, `required_libavb_version = 1`, **`flags = 0x0`** → tidak ada flag `HASHTREE_DISABLED`/`VERIFICATION_DISABLED` yang diset eksplisit; gambar 64 KB ini praktis vbmeta kosong tanpa descriptor → AVB dimatikan secara implisit.

---

## 6. Logika installer (`anykernel.sh`) — alur eksekusi

```
1. dump_boot                     → unpack boot.img yang ada (butuh stock boot!)
2. dtb swap                      → mv kona.dtb / kona-eff.dtb  ← FILE INI TIDAK ADA
3. Deteksi ROM                   → baca ro.build.version.oneui / ro.product.system.brand / ro.build.host
4. Patch cmdline per-ROM
5. dd vbmeta.img  → /dev/block/.../by-name/vbmeta
6. dd dtbo.img    → /dev/block/.../by-name/dtbo
7. flash_boot                    → repack + tulis boot
```

### 6.1 Matriks patch per ROM

| ROM terdeteksi | `android.is_aosp` | `android.is_uos` | `androidboot.selinux` | `verifiedbootstate` |
|---|---|---|---|---|
| OneUI 6/7/8/8.5/9 | `0` | `0` | — | — |
| GrapheneOS (`ro.build.host=tachyon`) | `0` | `0` | **`permissive`** | **`orange` → `green`** (spoof) |
| Oplus/Oppo | `1` | `0` | **`permissive`** | — |
| AOSP/lainnya | `1` | `0` | — | **`orange` → `green`** (spoof) |

- `android.is_aosp=0` di OneUI → trik agar fingerprint sensor mau jalan.
- `verifiedbootstate=green` → menyamarkan status bootloader unlocked. Ini murni kosmetik di level cmdline; tidak mengubah hardware fuse.

### 6.2 Daftar device yang diklaim

`r8q`, `y2q`, `z3q`, `r8q` (duplikat), `c2q` — semua keluarga kona (S20 series / S20 FE / Note 20).
`supported.versions = 14 - 17` (Android 14 s.d. 17).

---

## 7. Temuan kritis & risiko

### 🔴 Risiko tinggi

1. **`do.devicecheck=0`**
   Tidak ada verifikasi device. Zip ini akan jalan di perangkat apa pun yang punya path `/dev/block/platform/soc/1d84000.ufshc/by-name/boot`. Flash di device lain = **hard brick**. Kalau kamu bikin kernel sendiri, **wajib** set `do.devicecheck=1` + isi `device.name1..n`.

2. **`dd` mentah ke `vbmeta` dan `dtbo`**
   Bukan patch selektif — **timpa total**. Kalau ROM-mu (mis. OneUI 8.5) punya dtbo lebih baru dengan entri panel/touch berbeda, kamu kehilangan itu. Efek: layar tidak nyala, touch mati, atau bootloop. Idealnya hanya `dtbo` yang benar-benar perlu, dan itu pun sebaiknya di-patch, bukan di-`dd`.

3. **KernelSU + SUSFS tertanam tanpa dokumentasi**
   Tidak disebut di `anykernel.sh`, tidak ada di config. Pengguna yang flash tanpa tahu akan mendapat kernel ter-root. Sebaliknya, kalau kamu **tidak** mau root, kamu harus membuang patch-nya dari source — tidak bisa dimatikan dari config.

### 🟡 Bug / cacat paket

4. **Varian "efficient" mati.** `kona.dtb` dan `kona-eff.dtb` tidak ada di zip → `mv` gagal diam-diam (tanpa `|| abort`), selalu jatuh ke `dtb` default. Nama zip `*-eff*` tidak berefek apa pun.
5. **3 modul `=m` tidak dikirim.** `rmnet_perf`, `rmnet_shs`, `usb_gspca` → tidak pernah ada. Dengan `MODULE_SIG_FORCE=y`, tidak bisa ditambal dari luar.
6. **`device.name4=r8q` duplikat** dengan `device.name1` — sisa copy-paste, tidak berbahaya tapi menandakan kurang QA.
7. **Config stale** (`CC_VERSION_TEXT` clang 20 vs binary clang 24) → config yang di-embed bukan hasil build yang bersih.
8. **`KFENCE=y` + `INIT_ON_ALLOC_DEFAULT_ON=y`** di kernel rilis → potong performa tanpa manfaat bagi pengguna akhir.

### 🟢 Yang sebenarnya bagus

- Basis 4.19.325 (upstream stable terakhir untuk 4.19) — sudah menyerap banyak CVE.
- `EROFS=y` + `BinderFS=y` → kompatibel dengan Android 13+ / 16 / 17.
- `LTO_CLANG=y` → ukuran lebih kecil, inlining lebih agresif.
- Driver WLAN/IPA/RMNET/KGSL semua built-in → tidak bergantung pada modul ROM.
- Dukungan multi-ROM (OneUI 6–9, AOSP, GrapheneOS, Oplus) ditangani rapi di level cmdline.

---

## 8. Yang **tidak bisa** dipulihkan dari binary ini

> **Update:** source tree-nya ternyata **publik** — `github.com/notkernel-oss/not_samsung.sm8250-4.19`
> (branch `staging`). Commit `259b2bca` ada, author `Dreamer-1226`, 27 Nov 2026 06:37 UTC —
> persis cocok dengan banner build (`11:38 PKT` = `06:38 UTC`). Jadi kernel ini reproducible.

Tetap tidak bisa didapat dari binary saja:

| Tidak bisa didapat | Kenapa |
|---|---|
| Patch KernelSU/SUSFS | Ada di submodule terpisah (`KernelSU/`, `NoMount/`, `Baseband-guard/`) |
| Commit history & branch `FusionX` | Hanya hash `259b2bca` yang tersisa |
| Defconfig asli | Yang ada cuma `.config` hasil build, bukan `*_defconfig` |
| Script build (flag `make`, env) | Tidak pernah ditanam ke binary |
| Signing key modul (`certs/signing_key.pem`) | Private key tidak ikut |

**Tapi sekarang semuanya bisa diambil dari repo**, termasuk `build.sh` yang membongkar resep aslinya:

```
DEFCONFIG="vendor/kona-perf_defconfig
            vendor/samsung/kona-sec-common.config
            vendor/samsung/$DEVICE.config
            vendor/not/ksu.config
            vendor/not/localversion.config"
```

Dua hal yang langsung terjelaskan:

- **`4.19.325:FusionX/259b2bca`** → `localversion.config` berisi `CONFIG_LOCALVERSION=":<nama>"`,
  dan `LOCALVERSION_AUTO=y` menambahkan `/<hash>`. Build Astral memakai `:FusionX`; repo sekarang `:Iowa`.
- **KernelSU** → `vendor/not/ksu.config` menyalakan `CONFIG_KSU=y` + 11 sub-opsi
  (`KSU_LSM_SECURITY_HOOKS`, `KSU_FEATURE_SULOG`, `KSU_FEATURE_ADBROOT`, `KSU_HOSTSREDIRECT`, dst).
  **Tapi config yang ter-embed di binary Astral tidak punya satu pun simbol `CONFIG_KSU`** —
  artinya `config_data.gz` di kernel itu memang basi (konsisten dengan temuan §2), bukan berarti KSU mati.

---

## 9. Konsekuensi untuk tujuanmu

Kamu ingin **bikin custom kernel sendiri untuk S20 FE 5G**. Kesimpulan jujurnya:

> Zip ini berguna sebagai **referensi target** dan **template packaging**, bukan sebagai bahan bangunan. Untuk benar-benar punya kernel sendiri, kamu harus mulai dari **source tree** dan membangun ulang dari nol.

Yang bisa kamu "warisi" langsung dari paket ini (dan ini cukup berharga):
1. **Template AnyKernel3 yang sudah terbukti jalan** di r8q — tinggal ganti `Image.gz-dtb` dan `dtb`.
2. **`dtb` + `dtbo.img`** yang sudah cocok dengan bootloader S20 FE — ini bagian tersulit untuk dibuat sendiri.
3. **Daftar opsi config yang sudah teruji boot** di OneUI 6–9 → jadi baseline `defconfig`-mu.
4. **Peta patch cmdline per-ROM** (`android.is_aosp`, `is_uos`, `verifiedbootstate`) — kamu tidak perlu menemukannya sendiri.

Langkah selanjutnya ada di `02-roadmap-build-kernel.md`.
