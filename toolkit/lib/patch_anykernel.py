#!/usr/bin/env python3
"""patch_anykernel.py - edit anykernel.sh secara bedah (tanpa rewrite total).

Hanya menyentuh baris yang diminta; sisanya dibiarkan apa adanya supaya
tetap kompatibel dengan ak3-core.sh.

  python3 patch_anykernel.py anykernel.sh \
      --device r8q --devicecheck 1 \
      --drop-dtbo --drop-vbmeta \
      --label "Lycaon kernel r8q"
"""
import argparse
import re
import sys


def set_prop(text, key, value):
    pat = re.compile(r'^%s=.*$' % re.escape(key), re.M)
    line = '%s=%s' % (key, value)
    if pat.search(text):
        return pat.sub(line, text, count=1)
    return text.replace('properties() { \'', 'properties() { \'\n' + line, 1)


def set_device(text, devices):
    """device.name1..N = daftar device; baris sisanya dikomentari."""
    lines = text.splitlines()
    out, idx = [], 0
    for ln in lines:
        m = re.match(r'^#?\s*(device\.name\d+)=(.*)$', ln)
        if m:
            if idx < len(devices):
                out.append('device.name%d=%s' % (idx + 1, devices[idx]))
                idx += 1
            else:
                out.append('# %s  (dimatikan: kernel ini untuk %s)'
                           % (m.group(1) + '=' + m.group(2), ','.join(devices)))
        else:
            out.append(ln)
    # kalau jumlah device lebih banyak dari baris yang ada, tambahkan
    while idx < len(devices):
        out.append('device.name%d=%s' % (idx + 1, devices[idx]))
        idx += 1
    return '\n'.join(out) + '\n'


def drop_block(text, image):
    """Hapus blok `if [ -f "$home/<image>" ]; then ... fi`."""
    pat = re.compile(
        r'if \[ -f "\$home/%s" \]; then\n.*?\nfi\n' % re.escape(image), re.S)
    new, n = pat.subn(
        'ui_print " • %s dilewati (tidak ditimpa) • "\n' % image, text)
    return new, n


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('path')
    ap.add_argument('--device', default='r8q',
                    help='satu atau beberapa codename, pisahkan dengan koma')
    ap.add_argument('--devicecheck', default='1', choices=['0', '1'])
    ap.add_argument('--drop-dtbo', action='store_true')
    ap.add_argument('--drop-vbmeta', action='store_true')
    ap.add_argument('--label')
    a = ap.parse_args()

    text = open(a.path, encoding='utf-8').read()
    orig = text
    changes = []

    if a.label:
        text = re.sub(r'^kernel\.string=.*$', 'kernel.string=%s' % a.label,
                      text, count=1, flags=re.M)
        changes.append('kernel.string -> %s' % a.label)

    if a.devicecheck != '0':
        devices = [d.strip() for d in a.device.split(',') if d.strip()]
        text = set_prop(text, 'do.devicecheck', a.devicecheck)
        text = set_device(text, devices)
        changes.append('do.devicecheck=1, device.name=%s' % ','.join(devices))
    else:
        changes.append('devicecheck dibiarkan 0 (BERISIKO)')

    if a.drop_vbmeta:
        text, n = drop_block(text, 'vbmeta.img')
        changes.append('blok dd vbmeta dihapus (n=%d)' % n)

    if a.drop_dtbo:
        text, n = drop_block(text, 'dtbo.img')
        changes.append('blok dd dtbo dihapus (n=%d)' % n)

    if text == orig:
        print('tidak ada perubahan')
        return 0

    open(a.path, 'w', encoding='utf-8').write(text)
    for c in changes:
        print('  -', c)

    # validasi ringan: shell syntax check kalau sh tersedia
    import subprocess
    try:
        subprocess.run(['sh', '-n', a.path], check=True,
                       stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        print('  - syntax anykernel.sh: OK')
    except Exception as e:  # noqa: BLE001
        print('  ! syntax check gagal:', e, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
