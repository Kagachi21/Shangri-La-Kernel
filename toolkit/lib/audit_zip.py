#!/usr/bin/env python3
"""Audit satu zip kernel hasil build (AnyKernel3) tanpa perlu men-flash.

    python toolkit/lib/audit_zip.py kernel-r8q-67.zip
    python toolkit/lib/audit_zip.py kernel-r8q-67.zip --expect-tuned --expect-susfs

Yang diperiksa:

1. Identitas  — UTS release, banner build, compiler.
2. Config     — dibaca dari IKCONFIG di dalam `Image`, bukan dari file .config
                di repo. Jadi yang dilaporkan benar-benar config yang masuk ke
                binary yang akan di-flash.
3. GPU        — tabel frekuensi per speed-bin dibaca dari DTB hasil compile
                (`dtb`, bukan sumber .dtsi), plus corner RPMh di OPP table.
4. anykernel  — devicecheck dan cakupan versi Android.

Kenapa dari DTB: overclock GPU di tree ini hidup di `kona-v2-gpu.dtsi`, jadi
satu-satunya bukti yang sah adalah angka di DTB yang ikut terkirim ke device.

Kode keluar 0 kalau semua pemeriksaan wajib lolos, 1 kalau ada yang gagal.
"""

import argparse
import os
import struct
import sys
import tempfile
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import extract  # noqa: E402

FDT_MAGIC = b'\xd0\x0d\xfe\xed'

# Simbol yang wajib ada di setiap varian. Ini bukan tuning: SECCOMP menutup
# celah keamanan sekaligus syarat kode seccomp KernelSU hidup, KALLSYMS_ALL
# dipakai hook KernelSU/NoMount untuk mencari simbol internal.
REQUIRED = {
    'CONFIG_SECCOMP': 'y',
    'CONFIG_SECCOMP_FILTER': 'y',
    'CONFIG_KALLSYMS_ALL': 'y',
    'CONFIG_CPU_ISOLATION': 'y',
    'CONFIG_ARCH_KONA': 'y',
    'CONFIG_EROFS_FS': 'y',
    'CONFIG_ANDROID_BINDERFS': 'y',
    'CONFIG_F2FS_FS': 'y',
    'CONFIG_FS_ENCRYPTION': 'y',
    # `config KSU` bergantung pada `KPROBES && EXT4_FS`. Kalau KPROBES hilang,
    # olddefconfig membuang CONFIG_KSU tanpa error sama sekali — kernel jadi
    # tanpa root dan tidak ada satu pesan pun yang memberitahu. Dua baris ini
    # yang membuat kegagalan itu terlihat.
    'CONFIG_KPROBES': 'y',
    'CONFIG_KSU': 'y',
    # KPM sesuai panduan instalasi SukiSU-Nova untuk device non-GKI.
    'CONFIG_KPM': 'y',
}

SUSFS_CONFIGS = [
    'CONFIG_KSU_SUSFS',
    'CONFIG_KSU_SUSFS_SUS_PATH',
    'CONFIG_KSU_SUSFS_SUS_KSTAT',
    'CONFIG_KSU_SUSFS_SPOOF_UNAME',
    'CONFIG_KSU_SUSFS_OPEN_REDIRECT',
    'CONFIG_KSU_SUSFS_SPOOF_CMDLINE_OR_BOOTCONFIG',
    'CONFIG_KSU_SUSFS_HIDE_KSU_SUSFS_SYMBOLS',
]

# Harus tetap mati. Dua kelompok:
#
# 1. Tidak bisa dikompilasi di tree ini.
#    SCHED_AUTOGROUP men-select FAIR_GROUP_SCHED, dan fair.c:12984 memakai
#    p->__state (5.14+) — menyalakannya langsung gagal compile.
#
# 2. Sumber panas/lag yang sudah dibuktikan lewat config, bukan dugaan.
#    CPU_BOOST      handler input kedua di atas touchscreen; CPU_EVENT_BOOST
#                   sudah default y sehingga tidak ada yang hilang.
#    BLK_WBT(_MQ)   default n; menambah antrean di jalur tulis UFS+F2FS.
#    ZRAM zstd      CPU cost paling tinggi untuk zram yang jalan terus.
#    HZ_250         menimpa HZ_300 pilihan kona-perf_defconfig.
FORBIDDEN = [
    'CONFIG_SCHED_AUTOGROUP',
    'CONFIG_FAIR_GROUP_SCHED',
    'CONFIG_CPU_BOOST',
    'CONFIG_BLK_WBT',
    'CONFIG_BLK_WBT_MQ',
    'CONFIG_ZRAM_DEF_COMP_ZSTD',
    'CONFIG_HZ_250',
    # KSM memindai seluruh anon memory terus-menerus (ksmd) untuk dedup.
    # Di ponsel hasil dedup-nya kecil, biaya pemindaiannya konstan -> panas
    # saat layar diam.
    'CONFIG_KSM',
    # PANIC_ON_OOPS=y berarti satu WARN/oops di driver mana pun langsung
    # me-reboot ponsel. Itu setting debugging, bukan perilaku kernel harian.
    'CONFIG_PANIC_ON_OOPS',
]

# Harus menyala.
#   THINLTO/LTO_CLANG  arm64 men-select ARCH_SUPPORTS_THINLTO dan arch/Kconfig
#                      memberi `default y` pada keduanya — jadi ThinLTO memang
#                      sudah jadi keadaan default. Dicek di sini supaya tidak
#                      hilang diam-diam kalau base config berubah.
EXPECT_ON = ['CONFIG_HZ_300', 'CONFIG_ZRAM_DEF_COMP_LZ4',
             'CONFIG_LTO_CLANG', 'CONFIG_THINLTO']

# Harus bernilai tertentu (bukan sekadar y/n).
#   PANIC_TIMEOUT=5  config bawaan -1 -> panic membekukan device selamanya.
EXPECT_VAL = {'CONFIG_PANIC_TIMEOUT': '5'}

# Nama grup pwrlevels di kona-v2-gpu.dtsi -> speed-bin. Urutan tabel di dtsi
# tidak sama dengan urutan bin; pemetaan ini yang dipakai driver.
GROUP_TO_BIN = {
    'qcom,gpu-pwrlevels-0': 0,
    'qcom,gpu-pwrlevels-1': 1,
    'qcom,gpu-pwrlevels-2': 3,
    'qcom,gpu-pwrlevels-3': 2,
    'qcom,gpu-pwrlevels-4': 4,
}

# Nilai acuan. Bin 0 selalu puncak tabel dan tidak diubah.
#
# TUNED tidak lagi 840 di semua bin. 840 pada corner 278 hanya dijamin untuk
# bin 0 — speed-bin ada justru karena silikon di bawah bin 0 dibatasi. Memaksa
# bin 1/2/4 ke 840/NOM = frekuensi di luar batas uji pabrik + daya tertinggi
# di tabel, terus-menerus. Itu sumber panas build tuned lama.
# Tuned sekarang: puncak seragam 670 MHz, corner 262 yang memang sudah dipakai
# stock untuk 670 MHz.
STOCK = {0: 840, 1: 670, 2: 670, 3: 525, 4: 670}
TUNED = {0: 840, 1: 670, 2: 670, 3: 670, 4: 670}

# Corner RPMh acuan. Varian tuned hanya menurunkan corner titik BEBAN RENDAH
# (441.6 MHz 80 -> 64); 670/840 tetap corner stock. Tabel OPP dipakai bersama
# semua speed-bin, jadi menurunkan corner di 670/840 berarti meng-undervolt
# bin 0 juga di titik beban penuh.
STOCK_OPP = {840: 278, 670: 262}
TUNED_OPP = {840: 278, 670: 262, 441: 64}


def walk_fdt(data, base):
    """Yield (path, prop_name, value) untuk satu blob FDT."""
    (magic, _total, off_s, off_str, _rsv, _ver, _lc, _bc,
     size_str, size_s) = struct.unpack('>10I', data[base:base + 40])
    if magic != 0xd00dfeed:
        return
    s = data[base + off_s:base + off_s + size_s]
    strs = data[base + off_str:base + off_str + size_str]
    path, i = [], 0
    while i < len(s):
        tok = struct.unpack('>I', s[i:i + 4])[0]
        i += 4
        if tok == 1:
            e = s.find(b'\0', i)
            path.append(s[i:e].decode('utf8', 'replace'))
            i = (e + 1 + 3) & ~3
        elif tok == 2:
            if path:
                path.pop()
        elif tok == 3:
            ln, no = struct.unpack('>II', s[i:i + 8])
            i += 8
            e = strs.find(b'\0', no)
            yield ('/' + '/'.join(p for p in path if p),
                   strs[no:e].decode('utf8', 'replace'), s[i:i + ln])
            i = (i + ln + 3) & ~3
        elif tok == 9:
            return
        else:
            return


def u32(val):
    if not val or len(val) % 4:
        return None
    return struct.unpack('>%dI' % (len(val) // 4), val)


def gpu_tables(dtb_path):
    """Kembalikan list dict per SoC blob: model, bin->max freq, opp freq->corner."""
    data = open(dtb_path, 'rb').read()
    out = []
    for off in [m.start() for m in __import__('re').finditer(FDT_MAGIC, data)]:
        bins, opp = {}, {}
        model = ''
        for path, name, val in walk_fdt(data, off):
            if path == '/' and name == 'model':
                model = val.split(b'\0')[0].decode('utf8', 'replace')
            if name == 'qcom,gpu-freq' and 'gpu-pwrlevels' in path:
                group = path.split('/')[-2]
                if group in GROUP_TO_BIN and 'pwrlevel@0' in path:
                    v = u32(val)
                    if v:
                        bins[GROUP_TO_BIN[group]] = v[0] // 1000000
            # Corner RPMh ada di gpu-opp-table_v2 (bukan gpu-opp-table, itu
            # tabel busmon yang isinya 480/381/290 MHz). opp-microvolt di sini
            # bukan tegangan dalam uV, melainkan nomor corner: 278/262/230/192.
            if name == 'opp-microvolt' and 'gpu-opp-table_v2' in path:
                v = u32(val)
                node = path.split('/')[-1]
                if v and node.startswith('opp-'):
                    opp[int(node[4:]) // 1000000] = v[0]
        if bins or opp:
            out.append({'model': model, 'bins': bins, 'opp': opp})
    return out


def check_config(cfg_text, expect_susfs=False):
    d = extract.config_dict(cfg_text)
    bad = []
    for sym, want in REQUIRED.items():
        got = d.get(sym, 'n')
        if got != want:
            bad.append((sym, want, got))
    expected_susfs = 'y' if expect_susfs else 'n'
    for sym in SUSFS_CONFIGS:
        got = d.get(sym, 'n')
        if got != expected_susfs:
            bad.append((sym, expected_susfs, got))
    for sym in EXPECT_ON:
        if d.get(sym) != 'y':
            bad.append((sym, 'y', d.get(sym, 'n')))
    for sym, want in EXPECT_VAL.items():
        got = d.get(sym, 'n')
        if got != want:
            bad.append((sym, want, got))
    for sym in FORBIDDEN:
        if d.get(sym) == 'y':
            bad.append((sym, 'n', 'y'))
    return d, bad


def main(argv):
    ap = argparse.ArgumentParser()
    ap.add_argument('zip')
    ap.add_argument('--expect-tuned', action='store_true',
                    help='wajibkan tabel GPU = hasil --gpu-tuned')
    ap.add_argument('--expect-susfs', action='store_true',
                    help='wajibkan opsi SUSFS aktif; default memastikan semuanya mati')
    a = ap.parse_args(argv[1:])

    tmp = tempfile.mkdtemp(prefix='audit-')
    with zipfile.ZipFile(a.zip) as z:
        z.extract('Image', tmp)
        z.extract('dtb', tmp)
        ak = z.read('anykernel.sh').decode('utf8', 'replace')

    img = os.path.join(tmp, 'Image')
    dtb = os.path.join(tmp, 'dtb')
    fail = 0

    ver = extract.find_version(extract.load_image(img)[0])
    print('== identitas ==')
    for k in ('uts', 'banner', 'compiler'):
        print('  %-9s %s' % (k, ver.get(k)))

    print('\n== config (dari IKCONFIG di dalam Image) ==')
    cfg = extract.read_config(img)
    if not cfg:
        print('  !! IKCONFIG tidak ditemukan')
        return 1
    _d, bad = check_config(cfg, expect_susfs=a.expect_susfs)
    for sym in REQUIRED:
        print('  %s %s' % ('OK  ' if _d.get(sym) == 'y' else 'FAIL', sym))
    expected_susfs = 'y' if a.expect_susfs else 'n'
    for sym in SUSFS_CONFIGS:
        got = _d.get(sym, 'n')
        print('  %s %s (harus %s)' %
              ('OK  ' if got == expected_susfs else 'FAIL', sym, expected_susfs))
    for sym in EXPECT_ON:
        print('  %s %s (harus nyala)' % ('OK  ' if _d.get(sym) == 'y' else 'FAIL', sym))
    for sym, want in EXPECT_VAL.items():
        got = _d.get(sym, 'n')
        print('  %s %s=%s (harus %s)' % ('OK  ' if got == want else 'FAIL', sym, got, want))
    for sym in FORBIDDEN:
        print('  %s %s (harus mati)' % ('OK  ' if _d.get(sym) != 'y' else 'FAIL', sym))
    for sym, want, got in bad:
        print('  -> %s harus %s, dapat %s' % (sym, want, got))
    fail += len(bad)

    print('\n== tabel GPU (dari DTB hasil compile) ==')
    tables = gpu_tables(dtb)
    if not tables:
        print('  !! tidak ada node GPU di DTB')
        fail += 1
    for t in tables:
        print('  %s' % t['model'])
        for b in sorted(t['bins']):
            got = t['bins'][b]
            ref = TUNED if a.expect_tuned else STOCK
            mark = 'OK  ' if got == ref.get(b) else 'FAIL'
            print('    %s bin %d: %d MHz (acuan %s %d MHz)'
                  % (mark, b, got, 'tuned' if a.expect_tuned else 'stock', ref.get(b)))
            if got != ref.get(b):
                fail += 1
        if t['opp']:
            print('    OPP corner: %s' % ', '.join(
                '%d MHz=%d' % (k, v) for k, v in sorted(t['opp'].items())))
            ref_opp = TUNED_OPP if a.expect_tuned else STOCK_OPP
            for hz, want in ref_opp.items():
                got = t['opp'].get(hz)
                mark = 'OK  ' if got == want else 'FAIL'
                print('    %s corner %d MHz: %s (acuan %s %s)'
                      % (mark, hz, got, 'tuned' if a.expect_tuned else 'stock', want))
                if got != want:
                    fail += 1

    print('\n== anykernel.sh ==')
    for line in ak.splitlines():
        s = line.strip()
        if s.startswith(('do.devicecheck', 'device.name', 'supported.versions')):
            print('  %s' % s)

    print('\n%s' % ('SEMUA CEK LOLOS' if fail == 0 else 'ADA %d CEK GAGAL' % fail))
    return 0 if fail == 0 else 1


if __name__ == '__main__':
    sys.exit(main(sys.argv))
