# 04 — Audit permintaan fitur (jujur, per item)

Tanggal audit: 2026-12-03. Sumber yang diperiksa: repo ini, tiga zip kernel
(Astral, Shadow-One, hasil build kita), dan kelima repo yang dikirim.

Tree kernel yang ditambahkan user ke **root repo** juga termasuk yang diperiksa:
151.703 file / 2,4 GB, 4.19.325, `localversion-cip = -cip135`, `-std=gnu11`,
`vm_swappiness = 100`, folder submodule KernelSU/NoMount/Baseband-guard kosong.
Isinya sama dengan source yang di-clone CI, jadi tidak ada fitur baru dari tree ini.

Daftar repo yang dikirim:

- `notkernel-oss/not_samsung.sm8250-4.19` (branch `staging`, commit `a2655089`) — **dipakai sebagai base**
- `pascua28/android_kernel_samsung_s20fe`
- `ata-kaner/android_kernel_qcom_sm8250`
- `ata-kaner/kernel_samsung_sm8250`
- `ata-kaner/android_kernel_samsung_sm8250`

Legenda: ✅ aktif/terbukti di hasil build · ⚠️ tersedia tapi opt-in dan belum boot-test ·
❌ tidak bisa dibuktikan atau memang tidak ada · ➖ bukan fitur kernel.

## Daftar permintaan

| # | Permintaan | Status | Bukti / keterangan |
|---|---|---|---|
| 1 | Source dari notKernel, di-fork lalu dikembangkan | ✅ | Workflow clone `KERNEL_REPO=https://github.com/notkernel-oss/not_samsung.sm8250-4.19.git`, branch `staging`; UTS hasil build `4.19.325:ShangriLa/a2655089` |
| 2 | Custom kernel (bukan tweaker KernelSU) | ✅ | Hasil build adalah `Image` + `dtb` yang **dikompilasi dari source** dengan defconfig/fragment/patch sendiri. KernelSU hanya Kconfig opsional (`--no-ksu` menghilangkannya). Zip dipasang lewat AnyKernel3 mengganti `boot`, bukan aplikasi |
| 3 | Bisa di-build di GitHub | ✅ | `.github/workflows/build-kernel.yml`, runner `ubuntu-24.04`, 14/14 step hijau (run `46935245591`, `46937553107`) |
| 4 | Terpasang di S20 FE 5G (r8q) | ✅* | `do.devicecheck=1` dengan satu entri `device.name1=r8q`; `dtbo.img` hasil build ikut ditimpa dan `vbmeta.img` flags=3 ikut ditulis (wajib setelah `boot.img` di-repack). *) verifikasi installer, bukan boot fisik. **`r8s` dicabut**: S20 FE 4G = Exynos 990, tree ini tidak punya DTS/defconfig-nya |
| 5 | KernelSU v3.3.1 | ✅* | Default sekarang **pin asli notKernel `v3.3.0-25`** (gitlink `7d46da2a`) supaya manager `KernelSU_v3.3.0-25_32626-release.apk` cocok; versi `v3.3.1+63` tersedia lewat `KSU_SHA=d3bc4db...`. *) manager harus APK dari sKernelSU, bukan KernelSU official |
| 6 | "Support all KernelSU Manager" | ➖ | Kompatibilitas manager ada di sisi aplikasi; yang bisa dijamin kernel adalah versi KernelSU dan API supercall-nya. Tidak ada flag kernel untuk ini |
| 7 | MGLRU | ✅ | `CONFIG_LRU_GEN=y` + `LRU_GEN_ENABLED=y` sudah aktif dari defconfig, diverifikasi di `out/.config` |
| 8 | Swappiness 188 | ➖ **dibuang** | Patch `toolkit/patches/0100` masih ada tapi **default MATI** (`DO_SWAPPINESS=0`). Tree ini default `vm_swappiness = 100` (`mm/vmscan.c:185`). Swappiness tinggi = anon dipaksa masuk zram terus-menerus = panas saat idle; bersama zram zstd itu salah satu penyebab keluhan hang/panas. Nyalakan sendiri kalau mau: `--swappiness`. Bisa juga runtime: `/proc/sys/vm/swappiness` |
| 9 | ccache | ✅ | Workflow pasang ccache + `actions/cache` 2 GB + `USE_CCACHE=1`; log CI: `[+] ccache aktif (ccache version 4.9.1)` |
| 10 | GNU23 | ❌ | Dicoba sungguhan (run `46992001844`) dengan mengganti `-std=gnu11` → `gnu23` di `KBUILD_HOSTCFLAGS`/`KBUILD_CFLAGS`. Gagal: `include/linux/stddef.h:11:2: error: expected identifier`, `:12:2`, `include/linux/types.h:33:17: error: redeclaration of C++ built-in type 'bool'` — C23 menjadikan `bool`/`true`/`false` keyword. Patch opsi ini sudah dicabut, tidak disisipkan ke build |
| 11 | CIP 4.19.325-cip137 + backport Linux 5.10 | ❌ | Tidak ada penanda CIP di source maupun di `Image`; `grep CIP`/`cip137` negatif. Versi `4.19.325` memang sama, tapi itu bukan bukti CIP137 |
| 12 | CFI ARM64 untuk vendor config | ⚠️ | Awalnya hanya di `bengal`/`lito`; sekarang tersedia opt-in `--cfi` (`cfi.fragment`: `CFI_CLANG=y` + `CFI_PERMISSIVE=y`, violation = warning bukan panic). Run `46992524996` **14/14 sukses**, 40 flag fragment berlaku, `Image` 39.761.944 B vs 35.256.344 B standar (+4,5 MB instrumentasi). Belum boot-test |
| 13 | `zygoto_pid` | ❌ | Pencarian kode GitHub (`zygoto_pid`, `zygoto`) di kelima repo dan secara global: nol hasil yang relevan. Tidak ada patch yang bisa diambil |
| 14 | ddr boost changes | ❌ | `grep ddr_boost|ddrboost` di `drivers/soc/qcom` tidak menemukan apa pun di tree ini maupun di repo yang diberikan |
| 15 | kgsl timeout / kgsl adjustments | ❌ | Tidak ada diff atau commit yang bisa diidentifikasi dari sumber yang diberikan. Shadow-One juga tidak membawa penanda ini |
| 16 | "better RAM performance for 8GB devices" | ❌ | Tidak ada definisi patch yang jelas; tidak bisa diterjemahkan ke perubahan kode tanpa spesifikasi |
| 17 | bpf GPU mem trace fix (AstroRom reboot) | ❌ | `include/trace/events/gpu_mem.h` memang ada, tetapi tidak ada patch perbaikan yang disertakan. Tidak bisa dibedakan dari kode stock |
| 18 | OC sistem Shadow-One | ❌ | Tidak ada. Tabel GPU Shadow **identik byte demi byte** dengan hasil build kita (puncak bin0 840 MHz). Scan biner: `konabess=0`, `gpu_oc=0`, `undervolt=0`; kecocokan `undervoltage` berasal dari driver charger, bukan UV GPU |
| 19 | OC GPU | ⚠️ | `--gpu-oc` (eksplisit, **tidak dipakai varian tuned**): bin 1/2/4 670→840, bin 3 525→670, bin 0 sudah maksimal. Tegangan tidak diubah. **Peringatan**: 840@278 hanya dijamin untuk bin 0 — speed-bin ada justru karena silikon di bawah bin 0 dibatasi pabrik |
| 20 | Undervolt | ⚠️ / ❌ | GPU: `--gpu-uv` sekarang **hanya** titik beban rendah — 441.6 MHz corner 80→64 (LOW_SVS_L1→LOW_SVS). 400/305 MHz sudah di 16 (RETENTION), level terendah RPMh. 670/840 **tidak** diturunkan: tabel OPP dipakai bersama semua speed-bin, jadi menurunkan corner di sana = meng-UV bin 0 di titik beban penuh. **CPU: tidak mungkin dari kernel** — CPR di-fuse per unit silikon |
| 20b | **GPU tuned** | ✅* | `--gpu-tuned` = `--variant tuned`. **Desainnya berubah**: puncak seragam **670 MHz** untuk bin 1/2/3/4 pada corner `262` (NOM) — corner yang memang sudah dipakai stock untuk 670 MHz. Bin 0 tetap `840@278`. Alasan perubahan: versi lama memaksa bin 1/2/4 ke `840@278`, yaitu frekuensi di luar batas uji pabrik untuk bin tersebut, pada daya tertinggi tabel, terus-menerus — itu sumber panas build tuned lama. *) belum boot-test |
| 21 | Optimasi "RedMagic 11 Pro" | ✅* | Profil `gaming`: `CPU_BOOST`, `CPU_EVENT_BOOST`, `schedutil`, BFQ, zstd, PSI, BBR+fq/fq_codel/CAKE, debug off. *) tanpa overclock/tegangan/thermal dimatikan; RedMagic punya kipas aktif & 165 Hz yang tidak bisa ditiru kernel |
| 22 | Pakai di One UI 8.0 atau AOSP | ✅* | `supported.versions=14 - 17` (One UI 8 = Android 16, masuk rentang). AnyKernel3 mengganti kernel di `boot` dan **mempertahankan ramdisk ROM**, tetapi menimpa `dtbo` dari tree yang sama dan menulis `vbmeta` flags=3 — jadi tetap perlu ROM dengan DTS/overlay yang cocok. *) tetap belum boot-test |

## Kenapa CPU undervolt tidak bisa dilakukan di sini

Di `drivers/cpufreq/qcom-cpufreq-hw.c` fungsi `qcom_cpufreq_hw_read_lut()`:

```c
data = readl_relaxed(c->base + offsets[REG_FREQ_LUT] + i * lut_row_size);
...
data = readl_relaxed(c->base + offsets[REG_VOLT_LUT] + i * lut_row_size);
volt = FIELD_GET(LUT_VOLT, data) * 1000;
...
dev_pm_opp_add(cpu_dev, freq * 1000, volt);
```

Artinya **frekuensi dan tegangan CPU dibaca dari hardware LUT (OSM/EPSS)**, bukan dari
device-tree. DT `qcom,cpufreq-table-N` yang ada hanya dipakai sebagai *filter*
`of_find_freq()` — hanya bisa menyembunyikan baris, bukan menambah atau
menurunkan tegangan. Tidak ada `opp-microvolt` untuk CPU di `kona*.dtsi`.

Kesimpulan: untuk SM8250, undervolt/overclock CPU butuh ubahan firmware/OSM,
bukan source kernel. Melakukannya dengan memaksa `dev_pm_opp_add()` pada
tegangan buatan tidak akan dipakai OSM saat transisi P-state, jadi hasilnya
palsu dan berisiko. Karena itu tidak kami ship.

## Status akhir yang bisa kamu pakai

- **Build stabil (disarankan):** profil `gaming` + swappiness 188 + sKernelSU `v3.3.0-25` (pin notKernel),
  tanpa OC/UV. Ini yang sudah dirilis dan 14/14 hijau.
- **Build eksperimental:** sama + `--gpu-oc` dan/atau `--gpu-uv`. Perlu build
  terpisah dan uji di perangkatmu sendiri; rollback = flash `boot.img` lama.
- **Belum bisa diklaim:** item 10–18 di atas. Semua sumber sudah diperiksa;
  kalau kamu punya commit/URL yang benar-benar berisi itu, kirimkan dan saya
  akan port + build + verifikasi seperti item 8–9.

## Audit daftar tambahan (2026-12-03, permintaan panjang)

### Sudah aktif / diverifikasi di .config hasil build

| Permintaan | Status | Bukti |
|---|---|---|
| `CONFIG_SCHED_WALT=y` | ❌ | Simbol `SCHED_WALT` tidak ada di Kconfig tree ini; `kona-perf_defconfig` juga tidak memuatnya. Yang aktif EEVDF + CASS + PELT (lihat `docs/03-gaming-susfs-r8s.md`). **Dikonfirmasi ulang 2026-12-04:** kernel pembanding Shadow (`4.19.325-Shadow-9d3633a1`) memang `CONFIG_SCHED_WALT=y`, tetapi tree notKernel tidak punya `kernel/sched/walt.c`/`walt.h` sama sekali — hanya `cass.c` + `cass_rt.h`, dan `include/trace/events/walt.h` yang tidak di-include siapa pun. Jadi WALT itu soal **sumber yang tidak ada**, bukan config yang belum dinyalakan; butuh port ribuan baris. Repo kernel juga hanya punya satu branch (`staging`), tidak ada branch WALT |
| MGLRU | ✅ | `LRU_GEN=y` + `LRU_GEN_ENABLED=y` |
| `CONFIG_CPU_FREQ_DEFAULT_GOV_SCHEDUTIL=y` | ✅ | Aktif |
| Uclamp task/group | ✅ | verify CI: `CONFIG_UCLAMP_TASK=y`, `UCLAMP_TASK_GROUP=y`, buckets 20 |
| HZ 250 | ✅ (r4) | `CONFIG_HZ_250=y`, `CONFIG_HZ=250`, `HZ_300` off — diverifikasi dari IKCONFIG di `Image` run `47144997604` |
| mq-deadline / kyber / BFQ | ✅ / ⚠️ (r4) | `CONFIG_MQ_IOSCHED_KYBER=y` dan `CONFIG_IOSCHED_BFQ=y`. Default tetap **SSG** karena tree ini tidak punya simbol `CONFIG_DEFAULT_IOSCHED`; kyber/BFQ bisa dipilih lewat sysfs/cmdline. `mq-deadline` gagal compile di 4.19 ini |
| Fitur dari pembanding Shadow (2026-12-04) | ✅ | `toolkit/configs/optimize-features.fragment` (sekarang dipasang di **semua** profil, termasuk `safe`, dan selalu **paling akhir**): `SECCOMP`+`SECCOMP_FILTER` — **sebelumnya OFF**, jadi `struct seccomp` kosong dan kode seccomp KernelSU inert; `KALLSYMS_ALL`; `CPU_BOOST`; `BFQ_GROUP_IOSCHED`; `BLK_WBT`+`BLK_WBT_MQ`; `CPU_ISOLATION`. Hanya simbol yang benar-benar ada di Kconfig tree ini yang diambil. `SCHED_AUTOGROUP` **dibuang** (select `FAIR_GROUP_SCHED` yang rusak di tree ini) |
| Urutan apply fragment | ✅ | Run `47161923511` membuktikan urutan itu berkas efek: `BFQ_GROUP_IOSCHED=y` dibuang olddefconfig karena `IOSCHED_BFQ` belum dinyalakan saat features di-apply (gaming baru menyalakannya sesudahnya). Sekarang urutannya `safe → extra → gaming → features`. Aturannya: fragment dengan `depends on` harus di-apply setelah fragment yang memenuhi dependency-nya |
| BBR + fq/fq_codel/CAKE | ✅ | verify CI: `DEFAULT_TCP_CONG="bbr"`, `NET_SCH_CAKE=y` |
| ZRAM zstd/lz4 | ✅ | verify CI: `CONFIG_ZRAM_DEF_COMP_ZSTD=y`; `CRYPTO_LZ4` + `CRYPTO_ZSTD` keduanya y |
| Node `batt_slate_mode` / `store_mode` | ✅ | `drivers/battery_v2/sec_battery_sysfs.c:53,77`; `store_mode` benar memutus charging |
| Debug/logging dimatikan | ✅ (r4) | `DEBUG_KERNEL` dan `PRINTK_TIME` off di `.config` final. `SCHED_DEBUG`, `SCHEDSTATS`, `TIMER_STATS` tidak ada di Kconfig tree ini, jadi tidak bisa diubah lewat config |
| IKCONFIG sesuai .config akhir | ✅ (r4) | `build.sh` menyalin `.config` final ke `arch/arm64/configs/stock-defconfig` sebelum kompilasi; `syncconfig` saja tidak cukup karena `kernel/kernel/Makefile:132` menggzip file tetap itu. Diverifikasi dari `Image` run `47144997604`: `HZ_250=y`, `MQ_IOSCHED_KYBER=y`, `DEBUG_KERNEL` off |

### Tersedia tapi eksperimental / belum boot-test

| Permintaan | Status | Catatan |
|---|---|---|
| GPU 670/683 MHz @ NOM/SVS_L2 | ⚠️ | OPP 670 sudah `262` (NOM+6), **bukan** NOM_L1(320) — sudah memenuhi. OPP 305–441 sudah `16` (retention), lebih rendah dari MIN_SVS(48) — tidak bisa diturunkan lagi. Entry **683 MHz tidak ada di source mana pun**; ditambahkan hanya lewat `--gpu-683`, build-test, risiko PLL/gpu fault |
| CFI ARM64 | ⚠️ | `--cfi` build sukses (run `47147392683`), `CFI_CLANG=y` + `CFI_PERMISSIVE=y`, `Image` 39.817.240 B. Belum boot-test |
| SUSFS | ❌ | **Tidak bisa dinyalakan.** Patch kernel 4.19 yang ada — dan upstream `gitlab.com/simonpunk/susfs4ksu` branch `kernel-4.19` — masih **v1.5.5**. sKernelSU v3.3.0-25 memakai lem **v2.x** (`susfs_show_version`, `susfs_get_enabled_features`, `susfs_set_avc_log_spoofing`, `susfs_add_sus_path_loop`, …) yang tidak ada di v1.5.5. SukiSU-Nova v3.0.0 tidak punya `CONFIG_KSU_SUSFS` sama sekali — yang ada hanya `kernel/extension/susfs_extension.c`, jembatan UI manager ke `ksud susfs status`. `--susfs` sekarang **berhenti dengan pesan jelas** alih-alih menghasilkan kernel yang gagal di link (`SUSFS_EXPERIMENTAL=1` untuk memaksa). Rincian: `docs/05-permintaan-ronde3.md` bagian D |
| SukiSU-Nova | ✅* | **Compile + link bersih** di 4.19 (probe `47198825469`, build penuh `47202343574`). *) belum boot-test. Bukan hasil tambalan kecil: mesin SELinux-nya **diganti utuh** dengan versi sKernelSU, karena arsitekturnya beda — Nova memakai `struct selinux_policy` + swap pointer di bawah RCU, sedangkan 4.19 punya policy tunggal `selinux_state.ss->policydb` yang dimutasi di tempat di bawah `policy_rwlock`. `add_type()` juga butuh `flex_array` yang tidak bisa di-resize (Nova memakai `kvrealloc` pada array biasa). Yang tidak ikut: `feature/selinux_hide.c` (butuh `selinux_state.status_page` + policy swap; diganti stub kosong), dan `backup_sepolicy` (tidak ada karena policy tidak di-dup). Detail di `toolkit/patches/sukisu-nova-419/` |

### Tidak bisa / tidak ada bahan

| Permintaan | Status | Alasan |
|---|---|---|
| Kualitas audio / Bluetooth / WiFi / kamera "sangat baik" | ❌ | Tidak ada patch objektif. Kualitasnya ditentukan firmware/vendor blob & userspace EQ, bukan opsi defconfig. Tanpa diff acuan, tidak bisa diterjemahkan jadi kode |
| DDR Boost | ❌ | `grep ddr_boost` nol hasil di tree dan repo yang dikirim |
| Touch polling/debounce (driver sec_ts dimodifikasi) | ❌ | Patch driver touch tidak disertakan. Tidak bisa mengarang timing panel |
| Force high refresh 120/144 Hz | ❌ | Refresh rate diatur display stack/panel timing; 144 Hz tidak didukung panel r8q |
| CPU UV via CPR / margin 25–50 mV | ❌ | SM8250 memakai OSM/EPSS LUT hardware, bukan CPR; bukti di `qcom-cpufreq-hw.c` |
| `CONFIG_CPU_IDLE_GOV_TEO=y` | ❌ | Simbol tidak ada di 4.19 tree ini (`drivers/cpuidle/Kconfig` hanya ladder/menu) |
| `CONFIG_LTO_CLANG_THIN=y` | ✅ | Nama simbolnya beda: di 4.19 namanya `THINLTO` (`arch/Kconfig:514`, `default y`) dan arm64 men-select `ARCH_SUPPORTS_THINLTO`. Jadi **ThinLTO sudah aktif**; `LTO_CLANG=y` terlihat di log build |
| KSU hook manual di `fs/exec.c`, `fs/open.c`, dst. | ➖ | KSU sudah menyuntik hook sendiri lewat submodule; menyalin hook manual akan duplikat |
| cpu_input_boost | ⚠️ | Yang ada `drivers/cpufreq/cpu_event_boost.c` + `CONFIG_CPU_BOOST=y` (sudah aktif). Driver `devfreq_boost.c` ada di tree |
| SELinux write node charging untuk Game Booster One UI | ➖ | Node kernel sudah benar; izin akses app ada di policy ROM, bukan di kernel |
