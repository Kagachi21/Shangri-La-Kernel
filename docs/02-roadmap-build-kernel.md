# Roadmap: Bikin Custom Kernel Sendiri untuk S20 FE 5G (r8q)

Target: **SM-G781B / r8q / kona (SM8250)**, Android 14–17, OneUI 6–9 & AOSP.
Basis acuan: kernel 4.19.325 seperti pada paket Astral yang baru dianalisis.

> **Sudah ada toolkit-nya.** Perintah di dokumen ini sudah dibungkus jadi skrip di `toolkit/`:
> `build.sh` (compile), `package.sh` (bungkus + hardening), `verify.sh` (cek sebelum flash),
> plus `configs/kona-r8q_defconfig` yang diekstrak langsung dari kernel Astral.
> Lihat `toolkit/README.md`. Dokumen ini menjelaskan *kenapa*-nya, skripnya yang menjalankan.

---

## Fase 0 — Inventaris & backup (JANGAN DILEWATI)

Ini fase yang menentukan apakah kamu bisa pulih setelah brick atau tidak.

```bash
# Di TWRP (adb shell), backup 3 partisi kritis ke /sdcard
dd if=/dev/block/by-name/boot   of=/sdcard/backup/boot.img
dd if=/dev/block/by-name/dtbo   of=/sdcard/backup/dtbo.img
dd if=/dev/block/by-name/vbmeta of=/sdcard/backup/vbmeta.img
```

Salin juga ke PC. Simpan **stock boot.img sesuai firmware yang sedang terpasang** — bukan dari firmware lain.

| Cek | Status |
|---|---|
| Bootloader unlocked | ☐ |
| TWRP / OrangeFox untuk r8q terpasang | ☐ |
| Backup `boot` / `dtbo` / `vbmeta` ada di PC | ☐ |
| Tahu cara restore via Odin (AP = boot.img) | ☐ |
| Sadar Knox trip permanen (Samsung Pay/Health/Secure Folder mati) | ☐ |

---

## Fase 1 — Environment build

**Harus Linux.** Windows tidak bisa dipakai: tree ini punya symlink (`drivers/kernelsu` →
`../KernelSU/kernel`) dan file `aux.c` yang ilegal di NTFS.

### Kalau tidak punya Linux: GitHub Actions

Repo ini sudah punya `.github/workflows/build-kernel.yml`. Push repo ke GitHub, buka tab
**Actions → Build kernel r8q → Run workflow**, dan runner Linux GitHub yang mengerjakan
semuanya. Hasilnya zip siap-flash di tab **Artifacts**.

```bash
git remote add origin https://github.com/<username>/<repo>.git
git push -u origin main
```

Parameter yang bisa dipilih saat menjalankan: `device`, `opt` (`safe`/`extra`/`off`),
`localversion`, dan `ksu` (nyala/mati).

### Kalau punya Linux

```bash
sudo apt install -y build-essential bc bison flex libssl-dev libelf-dev \
  zip unzip git curl jq zstd python3 cpio rsync device-tree-compiler \
  gcc-aarch64-linux-gnu binutils-aarch64-linux-gnu
```

Toolchain: **Neutron clang** (yang dipakai Astral). `toolkit/build.sh` mengunduhnya otomatis
ke `kernel/tc/clang` dari `Neutron-Toolchains/clang-build-catalogue`. Kalau mau manual:

```bash
mkdir -p tc/clang && cd tc/clang
curl -L "$(curl -fsSL https://api.github.com/repos/Neutron-Toolchains/clang-build-catalogue/releases/latest \
  | jq -r '.assets[] | select(.name|endswith(".tar.zst")) | .browser_download_url' | head -1)" \
  | tar --zstd -x --strip-components=1
```

AOSP clang juga bisa, tapi hasilnya akan berbeda dari acuan (beda versi LLVM → beda kode mesin).

---

## Fase 2 — Source tree (sudah pasti)

Tree-nya **bukan** OSRC Samsung. Ini yang dipakai Astral:

```bash
git clone --depth=1 --single-branch -b staging \
  https://github.com/notkernel-oss/not_samsung.sm8250-4.19.git kernel
```

| Fakta | Nilai |
|---|---|
| Repo | `notkernel-oss/not_samsung.sm8250-4.19` |
| Branch | `staging` (satu-satunya) |
| Commit build Astral | `259b2bca` — author `Dreamer-1226`, 27 Nov 2026 06:37 UTC |
| Kernel | Linux 4.19.325, `ARCH_KONA` |
| Submodule | `KernelSU/`, `NoMount/`, `Baseband-guard/` |
| Defconfig | `arch/arm64/configs/vendor/kona-perf_defconfig` |
| Fragment device | `vendor/samsung/r8q.config` (2.084 B) + `kona-sec-common.config` (14.615 B) |

**Resep asli dari `build.sh` repo** (bukan tebakan):

```
DEFCONFIG="vendor/kona-perf_defconfig
            vendor/samsung/kona-sec-common.config
            vendor/samsung/$DEVICE.config
            vendor/not/ksu.config
            vendor/not/localversion.config"
make O=out ARCH=arm64 $DEFCONFIG
make O=out ARCH=arm64 olddefconfig
make -j$(nproc) O=out ARCH=arm64 CC=clang LD=ld.lld AS=llvm-as AR=llvm-ar \
     NM=llvm-nm OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump STRIP=llvm-strip \
     CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_ARM32=arm-linux-gnueabi- \
     LLVM=1 LLVM_IAS=1 dtbo.img
make ... Image
make -j$(nproc) O=out ARCH=arm64 \
  CC=clang LD=ld.lld AS=llvm-as AR=llvm-ar NM=llvm-nm \
  OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump STRIP=llvm-strip \
  CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_ARM32=arm-linux-gnueabi- \
  LLVM=1 LLVM_IAS=1 dtbs
cat out/arch/arm64/boot/dts/vendor/qcom/kona.dtb \
    out/arch/arm64/boot/dts/vendor/qcom/kona-v2.dtb \
    out/arch/arm64/boot/dts/vendor/qcom/kona-v2.1.dtb \
    > out/arch/arm64/boot/dtb
```

Perhatikan: target-nya **`Image`** (tidak dikompres) + `dtbo.img` + `dtb` hasil `cat`,
bukan `Image.gz-dtb`. Toolchain-nya Neutron clang di `tc/clang`.

> Koreksi penting: config yang ter-embed di binary Astral **basi** — tidak ada satu pun
> simbol `CONFIG_KSU` padahal `vendor/not/ksu.config` menyalakannya. Jadi jangan pakai
> config itu sebagai referensi tunggal; pakai fragment di repo.

---

## Fase 3 — Konfigurasi

Tree ini pakai sistem **defconfig + fragment berlapis**. Urutan merge menentukan pemenang
(yang terakhir menimpa). `toolkit/build.sh` sudah menyusunnya persis seperti upstream.

```bash
ls arch/arm64/configs/vendor/ | grep kona
# kona-perf_defconfig  kona_defconfig  kona-iot_defconfig  kona-iot-perf_defconfig

ls arch/arm64/configs/vendor/samsung/ | grep -E 'r8q|kona-sec'
# kona-sec-common.config  r8q.config
```

Kalau mau menyentuh config secara manual:

```bash
make O=out ARCH=arm64 vendor/kona-perf_defconfig \
    vendor/samsung/kona-sec-common.config vendor/samsung/r8q.config \
    vendor/not/ksu.config vendor/not/localversion.config
make O=out ARCH=arm64 menuconfig
```

Prioritas perubahan yang saya sarankan (dari termurah ke termahal):

| # | Perubahan | Efek | Risiko |
|---|---|---|---|
| 1 | Matikan `CONFIG_KFENCE` | +3–8% performa | Nol |
| 2 | Matikan `CONFIG_INIT_ON_ALLOC_DEFAULT_ON` | Sedikit lebih cepat | Rendah |
| 3 | `DEFAULT_TCP_CONG=bbr` + aktifkan `NET_SCH_FQ` | Throughput & latensi jaringan lebih baik | Nol |
| 4 | Default governor `schedutil` (dari `performance`) | Baterai jauh lebih awet | Nol |
| 5 | Tuning ZRAM (zstd, size 4–6 GB) | Multitasking lebih baik | Rendah |
| 6 | Aktifkan `UCLAMP_TASK` | Kontrol perf/thermal lebih halus | Sedang (butuh patch userspace) |
| 7 | GPU OC (ubah OPP table di DT) | FPS naik | **Tinggi** — thermal & tegangan |
| 8 | KernelSU + SUSFS | Root | Sedang — butuh patch source manual |

---

## Fase 4 — Build

```bash
./toolkit/build.sh                 # resep upstream + tuning
./toolkit/build.sh --stock         # persis upstream, tanpa tuning
./toolkit/build.sh --no-ksu        # buang KernelSU
CLANG_DIR=~/toolchains/neutron/bin ./toolkit/build.sh
```

Kalau mau manual, ini perintah mentahnya:

```bash
export PATH="$PWD/tc/clang/bin:$PATH"

make O=out ARCH=arm64 \
  vendor/kona-perf_defconfig \
  vendor/samsung/kona-sec-common.config \
  vendor/samsung/r8q.config \
  vendor/not/ksu.config \
  vendor/not/localversion.config
make O=out ARCH=arm64 olddefconfig

make -j$(nproc) O=out ARCH=arm64 \
  CC=clang LD=ld.lld AS=llvm-as AR=llvm-ar NM=llvm-nm \
  OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump STRIP=llvm-strip \
  CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_ARM32=arm-linux-gnueabi- \
  LLVM=1 LLVM_IAS=1 dtbo.img

make -j$(nproc) O=out ARCH=arm64 \
  CC=clang LD=ld.lld AS=llvm-as AR=llvm-ar NM=llvm-nm \
  OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump STRIP=llvm-strip \
  CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_ARM32=arm-linux-gnueabi- \
  LLVM=1 LLVM_IAS=1 Image

make -j$(nproc) O=out ARCH=arm64 \
  CC=clang LD=ld.lld AS=llvm-as AR=llvm-ar NM=llvm-nm \
  OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump STRIP=llvm-strip \
  CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_ARM32=arm-linux-gnueabi- \
  LLVM=1 LLVM_IAS=1 dtbs
cat out/arch/arm64/boot/dts/vendor/qcom/kona.dtb \
    out/arch/arm64/boot/dts/vendor/qcom/kona-v2.dtb \
    out/arch/arm64/boot/dts/vendor/qcom/kona-v2.1.dtb \
    > out/arch/arm64/boot/dtb
```

Output:

```
out/arch/arm64/boot/Image            ← kernel (tidak dikompres, ini yang dipakai AK3)
out/arch/arm64/boot/dtbo.img         ← dtbo
out/arch/arm64/boot/dtb              ← gabungan semua *.dtb (3 blob: kona v1/v2/v2.1)
```

Kalau mau versi string sendiri, ubah `CONFIG_LOCALVERSION` (lihat `vendor/not/localversion.config`):

```bash
./toolkit/build.sh --localversion ":Lycaon"
# hasil: 4.19.325:Lycaon/<hash>
```

---

## Fase 5 — Packaging (pakai template zip Astral)

Ini bagian yang bisa kamu warisi 100% dari paket yang sudah dianalisis.

```bash
./toolkit/package.sh --dtb auto --out dist/v1.zip --label "Lycaon r8q v1"
```

Skrip itu sudah melakukan semua edit di bawah secara otomatis (devicecheck, device.name,
pembuangan blok `dd`). Langkah manualnya, kalau kamu ingin paham:

```bash
mkdir -p ak3 && cd ak3
unzip ../astral-kernel-r8q-2026-11-27_11-57.zip

# ganti kernel + dtb, sisanya biarkan
cp ../out/arch/arm64/boot/Image ./Image
cp ../out/arch/arm64/boot/dtb   ./dtb

zip -r9 ../kernel-r8q-custom-v1.zip . -x '*.git*'
```

**Edit `anykernel.sh` yang wajib dilakukan** (surgical, jangan sentuh yang lain):

```sh
# 1. WAJIB: hidupkan device check
do.devicecheck=1
device.name1=r8q          # hapus y2q/z3q/c2q kalau kernel-mu khusus r8q

# 2. Hapus duplikat
# device.name4=r8q        ← hapus baris ini

# 3. HATI-HATI: pertimbangkan buang blok dd vbmeta & dtbo
#    Kalau dtbo dari zip ini tidak cocok dengan ROM-mu, layar bisa mati.
# if [ -f "$home/vbmeta.img" ]; then ... fi
# if [ -f "$home/dtbo.img" ]; then ... fi
```

Simpan `dtbo.img` & `vbmeta.img` hanya kalau kamu yakin ROM target-nya sama dengan yang dipakai pembuat acuan. Kalau ragu: **buang kedua blok itu** dan biarkan dtbo/vbmeta bawaan ROM.

> **Update 2026-12-03:** keputusan final build ini berbeda. `vbmeta` **wajib**
> ditulis dengan `flags=3` karena `boot.img` hasil repack kehilangan tanda tangan
> AVB; tanpa itu device berhenti di download mode. `dtbo` juga **ditimpa** dari
> DTS tree yang sama sejak r3. Blok `dd` dipertahankan di `anykernel.sh`;
> lihat `toolkit/README.md` dan `docs/04-feature-audit.md`.

---

## Fase 6 — Flash & rollback

```
1. Boot ke TWRP
2. Flash kernel-r8q-custom-v1.zip
3. Reboot system
```

Kalau gagal boot (layar hitam / bootloop / nyangkut di logo):

```bash
# Dari TWRP
dd if=/sdcard/backup/boot.img   of=/dev/block/by-name/boot
dd if=/sdcard/backup/dtbo.img   of=/dev/block/by-name/dtbo
dd if=/sdcard/backup/vbmeta.img of=/dev/block/by-name/vbmeta
```

Atau via Odin: tar `boot.img` → AP → flash.

**Uji pertama jangan langsung jadi daily driver.** Pakai 1–2 hari, cek: WiFi, data seluler, kamera, fingerprint, thermal saat gaming, deep sleep.

---

## Fase 7 — Verifikasi hasil build

Pakai `toolkit/verify.sh` (sudah diuji pada `Image.gz-dtb` Astral). Skrip ini membaca
`.config` yang tertanam di dalam kernel, jadi tidak perlu menyimpan config terpisah:

```bash
./toolkit/verify.sh                 # otomatis cari out/arch/arm64/boot/Image*
./toolkit/verify.sh path/to/Image
```

Yang dilaporkan: UTS + compiler, 7 opsi wajib, opsi tuning, deteksi KernelSU/SUSFS,
daftar `kona*.dtb`, dan jumlah blob di gabungan `dtb` (harus **3**).

> **Jangan percaya `/proc/config.gz` di kernel ini.** `kernel/Makefile:132` membangun
> `config_data.gz` dari `arch/arm64/configs/stock-defconfig` (file tetap), bukan dari
> `.config` hasil build. Jadi Image selalu melaporkan `CONFIG_LOCALVERSION="-perf"`
> dan `CONFIG_KFENCE=y` walaupun build memakai `:ShangriLa` dan KFENCE sudah dimatikan.
> `verify.sh` membaca `out/.config` (sumber kebenaran) bila tersedia; `extract.py`
> juga menerima file `.config` polos sebagai input untuk `check`/`config`.

### Hasil build nyata (GitHub Actions, 1 Des 2026)

Angka dari run yang berhasil, dibandingkan paket Astral sebagai acuan:

| Item | Build kita | Astral | Selisih |
|---|---|---|---|
| `Image` | 35.176.472 B (tanpa kompresi) | 23.162.718 B (`Image.gz-dtb`, gzip) | — (beda format) |
| `dtb` | 1.370.536 B, 3 file | 1.369.200 B, 3 blob | +1.336 B |
| `dtbo.img` | 4.786.669 B | 4.786.536 B | +133 B |
| UTS | `4.19.325:ShangriLa/<sha>` | `4.19.325:FusionX/259b2bca` | suffix beda (memang disetel) |
| clang | Neutron 24.0.0git `f42c87ba` | Neutron 24.0.0git | sama |

Blob dtb: `msm_id=356`, `soc_rev=0x10000 / 0x20000 / 0x20001` → kona v1, v2, v2.1.
Ukuran dtb dan dtbo yang hampir identik menunjukkan resep build kita setara dengan
pembuat paket aslinya. Waktu build ~9–12 menit di runner `ubuntu-24.04`.

Acuan yang harus cocok:
- `ARCH_KONA=y`
- 3 blob DTB (v1/v2/v2.1) di dalam `dtb`, urut v1 → v2 → v2.1
  (`SEC_KONA_BASE_DTB` di `arch/arm64/boot/dts/samsung/r8q/Makefile`)
- `EROFS=y`, `ANDROID_BINDERFS=y` (wajib untuk Android 13+)

---

## Checklist ringkas

```
[ ] Backup boot/dtbo/vbmeta tersimpan di PC
[ ] Runner Linux siap (ubuntu-24.04, glibc >= 2.38) — atau GitHub Actions
[ ] Source tree terpilih (A / B / C)
[ ] defconfig kona-perf berhasil di-build tanpa error
[ ] Image + dtb (3 blob) + dtbo.img dihasilkan
[ ] anykernel.sh: devicecheck=1, device.name1=r8q
[ ] Blok dd vbmeta/dtbo diputuskan (dibuang / dipertahankan)
[ ] Zip AK3 jadi
[ ] Flash + boot sukses
[ ] Rollback teruji (bisa restore)
```

---

## Catatan hukum

Kernel Linux = GPLv2. Kalau kamu mendistribusikan kernel-mu (zip flashable, link, dsb.), kamu **wajib** menyertakan source code lengkap termasuk patch-mu. Ini bukan formalitas — ini syarat lisensi, dan komunitas XDA/GitHub menegakkannya.
