# Shangri-La Kernel — toolkit build r8q

Repo: **`github.com/Kagachi21/Shangri-La-Kernel`**
Source tree: **`github.com/notkernel-oss/not_samsung.sm8250-4.19`** (branch `staging`) —
tree yang sama dengan yang dipakai membangun kernel Astral yang sudah dianalisis.

## Tidak punya Linux? Pakai GitHub Actions

Kamu **tidak perlu** Linux sama sekali. Repo ini sudah punya workflow yang membangun
kernel di runner Linux milik GitHub (gratis untuk repo publik), lalu memberi zip siap-flash.

```bash
# 1. buat repo kosong di GitHub, lalu dari folder ini:
git remote add origin https://github.com/<username>/<repo>.git
git push -u origin main

# 2. buka tab Actions -> "Build kernel r8q" -> Run workflow
# 3. pilih opt: safe / extra / off, lalu tunggu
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
kernel/                              ← source tree (di-clone, tidak di-commit)
out/                                 ← hasil build
dist/                                ← zip flashable
toolkit/
  build.sh                  compile (resep upstream + overlay optimasi)
  package.sh                bungkus jadi zip AK3 (hardened)
  verify.sh                 cek hasil build sebelum flash
  configs/
    optimize-safe.fragment  optimasi risiko rendah (default)
    optimize-extra.fragment optimasi tambahan
    kona-r8q_defconfig      snapshot config dari kernel Astral (referensi saja)
  lib/
    extract.py              baca UTS / IKCONFIG / DTB dari binary
    patch_anykernel.py      edit anykernel.sh secara bedah
```

## Setup (kalau punya Linux)

```bash
# 1. source tree
git clone --depth=1 --single-branch -b staging \
  https://github.com/notkernel-oss/not_samsung.sm8250-4.19.git kernel

# 2. dependensi (Ubuntu/Debian)
sudo apt install -y build-essential bc bison flex libssl-dev libelf-dev \
  zip unzip git curl jq zstd python3 cpio rsync device-tree-compiler \
  gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu
```

## Alur pakai

```bash
./toolkit/build.sh                     # resep upstream + optimasi safe
./toolkit/build.sh --opt extra         # optimasi tambahan
./toolkit/build.sh --opt off           # persis upstream, tanpa optimasi
./toolkit/build.sh --no-ksu            # buang KernelSU
./toolkit/build.sh --localversion ":Lycaon"

./toolkit/verify.sh
./toolkit/package.sh --dtb auto --out dist/v1.zip --label "Lycaon r8q v1"
```

## Overlay optimasi

Semua berbasis fakta dari `kona-perf_defconfig` di HEAD, bukan tebakan.

| Fragment | Isi | Dampak |
|---|---|---|
| `optimize-safe` | `INIT_ON_ALLOC_DEFAULT_ON` off, `KFENCE` off, BBR + `fq`, governor `schedutil`, ZRAM zstd | +beberapa % throughput, baterai lebih baik, jaringan lebih responsif |
| `optimize-extra` | + `SCHEDSTATS` off, `DEBUG_INFO` off, `FUNCTION_TRACER` off | build jauh lebih cepat, vmlinux kecil, sedikit lebih ringan |

**Tidak disertakan dengan sengaja:** overclock CPU/GPU, `CONFIG_HZ_300`, `UCLAMP_TASK`.
Alasannya ada di komentar dalam file fragment — singkatnya: butuh kalibrasi per-unit atau
userspace yang tidak ada di OneUI.

> Catatan: `optimize-extra` mematikan `DEBUG_INFO`, jadi kernel-mu tidak bisa dipakai untuk
> analisis crash dengan addr2line. Kalau mau debug, pakai `--opt safe`.

## Resep yang dipakai `build.sh`

Diambil langsung dari `build.sh` milik repo, bukan tebakan:

| Tahap | Isi |
|---|---|
| Defconfig | `vendor/kona-perf_defconfig` |
| Fragment | `vendor/samsung/kona-sec-common.config`, `vendor/samsung/$DEVICE.config`, `vendor/not/ksu.config`, `vendor/not/localversion.config` |
| Toolchain | Neutron clang (`tc/clang`), diunduh otomatis kalau belum ada |
| Flags | `LLVM=1 LLVM_IAS=1`, `CROSS_COMPILE=aarch64-linux-gnu-` |
| Target | `dtbo.img` lalu `Image` |
| dtb | `kona.dtb` + `kona-v2.dtb` + `kona-v2.1.dtb` digabung berurutan (3 varian SoC) |

`DEVICE` default `r8q`; fragment per-device tersedia untuk `r8q`, `y2q`, `z3q`, `c1q`, `c2q`, `x1q`, `f2q`, `bloomxq`, `gts7*`.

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
| `do.devicecheck=0` | `do.devicecheck=1` + `device.name1=r8q`, sisanya dikomentari |
| `dd` mentah ke `vbmeta` | blok dihapus, `vbmeta.img` dibuang dari zip |
| `dd` mentah ke `dtbo` | blok dihapus, `dtbo.img` dibuang dari zip |

Perilaku asli: `./toolkit/package.sh --keep-dtbo --keep-vbmeta`
(dengan `--keep-dtbo`, `dtbo.img` diambil dari hasil build, bukan dari template).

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
| `build.sh` | GitHub Actions `ubuntu-24.04` | **BERHASIL**: `Image` 35.176.472 B, `dtb` 3 blob, `dtbo.img` 4.786.669 B, ~9–12 menit |
| `verify.sh` | hasil build CI + `Image.gz-dtb` Astral | 7 opsi wajib OK, gabungan dtb 3 blob terkonfirmasi |
| `package.sh` | lokal (fixture Astral) + CI | zip 25 MB, `sh -n` lolos, dtbo/vbmeta terbuang |
| `package.sh` (tanpa dtb) | template slim | berhenti dengan pesan jelas, tidak menghasilkan zip rusak |
| `extract.py version` | `Image.gz-dtb` Astral | `4.19.325:FusionX/259b2bca` + host & compiler benar |
| `extract.py config` | `Image.gz-dtb` Astral | 6.489 baris config terekstrak |
| `extract.py dtb` | `dtb` Astral | 3 blob, msm_id 356, soc_rev 0x10000 / 0x20000 / 0x20001 |
| `build-kernel.yml` | parser YAML + 5 run nyata | valid, 10 step, 4 input |

Hasil build kita vs paket Astral: `dtb` 1.370.536 B vs 1.369.200 B (+1.336 B),
`dtbo.img` 4.786.669 B vs 4.786.536 B (+133 B). Selisih sekecil itu menunjukkan
resep build-nya setara dengan pembuat paket aslinya.

> Pelajaran dari run yang gagal: runner harus `ubuntu-24.04` (glibc ≥ 2.38), dan
> `api.github.com` tanpa token mudah kena 403 — karena itu ada rilis tetap sebagai
> cadangan. Keduanya sudah ditangani otomatis, tidak perlu kamu setel manual.

## Jebakan IKCONFIG (sudah ditangani)

`/proc/config.gz` di kernel ini **bukan** config hasil build-mu. Di `kernel/Makefile:132`:

```make
$(obj)/config_data.gz: arch/arm64/configs/stock-defconfig FORCE
```

Jadi Image selalu menyimpan defconfig tetap (`CONFIG_LOCALVERSION="-perf"`,
`CONFIG_KFENCE=y`, `DEFAULT_TCP_CONG="cubic"`) walaupun build sebenarnya memakai
`:ShangriLa`, KFENCE off, dan BBR. UTS string tetap benar karena dihasilkan dari
`utsrelease.h`, sehingga dua sumber itu terlihat bertentangan.

`verify.sh` mengambil `out/.config` bila ada; `extract.py check/config` juga menerima
file `.config` polos. Kalau kamu hanya punya zip flashable tanpa `out/`, anggap
nilai IKCONFIG sebagai referensi notation, bukan bukti config build-mu.

> Catatan jujur: `build.sh` belum pernah dieksekusi sampai selesai. Mesin ini Windows dan
> WSL diblokir kebijakan keamanan. Yang sudah terverifikasi: alur config, nama fragment,
> target make, dan cara penggabungan dtb — semuanya dicocokkan dengan `build.sh` upstream.
