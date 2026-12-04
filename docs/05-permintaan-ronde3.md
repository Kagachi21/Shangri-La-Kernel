# 05 — Audit permintaan ronde 3 (stock/tuned, SUSFS, panas-hang)

Tanggal: 2026-12-04. Tree: 4.19.325 Samsung kona (`r8q`), base
`notkernel-oss/not_samsung.sm8250-4.19@staging`.

Legenda:

- ✅ **selesai** — ada di hasil build, bisa dibuktikan dari config/DTB/zip.
- 🟡 **sebagian** — bagian yang mungkin dikerjakan sudah dikerjakan; sisanya
  dijelaskan alasannya.
- ❌ **tidak bisa** — simbolnya tidak ada di tree ini, atau memang bukan urusan
  kernel.
- ➖ **bukan fitur kernel** — hidup di firmware/userspace; kernel tidak punya
  tombolnya.

---

## A. Ringkasan yang harus dibaca dulu

Tiga hal yang paling memengaruhi jawaban "sudah semua belum":

1. **Premis angka GPU di daftar tidak cocok dengan perangkat ini.**
   Daftar menyebut puncak stock 587 MHz dan NOM_L1 1,05 V. Kenyataannya tabel
   di `arch/arm64/boot/dts/vendor/qcom/kona-v2-gpu.dtsi`:

   | frekuensi | corner RPMh | arti |
   |---|---|---|
   | 840 MHz | 278 | di atas NOM (256) |
   | 670 MHz | 262 | NOM |
   | 587 MHz | 230 | di atas SVS_L2 (224) |
   | 525 MHz | 192 | SVS_L1 |
   | 490 MHz | 112 | antara LOW_SVS_L2 (96) dan SVS (128) |
   | 441.6 MHz | 80 | LOW_SVS_L1 |
   | 400 / 305 MHz | 16 | RETENTION (level terendah yang dikenal RPMh) |

   Puncak stock = **840 MHz** (speed-bin 0) / **670 MHz** (bin 1, 2, 4) /
   525 MHz (bin 3). Jadi "670 MHz di NOM" yang diminta **sudah** jadi keadaan
   stock, dan 305–441 MHz **sudah** di level terendah yang bisa dipilih.
   Yang benar-benar bisa diperbaiki cuma satu: 441.6 MHz dari 80 → 64.

2. **`SCHED_WALT`, `CPU_IDLE_GOV_TEO`, `DEFAULT_IOSCHED` tidak ada di tree ini.**
   Bukan "belum dinyalakan" — Kconfig-nya tidak ada. Rincian di bagian C.
   (LTO justru **sudah aktif**: lihat C.1.)

3. **SUSFS sekarang nyala** lewat jembatan ABI v2→v1.5.5, tapi sebagian
   perintah v2 memang tidak ada di patch 4.19. Rincian di bagian D.

---

## B. Panas, lag, hang

Ini yang paling kamu tekankan, jadi dipisah.

### B.1 Yang diperbaiki di ronde ini

| # | Penyebab | Bukti | Perbaikan |
|---|---|---|---|
| 1 | `--tuned` memaksa bin 1/2/4 ke **840 MHz @ corner 278** | Tabel OPP dipakai bersama semua speed-bin; 840/278 hanya dijamin untuk bin 0. Speed-bin ada justru karena silikon di bawah bin 0 dibatasi pabrik | Tuned sekarang memuncakkan semua bin non-0 di **670 MHz @ 262** — corner yang memang sudah dipakai stock untuk 670 |
| 2 | `PANIC_TIMEOUT=-1` | Config bawaan `kona-perf_defconfig`. Artinya **setiap** panic membekukan device selamanya: layar diam, tidak bisa disentuh, harus force-reboot | `PANIC_TIMEOUT=5`. Panic tetap tercatat di pstore/ramoops, tapi device reboot sendiri |
| 3 | ZRAM kompresor zstd | CPU cost tertinggi dari semua backend, dibayar terus-menerus karena zram jalan nonstop | `ZRAM_DEF_COMP_LZ4` (decompress ~2× lzo-rle, cost CPU paling murah) |
| 4 | KSM | `ksmd` memindai seluruh anon memory terus-menerus; hasil dedup di ponsel kecil | `# CONFIG_KSM is not set` |
| 5 | Ftrace / QCOM_RTB / debugfs | Hook di hampir setiap fungsi + buffer trace Qualcomm | Mati di varian tuned |

### B.2 Yang sudah diperbaiki sebelumnya (commit `868a6a5`, masih berlaku)

swappiness 188 dibuang (tree ini default 100), zram zstd dibuang,
`CPU_BOOST` dibuang (handler input kedua di touchscreen — `CPU_EVENT_BOOST`
sudah `default y`), `BLK_WBT`/`BLK_WBT_MQ` dibuang (antrean tambahan di jalur
tulis UFS+F2FS), `HZ_250` dibuang (Samsung memilih `HZ_300`).

### B.3 Yang **tidak** dilakukan dan alasannya

| Item | Alasan |
|---|---|
| Mematikan `CONFIG_SEC_DEBUG` / task history Samsung | Memutus ramdump dan sebagian Knox. Keuntungan panasnya tidak sebanding dengan risiko brick saat debugging |
| Mematikan tima/rkp | Itu LSM Samsung di sisi vendor, bukan Kconfig kernel. Mematikannya justru memutus aplikasi banking yang kamu ingin disembunyikan dari root |
| Undervolt CPU lewat CPR | CPR kona di-*fuse* per unit silikon. Mengubah `qcom,cpr-*` di DT tanpa kalibrasi per-perangkat = crash acak yang tidak bisa diprediksi. Tidak ada cara memvalidasi tanpa perangkat fisik |
| Mengubah polling rate / debounce touchscreen | Node `zinitix` ada di `dtbo` (32 node) tapi arti tiap propertinya ada di driver, bukan di DT binding yang terdokumentasi. Mengubah angka tanpa tahu register = touchscreen mati. **Ini kemungkinan besar yang kamu alami di build sebelumnya** — dan bukan berasal dari config |

---

## C. Daftar permintaan, item per item

### C.1 Yang selesai

| Permintaan | Status | Bukti |
|---|---|---|
| Varian **Stock** dan **Tuned** | ✅ | `--variant stock\|tuned`; workflow punya job `plan` yang menghasilkan matriks, kedua varian dibangun paralel dengan ccache bersama |
| DDR boost untuk RAM | ✅ | `CONFIG_DEVFREQ_BOOST=y` sudah ada di `kona-perf_defconfig` (devfreq boost saat ada input). Tidak perlu ditambah |
| CPU input boost | ✅ | `CONFIG_CPU_EVENT_BOOST` `default y` di `drivers/cpufreq/Kconfig:227` — input/frame-ready boost memang sudah jalan |
| devfreq boost | ✅ | idem, `CONFIG_DEVFREQ_BOOST=y` |
| ZRAM & swap: lz4, algoritma built-in | ✅ | `ZRAM_DEF_COMP_LZ4=y`, `CRYPTO_LZ4=y`, `CRYPTO_LZ4HC=y`, `CRYPTO_ZSTD=y` |
| `ZRAM_WRITEBACK` | ❌ | Kode writeback di `zram_drv.c` adalah backport 5.x yang memakai `BLK_OPEN_READ/WRITE`, `blkdev_get_by_dev(dev, mode, holder, hops)`, `blkdev_put(bdev, holder)`, `bio_alloc(bdev, n, opf, gfp)` — tidak satu pun ada di 4.19. Terbukti gagal di run `47210740677`: 7 error di `zram_drv.o`, kedua varian. Bukan pilihan optimasi, memang tidak bisa dikompilasi di tree ini |
| I/O scheduler bfq / kyber | ✅ | `IOSCHED_BFQ=y`, `MQ_IOSCHED_KYBER=y`, `BFQ_GROUP_IOSCHED=y` (urutan fragment sudah diperbaiki) |
| GPU puncak 670 MHz di NOM | ✅ | Varian tuned: bin 1/2/3/4 semua 670 MHz @ corner 262 |
| Turunkan tegangan beban rendah 441 MHz | ✅ | `--uv`: 441.6 MHz corner 80 → 64 (LOW_SVS). 400/305 sudah di 16 (RETENTION) — tidak bisa turun lagi |
| UCLAMP_TASK + UCLAMP_TASK_GROUP | ✅ | sudah `y` dari defconfig Samsung, dipertahankan |
| MGLRU | ✅ | `LRU_GEN=y` + `LRU_GEN_ENABLED=y` sejak boot |
| `BLK_DEBUG_FS=n`, BBR | ✅ | `# CONFIG_BLK_DEBUG_FS is not set`, `TCP_CONG_BBR=y` + `DEFAULT_BBR=y` |
| Disable debug/logging (debug, ftrace, debugfs) | ✅ | varian tuned: `FTRACE`, `ENABLE_DEFAULT_TRACERS`, `QCOM_RTB`, `DEBUG_FS` semua mati |
| KernelSU hook di exec/open/read_write/stat | ✅ | KernelSU memakai manual hook (`CONFIG_KSU`); `fs/exec.c`, `fs/open.c`, `fs/read_write.c`, `fs/stat.c` termasuk yang di-hook |
| KSM off | ✅ | `# CONFIG_KSM is not set` |
| `SECURITY_SELINUX`, `SELINUX_DEVELOP`, `KSU`, `OVERLAY_FS` | ✅ | semuanya `y`; SELinux tetap **Enforcing** (DEVELOP hanya mengizinkan `setenforce`) |
| `ZRAM_WRITEBACK`, `CRYPTO_LZ4`, `CRYPTO_ZSTD` | 🟡 | `CRYPTO_LZ4`/`LZ4HC`/`ZSTD` ✅. `ZRAM_WRITEBACK` ❌ — lihat C.1 |
| `batt_slate_mode` (protect battery / Game Booster) | ✅ | **sudah ada** di tree: `SEC_BATTERY_ATTR(batt_slate_mode)` di `drivers/battery_v2/sec_battery_sysfs.c:53`. Tidak perlu patch kernel |
| Alur `savedefconfig` | ✅ | `build.sh` menyalin `.config` final ke `arch/arm64/configs/stock-defconfig` sebelum kompilasi, karena `kernel/kernel/Makefile:132` menggzip file itu untuk IKCONFIG |
| KSU disinkronkan dengan manager | ✅ | default `KSU_SOURCE=sukisu-nova` (manager kamu SukiSU-Nova) |

### C.2 Sebagian

| Permintaan | Status | Sisa yang tidak bisa |
|---|---|---|
| `vm.swappiness` 60–80 | 🟡 | Tree ini default **100** (`mm/vmscan.c:185`), bukan 60. Nilai 60–80 sengaja **tidak** dipaksa: menaikkan swappiness ke 188 adalah salah satu penyebab panas yang sudah dibuang di commit `868a6a5`. Bisa diubah runtime lewat `/proc/sys/vm/swappiness` tanpa build ulang |
| `vfs_cache_pressure` 50 | 🟡 | Hanya varian **tuned**, lewat `toolkit/patches/0200`. Varian stock tetap 100 |
| I/O scheduler `mq-deadline` | 🟡 | `MQ_IOSCHED_DEADLINE` ada di Kconfig, tapi `block/mq-deadline.c` **gagal compile** di tree 4.19 ini (run `47138407201`). Bfq + kyber yang tersedia |
| GPU 683 MHz | 🟡 | Ada sebagai `--gpu-683` (eksperimen). Tidak ada entri 683 MHz di source mana pun di tree ini, jadi tidak ada bukti PLL GPU bisa menghasilkan frekuensi itu |
| CFI clang | 🟡 | `--cfi` tersedia (CFI_CLANG + permissive). Belum boot-test |
| Clang terbaru + ThinLTO | ✅ | Neutron clang `06092026`. **ThinLTO sudah aktif sejak default**: `arch/arm64/Kconfig:61-62` men-select `ARCH_SUPPORTS_LTO_CLANG` + `ARCH_SUPPORTS_THINLTO`, dan `arch/Kconfig:520` (`LTO_CLANG`) serta `:514` (`THINLTO`) sama-sama `default y`. Log build: `CONFIG_LTO_CLANG = y` |
| Touchboost / latency sentuh | 🟡 | Boost CPU saat input sudah jalan (`CPU_EVENT_BOOST`). Polling rate & debounce tidak diubah — lihat B.3 |

### C.3 Tidak bisa, dengan bukti

| Permintaan | Kenapa |
|---|---|
| `CONFIG_SCHED_WALT=y` | **Tidak ada di tree ini.** Tidak ada `kernel/sched/walt.c` / `walt.h`, dan `CONFIG_SCHED_WALT` tidak ada di Kconfig mana pun. WALT itu port sumber ribuan baris + kalibrasi `sched_upmigrate`/`sched_downmigrate` per-SoC, bukan satu baris config |
| `CONFIG_CPU_IDLE_GOV_TEO=y` | **Tidak ada.** `drivers/cpuidle/Kconfig` hanya punya `CPU_IDLE_GOV_MENU` (dan `LADDER`/`HALT`). TEO baru masuk mainline 5.9 |
| ~~`CONFIG_LTO_CLANG_THIN=y`~~ | **Sudah terpenuhi** — nama simbolnya beda. Di 4.19 namanya `THINLTO` (bukan `LTO_CLANG_THIN`, yang baru ada di 5.12). `THINLTO` `default y` dan arm64 men-select `ARCH_SUPPORTS_THINLTO`, jadi varian ini **sudah** dibangun dengan ThinLTO |
| `CONFIG_DEFAULT_IOSCHED="mq-deadline"` | **Simbolnya tidak ada.** Default scheduler diatur lewat `block/Kconfig.iosched` per-driver (`IOSCHED_BFQ`/`MQ_IOSCHED_KYBER`), tidak ada string `DEFAULT_IOSCHED` |
| `CONFIG_HZ_250=y` | Sengaja **tidak**. `vendor/kona-perf_defconfig` memilih `HZ_300`; HZ memengaruhi granularitas scheduler dan semua timeout berbasis jiffies di driver Samsung. Menimpanya = regresi timing audio/display tanpa keuntungan yang bisa ditunjukkan |
| Audio / sinyal / Bluetooth / WiFi / kamera "sangat baik" | ➖ **Bukan knob kernel.** Kualitas audio = ACDB/mixer + HAL; sinyal = firmware modem + RIL; Bluetooth = stack Fluoride + firmware; WiFi = qcacld + firmware; kamera = CAMSS/ISP + HAL. Kernel hanya menyediakan driver. Tidak ada satu config pun yang menaikkan kualitasnya, dan mengubah default mixer justru berisiko mematikan suara |
| Force 120/144 Hz | ➖ Panel r8q 120 Hz; 144 Hz tidak didukung panel. Penguncian refresh rate ada di SurfaceFlinger / Game Booster (userspace). Kernel tidak punya tombolnya |
| Game Booster: izin tulis node charging via SELinux | ➖ Policy SELinux ada di **vendor image** (precompiled `sepolicy`), bukan di kernel. Node-nya sendiri (`batt_slate_mode`) sudah ada dan sudah bisa ditulis; yang menolak adalah policy. Perbaikannya lewat modul userspace, bukan build kernel |
| CPU undervolt via CPR/regulator | ❌ lihat B.3 — butuh kalibrasi per unit silikon, tidak bisa diverifikasi tanpa perangkat |

---

## D. SUSFS — nyala lewat jembatan ABI, bukan port v2 penuh

Sumber yang dipakai: `SukiSU-Nova v3.0.0`, `SukiSU_KernelPatch_patch`,
panduan `sukisu.org/guide/installation`, `sidex15/susfs4ksu-module`, dan
`goRhanHee/kernel_samsung_sm8250` (bukti port SUSFS 1.5.x non-GKI untuk S20
Snapdragon / 4.19).

| Komponen | Versi / fakta |
|---|---|
| Patch kernel 4.19 | **v1.5.5** (`toolkit/susfs/...` dan upstream `gitlab.com/simonpunk/susfs4ksu` branch `kernel-4.19`; GoRhanHee memakai v1.5.9 NON-GKI pada 4.19.113) |
| sKernelSU v3.3.x | glue **v2.x** lewat `prctl`; tidak dipakai |
| SukiSU-Nova v3.0.0 | `ksud` memakai `syscall(SYS_reboot, 0xDEADBEEF, 0xFAFAFAFA, cmd, payload)` — ABI **v2**; `kernel/extension/susfs_extension.c` hanya jembatan UI |

Karena ABI-nya beda, dibuat jembatan `toolkit/susfs/nova_bridge.c` yang
dipasang patch `toolkit/patches/0300-susfs-nova-reboot-bridge.patch`:

* hook di `SYSCALL_DEFINE4(reboot)` **hanya** untuk pasangan magic tersebut;
  reboot normal tidak berubah;
* diterjemahkan ke fungsi v1.5.5: `SHOW_VERSION`, `SHOW_VARIANT`,
  `SHOW_ENABLED_FEATURES`, `ADD_SUS_PATH`, `ADD/UPDATE_SUS_KSTAT`,
  `SET_UNAME`, `ENABLE_LOG`, `SET_CMDLINE_OR_BOOTCONFIG`, `ADD_OPEN_REDIRECT`;
* inode number diresolve dari path, karena v1.5.5 meng-hash list by `i_ino`;
* predikat `susfs_is_current_ksu_domain` / `_zygote_domain` disediakan bridge
  karena hook `fs/namespace.c` memanggilnya dan Nova tidak punya helper itu;
* panggilan SID v2 (`susfs_set_*_sid`) di `rules.c` hasil transplant
  **dibuang** — v1.5.5 tidak punya konsep SID;
* perintah yang tidak ada di v1.5.5 (`add_sus_path_loop`, uid-filter,
  `sus_map`, AVC spoofing, hide-sus-mounts) dibiarkan menjawab **126**,
  yaitu `ERR_CMD_NOT_SUPPORTED` yang memang dianggap "OK, kernel tidak
  mendukung" oleh `ksud` Nova.

Config: `CONFIG_KSU_SUSFS*` didefinisikan di `fs/Kconfig` oleh patch 0300
(Nova sendiri tidak punya simbol itu); `CONFIG_KPM=y` dan KALLSYMS sesuai
panduan instalasi untuk device non-GKI. Audit final membaca IKCONFIG di
dalam `Image`: semua simbol = `y`, dan string bridge
`SUSFS_LINUX_419_NON_GKI` / `v1.5.5` / `non-gki` hadir di biner.

**Batas jujur:** ini bukan port SUSFS v2 penuh. Fitur v2 yang tidak ada di
patch 4.19 tidak akan aktif walau manager menampilkannya, dan kernel belum
di-boot-test di perangkat. Yang sudah dibuktikan: compile, link, verifikasi
config, dan audit zip untuk kedua varian.

---

## E. Cara memverifikasi sendiri

```bash
# setelah build, audit zip tanpa flash:
python3 toolkit/lib/audit_zip.py dist/kernel-r8q-tuned-<run>.zip --expect-tuned
python3 toolkit/lib/audit_zip.py dist/kernel-r8q-stock-<run>.zip

# di perangkat, cek nilai yang diklaim:
cat /proc/sys/vm/swappiness          # 100 (stock tree)
cat /proc/sys/vm/vfs_cache_pressure  # 50 (tuned), 100 (stock)
zcat /proc/config.gz | grep -E 'ZRAM_DEF_COMP|PANIC_TIMEOUT|KSM|DEVFREQ_BOOST'
```
