#!/usr/bin/env bash
#
# package.sh - bungkus kernel jadi zip flashable AnyKernel3 (hardened)
#
# Default: devicecheck AKTIF untuk r8q saja (S20 FE 5G, SM-G781B, SM8250 kona),
# vbmeta bawaan (AVB verification disabled) ditulis, DTBO ROM dipertahankan.
#
# r8s sengaja TIDAK didaftarkan: r8s adalah S20 FE 4G (SM-G780F) berbasis
# Exynos 990, platform yang sama sekali berbeda dari kona/SM8250. Source tree
# ini tidak punya satu pun DTS/defconfig r8s, jadi kernel ini tidak akan pernah
# cocok untuk device tersebut.
#
# Pemakaian:
#   ./toolkit/package.sh                                  # auto dari out/
#   ./toolkit/package.sh --dtb auto --out dist/v1.zip
#   ./toolkit/package.sh --keep-dtbo --keep-vbmeta        # tulis DTBO hasil build
#
# Env:
#   TEMPLATE_ZIP  zip AK3 acuan (default: zip Astral di root repo)
#   OUT_DIR       direktori hasil build
#
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
OUT_DIR="${OUT_DIR:-$ROOT/out}"
if [ -z "${TEMPLATE_ZIP:-}" ]; then
  if [ -f "$ROOT/ak3/template-ak3.zip" ]; then
    TEMPLATE_ZIP="$ROOT/ak3/template-ak3.zip"
  else
    TEMPLATE_ZIP="$ROOT/astral-kernel-r8q-2026-11-27_11-57.zip"
  fi
fi

KERNEL=""          # auto: Image (upstream) atau Image.gz-dtb
DTB="auto"
OUTZIP="$ROOT/dist/kernel-r8q-$(date +%Y%m%d-%H%M).zip"
DEVICE="r8q"
LABEL=""
# DTBO bisa spesifik pada firmware/region. Pertahankan DTBO ROM secara default;
# --keep-dtbo hanya untuk target yang sudah diverifikasi cocok dengan DTS build.
KEEP_DTBO=0
# WAJIB 1 untuk Samsung: boot yang sudah dimodifikasi tidak akan lolos verifikasi
# AVB terhadap vbmeta stock, dan bootloader langsung melempar device ke download
# mode. vbmeta bawaan (flags=3: hashtree + verification disabled) yang dipakai
# paket r8q yang sudah terbukti boot ikut ditulis. Matikan dengan --no-vbmeta.
KEEP_VBMETA=1
PY="$(command -v python3 || command -v python)"

die() { printf '\033[31m[!]\033[0m %s\n' "$*" >&2; exit 1; }
say() { printf '\033[36m[*]\033[0m %s\n' "$*"; }
ok()  { printf '\033[32m[+]\033[0m %s\n' "$*"; }
warn(){ printf '\033[33m[~]\033[0m %s\n' "$*" >&2; }

while [ $# -gt 0 ]; do
  case "$1" in
    --template)    TEMPLATE_ZIP="$2"; shift 2 ;;
    --kernel)      KERNEL="$2"; shift 2 ;;
    --dtb)         DTB="$2"; shift 2 ;;
    --out)         OUTZIP="$2"; shift 2 ;;
    --device)      DEVICE="$2"; shift 2 ;;  # daftar dipisah koma; untuk kernel ini hanya "r8q"
    --label)       LABEL="$2"; shift 2 ;;
    --keep-dtbo)   KEEP_DTBO=1; shift ;;
    --no-dtbo)     KEEP_DTBO=0; shift ;;
    --keep-vbmeta) KEEP_VBMETA=1; shift ;;
    --no-vbmeta)   KEEP_VBMETA=0; shift ;;
    -h|--help)     sed -n '2,16p' "$0"; exit 0 ;;
    *)             die "argumen tidak dikenal: $1" ;;
  esac
done

[ -f "$TEMPLATE_ZIP" ] || die "template zip tidak ada: $TEMPLATE_ZIP"
if [ -z "$KERNEL" ]; then
  for c in "$OUT_DIR/arch/arm64/boot/Image" "$OUT_DIR/arch/arm64/boot/Image.gz-dtb"; do
    # 'if', bukan '[ ] && { }': dengan set -e, kandidat pertama yang tidak ada
    # akan mematikan skrip sebelum sempat mencoba kandidat kedua.
    if [ -f "$c" ]; then KERNEL="$c"; break; fi
  done
fi
[ -n "$KERNEL" ] && [ -f "$KERNEL" ] || die "kernel tidak ada di $OUT_DIR/arch/arm64/boot (jalankan build.sh dulu)"
command -v unzip >/dev/null || die "unzip tidak ditemukan"

WORK="$(mktemp -d)"
cleanup() { [ -d "$WORK" ] && "$PY" -c "import shutil,sys; shutil.rmtree(sys.argv[1], ignore_errors=True)" "$WORK"; }
trap cleanup EXIT
unzip -q "$TEMPLATE_ZIP" -d "$WORK"
[ -f "$WORK/anykernel.sh" ] || die "template bukan AK3 (anykernel.sh tidak ada)"

say "kernel : $(basename "$KERNEL")  ($(stat -c%s "$KERNEL" 2>/dev/null || echo '?') bytes)"
# upstream menghasilkan `Image` (tidak dikompres); zip Astral memakai `Image.gz-dtb`.
# AK3 menerima keduanya, jadi nama file disesuaikan dengan isi sebenarnya.
if [ "$("$PY" -c "import sys;d=open(sys.argv[1],'rb').read(2);print('gz' if d==b'\x1f\x8b' else 'raw')" "$KERNEL")" = "gz" ]; then
  KNAME="Image.gz-dtb"
else
  KNAME="Image"
fi
cp -f "$KERNEL" "$WORK/$KNAME"
say "        disimpan sebagai $KNAME"

# ------------------------------------------------------------------ dtb
# Urutan blob HARUS kona v1 -> v2 -> v2.1, sama seperti
#   SEC_KONA_BASE_DTB := $(QCOM_DTB)/kona.dtb $(QCOM_DTB)/kona-v2.dtb $(QCOM_DTB)/kona-v2.1.dtb
# di arch/arm64/boot/dts/samsung/r8q/Makefile. `find | sort` memberi urutan
# terbalik (v2.1, v2, v1) karena "kona-v2.1" < "kona-v2" < "kona" secara leksikal.
BASE_ORDER=(kona.dtb kona-v2.dtb kona-v2.1.dtb)

resolve_dtb() {
  if [ "$DTB" != "auto" ]; then
    [ -f "$DTB" ] || die "dtb tidak ada: $DTB"
    echo "$DTB"; return
  fi

  # build.sh sudah menggabungkan ketiganya dengan urutan benar.
  local assembled="$OUT_DIR/arch/arm64/boot/dtb"
  if [ -f "$assembled" ]; then
    say "  pakai gabungan dari build.sh (urutan sudah benar)" >&2
    echo "$assembled"; return
  fi

  local d="" cand
  for cand in "$OUT_DIR/arch/arm64/boot/dts/vendor/qcom" "$OUT_DIR/arch/arm64/boot/dts/qcom"; do
    if [ -d "$cand" ]; then d="$cand"; break; fi
  done
  if [ -z "$d" ]; then
    warn "direktori dts tidak ada -> memakai dtb dari template (sudah terbukti boot)"
    echo "__TEMPLATE__"; return
  fi

  local tmp="$WORK/dtb.concat" f any=0
  : > "$tmp"
  for f in "${BASE_ORDER[@]}"; do
    if [ -f "$d/$f" ]; then
      cat "$d/$f" >> "$tmp"
      say "  + $f" >&2
      any=1
    fi
  done
  if [ "$any" = 0 ]; then
    warn "trio kona tidak ada di $d -> memakai dtb dari template"
    echo "__TEMPLATE__"; return
  fi
  echo "$tmp"
}

RESOLVED="$(resolve_dtb)"
[ -n "$RESOLVED" ] || die "gagal menentukan dtb (lihat pesan di atas)"
if [ "$RESOLVED" != "__TEMPLATE__" ]; then
  cp -f "$RESOLVED" "$WORK/dtb"
  say "dtb : digabung dari hasil build"
  [ -n "$PY" ] && "$PY" "$HERE/lib/extract.py" dtb "$WORK/dtb" | sed 's/^/    /'
else
  [ -f "$WORK/dtb" ] || die "tidak ada dtb: hasil build kosong dan template tidak menyediakannya"
  say "dtb : dari template"
fi

# --------------------------------------------------------------- vbmeta
# Paket r8q yang terbukti boot (Astral, Shadow) sama-sama menulis vbmeta
# dengan flags=3 (AVB hashtree + verification disabled). Tanpa itu, boot.img
# hasil repack gagal verifikasi dan device berhenti di download mode.
if [ "$KEEP_VBMETA" = 1 ]; then
  VBMETA_SRC="${VBMETA_IMG:-$HERE/vbmeta/r8q-avb-disabled.img}"
  [ -f "$VBMETA_SRC" ] || die "vbmeta tidak ada: $VBMETA_SRC (pakai --no-vbmeta kalau memang tidak mau menulis vbmeta)"
  "$PY" - "$VBMETA_SRC" <<'EOF' || die "vbmeta bukan image AVB yang valid"
import sys
d = open(sys.argv[1], 'rb').read(128)
if d[:4] != b'AVB0':
    sys.exit(1)
flags = int.from_bytes(d[0x78:0x7c], 'big')
print('  vbmeta flags = %d (%s)' % (flags, 'verification disabled' if flags & 2 else 'verification AKTIF'))
sys.exit(0 if flags & 2 else 1)
EOF
  cp -f "$VBMETA_SRC" "$WORK/vbmeta.img"
  say "vbmeta : ditulis ke partisi vbmeta ($(stat -c%s "$WORK/vbmeta.img") bytes)"
fi

# --------------------------------------------------------------- anykernel
PATCH_ARGS=(--device "$DEVICE" --devicecheck 1)
[ "$KEEP_DTBO" = 0 ]   && PATCH_ARGS+=(--drop-dtbo)
[ "$KEEP_VBMETA" = 0 ] && PATCH_ARGS+=(--drop-vbmeta)
[ -n "$LABEL" ]        && PATCH_ARGS+=(--label "$LABEL")

say "patch anykernel.sh"
"$PY" "$HERE/lib/patch_anykernel.py" "$WORK/anykernel.sh" "${PATCH_ARGS[@]}" | sed 's/^/  /'

DROP=""
if [ "$KEEP_DTBO" = 1 ]; then
  [ -f "$OUT_DIR/arch/arm64/boot/dtbo.img" ] || die "dtbo.img tidak ada di $OUT_DIR/arch/arm64/boot — jalankan build.sh dulu (atau pakai --no-dtbo)"
  cp -f "$OUT_DIR/arch/arm64/boot/dtbo.img" "$WORK/dtbo.img"
  say "dtbo : ditulis ke partisi dtbo ($(stat -c%s "$WORK/dtbo.img") bytes)"
else
  say "dtbo : tidak ditimpa; overlay firmware yang terpasang dipertahankan"
fi
[ "$KEEP_DTBO" = 0 ]   && DROP="$DROP $WORK/dtbo.img"
[ "$KEEP_VBMETA" = 0 ] && DROP="$DROP $WORK/vbmeta.img"
[ -n "$DROP" ] && "$PY" -c "import os,sys
for p in sys.argv[1:]:
    if os.path.exists(p): os.remove(p)" $DROP

# ------------------------------------------------------------------- zip
mkdir -p "$(dirname "$OUTZIP")"
# WAJIB absolut: di bawah ini skrip 'cd "$WORK"' sebelum memanggil zip,
# path relatif seperti dist/x.zip jadi tidak bisa ditulis (zip error 15).
OUTZIP="$(cd "$(dirname "$OUTZIP")" && pwd)/$(basename "$OUTZIP")"
[ -f "$OUTZIP" ] && "$PY" -c "import os,sys; os.remove(sys.argv[1])" "$OUTZIP"
if command -v zip >/dev/null; then
  ( cd "$WORK" && zip -q -r -9 "$OUTZIP" . -x '.*' )
else
  "$PY" - "$WORK" "$OUTZIP" <<'EOF'
import os, sys, zipfile
src, dst = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(dst, 'w', zipfile.ZIP_DEFLATED, compresslevel=9) as z:
    for root, _dirs, files in os.walk(src):
        for f in files:
            p = os.path.join(root, f)
            z.write(p, os.path.relpath(p, src))
EOF
fi

ok "selesai: $OUTZIP"
printf '\n  %-14s %s\n' "ukuran" "$(du -h "$OUTZIP" | cut -f1)"
printf '  %-14s %s\n' "sha256" "$(sha256sum "$OUTZIP" | cut -d' ' -f1)"
printf '  %-14s %s\n' "device" "$DEVICE"
printf '  %-14s %s\n' "dtbo" "$([ "$KEEP_DTBO" = 1 ] && echo 'DITIMPA (hasil build)' || echo 'tidak disentuh')"
printf '  %-14s %s\n' "vbmeta" "$([ "$KEEP_VBMETA" = 1 ] && echo 'DITULIS (verification disabled)' || echo 'tidak disentuh -> boot modif akan gagal AVB')"

if [ "$KEEP_VBMETA" = 0 ]; then
  warn "--no-vbmeta: kalau vbmeta di device masih stock, boot.img hasil repack akan ditolak dan device masuk download mode."
fi
if [ "$KEEP_DTBO" = 1 ]; then
  warn "--keep-dtbo: dtbo.img hasil build ditulis mentah. Pastikan cocok dengan ROM target."
fi
