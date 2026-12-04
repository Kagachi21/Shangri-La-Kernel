#!/usr/bin/env bash
#
# verify.sh - cek hasil build sebelum di-flash
#
#   ./toolkit/verify.sh                        # cek out/ + dist terakhir
#   ./toolkit/verify.sh path/Image.gz-dtb
#
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
OUT_DIR="${OUT_DIR:-$ROOT/out}"
PY="$(command -v python3 || command -v python)"

# Upstream menghasilkan `Image` TIDAK dikompres (Astral mengirim Image.gz-dtb).
# Terima keduanya, jangan asumsikan salah satu.
IMG="${1:-}"
if [ -z "$IMG" ]; then
  for c in "$OUT_DIR/arch/arm64/boot/Image" "$OUT_DIR/arch/arm64/boot/Image.gz-dtb"; do
    if [ -f "$c" ]; then IMG="$c"; break; fi
  done
fi

# Sumber config: out/.config adalah config FINAL yang dipakai gcc/clang.
# Catatan IKCONFIG: kernel/kernel/Makefile:132 menggzip
# arch/arm64/configs/stock-defconfig, bukan .config. build.sh sekarang menyalin
# .config final ke file itu sebelum kompilasi, jadi /proc/config.gz ikut benar.
# Tetap utamakan out/.config karena lebih langsung dan tidak bergantung Image.
CFG="$IMG"
if [ -f "$OUT_DIR/.config" ]; then CFG="$OUT_DIR/.config"; fi

RED=$'\033[31m'; GRN=$'\033[32m'; YEL=$'\033[33m'; CYN=$'\033[36m'; RST=$'\033[0m'
FAIL=0

[ -f "$IMG" ] || { echo "${RED}[!]${RST} tidak ada Image di $OUT_DIR/arch/arm64/boot/"; exit 1; }
echo "${CYN}== berkas hasil ==${RST}"
printf '  %-12s %s (%s bytes)\n' "image" "$(basename "$IMG")" "$(stat -c%s "$IMG")"
printf '  %-12s %s\n' "sumber cfg" "$(basename "$CFG")"
for f in dtb dtbo.img; do
  p="$OUT_DIR/arch/arm64/boot/$f"
  if [ -f "$p" ]; then printf '  %-12s %s (%s bytes)\n' "$f" "ada" "$(stat -c%s "$p")"
  else printf '  %-12s %s\n' "$f" "${YEL}tidak ada${RST}"; fi
done
echo
echo "${CYN}== identitas kernel ==${RST}"
"$PY" "$HERE/lib/extract.py" version "$IMG" | sed 's/^/  /'

echo
echo "${CYN}== opsi wajib ==${RST}"
# KPROBES + KSU ada di sini karena `config KSU` bergantung pada
# `KPROBES && EXT4_FS`: tanpa KPROBES, olddefconfig membuang CONFIG_KSU tanpa
# error, dan hasilnya kernel tanpa root. Ini pernah terjadi pada varian stock
# saat KPROBES hanya dipasang di profil gaming.
REQUIRED=(ARCH_KONA ARM64 EROFS_FS ANDROID_BINDERFS F2FS_FS FS_ENCRYPTION FS_ENCRYPTION_INLINE_CRYPT KPROBES KSU)
for k in "${REQUIRED[@]}"; do
  if "$PY" "$HERE/lib/extract.py" check "$CFG" "$k" >/dev/null 2>&1; then
    printf '  %sOK%s   %s\n' "$GRN" "$RST" "CONFIG_$k"
  else
    printf '  %sMISS%s CONFIG_%s\n' "$RED" "$RST" "$k"
    FAIL=1
  fi
done

echo
echo "${CYN}== opsi SUSFS ==${RST}"
SUSFS_EXPECTED="${EXPECT_SUSFS:-0}"
SUSFS_OPTIONS=(KSU_SUSFS KSU_SUSFS_SUS_PATH KSU_SUSFS_SUS_KSTAT KSU_SUSFS_SPOOF_UNAME
               KSU_SUSFS_OPEN_REDIRECT KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG
               KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS)
for k in "${SUSFS_OPTIONS[@]}"; do
  actual=0
  if "$PY" "$HERE/lib/extract.py" check "$CFG" "$k" >/dev/null 2>&1; then actual=1; fi
  if [ "$actual" = "$SUSFS_EXPECTED" ]; then
    printf '  %sOK%s   CONFIG_%s=%s\n' "$GRN" "$RST" "$k" "$actual"
  else
    printf '  %sMISS%s CONFIG_%s (diharapkan %s, ditemukan %s)\n' \
      "$RED" "$RST" "$k" "$SUSFS_EXPECTED" "$actual"
    FAIL=1
  fi
done
if [ "$SUSFS_EXPECTED" = 1 ]; then
  echo "${CYN}== opsi KPM untuk SUSFS (wajib) ==${RST}"
  for k in KPM KALLSYMS KALLSYMS_ALL; do
    if "$PY" "$HERE/lib/extract.py" check "$CFG" "$k" >/dev/null 2>&1; then
      printf '  %sOK%s   CONFIG_%s\n' "$GRN" "$RST" "$k"
    else
      printf '  %sMISS%s CONFIG_%s\n' "$RED" "$RST" "$k"
      FAIL=1
    fi
  done
fi

echo
echo "${CYN}== opsi tuning (informasi) ==${RST}"
for k in KFENCE INIT_ON_ALLOC_DEFAULT_ON TCP_CONG_BBR DEFAULT_TCP_CONG CPU_FREQ_DEFAULT_GOV_SCHEDUTIL LTO_CLANG KSU_SUSFS \
         CPU_BOOST CPU_EVENT_BOOST IOSCHED_BFQ ZRAM_DEF_COMP_ZSTD NET_SCH_CAKE \
         UCLAMP_TASK UCLAMP_TASK_GROUP UCLAMP_BUCKETS_COUNT LRU_GEN LRU_GEN_ENABLED SCHED_CASS \
         ZRAM_DEF_COMP_LZ4 ZRAM_WRITEBACK CRYPTO_LZ4 CRYPTO_ZSTD KSM BLK_DEBUG_FS \
         PANIC_TIMEOUT PANIC_ON_OOPS FTRACE QCOM_RTB DEBUG_FS SECURITY_SELINUX_DEVELOP \
         OVERLAY_FS CPU_FREQ_GOV_PERFORMANCE SECURITY_SELINUX LTO_CLANG THINLTO; do
  line="$("$PY" "$HERE/lib/extract.py" check "$CFG" "$k" 2>/dev/null | head -1 | sed 's/^ *//')" || true
  # 'if' bukan '&&' — dengan set -e, '[ -n "" ] && ...' akan mematikan skrip
  case "$line" in
    MISSING*) printf '  %-40s = off (tidak diset)\n' "CONFIG_$k" ;;
    *) if [ -n "$line" ]; then printf '  %s\n' "$line"; fi ;;
  esac
done

echo
echo "${CYN}== patch (bukan CONFIG, jadi dicek di source) ==${RST}"
KDIR="${KERNEL_DIR:-$ROOT}"
if [ -f "$KDIR/mm/vmscan.c" ]; then
  SW="$(grep -m1 '^int vm_swappiness' "$KDIR/mm/vmscan.c" | tr -dc '0-9')"
  printf '  %-40s = %s\n' "mm/vmscan.c vm_swappiness" "${SW:-<tidak ketemu>}"
else
  printf '  %-40s %s\n' "mm/vmscan.c" "${YEL}tree tidak ada, dilewati${RST}"
fi
if [ -f "$KDIR/fs/dcache.c" ]; then
  VP="$(grep -m1 '^int sysctl_vfs_cache_pressure' "$KDIR/fs/dcache.c" | tr -dc '0-9')"
  printf '  %-40s = %s\n' "fs/dcache.c vfs_cache_pressure" "${VP:-<tidak ketemu>}"
fi

GPU_DTSI="$KDIR/arch/arm64/boot/dts/vendor/qcom/kona-v2-gpu.dtsi"
if [ -f "$GPU_DTSI" ]; then
  echo "  Adreno 650 (kona v2/v2.1):"
  "$PY" - "$GPU_DTSI" <<'PY'
import re, sys
lines = open(sys.argv[1], encoding='utf-8').read().splitlines()
cur = None
tops = []
for i, ln in enumerate(lines):
    m = re.match(r'\s*qcom,speed-bin\s*=\s*<(\d+)>;', ln)
    if m:
        cur = int(m.group(1))
    if cur is not None and 'qcom,gpu-pwrlevel@0 {' in ln:
        for j in range(i, i + 6):
            mm = re.search(r'qcom,gpu-freq\s*=\s*<(\d+)>;', lines[j])
            if mm:
                tops.append((cur, int(mm.group(1)) // 1000000))
                cur = None
                break
print('    puncak per speed-bin : ' + '  '.join(
    'bin%d=%dMHz' % (b, f) for b, f in tops))
for hz in (840, 670):
    hit = None
    for i, ln in enumerate(lines):
        if re.search(r'opp-%d000000\s*\{' % hz, ln):
            hit = i
            break
    if hit is not None:
        for j in range(hit, hit + 6):
            mm = re.search(r'opp-microvolt\s*=\s*<(\d+)>;', lines[j])
            if mm:
                print('    corner OPP %dMHz       : %s' % (hz, mm.group(1)))
                break
PY
fi

echo
echo "${CYN}== root solution ==${RST}"
SCAN="$("$PY" "$HERE/lib/extract.py" scan "$IMG")"
echo "  $SCAN"
# HITUNG STRING BUKAN BUKTI. `susfs` muncul di Image walau dukungan SUSFS
# tidak dikompilasi, karena SukiSU-Nova punya kernel/extension/susfs_extension.c
# (jembatan UI manager ke `ksud susfs status`) yang mengandung string itu.
# Yang menentukan adalah CONFIG_KSU_SUSFS di config final.
SUSFS_CFG="$("$PY" "$HERE/lib/extract.py" check "$CFG" KSU_SUSFS 2>/dev/null | head -1 | sed 's/^ *//')" || true
case "$SUSFS_CFG" in
  MISSING*) echo "  ${YEL}-> SUSFS kernel support: TIDAK ADA (CONFIG_KSU_SUSFS tidak diset; angka 'susfs' di atas cuma string)${RST}" ;;
  "")       echo "  ${YEL}-> SUSFS kernel support: tidak bisa dibaca dari config${RST}" ;;
  *)        echo "  ${GRN}-> SUSFS kernel support: $SUSFS_CFG${RST}" ;;
esac
if echo "$SCAN" | grep -q 'KernelSU: 0  susfs: 0'; then
  echo "  ${GRN}-> bersih, tanpa KernelSU/SUSFS${RST}"
  if [ "${EXPECT_SUSFS:-0}" = 1 ]; then
    echo "  ${RED}-> SUSFS diharapkan tapi tidak ditemukan di Image${RST}"
    FAIL=1
  fi
else
  echo "  ${YEL}-> kernel ini TER-ROOT (KernelSU tertanam)${RST}"
fi
if [ "${EXPECT_SUSFS:-0}" = 1 ] && ! echo "$SCAN" | grep -q 'susfs: 0'; then
  echo "  ${GRN}-> SUSFS terdeteksi${RST}"
fi

echo
echo "${CYN}== dtb di out/ ==${RST}"
FOUND=0
for d in "$OUT_DIR/arch/arm64/boot/dts/vendor/qcom" "$OUT_DIR/arch/arm64/boot/dts/qcom"; do
  [ -d "$d" ] || continue
  for f in "$d"/kona*.dtb; do
    [ -f "$f" ] || continue
    printf '  %s\n' "$(basename "$f")"
    FOUND=1
  done
done
if [ "$FOUND" = 0 ]; then
  echo "  (tidak ada — paket akan memakai dtb dari template)"
fi

# boot.img butuh gabungan 3 varian SoC; 1 blob = salah satu revisi kona hilang.
DTB_OUT="$OUT_DIR/arch/arm64/boot/dtb"
if [ -f "$DTB_OUT" ]; then
  NB="$("$PY" "$HERE/lib/extract.py" dtb "$DTB_OUT" 2>/dev/null | grep -c 'blob [0-9]' || true)"
  if [ "${NB:-0}" = 3 ]; then
    echo "  ${GRN}-> gabungan dtb: 3 blob (kona v1 + v2 + v2.1) OK${RST}"
  else
    echo "  ${YEL}-> gabungan dtb: ${NB:-0} blob, normalnya 3${RST}"
  fi
fi

echo
if [ "$FAIL" = 1 ]; then
  echo "${RED}[!] ada opsi wajib yang hilang — jangan flash dulu${RST}"
  exit 1
fi
echo "${GRN}[+] semua opsi wajib lengkap${RST}"
