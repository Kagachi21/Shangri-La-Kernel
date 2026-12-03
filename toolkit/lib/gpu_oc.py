#!/usr/bin/env python3
"""gpu_oc.py - tuning Adreno 650: OC frekuensi dan/atau UV corner tegangan.

Bukti dari tree ini (bukan asumsi):

  1. arch/arm64/boot/dts/vendor/qcom/kona-v2-gpu.dtsi berisi 5 tabel
     qcom,gpu-pwrlevels-{0..4}, satu per qcom,speed-bin (fuse silikon).
     Puncak tiap bin: 0=840, 1=670, 2=670, 3=525, 4=670 MHz.
     Entri 840 MHz dan 670 MHz memakai qcom,bus-freq-ddr7/ddr8 = 11 yang
     sama, jadi corner bus/DRAM-nya sudah ada — OC tidak perlu OPP baru.

  2.gpu_opp_table_v2 di file yang sama mendefinisikan pasangan freq/corner:
        840 MHz -> 278      670 MHz -> 262      587 MHz -> 230
        525 MHz -> 192      490 MHz -> 112 ...
     Angka itu adalah konstanta RPMh (lihat
     include/dt-bindings/regulator/qcom,rpmh-regulator-levels.h):
        192 = SVS_L1, 224 = SVS_L2, 256 = NOM, 320 = NOM_L1.
     Jadi 278 = NOM+22 dan 262 = NOM+6 — keduanya corner sah.

KEBIJAKAN (sengaja konservatif):
  --oc : tiap bin naik SATU tingkat, bin 0 sudah maksimal tidak diubah.
         bin 1/2/4: 670 -> 840, bin 3: 525 -> 670. Tegangan tidak disentuh.
  --uv : 840 MHz 278 -> 262 (corner 670 MHz), 670 MHz 262 -> 230
         (corner 587 MHz). Dua OPP teratas saja; yang lain tidak diubah.
  --tuned : OC frekuensi dengan TEGANGAN STOCK untuk frekuensi tujuan.
         bin 1/2/4 : 670 -> 840, dan 840 memakai corner 278 yang memang sudah
                     ditetapkan tabel untuk 840 MHz
         bin 3     : 525 -> 670, dan 670 memakai corner 262 yang memang sudah
                     ditetapkan tabel untuk 670 MHz
         Jadi tidak ada undervolt sama sekali: setiap frekuensi berjalan pada
         corner yang ditulis driver untuk frekuensi itu.

         KOREKSI PENTING dari versi sebelumnya: dulu --tuned menurunkan OPP
         840 MHz dari 278 ke 262 dengan alasan "bin 0 tidak di-UV". Itu salah.
         Tabel OPP dipakai bersama oleh SEMUA speed-bin — bin 0 juga berjalan
         di 840 MHz. Menurunkan corner 840 ke 262 berarti menurunkan tegangan
         bin 0 juga, di OPP dengan beban paling tinggi. Itu undervolt pada
         titik paling rawan, dan sudah dibuang dari --tuned. Yang masih mau
         undervolt bisa memakai --uv secara terpisah.

Semua default MATI. Ini perubahan device-tree, jadi selalu ada risiko
stabilitas per unit — speed-bin ada karena silikon memang diuji dan dibatasi.
Tidak ada jalan memverifikasi ini tanpa mencoba di perangkat. Rollback:
flash ulang backup boot/dtbo/vbmeta lama (zip ini menimpa ketiganya).

Pemakaian:
  python3 gpu_oc.py <kona-v2-gpu.dtsi> --tuned --dry-run
  python3 gpu_oc.py <kona-v2-gpu.dtsi> --tuned
  python3 gpu_oc.py <kona-v2-gpu.dtsi> --oc --uv      # OC + UV (lebih agresif)
"""

import re
import sys

# bin -> frekuensi puncak tujuan (Hz)
DEFAULT_OC_TARGETS = {
    1: 840000000,
    2: 840000000,
    3: 670000000,
    4: 840000000,
}

# Eksperimen: 683 MHz pada corner NOM-ish (262). TIDAK ada entri 683 MHz di
# source mana pun di tree ini, jadi tidak ada bukti PLL GPU bisa menghasilkan
# frekuensi ini. Hanya untuk build-test; risiko stabilitas ditanggung pemakai.
DEFAULT_683_TARGETS = {
    1: 683000000,
    2: 683000000,
    4: 683000000,
}
OPP_683 = """		opp-683000000 {
			opp-hz = /bits/ 64 <683000000>;
			opp-microvolt = <262>;
		};

"""

# OPP (Hz) -> corner tegangan tujuan
DEFAULT_UV_TARGETS = {
    840000000: 262,
    670000000: 230,
}


def tune_freq(text, targets):
    lines = text.splitlines(keepends=True)
    changes = []
    starts = []
    for i, ln in enumerate(lines):
        m = re.match(r"\s*qcom,speed-bin\s*=\s*<(\d+)>;", ln)
        if m:
            starts.append((i, int(m.group(1))))
    if not starts:
        raise SystemExit("gpu_oc: tidak menemukan qcom,speed-bin")

    bounds = []
    for idx, (pos, sb) in enumerate(starts):
        end = starts[idx + 1][0] if idx + 1 < len(starts) else len(lines)
        bounds.append((sb, pos, end))

    for sb, pos, end in bounds:
        if sb not in targets:
            continue
        want = targets[sb]
        p0 = None
        for i in range(pos, end):
            if re.search(r"qcom,gpu-pwrlevel@0\s*\{", lines[i]):
                p0 = i
                break
        if p0 is None:
            raise SystemExit("gpu_oc: pwrlevel@0 speed-bin %d tidak ada" % sb)
        for i in range(p0, min(p0 + 12, end)):
            m = re.match(r"(\s*)qcom,gpu-freq\s*=\s*<(\d+)>;", lines[i].rstrip("\n"))
            if not m:
                continue
            old = int(m.group(2))
            if old >= want:
                changes.append(("freq", sb, old, old, "sudah >= target"))
            else:
                lines[i] = "%sqcom,gpu-freq = <%d>;\n" % (m.group(1), want)
                changes.append(("freq", sb, old, want, "diubah"))
            break
    return "".join(lines), changes


def add_opp(text, needle="\t\topp-670000000 {"):
    """Sisipkan OPP 683 MHz tepat sebelum OPP 670 MHz (urut menurun)."""
    if "opp-683000000 {" in text:
        return text, [("opp", 683000000, 0, 0, "sudah ada")]
    idx = text.find(needle)
    if idx < 0:
        raise SystemExit("gpu_683: OPP 670 MHz tidak ditemukan")
    return text[:idx] + OPP_683 + text[idx:], [("opp", 683000000, 0, 0, "ditambah")]


def tune_voltage(text, targets):
    lines = text.splitlines(keepends=True)
    changes = []
    for hz, want in targets.items():
        node = re.compile(r"opp-%d\s*\{" % hz)
        hit = None
        for i, ln in enumerate(lines):
            if node.search(ln):
                hit = i
                break
        if hit is None:
            raise SystemExit("gpu_uv: OPP %d MHz tidak ada" % (hz // 1000000))
        found = False
        for i in range(hit, min(hit + 10, len(lines))):
            m = re.match(r"(\s*)opp-microvolt\s*=\s*<(\d+)>;", lines[i].rstrip("\n"))
            if not m:
                continue
            old = int(m.group(2))
            if old <= want:
                changes.append(("volt", hz, old, old, "sudah <= target"))
            else:
                lines[i] = "%sopp-microvolt = <%d>;\n" % (m.group(1), want)
                changes.append(("volt", hz, old, want, "diubah"))
            found = True
            break
        if not found:
            raise SystemExit("gpu_uv: opp-microvolt OPP %d tidak ada" % hz)
    return "".join(lines), changes


def main(argv):
    if len(argv) < 2:
        print(__doc__)
        return 1
    path = argv[1]
    # --tuned = OC frekuensi dengan tegangan stock untuk frekuensi tujuan.
    # TIDAK menurunkan corner OPP (lihat catatan "KOREKSI PENTING" di docstring:
    # OPP 840 dipakai bersama semua bin, jadi menurunkannya = undervolt bin 0).
    tuned = "--tuned" in argv or "--ocuv" in argv
    do_oc = "--oc" in argv or tuned or ("--dry-run" in argv and "--gpu-683" not in argv)
    do_683 = "--gpu-683" in argv
    do_uv = "--uv" in argv
    if do_oc and do_683:
        print("gpu_oc: --oc/--tuned dan --gpu-683 tidak bisa bersamaan")
        return 1
    if not (do_oc or do_683 or do_uv):
        print("gpu_oc: beri --tuned / --oc / --uv / --gpu-683")
        return 1
    dry = "--dry-run" in argv

    with open(path, "r", encoding="utf-8", newline="") as f:
        text = f.read()

    new = text
    changes = []
    if do_oc:
        new, c = tune_freq(new, DEFAULT_OC_TARGETS)
        changes += c
    if do_683:
        new, c = tune_freq(new, DEFAULT_683_TARGETS)
        changes += c
        new, c = add_opp(new)
        changes += c
    if do_uv:
        new, c = tune_voltage(new, DEFAULT_UV_TARGETS)
        changes += c

    for kind, key, old, nw, note in changes:
        if kind == "freq":
            print("  bin %d: GPU %d -> %d MHz (%s)" %
                  (key, old // 1000000, nw // 1000000, note))
        elif kind == "opp":
            print("  OPP %d MHz: %s" % (key // 1000000, note))
        else:
            print("  OPP %d MHz: corner %d -> %d (%s)" %
                  (key // 1000000, old, nw, note))

    real = [c for c in changes if c[4] in ("diubah", "ditambah")]
    if not real:
        print("gpu_tune: tidak ada perubahan")
        return 0
    if dry:
        print("gpu_tune: dry-run, file tidak ditulis")
        return 0

    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(new)
    print("gpu_tune: %s diperbarui (%d entri)" % (path, len(real)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
