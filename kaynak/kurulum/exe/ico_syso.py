"""eroai.ico -> Go icin Windows kaynak nesnesi (rsrc_windows_amd64.syso): exe'ye ikon gomer."""
import struct, sys

def build(ico_path, out_path):
    d = open(ico_path, "rb").read()
    _, _, n = struct.unpack("<HHH", d[:6])
    imgs = []
    for i in range(n):
        w, h, cc, res, pl, bc, size, off = struct.unpack("<BBBBHHII", d[6 + 16 * i:22 + 16 * i])
        imgs.append((w, h, cc, pl, bc, d[off:off + size]))
    grp = struct.pack("<HHH", 0, 1, n)
    for i, (w, h, cc, pl, bc, data) in enumerate(imgs):
        grp += struct.pack("<BBBBHHIH", w, h, cc, 0, pl or 1, bc, len(data), i + 1)
    # veri blogu: once ikon resimleri, sonra grup
    datas = [m[5] for m in imgs] + [grp]
    # dizin yapisi: root(2 tip) -> tip dizinleri -> ad dizinleri -> dil dizinleri -> veri girisleri
    # Duzen: tum dizinleri ardisik yaz, sonra data entry'ler, sonra veriler.
    types = [(3, list(range(1, n + 1))), (14, [1])]
    # hesapla boyutlari
    def dir_size(k): return 16 + 8 * k
    off = 0
    root_off = 0
    off += dir_size(len(types))
    type_offs = []
    for t, ids in types:
        type_offs.append(off); off += dir_size(len(ids))
    name_offs = {}
    for t, ids in types:
        for i in ids:
            name_offs[(t, i)] = off; off += dir_size(1)
    entry_offs = {}
    for t, ids in types:
        for i in ids:
            entry_offs[(t, i)] = off; off += 16
    data_offs = []
    for dd in datas:
        data_offs.append(off); off += (len(dd) + 3) & ~3
    sec = bytearray(off)
    relocs = []
    def put_dir(o, entries):
        struct.pack_into("<IIHHHH", sec, o, 0, 0, 0, 0, 0, len(entries))
        for k, (idv, target, is_dir) in enumerate(entries):
            struct.pack_into("<II", sec, o + 16 + 8 * k, idv, target | (0x80000000 if is_dir else 0))
    put_dir(root_off, [(t, type_offs[k], True) for k, (t, _) in enumerate(types)])
    for k, (t, ids) in enumerate(types):
        put_dir(type_offs[k], [(i, name_offs[(t, i)], True) for i in ids])
        for i in ids:
            put_dir(name_offs[(t, i)], [(0x409, entry_offs[(t, i)], False)])
    di = 0
    for t, ids in types:
        for i in ids:
            eo = entry_offs[(t, i)]
            struct.pack_into("<IIII", sec, eo, data_offs[di], len(datas[di]), 0, 0)
            relocs.append(eo)
            sec[data_offs[di]:data_offs[di] + len(datas[di])] = datas[di]
            di += 1
    # COFF
    hdr_size = 20 + 40
    raw_off = hdr_size
    reloc_off = raw_off + len(sec)
    sym_off = reloc_off + 10 * len(relocs)
    file_hdr = struct.pack("<HHIIIHH", 0x8664, 1, 0, sym_off, 1, 0, 0)
    sh = struct.pack("<8sIIIIIIHHI", b".rsrc\0\0\0", 0, 0, len(sec), raw_off, reloc_off, 0, len(relocs), 0, 0x40000040)
    rel = b"".join(struct.pack("<IIH", r, 0, 3) for r in relocs)   # ADDR32NB
    sym = struct.pack("<8sIhHBB", b".rsrc\0\0\0", 0, 1, 0, 3, 0)
    open(out_path, "wb").write(file_hdr + sh + bytes(sec) + rel + sym + struct.pack("<I", 4))

if __name__ == "__main__":
    build(sys.argv[1], sys.argv[2])
