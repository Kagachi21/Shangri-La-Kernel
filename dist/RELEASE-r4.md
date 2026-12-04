# Shangri-La Ctarnidd of the Abyss — r4 (SUSFS ON)

Dua varian untuk **r8q / SM-G781B / SM8250 kona**: `stock` dan `tuned`.
Keduanya memakai **SukiSU-Nova v3.0.0** dan **SUSFS nyala**.

CI: run `47346723971` — kedua job hijau. Kernel commit `a2655089`
(`not_samsung.sm8250-4.19@staging`). Kedua zip lolos `audit_zip.py` tanpa satu
pun FAIL.

## Yang berubah dari r3

| item | r3 | r4 |
|---|---|---|
| SUSFS | mati | **nyala** di stock dan tuned |
| KPM | tidak diset | **`CONFIG_KPM=y`** + KALLSYMS/ALL |
| Manager | SukiSU-Nova | SukiSU-Nova (sama) |
| DTBO | ditimpa hasil build | **dipertahankan dari ROM** (perubahan kamu) |
| PANIC_ON_OOPS | mati | mati (sama) |
| PANIC_TIMEOUT | 5 dtk | 5 dtk (sama) |
| zram | lz4 | lz4 (sama) |
| GPU tuned | 670 MHz maks, UV 441 MHz | sama |

## Bagaimana SUSFS bisa nyala di 4.19

Tiga sumber yang kamu kasih jadi kunci:

* `SukiSU-Nova/SukiSU_KernelPatch_patch` + panduan `sukisu.org/guide/installation`
  → `CONFIG_KPM=y`, dan untuk non-GKI `CONFIG_KALLSYMS=y` + `KALLSYMS_ALL=y`.
* `goRhanHee/kernel_samsung_sm8250` → bukti nyata SUSFS 1.5.x **NON-GKI** jalan
  di kernel 4.19.113 untuk keluarga S20 Snapdragon.
* `sidex15/susfs4ksu-module` → userspace `ksu_susfs`, bukan patch kernel;
  tetap butuh sisi kernel.

Masalahnya: `ksud` Nova mengirim perintah lewat
`reboot(0xDEADBEEF, 0xFAFAFAFA, cmd, payload)` (ABI v2), sedangkan patch
SUSFS 4.19 yang tersedia adalah **v1.5.5**. Jembatan baru
(`toolkit/patches/0300-susfs-nova-reboot-bridge.patch`) menerjemahkan perintah
yang memang ada di v1.5.5, dan membiarkan sisanya menjawab `126 =
ERR_CMD_NOT_SUPPORTED` — perilaku yang memang diharapkan Nova.

**Bekerja:** `sus_path`, `sus_kstat` (add/update/static), `spoof uname`,
`open_redirect`, `spoof cmdline`, `enable_log`, query versi/varian/feature,
sembunyikan simbol `ksu_`/`susfs_` dari kallsyms.

**Tidak aktif** (memang tidak ada di patch v1.5.5): `add_sus_path_loop`,
uid-filter, `sus_map`, AVC-log spoofing, `hide_sus_mounts_for_non_su_procs`.
Ini bukan bug build — Nova akan menerima jawaban "tidak didukung" untuk
perintah itu.

## Batas yang jujur

* Compile + link + verifikasi config + audit zip **lulus**. **Boot-test belum
  dilakukan** — saya tidak punya perangkatnya.
* KPM = kemampuan memuat Kernel Patch Module. Itu tidak otomatis berarti
  modul SUSFS versi v2 bisa dipasang; modul v2 tetap membutuhkan kernel v2.

## Cara flash

AnyKernel3, via recovery:

1. Backup `boot`, `dtbo`, `vbmeta`.
2. Flash zip. `boot` ditimpa; **`dtbo` ROM dipertahankan** sesuai perubahan
   yang kamu minta.
3. `vbmeta` tetap harus ditulis dengan `flags=3`. Tanpa itu device berhenti di
   Samsung download mode.
4. Reboot, buka manager SukiSU-Nova, cek status root dan menu SuSFS.

## Artifact

| file | ukuran | sha256 |
|---|---|---|
| `kernel-r8q-stock-88.zip` | 18 MB | `bbb4bd9fe06fdd9b732275c2c8d84c14bfad023cc8e18a7121c86f88f76178ef` |
| `kernel-r8q-tuned-88.zip` | 18 MB | `de3fcc5d8980920a5a30eb6e9d089129e8a0dda470d180a64c0abca3c98a8192` |

Audit mandiri:

```bash
python3 toolkit/lib/audit_zip.py kernel-r8q-stock-88.zip
python3 toolkit/lib/audit_zip.py kernel-r8q-tuned-88.zip --expect-tuned
```
