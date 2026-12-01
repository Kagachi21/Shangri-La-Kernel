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
IMG="${1:-$OUT_DIR/arch/arm64/boot/Image.gz-dtb}"
PY="$(command -v python3 || command -v python)"

RED=$'\033[31m'; GRN=$'\033[32m'; YEL=$'\033[33m'; CYN=$'\033[36m'; RST=$'\033[0m'
FAIL=0

[ -f "$IMG" ] || { echo "${RED}[!]${RST} tidak ada: $IMG"; exit 1; }

echo "${CYN}== identitas kernel ==${RST}"
"$PY" "$HERE/lib/extract.py" version "$IMG" | sed 's/^/  /'

echo
echo "${CYN}== opsi wajib ==${RST}"
REQUIRED=(ARCH_KONA ARM64 EROFS_FS ANDROID_BINDERFS F2FS_FS FS_ENCRYPTION FS_ENCRYPTION_INLINE_CRYPT)
for k in "${REQUIRED[@]}"; do
  if "$PY" "$HERE/lib/extract.py" check "$IMG" "$k" >/dev/null 2>&1; then
    printf '  %sOK%s   %s\n' "$GRN" "$RST" "CONFIG_$k"
  else
    printf '  %sMISS%s CONFIG_%s\n' "$RED" "$RST" "$k"
    FAIL=1
  fi
done

echo
echo "${CYN}== opsi tuning (informasi) ==${RST}"
for k in KFENCE INIT_ON_ALLOC_DEFAULT_ON TCP_CONG_BBR DEFAULT_TCP_CONG CPU_FREQ_DEFAULT_GOV_SCHEDUTIL LTO_CLANG; do
  line="$("$PY" "$HERE/lib/extract.py" check "$IMG" "$k" 2>/dev/null | head -1 | sed 's/^ *//')" || true
  [ -n "$line" ] && printf '  %s\n' "$line"
done

echo
echo "${CYN}== root solution ==${RST}"
SCAN="$("$PY" "$HERE/lib/extract.py" scan "$IMG")"
echo "  $SCAN"
if echo "$SCAN" | grep -q 'KernelSU: 0  susfs: 0'; then
  echo "  ${GRN}-> bersih, tanpa KernelSU/SUSFS${RST}"
else
  echo "  ${YEL}-> kernel ini TER-ROOT (KernelSU/SUSFS tertanam)${RST}"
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
[ "$FOUND" = 0 ] && echo "  (tidak ada — paket akan memakai dtb dari template)"

echo
if [ "$FAIL" = 1 ]; then
  echo "${RED}[!] ada opsi wajib yang hilang — jangan flash dulu${RST}"
  exit 1
fi
echo "${GRN}[+] semua opsi wajib lengkap${RST}"
