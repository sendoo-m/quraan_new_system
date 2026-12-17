"""
يبني ملف الترجمة الإنجليزية للوحة الأدمن (locale/en/LC_MESSAGES/django.po و .mo) من القاموس EN.
الموقع يبقى عربيًا؛ الأدمن فقط يُعرض بالإنجليزية (core/middleware.AdminEnglishMiddleware).
التشغيل:  python scripts/build_admin_translations.py
"""
import array
import ast
import os

BASE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(BASE, 'locale', 'en', 'LC_MESSAGES')


def load_map():
    src = open(os.path.join(BASE, 'scripts', 'admin_en_map.py'), encoding='utf-8').read()
    return ast.literal_eval(src.split('=', 1)[1].strip())


def esc(s):
    return s.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')


def write_po(m):
    lines = ['msgid ""', 'msgstr ""', '"Content-Type: text/plain; charset=UTF-8\\n"', '"Language: en\\n"', '']
    for k in sorted(m):
        lines += [f'msgid "{esc(k)}"', f'msgstr "{esc(m[k])}"', '']
    open(os.path.join(OUT, 'django.po'), 'w', encoding='utf-8').write('\n'.join(lines))


def write_mo(m):
    """نفس صيغة GNU msgfmt (مأخوذة من Tools/i18n/msgfmt.py)"""
    m = dict(m)
    m[''] = 'Content-Type: text/plain; charset=UTF-8\nLanguage: en\n'
    keys = sorted(m)
    ids = strs = b''
    offsets = []
    for k in keys:
        kb, vb = k.encode('utf-8'), m[k].encode('utf-8')
        offsets.append((len(ids), len(kb), len(strs), len(vb)))
        ids += kb + b'\0'
        strs += vb + b'\0'
    keystart = 7 * 4 + 16 * len(keys)
    valuestart = keystart + len(ids)
    koffsets, voffsets = [], []
    for o1, l1, o2, l2 in offsets:
        koffsets += [l1, o1 + keystart]
        voffsets += [l2, o2 + valuestart]
    import struct
    out = struct.pack('Iiiiiii', 0x950412de, 0, len(keys), 7 * 4, 7 * 4 + len(keys) * 8, 0, 0)
    out += array.array('i', koffsets + voffsets).tobytes() + ids + strs
    open(os.path.join(OUT, 'django.mo'), 'wb').write(out)


if __name__ == '__main__':
    os.makedirs(OUT, exist_ok=True)
    m = load_map()
    write_po(m)
    write_mo(m)
    print(f'{len(m)} strings → {OUT}')
