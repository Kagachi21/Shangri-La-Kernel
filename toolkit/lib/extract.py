#!/usr/bin/env python3
"""extract.py - bedah Image.gz-dtb / dtb / dtbo tanpa tool eksternal.

Dipakai oleh build.sh & verify.sh. Tidak butuh dependensi selain stdlib.

  python3 extract.py version  <Image.gz-dtb>
  python3 extract.py config   <Image.gz-dtb> [--out file]
  python3 extract.py dtb      <dtb>
  python3 extract.py check    <Image.gz-dtb> ARCH_KONA EROFS_FS ...
"""
import re
import struct
import sys
import zlib


def load_image(path):
    """Return (raw_kernel_image_bytes, trailing_bytes)."""
    data = open(path, 'rb').read()
    if data[:2] != b'\x1f\x8b':
        return data, b''
    dec = zlib.decompressobj(31)
    img = dec.decompress(data)
    return img, dec.unused_data


def find_version(img):
    # UTS_RELEASE paling andal diambil dari literal path firmware:
    #   /lib/firmware/updates/<UTS_RELEASE>
    uts = None
    m = re.search(rb'/lib/firmware/updates/([^\x00]{3,96})', img)
    if m:
        uts = m.group(1).decode('utf8', 'replace')
    if not uts:
        m = re.search(rb'(\d+\.\d+\.\d+[^\x00\n]{0,120})', img)
        uts = m.group(1).decode('utf8', 'replace') if m else None

    banner = re.search(rb'#\d+ SMP[^\x00\n]{0,80}', img)
    compiler = re.search(rb'clang version [0-9][^\x00\)]{0,60}', img)
    host = re.search(rb'\(([A-Za-z0-9._\-]{3,}@[A-Za-z0-9._\-]{3,})\)', img)
    return {
        'uts': uts,
        'banner': banner.group(0).decode('utf8', 'replace') if banner else None,
        'compiler': compiler.group(0).decode('utf8', 'replace') if compiler else None,
        'host': host.group(1).decode('utf8', 'replace') if host else None,
    }


def find_ikconfig(img):
    """Scan for a gzip stream whose payload is a kernel .config."""
    start = 0
    while True:
        i = img.find(b'\x1f\x8b\x08', start)
        if i < 0:
            return None
        try:
            txt = zlib.decompressobj(31).decompress(img[i:i + 1_000_000])
            if txt.startswith(b'#') and b'CONFIG_' in txt[:4000]:
                return txt.decode('utf8', 'replace')
        except zlib.error:
            pass
        start = i + 1


def read_config(path):
    """Ambil teks .config dari file config polos ATAU dari Image kernel.

    Catatan tree ini: kernel/kernel/Makefile:132 menggzip
    `arch/arm64/configs/stock-defconfig`, bukan .config. build.sh r4 menyalin
    .config final ke file itu sebelum kompilasi, jadi IKCONFIG di Image kini
    mengikuti build. Tetap utamakan out/.config bila tersedia.
    """
    with open(path, 'rb') as f:
        head = f.read(4000)
    if head.startswith(b'#') and b'CONFIG_' in head:
        with open(path, 'rb') as f:
            return f.read().decode('utf8', 'replace')
    img, _ = load_image(path)
    return find_ikconfig(img)


def parse_fdt(data, base):
    (magic, _total, off_s, off_str, _rsv, _ver, _lc,
     _bc, size_str, size_s) = struct.unpack('>10I', data[base:base + 40])
    if magic != 0xd00dfeed:
        return None
    s = data[base + off_s: base + off_s + size_s]
    strs = data[base + off_str: base + off_str + size_str]
    nodes, path, cur, i = [], [], None, 0
    while i < len(s):
        tok = struct.unpack('>I', s[i:i + 4])[0]
        i += 4
        if tok == 1:
            e = s.find(b'\x00', i)
            name = s[i:e].decode('utf8', 'replace')
            i = (e + 1 + 3) & ~3
            path.append(name)
            cur = {'path': '/' + '/'.join(p for p in path if p), 'props': {}}
            nodes.append(cur)
        elif tok == 2:
            if path:
                path.pop()
        elif tok == 3:
            ln, no = struct.unpack('>II', s[i:i + 8])
            i += 8
            val = s[i:i + ln]
            i = (i + ln + 3) & ~3
            if cur is not None:
                e = strs.find(b'\x00', no)
                cur['props'][strs[no:e].decode('utf8', 'replace')] = val
        elif tok == 9:
            break
        else:
            break
    return nodes


def dtb_summary(path):
    data = open(path, 'rb').read()
    out = []
    for off in [m.start() for m in re.finditer(b'\xd0\x0d\xfe\xed', data)]:
        nodes = parse_fdt(data, off)
        if not nodes:
            continue
        root = nodes[0]['props']
        model = root.get('model', b'').split(b'\x00')[0].decode('utf8', 'replace')
        msm = root.get('qcom,msm-id', b'')
        mid = struct.unpack('>II', msm[:8]) if len(msm) >= 8 else (0, 0)
        out.append({'offset': off, 'model': model,
                    'msm_id': mid[0], 'soc_rev': mid[1]})
    return out


def config_dict(text):
    d = {}
    for line in text.splitlines():
        if line.startswith('CONFIG_') and '=' in line:
            k, v = line.split('=', 1)
            d[k] = v
    return d


def main(argv):
    if len(argv) < 3:
        print(__doc__)
        return 2
    cmd, path = argv[1], argv[2]

    if cmd == 'version':
        img, _ = load_image(path)
        info = find_version(img)
        print('uts      :', info['uts'])
        print('banner   :', info['banner'])
        print('compiler :', info['compiler'])
        print('host     :', info['host'])
        return 0

    if cmd == 'config':
        txt = read_config(path)
        if not txt:
            print('!! IKCONFIG tidak ditemukan', file=sys.stderr)
            return 1
        if '--out' in argv:
            open(argv[argv.index('--out') + 1], 'w').write(txt)
        else:
            sys.stdout.write(txt)
        return 0

    if cmd == 'dtb':
        for i, b in enumerate(dtb_summary(path)):
            print('blob %d  msm_id=%d soc_rev=0x%x  %s'
                  % (i, b['msm_id'], b['soc_rev'], b['model']))
        return 0

    if cmd == 'scan':
        img, _ = load_image(path)
        hits = {k: img.count(k) for k in (b'KernelSU', b'susfs', b'APatch')}
        print('KernelSU: %d  susfs: %d  APatch: %d'
              % (hits[b'KernelSU'], hits[b'susfs'], hits[b'APatch']))
        return 0

    if cmd == 'check':
        txt = read_config(path)
        if not txt:
            print('!! IKCONFIG tidak ditemukan', file=sys.stderr)
            return 1
        cfg = config_dict(txt)
        bad = 0
        for key in argv[3:]:
            k = 'CONFIG_' + key
            v = cfg.get(k)
            if v is None:
                print('  MISSING  %s' % k)
                bad += 1
            else:
                print('  %-40s = %s' % (k, v))
        return 1 if bad else 0

    print('perintah tidak dikenal:', cmd, file=sys.stderr)
    return 2


if __name__ == '__main__':
    sys.exit(main(sys.argv))
