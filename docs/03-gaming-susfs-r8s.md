# 03 — Implementasi gabungan: gaming + SUSFS (target r8q)

Dokumen ini mencatat apa yang benar-benar diimplementasikan dari tiga sumber
yang diberikan, dan apa yang **tidak** diklaim.

## Sumber yang dipakai

| Sumber | Yang diambil | Yang tidak diambil |
|---|---|---|
| `notkernel-oss/not_samsung.sm8250-4.19` (staging `a2655089`) | Base kernel 4.19.325, MGLRU, config Samsung, KernelSU | — |
| `astral-kernel-r8q` | Resep dtb 3 blob (kona v1/v2/v2.1), struktur AK3, hardening installer | dtbo/vbmeta yang menimpa partisi |
| `Shadow-One-UI-20261028` | SUSFS, devicecheck multi-varian, ide cmdline per-ROM | `dd` ke vbmeta/dtbo, `Image.gz` terkompresi |

## SUSFS — status: eksperimental, default OFF

Percobaan pertama (run `46931734475`) membuktikan satu hal penting:
**sKernelSU memakai ABI SUSFS v2.x** (diuji di `v3.3.1+63`; pin notKernel
`v3.3.0-25` bahkan belum punya glue SUSFS), sedangkan patch kernel 4.19 yang
tersedia di `susfs4ksu` masih **v1.5.5**. Gejalanya:

```
drivers/kernelsu/supercall/supercall.c:96: error:
  use of undeclared identifier 'SUSFS_MAGIC'
... 'CMD_SUSFS_ADD_SUS_PATH_LOOP', 'susfs_show_variant',
    'susfs_get_enabled_features', 'susfs_add_sus_path_loop' ...
```

Karena itu:

- Build default **tanpa SUSFS** (`DO_SUSFS=0`), KernelSU tetap aktif.
- `--susfs` / workflow input `susfs` disediakan untuk eksperimen, tetapi
  akan gagal compile sampai ada patch ABI v2.x untuk 4.19.
- Patch `toolkit/susfs/50_add_susfs_in_kernel-4.19-samsung.patch` dan
  `configs/susfs.fragment` tetap disimpan; keduanya sudah lolos
  `git apply --check` dan siap dipakai setelah ABI-nya cocok.

Yang sudah dilakukan (tetap berguna untuk porting nanti):

- KernelSU dikembalikan ke pin asli notKernel `v3.3.0-25` (gitlink `7d46da2a`)
  supaya cocok dengan manager `KernelSU_v3.3.0-25_32626-release.apk`.
- Patch kernel-side v1.5.5 diadaptasi ke tree Samsung ini:
  `vfs_create_mount()`, `clone_mnt()` dengan `alloc_vfsmnt(name, spoof, id)`,
  dan field KABI 8 untuk `susfs_last_fake_mnt_id`.
- `susfs_init()` didaftarkan lewat `late_initcall()`.
- Bug Makefile sKernelSU (`$(info ...) found!`) diperbaiki saat setup.

## Profil `gaming`

`--opt gaming` = `safe` + `extra` + `optimize-gaming.fragment`:

| Area | Setelan |
|---|---|
| CPU | `schedutil` default, `CPU_BOOST`, `CPU_EVENT_BOOST` (input + frame-ready), UCLAMP (20 bucket dari Samsung) |
| GPU | `msm-adreno-tz` (default Qualcomm), tanpa overclock |
| I/O | BFQ |
| Memori | PSI, ZRAM zstd, MGLRU aktif sejak boot (`LRU_GEN_ENABLED=y`) |
| Network | BBR default, fq + fq_codel + CAKE |
| Debug | SCHEDSTATS / DEBUG_INFO / KFENCE / SLUB_DEBUG / init-on-alloc off |

Tidak ada overclock CPU/GPU, tidak ada perubahan tegangan, dan thermal stock
tetap aktif. Ini bukan replika RedMagic 11 Pro (perangkat itu punya fan aktif,
layar 165 Hz, dan tuning hardware); ini tuning kernel-side yang aman.

### Yang ternyata sudah aktif (jadi tidak diubah)

Dicek langsung di `kona-perf_defconfig` / `kona-sec-common.config`, bukan diasumsikan:

| Simbol | Nilai di tree | Arti |
|---|---|---|
| `CONFIG_LRU_GEN` + `LRU_GEN_ENABLED` | `y` | MGLRU sudah jadi default sejak boot |
| `CONFIG_SCHED_MC` | `y` | load balancing multi-cluster aktif |
| `CONFIG_SCHED_CASS` | `y` | Capacity Aware Superset Scheduler |
| `CONFIG_UCLAMP_TASK` / `_TASK_GROUP` | `y` | uclamp aktif, `BUCKETS_COUNT=20` (maksimum) |
| `CONFIG_PSI` | `y` | pressure stall info untuk lmkd |

Satu koreksi penting: tree ini **tidak punya WALT**. Tidak ada `kernel/sched/walt.c`
maupun simbol `SCHED_WALT` di mana pun (yang muncul di `stock-defconfig` hanya sisa
config lama). Yang dipakai justru scheduler generasi baru: **EEVDF** — terlihat di
`kernel/sched/features.h` (`SCHED_FEAT_PLACE_LAG`, `PLACE_DEADLINE_INITIAL`,
`RUN_TO_PARITY`, `ENFORCE_ELIGIBILITY` yang bekerja di atas `avg_vruntime`/lag) —
ditambah CASS dan PELT. Untuk frame pacing ini justru lebih baik daripada WALT,
jadi tidak ada yang perlu ditambal di sisi scheduler.

### Dua koreksi dari hasil build

1. **`CONFIG_MSM_PERFORMANCE=y` tidak bisa dipakai.** Run `46933208180` gagal:

   ```
   drivers/soc/qcom/msm_performance.c:20:10: fatal error:
     'linux/sched/core_ctl.h' file not found
   ```

   `core_ctl.h` tidak ada di tree ini (core_ctl dihapus), dan Kconfig-nya
   `default n` — Samsung sendiri mematikannya. Jadi simbol ini dibuang, bukan
   dipaksa. Sekarang `build.sh` mencetak peringatan kalau flag fragment tidak
   berlaku, supaya kejadian seperti ini kelihatan sebelum kompilasi panjang.

2. **`UCLAMP_BUCKETS_COUNT` jangan diturunkan.** Rentangnya 5..20 dan makin
   besar makin halus granulasi clamp. Samsung sudah pakai 20; memaksa 5 justru
   menurunkan presisi boosting. Override itu dihapus.

## OC / UV GPU (opt-in, belum boot-test)

Shadow-One **tidak** membawa OC/UV: tabel GPU-nya identik dengan build kita dan
scan biner hanya menemukan `undervoltage` di driver charger. Jadi kalau ingin OC,
fiturnya harus dibuat sendiri dari device-tree.

`toolkit/lib/gpu_oc.py` mengubah `kona-v2-gpu.dtsi` (dipakai kona v2 **dan** v2.1):

| Mode | Perubahan | Alasan aman secara struktural |
|---|---|---|
| `--gpu-oc` | bin 1/2/4 670→840 MHz, bin 3 525→670 MHz; bin 0 sudah 840 | Entri 840 dan 670 memakai `qcom,bus-freq-ddr7/ddr8` yang sama, jadi OPP/corner sudah ada — tidak perlu menambah node atau tegangan |
| `--gpu-uv` | OPP 840 corner 278→262, OPP 670 corner 262→230 | 262 dan 230 adalah corner RPMh yang sudah dipakai OPP lain, jadi bukan nilai arbitrer |

Keduanya default **mati**; diaktifkan lewat `--gpu-oc` / `--gpu-uv` atau input
workflow `gpu_oc` / `gpu_uv`. verifikasi CI mencetak puncak per speed-bin dan
corner OPP dari source hasil patch, jadi perubahannya terlihat di log.

**Risiko nyata:** speed-bin ada karena silikon diuji per unit. Unit bin 3
mungkin memang tidak stabil di 670 MHz. Tidak ada cara membuktikan stabilitas
di runner; satu-satunya uji adalah pemakaian di perangkat. Rollback selalu
possible dengan flash backup `boot`/`dtbo`/`vbmeta` lama (zip ini menimpa ketiganya).

CPU **tidak** di-OC/UV. Voltage LUT CPU berada di hardware OSM/EPSS dan dibaca
lewat `readl_relaxed(REG_VOLT_LUT)` di `drivers/cpufreq/qcom-cpufreq-hw.c`;
tidak ada `opp-microvolt` CPU di device-tree. Detail lengkap ada di
`docs/04-feature-audit.md`.

## CFI (opt-in)

`--cfi` menambah `CONFIG_CFI_CLANG=y` + `CONFIG_CFI_PERMISSIVE=y` lewat
`toolkit/configs/cfi.fragment`. CFI butuh LTO (sudah aktif di profil `gaming`),
dan mode permissive dipilih supaya violation hanya warning — bukan panic —
kalau ada driver vendor yang tidak CFI-clean.

Run `46992524996` sukses 14/14; `check_effective()` melaporkan 40 flag fragment
berlaku, dan `Image` tumbuh dari 35.256.344 B menjadi 39.761.944 B (+4,5 MB)
sesuai instrumentasi CFI. Masih perlu uji boot di perangkat.

GNU23 **tidak** dijadikan opsi: run `46992001844` gagal dengan
`stddef.h:11:2: expected identifier` dan `types.h:33:17: redeclaration of
C++ built-in type 'bool'` — kernel 4.19 tidak C23-clean.

## Dukungan device: hanya `r8q`

- Target: **SM-G781B** (S20 FE 5G), SoC SM8250 "kona".
- Installer: `do.devicecheck=1` dengan satu entri, `device.name1=r8q`.
- **vbmeta DITULIS** dan **dtbo DITIMPA** dari hasil build tree yang sama.
  vbmeta wajib karena `boot.img` hasil repack kehilangan tanda tangan AVB;
  dtbo wajib karena overlay r8q (panel/touch/charging) ada di partisi itu.
- **`r8s` tidak didukung.** S20 FE 4G (SM-G780F) memakai Exynos 990, bukan kona.
  Tree ini tidak punya DTS maupun defconfig `r8s` sama sekali, jadi `build.sh`
  menolak `DEVICE` selain `r8q` dan `package.sh` tidak mendaftarkan codename lain.
  Klaim "r8s = Snapdragon" di versi dokumen sebelumnya **salah** dan sudah dihapus.

## Peringatan

- Kernel ini belum diuji boot di perangkat. Verifikasi hanya sampai build,
  konfigurasi, dan struktur paket.
- Backup `boot`, `vendor_boot`, `dtbo`, `vbmeta` sebelum flash.
- SUSFS mengubah syscall/VFS; kalau ada ROM yang tidak mau boot, coba build
  dengan `--no-susfs` untuk memisahkan penyebabnya.
