# Toolkit build kernel r8q

Source tree: **`github.com/notkernel-oss/not_samsung.sm8250-4.19`** (branch `staging`).
Itu tree yang sama dengan yang dipakai membangun kernel Astral yang sudah dianalisis.

## Struktur

```
kernel/                     ← source tree 4.19 (hasil git clone)
out/                        ← hasil build
dist/                       ← zip flashable
toolkit/
  build.sh                  compile (resep upstream + opsi tuning)
  package.sh                bungkus jadi zip AK3 (hardened)
  verify.sh                 cek hasil build sebelum flash
  configs/
    kona-r8q_defconfig      snapshot config dari kernel Astral (referensi saja)
    tuning-perf.fragment    overlay tuning
  lib/
    extract.py              baca UTS / IKCONFIG / DTB dari binary
    patch_anykernel.py      edit anykernel.sh secara bedah
```

## Setup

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
./toolkit/build.sh                     # resep upstream + tuning
./toolkit/build.sh --stock             # persis upstream, tanpa tuning
./toolkit/build.sh --no-ksu            # buang KernelSU
./toolkit/build.sh --localversion ":Lycaon"

./toolkit/verify.sh
./toolkit/package.sh --dtb auto --out dist/v1.zip --label "Lycaon r8q v1"
```

## Resep yang dipakai `build.sh`

Diambil langsung dari `build.sh` milik repo, bukan tebakan:

| Tahap | Isi |
|---|---|
| Defconfig | `vendor/kona-perf_defconfig` |
| Fragment | `vendor/samsung/kona-sec-common.config`, `vendor/samsung/$DEVICE.config`, `vendor/not/ksu.config`, `vendor/not/localversion.config` |
| Toolchain | Neutron clang (`tc/clang`), diunduh otomatis kalau belum ada |
| Flags | `LLVM=1 LLVM_IAS=1`, `CROSS_COMPILE=aarch64-linux-gnu-` |
| Target | `dtbo.img` lalu `Image` |
| dtb | `cat $(find out/.../dts/vendor/qcom -name '*.dtb' \| sort)` |

`DEVICE` default `r8q`; fragment per-device tersedia untuk `r8q`, `y2q`, `z3q`, `c1q`, `c2q`, `x1q`, `f2q`, `bloomxq`, `gts7*`.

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

Kesimpulan: **clone ulang di mesin Linux/WSL tempat kamu build.** Tree lokal di Windows
hanya untuk dibaca/direferensikan.

## Status uji

| Skrip | Diuji pada | Hasil |
|---|---|---|
| `extract.py version` | `Image.gz-dtb` Astral | `4.19.325:FusionX/259b2bca` + host & compiler benar |
| `extract.py config` | `Image.gz-dtb` Astral | 6.489 baris config terekstrak |
| `extract.py dtb` | `dtb` Astral | 3 blob, msm_id 356, soc_rev 0x10000 / 0x20000 / 0x20001 |
| `package.sh` | template Astral utuh | zip 25 MB, `sh -n` lolos, dtbo/vbmeta terbuang |
| `verify.sh` | `Image.gz-dtb` Astral | 7 opsi wajib OK, KernelSU/SUSFS terdeteksi |
| `build.sh` | — | **belum dijalankan**: butuh Linux + toolchain aarch64 |

> Catatan jujur: `build.sh` belum pernah dieksekusi sampai selesai. Mesin ini Windows dan
> WSL diblokir kebijakan keamanan. Yang sudah terverifikasi: alur config, nama fragment,
> target make, dan cara penggabungan dtb — semuanya dicocokkan dengan `build.sh` upstream.
