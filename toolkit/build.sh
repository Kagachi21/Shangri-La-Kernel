#!/usr/bin/env bash
#
# build.sh - build kernel 4.19 untuk Galaxy S20 FE 5G (r8q / SM8250 kona)
#
# Mengikuti resep asli repo notkernel-oss/not_samsung.sm8250-4.19 (build.sh upstream):
#   defconfig  : vendor/kona-perf_defconfig
#   fragment   : vendor/samsung/kona-sec-common.config
#                vendor/samsung/$DEVICE.config
#                vendor/not/ksu.config
#                vendor/not/localversion.config
#   toolchain  : Neutron clang (tc/clang)
#   target     : dtbo.img, Image, dtbs
#   dtb        : kona.dtb + kona-v2.dtb + kona-v2.1.dtb (3 varian SoC, urut)
#
# Pemakaian:
#   ./toolkit/build.sh --variant stock      # varian STOCK  (default CI)
#   ./toolkit/build.sh --variant tuned      # varian TUNED
#   ./toolkit/build.sh                     # resep upstream + optimasi 'safe'
#   ./toolkit/build.sh --opt gaming        # profil gaming (safe+extra+gaming)
#   ./toolkit/build.sh --opt extra         # optimasi tambahan
#   ./toolkit/build.sh --opt off           # persis upstream, tanpa optimasi
#   ./toolkit/build.sh --no-susfs          # KernelSU tanpa SUSFS
#   ./toolkit/build.sh --swappiness        # aktifkan patch swappiness=188 (default mati)
#   ./toolkit/build.sh --gpu-tuned         # GPU 670 MHz semua bin + UV 441 MHz
#   ./toolkit/build.sh --gpu-oc            # OC GPU 840 di semua bin (ekperimental)
#   ./toolkit/build.sh --gpu-uv            # UV titik beban rendah (ekperimental)
#   ./toolkit/build.sh --cfi               # CFI clang + permissive (ekperimental)
#   ./toolkit/build.sh --no-ksu            # buang KernelSU
#   DEVICE=r8q ./toolkit/build.sh -j8
#
# Varian:
#   stock : OPT=safe, GPU apa adanya, tanpa pembuangan debug agresif.
#           Paling dekat ke stock Samsung; hanya fitur wajib (SECCOMP,
#           KALLSYMS_ALL, BBR, schedutil, zram lz4) + jaring panic reboot.
#   tuned : OPT=gaming + GPU 670 MHz semua bin + UV 441 MHz + swappiness
#           tetap 100 + vfs_cache_pressure 50 + buang debug/ftrace/debugfs.
#
# Env:
#   KERNEL_DIR   source tree                 (default <repo>/kernel)
#   OUT_DIR      output                      (default <repo>/out)
#   DEVICE       codename target             (default r8q)
#   CLANG_DIR    bin/ toolchain clang        (default <tree>/tc/clang)
#   JOBS         job make                    (default nproc)
#   KSU_SOURCE   skernel | sukisu-nova       (default skernel)
#   KSU_PROBE    =1 -> kompilasi drivers/kernelsu saja lalu berhenti (dev)
#
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
PY="$(command -v python3 || command -v python)"

# Source kanonik = tree kernel yang ditambahkan user di root repo.
# CI menimpa KERNEL_DIR=kernel karena source tidak di-commit (2,4 GB).
KERNEL_DIR="${KERNEL_DIR:-$ROOT}"
OUT_DIR="${OUT_DIR:-$ROOT/out}"
DEVICE="${DEVICE:-r8q}"
JOBS="${JOBS:-$(nproc 2>/dev/null || getconf _NPROCESSORS_ONLN)}"

FRAGMENTS=()
OPT="safe"
VARIANT=""
DO_KSU=1
# SUSFS default OFF: sKernelSU v3.3.1+ memakai ABI SUSFS v2.x, sedangkan
# patch 4.19 yang tersedia masih v1.5.5. Nyalakan dengan --susfs hanya
# kalau patch ABI-nya sudah cocok.
DO_SUSFS=0
# swappiness 188 (patch toolkit/patches/0100): anon lebih dipilih masuk zram
# daripada page cache file dibuang.
#
# DEFAULT MATI. Patch itu sendiri sudah memperingatkan bahwa ia menaikkan beban
# kompresi zram; dikombinasikan dengan ZRAM_DEF_COMP=zstd (CPU paling mahal)
# hasilnya adalah kernel yang terus mengompres di latar belakang -> panas saat
# idle dan stutter. Nilai stock tree ini 100, dan itu yang dipakai sekarang.
# Nyalakan sendiri kalau memang mau: --swappiness
DO_SWAPPINESS=0
# OC/UV GPU mengubah device-tree, bukan config. Default MATI karena stabilitas
# tiap unit silikon hanya bisa dibuktikan di perangkat, bukan di runner.
DO_GPU_OC=0
DO_GPU_UV=0
DO_GPU_683=0
# Varian GPU "tuned": puncak seragam 670 MHz + tegangan beban rendah LOW_SVS.
# Ini BUKAN overclock ke 840 (lihat docstring gpu_oc.py: 840 di bin 1/2 adalah
# frekuensi di luar batas yang diuji pabrik, dan itu sumber panas build tuned
# yang lama).
DO_GPU_TUNED=0
# CFI dicoba sebagai fragment opt-in; GNU23 tidak — 4.19 tidak C23-clean.
DO_CFI=0
DO_SEC=1
DO_CLEAN=0
LOCALVER_OVERRIDE=""
# Sumber KernelSU. User memakai manager SukiSU-Nova, jadi default-nya
# SukiSU-Nova v3.0.0 (sudah membawa ekstensi SUSFS). Fallback ke submodule
# pin notKernel (sKernelSU v3.3.0-25) lewat KSU_SOURCE=skernel.
# Default kembali ke pin notKernel: SukiSU-Nova v3.0.0 gagal compile di 4.19
# (struct seccomp.filter, __NR_reboot, MODULE_IMPORT_NS — API GKI >= 5.9).
# Opsi KSU_SOURCE=sukisu-nova tetap ada untuk eksperimen backport.
KSU_SOURCE="${KSU_SOURCE:-skernel}"
case "$KSU_SOURCE" in
  sukisu-nova)
    KSU_URL="https://github.com/SukiSU-Nova/SukiSU-Nova"
    KSU_SHA="${KSU_SHA:-c60f21b9e00e35e898f8d21e0612465b76b9beec}"
    KSU_REF="${KSU_REF:-v3.0.0}" ;;
  skernel)
    KSU_URL="https://github.com/doubledashdot/sKernelSU"
    KSU_SHA="${KSU_SHA:-7d46da2ae166570c14b5336a5f5fe3336aa99f07}"
    KSU_REF="${KSU_REF:-v3.3.0-25}" ;;
  *) printf '[!] KSU_SOURCE=%s tidak dikenal (sukisu-nova | skernel)\n' "$KSU_SOURCE" >&2; exit 1 ;;
esac
# Submodule lain persis seperti gitlink notKernel staging.
NOMOUNT_SHA="${NOMOUNT_SHA:-9122a0bf5705e50d9a0ba12ef662413028f3a877}"
BASEBAND_SHA="${BASEBAND_SHA:-a54e0dc6cf0aff4dd87fec49644a02d2eb612905}"

die() { printf '\033[31m[!]\033[0m %s\n' "$*" >&2; exit 1; }
say() { printf '\033[36m[*]\033[0m %s\n' "$*"; }
ok()  { printf '\033[32m[+]\033[0m %s\n' "$*"; }
warn(){ printf '\033[33m[~]\033[0m %s\n' "$*" >&2; }

while [ $# -gt 0 ]; do
  case "$1" in
    -j|--jobs)      JOBS="$2"; shift 2 ;;
    -d|--device)    DEVICE="$2"; shift 2 ;;
    --fragment)     FRAGMENTS+=("$2"); shift 2 ;;
    --localversion) LOCALVER_OVERRIDE="$2"; shift 2 ;;
    --opt)          OPT="$2"; shift 2 ;;
    --no-tuning)    OPT="off"; shift ;;
    --no-ksu)       DO_KSU=0; DO_SUSFS=0; shift ;;
    --no-susfs)     DO_SUSFS=0; shift ;;
    --susfs)        DO_SUSFS=1; shift ;;
    --no-swappiness) DO_SWAPPINESS=0; shift ;;
    --swappiness) DO_SWAPPINESS=1; shift ;;
    --gpu-oc)       DO_GPU_OC=1; shift ;;
    --gpu-683)      DO_GPU_683=1; shift ;;
    --gpu-uv)       DO_GPU_UV=1; shift ;;
    # Satu tombol: puncak seragam 670 MHz + corner LOW_SVS di 441 MHz.
    # Tidak ada 840 MHz di bin non-0 — itu yang bikin panas.
    --gpu-tuned|--gpu-ocuv) DO_GPU_TUNED=1; shift ;;
    # Varian siap pakai. Ini yang dipakai CI; tidak perlu hafal kombinasi flag.
    #   stock = config aman + fitur wajib, GPU apa adanya, tanpa buang debug
    #   tuned = stock + gaming (scheduler/I-O/zram/network) + GPU 670 + UV ringan
    --variant)      VARIANT="$2"; shift 2 ;;
    --cfi)          DO_CFI=1; shift ;;
    --no-sec)       DO_SEC=0; shift ;;
    --clean)        DO_CLEAN=1; shift ;;
    --stock)        OPT="off"; shift ;;
    -h|--help)      sed -n '2,30p' "$0"; exit 0 ;;
    *)              die "argumen tidak dikenal: $1" ;;
  esac
done

case "${VARIANT:-}" in
  "") ;;
  stock)
    OPT="safe"
    DO_GPU_TUNED=0; DO_GPU_OC=0; DO_GPU_UV=0; DO_GPU_683=0
    ;;
  tuned)
    OPT="gaming"
    DO_GPU_TUNED=1
    ;;
  *) die "--variant harus 'stock' atau 'tuned' (diberi: $VARIANT)" ;;
esac

case "$OPT" in
  off|safe|extra|gaming) ;;
  *) die "--opt harus salah satu dari: off, safe, extra, gaming" ;;
esac

# ------------------------------------------------------------------ prasyarat
[ -f "$KERNEL_DIR/Makefile" ] || die "source tree tidak ada di $KERNEL_DIR
  git clone --depth=1 -b staging https://github.com/notkernel-oss/not_samsung.sm8250-4.19.git kernel"
[ -d "$KERNEL_DIR/arch/arm64" ] || die "$KERNEL_DIR bukan tree arm64"

KVER="$(sed -n 's/^VERSION = //p;s/^PATCHLEVEL = //p;s/^SUBLEVEL = //p' "$KERNEL_DIR/Makefile" | head -3 | paste -sd.)"
say "kernel tree : $KERNEL_DIR  (Linux $KVER)"
say "device      : $DEVICE"

# Target build hanya r8q (S20 FE 5G, SM-G781B, SM8250 kona).
# r8s = S20 FE 4G (SM-G780F), Exynos 990 — platform lain, bukan kona.
# Tree ini tidak punya DTS/defconfig r8s sama sekali, jadi jangan pernah
# menghasilkan zip untuk codename itu.
case "$DEVICE" in
  r8q) SEC_DEVICE="r8q" ;;
  *)   die "device '$DEVICE' tidak didukung. Kernel ini hanya untuk r8q (SM-G781B, kona). r8s = Exynos 990, bukan target tree ini." ;;
esac
say "output      : $OUT_DIR"
say "jobs        : $JOBS"

# ---------------------------------------------------------------- submodule
KSU_DIR="$KERNEL_DIR/KernelSU"

# Ekstrak di Windows kadang mengubah symlink jadi file teks berisi targetnya.
# Di Linux itu bukan symlink, jadi `source "drivers/kernelsu/Kconfig"` gagal.
if [ -f "$KERNEL_DIR/drivers/kernelsu" ] && [ ! -L "$KERNEL_DIR/drivers/kernelsu" ]; then
  LINK_TARGET="$(cat "$KERNEL_DIR/drivers/kernelsu" 2>/dev/null || true)"
  if [ "$LINK_TARGET" = "../KernelSU/kernel" ]; then
    ln -sfn "$LINK_TARGET" "$KERNEL_DIR/drivers/kernelsu" \
      && ok "drivers/kernelsu: symlink dipulihkan"
  fi
fi

# Pakai submodule persis seperti yang dipin notKernel staging. Folder di tree
# hasil ekstrak Windows KOSONG (gitlink tidak ikut ter-copy), jadi isi sendiri
# dari URL di .gitmodules pada SHA yang tercatat — bukan tag acakan versi lain.
init_submodule() {
  local dir="$1" url="$2" sha="$3" label="$4" cur
  [ -d "$dir" ] || mkdir -p "$dir"
  if [ -z "$(ls -A "$dir" 2>/dev/null)" ]; then
    say "$label kosong — ambil pinned commit ${sha:0:12}"
    git init -q "$dir" || die "git init $label gagal"
    git -C "$dir" remote add origin "$url" 2>/dev/null || true
    git -C "$dir" fetch -q --depth=1 origin "$sha" || die "fetch $label $sha gagal"
    git -C "$dir" checkout -q FETCH_HEAD || die "checkout $label gagal"
    ok "$label siap ($(git -C "$dir" rev-parse --short HEAD))"
  elif [ -e "$dir/.git" ]; then
    cur="$(git -C "$dir" rev-parse HEAD 2>/dev/null || echo '')"
    if [ "$cur" != "$sha" ]; then
      say "$label: ${cur:0:12} -> ${sha:0:12}"
      git -C "$dir" fetch -q --depth=1 origin "$sha" || die "fetch $label gagal"
      git -C "$dir" checkout -q FETCH_HEAD || die "checkout $label gagal"
    else
      ok "$label sudah di pinned commit ${sha:0:12}"
    fi
  else
    ok "$label sudah terisi (bukan git repo, dipakai apa adanya)"
  fi
}

if [ "$DO_KSU" = 1 ]; then
  init_submodule "$KSU_DIR" "$KSU_URL" "$KSU_SHA" "KernelSU/$KSU_SOURCE ($KSU_REF)"
fi
init_submodule "$KERNEL_DIR/NoMount" \
  https://github.com/maxsteeel/nomount \
  "$NOMOUNT_SHA" "NoMount"
init_submodule "$KERNEL_DIR/Baseband-guard" \
  https://github.com/vc-teahouse/Baseband-guard \
  "$BASEBAND_SHA" "Baseband-guard"

[ ! "$DO_KSU" = 1 ] || [ -f "$KSU_DIR/kernel/Makefile" ] || die "KernelSU tidak lengkap"

# SukiSU-Nova ditulis untuk GKI >= 5.x. Di 4.19 makro MODULE_IMPORT_NS belum
# ada, jadi baris itu terbaca sebagai deklarasi fungsi implicit-int dan
# menggagalkan compile. Batasi ke kernel >= 5.3, di 4.19 cukup dilewati.
if [ "$DO_KSU" = 1 ] && [ "$KSU_SOURCE" = "sukisu-nova" ]; then
  "$PY" - "$KSU_DIR/kernel/core/init.c" <<'PYEOF' || die "patch MODULE_IMPORT_NS gagal"
import re, sys
p = sys.argv[1]
s = open(p, encoding='utf-8').read()
pat = re.compile(
    r'#if LINUX_VERSION_CODE >= KERNEL_VERSION\(6, 13, 0\)\s*\n'
    r'MODULE_IMPORT_NS\("VFS_internal[^"]*"\);\s*\n'
    r'#else\s*\n'
    r'MODULE_IMPORT_NS\(VFS_internal[^;]*\);\s*\n'
    r'#endif')
new = ('#if LINUX_VERSION_CODE >= KERNEL_VERSION(6, 13, 0)\n'
       'MODULE_IMPORT_NS("VFS_internal_I_am_really_a_filesystem_and_am_NOT_a_driver");\n'
       '#elif LINUX_VERSION_CODE >= KERNEL_VERSION(5, 3, 0)\n'
       'MODULE_IMPORT_NS(VFS_internal_I_am_really_a_filesystem_and_am_NOT_a_driver);\n'
       '#endif')
s2, n = pat.subn(new, s)
if n == 0 and 'MODULE_IMPORT_NS(VFS_internal' in s:
    line = 'MODULE_IMPORT_NS(VFS_internal_I_am_really_a_filesystem_and_am_NOT_a_driver);'
    guarded = ('#if LINUX_VERSION_CODE >= KERNEL_VERSION(5, 3, 0)\n'
               + line + '\n#endif')
    open(p, 'w', encoding='utf-8', newline='\n').write(s.replace(line, guarded))
    print('  MODULE_IMPORT_NS: fallback patch')
else:
    open(p, 'w', encoding='utf-8', newline='\n').write(s2)
    print('  MODULE_IMPORT_NS: %d blok dibatasi ke >= 5.3' % n)
PYEOF

  # Celah API 4.19 lainnya (seccomp, tracepoint prio, TWA_RESUME). Patcher
  # menolak jalan kalau tree bukan 4.19, dan gagal keras kalau pola upstream
  # berubah — supaya tidak diam-diam menghasilkan kernel yang salah.
  say "backport SukiSU-Nova ke 4.19"
  "$PY" "$HERE/lib/ksu_nova_419.py" "$KSU_DIR/kernel" "$KERNEL_DIR" \
    || die "backport SukiSU-Nova ke 4.19 gagal"
  ok "backport 4.19 applied"
fi

# sKernelSU v3.3.1+ punya bug Makefile: `$(info ...) found!` menyisakan teks
# " found!" di awal baris saat fs/susfs.c ada -> "missing separator".
KSU_MK="$KSU_DIR/kernel/Makefile"
if [ -f "$KSU_MK" ] && grep -q 'Version $(SUSFS_VERSION)) found!' "$KSU_MK"; then
  sed -i 's#Version \$(SUSFS_VERSION)) found!#Version \$(SUSFS_VERSION) found!)#' "$KSU_MK"
  ok "KernelSU Makefile: syntax info SUSFS diperbaiki"
fi

# Patch SUSFS sisi kernel (fs/susfs.c + hook di vfs/proc/overlayfs).
#
# KENAPA ADA PEMERIKSAAN VERSI DI SINI
# SUSFS punya dua sisi: patch kernel (fs/susfs.c + hook) dan lem di sisi
# KernelSU yang menerjemahkan perintah dari userspace. Keduanya harus memakai
# nomor perintah DAN bentuk struct yang sama.
#
#   - Patch kernel untuk 4.19 yang tersedia (upstream, branch kernel-4.19,
#     dan salinan di toolkit/susfs/) adalah **v1.5.5**. Tidak ada v2.x untuk
#     4.19 — diperiksa 2026-12-04 di gitlab.com/simonpunk/susfs4ksu.
#   - sKernelSU v3.3.0-25 membawa lem **v2.x**: ia memanggil
#     susfs_show_version(), susfs_get_enabled_features(), susfs_show_variant(),
#     susfs_set_avc_log_spoofing(), susfs_add_sus_path_loop(),
#     susfs_start_sdcard_monitor_fn(), susfs_is/set_current_proc_umounted().
#     Tidak satu pun dari itu ada di v1.5.5 -> link vmlinux gagal
#     (undefined symbol), dan walaupun dipaksa jalan, struct
#     st_susfs_version/st_susfs_variant yang dipertukarkan beda layout.
#   - SukiSU-Nova v3.0.0 tidak punya CONFIG_KSU_SUSFS sama sekali. Yang ada
#     hanya kernel/extension/susfs_extension.c, yaitu jembatan UI manager ke
#     `ksud susfs status` — bukan dukungan kernel.
#
# Jadi menyalakan --susfs hari ini menghasilkan kernel yang gagal di link atau
# (kalau dipaksa) SUSFS yang melaporkan versi salah ke userspace. Lebih baik
# berhenti di sini dengan pesan jelas daripada mengirim zip yang tidak boot.
# SUSFS_EXPERIMENTAL=1 melewati pemeriksaan ini untuk yang mau memport sendiri.
if [ "$DO_SUSFS" = 1 ]; then
  [ "$DO_KSU" = 1 ] || die "SUSFS membutuhkan KernelSU (jangan pakai --no-ksu)"
  SUSFS_PATCH="$HERE/susfs/50_add_susfs_in_kernel-4.19-samsung.patch"
  [ -f "$SUSFS_PATCH" ] || die "patch SUSFS tidak ada: $SUSFS_PATCH"

  if [ "${SUSFS_EXPERIMENTAL:-0}" != 1 ]; then
    if ! grep -rqs "config KSU_SUSFS" "$KSU_DIR/kernel/Kconfig"; then
      die "SUSFS: $KSU_SOURCE tidak punya CONFIG_KSU_SUSFS di kernel/Kconfig.
     SukiSU-Nova v3.0.0 tidak mendukung SUSFS sisi kernel (hanya punya
     kernel/extension/susfs_extension.c = jembatan UI manager, bukan hook).
     Pakai KSU_SOURCE=skernel, atau kirim --no-susfs."
    fi
    if grep -rqs "susfs_show_version\|susfs_get_enabled_features" "$KSU_DIR/kernel"; then
      die "SUSFS: versi tidak cocok.
     $KSU_SOURCE memakai API SUSFS v2.x (susfs_show_version, dst).
     Patch kernel 4.19 yang tersedia hanya v1.5.5 (tidak ada v2.x untuk 4.19).
     Selisihnya bukan cuma nama fungsi: struct st_susfs_version /
     st_susfs_variant / st_susfs_enabled_features yang dipertukarkan dengan
     userspace beda layout, jadi memaksa link akan menghasilkan SUSFS yang
     melaporkan data salah.
     Kalau kamu memang mau memport sendiri: SUSFS_EXPERIMENTAL=1."
    fi
  else
    warn "SUSFS_EXPERIMENTAL=1 — pemeriksaan versi dilewati, hasil belum tentu jalan"
  fi

  say "apply SUSFS (kernel-side hooks, v1.5.5)"
  patch -p1 -d "$KERNEL_DIR" --forward --no-backup-if-mismatch < "$SUSFS_PATCH" >/dev/null \
    || die "patch SUSFS gagal — cek konflik di $KERNEL_DIR"
  ok "SUSFS applied"
fi

# Patch kecil dari toolkit/patches/, diterapkan berurutan sesuai nama file.
# Gagal satu patch = berhenti, bukan lanjut dengan kernel setengah jadi.
apply_patches() {
  local p b
  for p in "$HERE"/patches/*.patch; do
    [ -f "$p" ] || continue
    b="$(basename "$p")"
    case "$b" in
      0100-mm-swappiness-188.patch)
        if [ "$DO_SWAPPINESS" != 1 ]; then say "lewati: $b (--no-swappiness)"; continue; fi ;;
      0200-fs-dcache-vfs-cache-pressure-50.patch)
        if [ "$OPT" != "gaming" ]; then say "lewati: $b (hanya profil gaming/tuned)"; continue; fi ;;
    esac
    say "apply patch: $b"
    patch -p1 -d "$KERNEL_DIR" --forward --no-backup-if-mismatch < "$p" >/dev/null \
      || die "patch gagal: $b — tree tidak cocok"
    ok "$b applied"
  done
}
apply_patches

# Tuning GPU lewat device-tree (tidak lewat Kconfig). File yang sama dipakai
# kona v2 dan v2.1 — dua varian SoC yang dipakai S20 FE Snapdragon. v1 memakai
# tabel 480 MHz yang tidak punya OPP di atasnya, jadi sengaja tidak diubah.
if [ "$DO_GPU_TUNED" = 1 ] || [ "$DO_GPU_OC" = 1 ] || [ "$DO_GPU_UV" = 1 ] || [ "$DO_GPU_683" = 1 ]; then
  GPU_DTSI="$KERNEL_DIR/arch/arm64/boot/dts/vendor/qcom/kona-v2-gpu.dtsi"
  [ -f "$GPU_DTSI" ] || die "GPU dtsi tidak ada: $GPU_DTSI"
  GPU_FLAGS=()
  # "tuned" = satu set angka: puncak 670 MHz untuk semua bin non-0 + corner
  # LOW_SVS di 441 MHz. Tegangan di 670/840 TIDAK diturunkan: tabel OPP
  # dipakai bersama semua speed-bin, jadi menurunkan corner di sana berarti
  # meng-undervolt bin 0 juga di titik beban penuh.
  [ "$DO_GPU_TUNED" = 1 ] && GPU_FLAGS+=(--tuned --uv)
  [ "$DO_GPU_OC" = 1 ] && GPU_FLAGS+=(--oc)
  [ "$DO_GPU_683" = 1 ] && GPU_FLAGS+=(--gpu-683)
  [ "$DO_GPU_UV" = 1 ] && GPU_FLAGS+=(--uv)
  say "tuning GPU device-tree (${GPU_FLAGS[*]})"
  warn "tuning GPU belum di-boot-test — flash boot.img lama untuk rollback"
  [ "$DO_GPU_683" = 1 ] && warn "683 MHz TIDAK ada di source/tree mana pun: build-test saja, tidak ada bukti PLL mendukungnya"
  "$PY" "$HERE/lib/gpu_oc.py" "$GPU_DTSI" "${GPU_FLAGS[@]}" \
    || die "tuning GPU gagal"
  ok "GPU dtsi diperbarui"
fi

# ---------------------------------------------------------------- toolchain
TC_DIR="${CLANG_DIR:-$KERNEL_DIR/tc/clang}"
if [ ! -x "$TC_DIR/bin/clang" ] && [ ! -x "$TC_DIR/clang" ]; then
  warn "toolchain tidak ada di $TC_DIR — unduh Neutron clang"
  command -v curl >/dev/null || die "curl tidak ada"
  command -v jq   >/dev/null || die "jq tidak ada (apt install jq)"
  command -v zstd >/dev/null || warn "zstd tidak ada, tar --zstd mungkin gagal (apt install zstd)"
  mkdir -p "$TC_DIR"

  # Rilis tetap: dipakai kalau GitHub API kena rate-limit (403 tanpa token).
  # Diverifikasi 1 Des 2026 dari clang-build-catalogue releases/latest.
  NEUTRON_FALLBACK="https://github.com/Neutron-Toolchains/clang-build-catalogue/releases/download/06092026/neutron-clang-06092026.tar.zst"

  ASSET_URL=""
  if [ -n "${GITHUB_TOKEN:-}" ]; then
    AUTH=(-H "Authorization: Bearer $GITHUB_TOKEN")
  else
    AUTH=()
    warn "GITHUB_TOKEN tidak diset — API publik gampang kena 403"
  fi
  ASSET_URL="$(curl -fsSL --max-time 30 "${AUTH[@]}" \
    https://api.github.com/repos/Neutron-Toolchains/clang-build-catalogue/releases/latest 2>/dev/null \
    | jq -r '.assets[]? | select(.name | endswith(".tar.zst")) | .browser_download_url' 2>/dev/null \
    | head -n1)" || true

  case "$ASSET_URL" in
    ""|null) warn "API GitHub gagal — pakai rilis tetap 06092026"; ASSET_URL="$NEUTRON_FALLBACK" ;;
  esac
  say "toolchain   : $(basename "$ASSET_URL")"

  curl -fL --retry 3 --retry-delay 5 "$ASSET_URL" | tar --zstd -x -C "$TC_DIR" --strip-components=1 \
    || die "unduh/ekstrak toolchain gagal: $ASSET_URL"
fi
TC_BIN="$TC_DIR/bin"; [ -x "$TC_BIN/clang" ] || TC_BIN="$TC_DIR"
export PATH="$TC_BIN:$PATH"
command -v clang >/dev/null || die "clang tidak ada di PATH setelah setup toolchain"

# clang bisa ADA tapi TIDAK BISA JALAN (mis. glibc runner terlalu lama).
# Tanpa cek ini, build lanjut lalu mati di fixdep dengan error yang menyesatkan.
if ! clang --version >/dev/null 2>&1; then
  die "toolchain tidak bisa dijalankan: $(clang --version 2>&1 | head -2 | tr '\n' ' ')
Biasanya glibc runner terlalu lama (Neutron clang butuh >= 2.38).
Pakai runner ubuntu-24.04, atau tunjuk CLANG_DIR ke toolchain lain."
fi
say "clang       : $(clang --version | head -1)"

# ----------------------------------------------------------------- fragment
CFG_ROOT="$KERNEL_DIR/arch/arm64/configs"
DEFCONFIG="vendor/kona-perf_defconfig"
[ -f "$CFG_ROOT/$DEFCONFIG" ] || die "defconfig tidak ada: $DEFCONFIG"

if [ "$DO_SEC" = 1 ] && [ ! -f "$CFG_ROOT/vendor/samsung/kona-sec-common.config" ]; then
  warn "fragment samsung tidak ada, dilewati"; DO_SEC=0
fi

[ "$DO_SEC" = 1 ] && FRAGMENTS+=("vendor/samsung/kona-sec-common.config")
[ "$DO_SEC" = 1 ] && FRAGMENTS+=("vendor/samsung/$SEC_DEVICE.config")
[ "$DO_KSU" = 1 ] && FRAGMENTS+=("vendor/not/ksu.config")
FRAGMENTS+=("vendor/not/localversion.config")

VALID=()
for f in "${FRAGMENTS[@]}"; do
  if [ -f "$CFG_ROOT/$f" ]; then VALID+=("$f"); else warn "fragment tidak ada, dilewati: $f"; fi
done
FRAGMENTS=("${VALID[@]}")

if [ "$DO_CLEAN" = 1 ] && [ -d "$OUT_DIR" ]; then
  say "bersihkan $OUT_DIR"
  "$PY" -c "import shutil,sys; shutil.rmtree(sys.argv[1], ignore_errors=True)" "$OUT_DIR"
fi
mkdir -p "$OUT_DIR"

say "konfigurasi:"
printf '    %s\n' "$DEFCONFIG" "${FRAGMENTS[@]}"

# ccache: hanya mempercepat build, tidak mengubah isi kernel. Diaktifkan lewat
# USE_CCACHE=1 (workflow melakukannya). `CC="ccache clang"` harus jadi SATU
# argumen make, bukan dua.
CC_BIN="clang"
if [ "${USE_CCACHE:-0}" = 1 ]; then
  if command -v ccache >/dev/null 2>&1; then
    CC_BIN="ccache clang"
    ok "ccache aktif ($(ccache --version | head -1))"
  else
    warn "USE_CCACHE=1 tapi ccache tidak terpasang — lanjut tanpa ccache"
  fi
fi

MAKE_ARGS=(
  -C "$KERNEL_DIR" O="$OUT_DIR" ARCH=arm64
  "CC=$CC_BIN" LD=ld.lld AS=llvm-as AR=llvm-ar NM=llvm-nm
  OBJCOPY=llvm-objcopy OBJDUMP=llvm-objdump STRIP=llvm-strip
  CROSS_COMPILE=aarch64-linux-gnu- CROSS_COMPILE_ARM32=arm-linux-gnueabi-
  LLVM=1 LLVM_IAS=1
)

make "${MAKE_ARGS[@]}" "$DEFCONFIG" "${FRAGMENTS[@]}"
make "${MAKE_ARGS[@]}" olddefconfig

if [ -n "$LOCALVER_OVERRIDE" ]; then
  say "override LOCALVERSION -> $LOCALVER_OVERRIDE"
  sed -i "s|^CONFIG_LOCALVERSION=.*|CONFIG_LOCALVERSION=\"$LOCALVER_OVERRIDE\"|" "$OUT_DIR/.config"
  make "${MAKE_ARGS[@]}" olddefconfig
fi

APPLIED_FRAGMENTS=()
apply_fragment() {
  local f="$1"
  [ -f "$f" ] || die "fragment tidak ada: $f"
  say "apply fragment: $(basename "$f")"
  bash "$KERNEL_DIR/scripts/kconfig/merge_config.sh" -m -O "$OUT_DIR" \
    "$OUT_DIR/.config" "$f" >/dev/null
  make "${MAKE_ARGS[@]}" olddefconfig
  APPLIED_FRAGMENTS+=("$f")
}

apply_opt() {
  apply_fragment "$HERE/configs/optimize-$1.fragment"
}

# URUTAN PENTING. optimize-features.fragment HARUS paling akhir.
#
# Bukti run 47161923511: `check_effective` melaporkan
#   CONFIG_BFQ_GROUP_IOSCHED=y -> jadi '# CONFIG_BFQ_GROUP_IOSCHED is not set'
# Penyebabnya bukan Kconfig, tapi urutan. `config BFQ_GROUP_IOSCHED` bergantung
# pada `IOSCHED_BFQ && BLK_CGROUP`. IOSCHED_BFQ baru dinyalakan oleh
# optimize-gaming.fragment, jadi saat features di-apply lebih dulu, olddefconfig
# melihat dependency-nya belum terpenuhi dan membuang simbolnya. Sesudah itu
# tidak ada yang menyalakannya lagi — gaming cuma menyentuh IOSCHED_BFQ.
# Aturan umumnya: fragment yang punya `depends on` harus di-apply SETELAH
# fragment yang memenuhi dependency-nya.
#
# features juga dipasang untuk opt=safe, bukan cuma extra/gaming. Isinya bukan
# tuning: SECCOMP (celah keamanan + syarat kode seccomp KernelSU hidup),
# KALLSYMS_ALL (hook KernelSU/NoMount cari simbol internal), WBT, CPU_BOOST.
# Semua itu harus ada di semua varian, termasuk yang paling konservatif.
case "$OPT" in
  safe)   apply_opt safe;   apply_opt features ;;
  extra)  apply_opt safe; apply_opt extra;  apply_opt features ;;
  gaming) apply_opt safe; apply_opt extra; apply_opt gaming; apply_opt features ;;
  off)    say "optimasi: mati (config apa adanya dari repo)" ;;
esac

# SUSFS harus setelah ksu.config (CONFIG_KSU) dan setelah olddefconfig.
if [ "$DO_SUSFS" = 1 ]; then
  apply_fragment "$HERE/configs/susfs.fragment"
fi

# CFI butuh LTO_CLANG dari profil gaming, jadi dipasang paling akhir.
if [ "$DO_CFI" = 1 ]; then
  apply_fragment "$HERE/configs/cfi.fragment"
fi

# --------------------------------------------------- cek config hasil merge
# Fragment bisa "hilang" tanpa suara: simbol tidak ada di Kconfig, dependency
# tidak terpenuhi, atau ditimpa fragment lain. Tanpa cek ini kita baru tahu
# setelah 30 menit kompilasi. Contoh nyata: CONFIG_UCLAMP_BUCKETS_COUNT=5
# ditolak karena range-nya 5..20 dan Samsung sudah pakai 20.
check_effective() {
  local f line sym val got bad=0 n=0
  for f in "${APPLIED_FRAGMENTS[@]}"; do
    [ -f "$f" ] || continue
    while IFS= read -r line; do
      case "$line" in
        "CONFIG_"*"="*)
          sym="${line%%=*}"; val="${line#*=}" ;;
        "# CONFIG_"*" is not set")
          sym="${line#\# }"; sym="${sym% is not set}"; val="is not set" ;;
        *) continue ;;
      esac
      n=$((n + 1))
      got="$(grep -m1 -e "^$sym=" -e "^# $sym is not set$" "$OUT_DIR/.config" || true)"
      if [ "$val" = "is not set" ]; then
        # Tidak ada sama sekali di .config = dependency-nya tidak terpenuhi
        # (mis. SCHEDSTATS butuh DEBUG_KERNEL, FUNCTION_TRACER butuh
        # HAVE_FUNCTION_TRACER) -> artinya memang sudah mati. Bukan masalah.
        case "$got" in
          "# $sym is not set"|"") ;;
          *) warn "config $(basename "$f"): $sym diminta mati, tapi -> '$got'"; bad=1 ;;
        esac
      else
        case "$got" in
          "") warn "config $(basename "$f"): $sym=$val tidak ada di .config (dependency tidak terpenuhi?)"; bad=1 ;;
          *) got="${got#*=}"
             [ "$got" = "$val" ] || { warn "config $(basename "$f"): $sym=$val -> jadi '$got'"; bad=1; } ;;
        esac
      fi
    done < "$f"
  done
  if [ "$bad" = 0 ]; then
    ok "semua $n flag fragment berlaku apa adanya"
  else
    warn "ada flag fragment yang tidak berlaku — lihat baris di atas"
  fi
  return 0
}
check_effective

# IKCONFIG TIDAK dibaca dari .config: kernel/kernel/Makefile:132 menggzip
# arch/arm64/configs/stock-defconfig (file tetap). syncconfig saja tidak cukup —
# /proc/config.gz tetap melaporkan config lama walaupun .config sudah benar.
# Salin .config final ke file sumber itu SEBELUM Image dikompilasi.
make "${MAKE_ARGS[@]}" syncconfig >/dev/null
cp -f "$OUT_DIR/.config" "$KERNEL_DIR/arch/arm64/configs/stock-defconfig"

# ---------------------------------------------------- KSU_PROBE (dev saja)
# Kompilasi HANYA direktori KernelSU, tanpa Image/dtb/dtbo. Dipakai untuk
# iterasi backport (mis. SukiSU-Nova ke 4.19): satu build kernel penuh makan
# ~40 menit, sedangkan probe ini beberapa menit dan error compile-nya identik
# karena memakai flag MAKE_ARGS yang sama. Tidak pernah dipakai untuk rilis.
if [ "${KSU_PROBE:-0}" = 1 ]; then
  [ "$DO_KSU" = 1 ] || die "KSU_PROBE=1 butuh KernelSU (jangan pakai --no-ksu)"
  [ -d "$KERNEL_DIR/drivers/kernelsu" ] || die "drivers/kernelsu tidak ada — probe butuh tree utuh"
  say "KSU_PROBE=1 — kompilasi drivers/kernelsu saja (Image tidak dibangun)"
  LOG="$OUT_DIR/ksu-probe.log"
  : > "$LOG"
  # selinux/*.c KSU memakai header internal SELinux, dan flask.h adalah berkas
  # HASIL BUILD (scripts/selinux/genheaders). Tanpa langkah ini probe gagal
  # dengan "flask.h file not found" yang tidak pernah muncul di build penuh,
  # karena di build penuh security/selinux dibangun sebelum drivers/.
  say "prasyarat probe: security/selinux (flask.h, av_permissions.h)"
  make "${MAKE_ARGS[@]}" -j"$JOBS" security/selinux/ >>"$LOG" 2>&1 \
    || warn "security/selinux gagal disiapkan — error flask.h bisa muncul"
  set +e
  make "${MAKE_ARGS[@]}" -j"$JOBS" drivers/kernelsu/ 2>&1 | tee "$LOG"
  RC=${PIPESTATUS[0]}
  set -e
  echo "------------------------------------------------------------"
  if [ "$RC" = 0 ]; then
    ok "probe: drivers/kernelsu compile bersih"
  else
    warn "probe gagal (rc=$RC) — ringkasan error:"
    grep -E "error:|fatal error:|No such file" "$LOG" | sed 's/^/    /' | sort -u | head -80 || true
  fi
  exit "$RC"
fi

# -------------------------------------------------------------------- build
# Catatan urutan (diverifikasi dari log CI, bukan asumsi):
#   `make dtbo.img` SUDAH membangun `dtbs` lebih dulu — log menunjukkan
#   kona.dtb / kona-v2.dtb / kona-v2.1.dtb + semua overlay di-DTC sebelum
#   DTBOIMG. Jadi keduanya tidak perlu diurutkan manual.
# `Image` tetap didahulukan supaya masalah device-tree tidak menghanguskan
# hasil kompilasi kernel yang sudah jadi.
say "build Image"
make "${MAKE_ARGS[@]}" -j"$JOBS" Image

say "build dtbo.img (+ dtbs sebagai prasyaratnya)"
make "${MAKE_ARGS[@]}" -j"$JOBS" dtbo.img \
  || warn "dtbo.img gagal — package.sh membuang dtbo secara default, lanjut"

say "build dtbs"
make "${MAKE_ARGS[@]}" -j"$JOBS" dtbs || warn "target dtbs gagal sebagian, lanjut dengan apa yang ada"

BOOT_DIR="$OUT_DIR/arch/arm64/boot"
DTS_DIR="$BOOT_DIR/dts/vendor/qcom"
IMG="$BOOT_DIR/Image"
[ -f "$IMG" ] || die "Image tidak dihasilkan — cek error di atas"
[ -d "$DTS_DIR" ] || die "direktori dts tidak ada: $DTS_DIR"

# dtb untuk boot.img = 3 varian SoC kona, urut v1 -> v2 -> v2.1.
# JANGAN pakai "semua *.dtb": `make dtbs` menghasilkan 40+ dtb board lain
# (kona-mtp, kona-cdp, qrb5165, ...) yang akan merusak blob ini.
BASE_DTBS="kona.dtb kona-v2.dtb kona-v2.1.dtb"
: > "$OUT_DIR/dtb.list"
for b in $BASE_DTBS; do
  if [ -f "$DTS_DIR/$b" ]; then
    echo "$DTS_DIR/$b" >> "$OUT_DIR/dtb.list"
  else
    warn "dtb tidak ditemukan: $b"
  fi
done

if [ ! -s "$OUT_DIR/dtb.list" ]; then
  warn "trio kona tidak ada — fallback ke semua kona*.dtb"
  find "$DTS_DIR" -maxdepth 1 -name 'kona*.dtb' | sort > "$OUT_DIR/dtb.list"
fi
[ -s "$OUT_DIR/dtb.list" ] || die "tidak ada file .dtb sama sekali di $DTS_DIR"

NDTB="$(wc -l < "$OUT_DIR/dtb.list")"
[ "$NDTB" -eq 3 ] || warn "dtb yang digabung $NDTB file (normalnya 3)"
cat $(cat "$OUT_DIR/dtb.list") > "$BOOT_DIR/dtb"

ok "selesai"
printf '\n'
printf '  %-10s %s\n' "Image"    "$IMG ($(stat -c%s "$IMG") bytes)"
printf '  %-10s %s\n' "dtb"      "$BOOT_DIR/dtb ($(stat -c%s "$BOOT_DIR/dtb") bytes, $(wc -l < "$OUT_DIR/dtb.list") file)"
printf '  %-10s %s\n' "dtbo.img" "$BOOT_DIR/dtbo.img ($(stat -c%s "$BOOT_DIR/dtbo.img" 2>/dev/null || echo '?') bytes)"
printf '\n  dtb yang digabung:\n'
sed 's|.*/|    |' "$OUT_DIR/dtb.list"

if [ -n "$PY" ]; then
  printf '\n'
  "$PY" "$HERE/lib/extract.py" version "$IMG" | sed 's/^/  /'
  "$PY" "$HERE/lib/extract.py" dtb "$BOOT_DIR/dtb" | sed 's/^/  /'
  if [ "$DO_SUSFS" = 1 ]; then
    "$PY" "$HERE/lib/extract.py" scan "$IMG" kernelsu susfs | sed 's/^/  /'
  fi
fi

printf '\n  langkah berikutnya:\n'
printf '    ./toolkit/package.sh --dtb auto --out dist/kernel-r8q.zip\n\n'
