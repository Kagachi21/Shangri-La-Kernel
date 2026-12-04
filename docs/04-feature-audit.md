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
| 4 | Terpasang di S20 FE 5G (r8q) | ✅* | `do.devicecheck=1` dengan satu entri `device.name1=r8q`; DTBO ROM dipertahankan secara default (`--keep-dtbo` opt-in) dan `vbmeta.img` flags=3 ikut ditulis. *) verifikasi installer, bukan boot fisik. **`r8s` dicabut**: S20 FE 4G = Exynos 990, tree ini tidak punya DTS/defconfig-nya |
| 5 | KernelSU / SukiSU-Nova | ✅* | sKernelSU pin notKernel `v3.3.0-25` tersedia; workflow build memilih SukiSU-Nova `v3.0.0` (rilis terbaru yang dicek 2026-12-04) dengan backport 4.19. Compile/link terverifikasi, belum boot-test |
| 6 | "Support all KernelSU Manager" | ➖ | Tidak ada jaminan universal: manager harus cocok dengan fork, signature, dan API supercall (sKernelSU vs SukiSU-Nova). |
| 7 | MGLRU | ✅ | `CONFIG_LRU_GEN=y` + `LRU_GEN_ENABLED=y` sudah aktif dari defconfig, diverifikasi di `out/.config` |
| 8 | Swappiness 188 | ➖ **dibuang** | Patch masih tersedia tetapi default mati; tree memakai `vm_swappiness = 100`. Profil default memilih ZRAM LZ4 untuk menekan biaya CPU, bukan ZSTD. |
| 9 | ccache | ✅ | Workflow pasang ccache + `actions/cache` 2 GB + `USE_CCACHE=1`; log CI: `[+] ccache aktif (ccache version 4.9.1)` |
| 10 | GNU23 | ❌ | Dicoba sungguhan (run `46992001844`) dengan mengganti `-std=gnu11` → `gnu23` di `KBUILD_HOSTCFLAGS`/`KBUILD_CFLAGS`. Gagal: `include/linux/stddef.h:11:2: error: expected identifier`, `:12:2`, `include/linux/types.h:33:17: error: redeclaration of C++ built-in type 'bool'` — C23 menjadikan `bool`/`true`/`false` keyword. Patch opsi ini sudah dicabut, tidak disisipkan ke build |
| 11 | CIP 4.19.325-cip137 + backport Linux 5.10 | ❌ | Tidak ada penanda CIP di source maupun di `Image`; `grep CIP`/`cip137` negatif. Versi `4.19.325` memang sama, tapi itu bukan bukti CIP137 |
| 12 | CFI ARM64 untuk vendor config | ⚠️ | Awalnya hanya di `bengal`/`lito`; sekarang tersedia opt-in `--cfi` (`cfi.fragment`: `CFI_CLANG=y` + `CFI_PERMISSIVE=y`, violation = warning bukan panic). Run `46992524996` **14/14 sukses**, 40 flag fragment berlaku, `Image` 39.761.944 B vs 35.256.344 B standar (+4,5 MB instrumentasi). Belum boot-test |
| 13 | `zygoto_pid` | ❌ | Pencarian kode GitHub (`zygoto_pid`, `zygoto`) di kelima repo dan secara global: nol hasil yang relevan. Tidak ada patch yang bisa diambil |
| 14 | custom DDR boost changes | ❌ / ✅ | Patch `ddr_boost` eksternal tidak ada, tetapi `CONFIG_DEVFREQ_BOOST=y` dan frekuensi boost LLCC/DDR sudah disetel di `kona-perf_defconfig`; efektivitas pada ROM/perangkat perlu boot-test |
| 15 | kgsl timeout / kgsl adjustments | ❌ | Tidak ada diff atau commit yang bisa diidentifikasi dari sumber yang diberikan. Shadow-One juga tidak membawa penanda ini |
| 16 | "better RAM performance for 8GB devices" | ❌ | Tidak ada definisi patch yang jelas; tidak bisa diterjemahkan ke perubahan kode tanpa spesifikasi |
| 17 | bpf GPU mem trace fix (AstroRom reboot) | ❌ | `include/trace/events/gpu_mem.h` memang ada, tetapi tidak ada patch perbaikan yang disertakan. Tidak bisa dibedakan dari kode stock |
| 18 | OC sistem Shadow-One | ❌ | Tidak ada. Tabel GPU Shadow **identik byte demi byte** dengan hasil build kita (puncak bin0 840 MHz). Scan biner: `konabess=0`, `gpu_oc=0`, `undervolt=0`; kecocokan `undervoltage` berasal dari driver charger, bukan UV GPU |
| 19 | OC GPU | ⚠️ | `--gpu-oc` (eksplisit, **tidak dipakai varian tuned**): bin 1/2/4 670→840, bin 3 525→670, bin 0 sudah maksimal. Tegangan tidak diubah. **Peringatan**: 840@278 hanya dijamin untuk bin 0 — speed-bin ada justru karena silikon di bawah bin 0 dibatasi pabrik |
| 20 | Undervolt | ⚠️ / ❌ | GPU: `--gpu-uv` sekarang **hanya** titik beban rendah — 441.6 MHz corner 80→64 (LOW_SVS_L1→LOW_SVS). 400/305 MHz sudah di 16 (RETENTION), level terendah RPMh. 670/840 **tidak** diturunkan: tabel OPP dipakai bersama semua speed-bin, jadi menurunkan corner di sana = meng-UV bin 0 di titik beban penuh. **CPU: tidak mungkin dari kernel** — CPR di-fuse per unit silikon |
| 20b | **GPU tuned** | ✅* | `--gpu-tuned` = `--variant tuned`. **Desainnya berubah**: puncak seragam **670 MHz** untuk bin 1/2/3/4 pada corner `262` (NOM) — corner yang memang sudah dipakai stock untuk 670 MHz. Bin 0 tetap `840@278`. Alasan perubahan: versi lama memaksa bin 1/2/4 ke `840@278`, yaitu frekuensi di luar batas uji pabrik untuk bin tersebut, pada daya tertinggi tabel, terus-menerus — itu sumber panas build tuned lama. *) belum boot-test |
| 21 | Optimasi gaming | ✅* | Profil tuned: `CPU_EVENT_BOOST`, schedutil, BFQ/Kyber tersedia, LZ4, PSI, BBR+fq/fq_codel/CAKE. GPU tuning eksperimental; thermal protection tidak dimatikan. |
| 22 | Pakai di One UI 8.0 atau AOSP | ⚠️ | AnyKernel3 mempertahankan ramdisk ROM dan DTBO ROM tidak ditimpa secara default; `vbmeta` tetap diubah. Tidak ada boot-test untuk One UI spesifik. Jika `--keep-dtbo` dipakai, DTBO build harus cocok dengan ROM/region r8q. |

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

## Status varian yang tersedia

- **Stock-like:** `--variant stock` memakai profil `safe`, GPU OPP Samsung,
  LZ4, BBR, schedutil, serta prasyarat KernelSU. Belum diverifikasi boot fisik.
- **Tuned:** `--variant tuned` menambahkan profil gaming, menaikkan speed-bin
  GPU 3 ke OPP 670 MHz stock dan UV ringan di 441.6 MHz. Belum diverifikasi boot
  fisik; siapkan backup boot/dtbo/vbmeta untuk rollback.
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
| HZ 250 | ❌ | Defconfig kona memilih `CONFIG_HZ_300`; memaksa 250 tidak dianggap aman tanpa pengujian timeout/driver perangkat. |
| mq-deadline / kyber / BFQ | ✅ tuned / ⚠️ | Tuned membangun Kyber dan BFQ (+ BFQ group); default scheduler tetap **SSG** karena tree ini tidak punya `CONFIG_DEFAULT_IOSCHED`. Scheduler lain perlu dipilih runtime. `mq-deadline` gagal compile di 4.19 ini. |
| Fitur prasyarat dari pembanding Shadow | ✅ | Fragment `optimize-features` diterapkan pada semua profil, termasuk `off`: `SECCOMP`+`SECCOMP_FILTER`, `KPROBES`, `KALLSYMS_ALL`, `CPU_ISOLATION`. `BFQ_GROUP_IOSCHED` hanya di profil gaming karena stock menonaktifkan BFQ. `SCHED_AUTOGROUP` dibuang karena select `FAIR_GROUP_SCHED` yang rusak di tree ini. |
| Validasi Kconfig hasil merge | ✅ | Build sekarang berhenti sebelum kompilasi penuh bila flag positif yang diminta fragment hilang/berubah setelah `olddefconfig`. |
| BBR + fq/fq_codel/CAKE | ✅ | verify CI: `DEFAULT_TCP_CONG="bbr"`, `NET_SCH_CAKE=y` |
| ZRAM zstd/lz4 | ✅ | LZ4 dipilih sebagai kompresor default untuk menekan biaya CPU; backend lain hanya dipakai jika dibangun dan dipilih runtime. |
| Node `batt_slate_mode` / `store_mode` | ✅ | `drivers/battery_v2/sec_battery_sysfs.c:53,77`; `store_mode` benar memutus charging |
| Debug/logging dimatikan | ✅ tuned / stock default | Profil tuned meminta `DEBUG_KERNEL`, `PRINTK_TIME`, dan tracing dimatikan; stock-like mempertahankan setelan diagnostik bawaan Samsung. Beberapa simbol debug memang tidak ada di Kconfig tree ini. |
| IKCONFIG sesuai .config akhir | ✅ | `build.sh` menyalin `.config` final ke `arch/arm64/configs/stock-defconfig` sebelum kompilasi; `syncconfig` saja tidak cukup karena makefile kernel menggzip file tetap itu. Nilai dari run r4 lama (misalnya HZ 250) bukan representasi konfigurasi varian sekarang. |

### Tersedia tapi eksperimental / belum boot-test

| Permintaan | Status | Catatan |
|---|---|---|
| GPU 670/683 MHz @ NOM/SVS_L2 | ⚠️ | OPP 670 sudah `262` (NOM+6), **bukan** NOM_L1(320) — sudah memenuhi. OPP 305–441 sudah `16` (retention), lebih rendah dari MIN_SVS(48) — tidak bisa diturunkan lagi. Entry **683 MHz tidak ada di source mana pun**; ditambahkan hanya lewat `--gpu-683`, build-test, risiko PLL/gpu fault |
| CFI ARM64 | ⚠️ | `--cfi` build sukses (run `47147392683`), `CFI_CLANG=y` + `CFI_PERMISSIVE=y`, `Image` 39.817.240 B. Belum boot-test |
| SUSFS | ✅* | **NYALA di kedua varian (r4).** Patch kernel 4.19 v1.5.5 + jembatan ABI `toolkit/patches/0300-susfs-nova-reboot-bridge.patch`: `ksud` Nova mengirim `reboot(DEADBEEF, FAFAFAFA, cmd, payload)` (v2), jembatan menerjemahkan ke fungsi v1.5.5 yang ada. Yang bekerja: `SUS_PATH`, `SUS_KSTAT`, `SPOOF_UNAME`, `OPEN_REDIRECT`, `SPOOF_CMDLINE`, `HIDE_KSU_SUSFS_SYMBOLS`, `ENABLE_LOG`, versi/variant/feature query. Perintah v2 murni (`add_sus_path_loop`, uid-filter, `sus_map`, AVC spoofing, hide-sus-mounts) menjawab 126 = tidak didukung — sesuai kontrak Nova. `CONFIG_KPM=y` + KALLSYMS aktif. *) build & audit lolos, **belum boot-test**. Rincian: `docs/05-permintaan-ronde3.md` bagian D |
| SukiSU-Nova | ✅* | Compile + link bersih di 4.19 menurut probe/build CI. Hanya `selinux/rules.c` dan `sepolicy.c` diganti utuh dengan versi 4.19-ready sKernelSU; API manager dan bagian lain tetap Nova. Belum boot-test; `selinux_hide` dan backup/restore policy tidak tersedia pada arsitektur ini. Detail di `toolkit/patches/sukisu-nova-419/`. |

### Tidak bisa / tidak ada bahan

| Permintaan | Status | Alasan |
|---|---|---|
| Kualitas audio / Bluetooth / WiFi / kamera "sangat baik" | ❌ | Tidak ada patch objektif. Kualitasnya ditentukan firmware/vendor blob & userspace EQ, bukan opsi defconfig. Tanpa diff acuan, tidak bisa diterjemahkan jadi kode |
| DDR Boost | ❌ | `grep ddr_boost` nol hasil di tree dan repo yang dikirim |
| Touch polling/debounce (driver sec_ts dimodifikasi) | ❌ | Patch driver touch tidak disertakan. Tidak bisa mengarang timing panel |
| Force high refresh 120/144 Hz | ❌ | Panel r8q mendukung hingga 120 Hz, bukan 144 Hz; penguncian refresh game diatur display stack/One UI, bukan opsi kernel universal. |
| CPU UV via CPR / margin 25–50 mV | ❌ | SM8250 memakai OSM/EPSS LUT hardware, bukan CPR; bukti di `qcom-cpufreq-hw.c` |
| `CONFIG_CPU_IDLE_GOV_TEO=y` | ❌ | Simbol tidak ada di 4.19 tree ini (`drivers/cpuidle/Kconfig` hanya ladder/menu) |
| `CONFIG_LTO_CLANG_THIN=y` | ✅ | Nama simbolnya beda: di 4.19 namanya `THINLTO` (`arch/Kconfig:514`, `default y`) dan arm64 men-select `ARCH_SUPPORTS_THINLTO`. Jadi **ThinLTO sudah aktif**; `LTO_CLANG=y` terlihat di log build |
| KSU hook manual di `fs/exec.c`, `fs/open.c`, dst. | ➖ | KSU sudah menyuntik hook sendiri lewat submodule; menyalin hook manual akan duplikat |
| Input/devfreq boost | ✅* | `CPU_EVENT_BOOST` dipakai untuk CPU; `CONFIG_DEVFREQ_BOOST=y` dan `CONFIG_DEVFREQ_CPU_LLCC_DDR_BW_BOOST_FREQ` disetel di defconfig. Driver mendengar input touchscreen dan memicu boost pada devfreq yang terdaftar. *) durasi/efek termal aktual tetap perlu boot-test pada ROM target. |
| SELinux write node charging untuk Game Booster One UI | ➖ | Node kernel sudah benar; izin akses app ada di policy ROM, bukan di kernel |
