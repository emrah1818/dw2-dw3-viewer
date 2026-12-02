"""0.99.5: Digimon Digital Card Battle as import source. Synthetic data only (no game files)."""
import hashlib
import json
import struct
from pathlib import Path

import numpy as np
import pytest

import android_api as api
from dw2studio import dcb_format as F
from dw2studio import dcb, dcb_actions, dw3_actions


# --------------------------------------------------------------------------- synthetic game files
def _omd(verts, quads_kind1, fan_kind0, tex=True):
    """One OMD0 object: a quad strip (kind 1, two quads) and a triangle fan (kind 0, two triangles)."""
    nv = len(verts)
    body = struct.pack('<I', 1) + struct.pack('<I', nv) + b''.join(struct.pack('<hhhh', *v, 0) for v in verts)
    body += struct.pack('<I', 1) + bytes([nv, 128, 128, 128]) + b''.join(struct.pack('<hhhh', 0, 0, -4096, 0) for _ in verts)
    ref = lambda v: struct.pack('<HH', 8 * nv + 4 * v, 8 * v)
    clut, tpage = (480 << 6), 10
    uv = lambda u, w, extra=0: struct.pack('<BBH', u, w, extra)
    a, b_, c, d, e, f = quads_kind1
    body += struct.pack('<I', 0x3C | (1 << 8))                        # one kind-1 (strip) group of quads
    body += struct.pack('<HH', 1, 2)
    body += ref(a) + ref(b_) + ref(c) + ref(d) + uv(0, 0, clut) + uv(15, 0, tpage) + uv(0, 7) + uv(15, 7)
    body += ref(e) + ref(f) + uv(0, 15) + uv(15, 15)
    g, h, i, j = fan_kind0
    body += struct.pack('<I', 0x34 | (1 << 20))                       # one kind-0 (fan) group of triangles
    body += struct.pack('<HH', 1, 2)
    body += ref(g) + ref(h) + ref(i) + uv(0, 0, clut) + uv(8, 0, tpage) + uv(0, 8)
    body += ref(j) + uv(8, 8)
    body += struct.pack('<I', 0)
    head = b'OMD0' + struct.pack('<II', 0, 1) + bytes(20) + struct.pack('<I', 0x24)
    return head + body


def _tim():
    clut = struct.pack('<16H', 0, *([0x7C1F] * 15))                       # index 0 transparent, rest magenta
    image = bytes([0x11] * (8 * 16))                                     # 16 x 16 texels of index 1
    return (struct.pack('<II', 0x10, 8) + struct.pack('<IHHHH', 12 + len(clut), 0, 480, 16, 1) + clut
            + struct.pack('<IHHHH', 12 + len(image), 640, 0, 4, 16) + image)


def _motion(n, keys):
    out = struct.pack('<I', len(keys))
    for frames, rot_y in keys:
        out += struct.pack('<I', frames)
        for j in range(32):
            out += struct.pack('<12h', 0, rot_y if j < n else 0, 0, 0, 0, 0, 0, 0, 4096, 4096, 4096, 0)
    return out


def make_pak():
    verts = [(0, 0, 0), (10, 0, 0), (0, 10, 0), (10, 10, 0), (0, 20, 0), (10, 20, 0)]
    model = bytearray(b'189.tim'.ljust(16, b'\0'))
    model += struct.pack('<I', 2) + bytes([1, 0xFF]).ljust(32, b'\0')
    # node 0 hangs below node 1 (its parent comes later): the source must list parents first
    model += struct.pack('<ihhhh', 1, 0, -20, 0, 0) + struct.pack('<ihhhh', -1, 0, -40, 5, 0)
    for _ in range(2):
        model += _omd(verts, (0, 1, 2, 3, 4, 5), (0, 1, 2, 3))
    out = struct.pack('<hhI', 0, 189, len(model)) + model
    for i in range(8):
        keys = [(4, 0), (6, 1024), (6, 3072)] if i == 0 else [(4, 0), (5, 512)]
        m = _motion(2, keys)
        out += struct.pack('<hhI', 1, i, len(m)) + m
    t = _tim()
    out += struct.pack('<hhI', 5, 3, len(t)) + t
    return out


def make_drv(files):
    """DRV archive: one folder level, 2048-byte sectors (dcb_format.drv_files)."""
    directory = bytearray(2048)
    data = bytearray()
    for i, (name, payload) in enumerate(files.items()):
        stem, ext = name.split('.')
        sec = 1 + len(data) // 2048
        rec = bytes([1]) + ext.encode().ljust(3, b'\0') + struct.pack('<III', sec, len(payload), 0) + stem.encode().ljust(16, b'\0')
        directory[32 * i:32 * i + 32] = rec
        data += payload + bytes(-len(payload) % 2048)
    return bytes(directory + data)


def make_cards():
    out = bytearray(b'0ACD' + struct.pack('<HH', 2, 0))
    for i, (name, model) in enumerate((('Magnamon', 189), ('Testmon', 189))):
        r = bytearray(316)
        r[0] = i; r[3:3 + len(name)] = name.encode()
        struct.pack_into('<H', r, 30, 650)
        for o, attack in zip((38, 66, 94), ('Plasma Shot', 'Plasma Blast', 'Aura Barrier')):
            r[o:o + len(attack)] = attack.encode()
        r[229] = model
        out += r
    return bytes(out)


def dir_record(name, lba, size, directory=False):
    ident = name.encode(); length = 33 + len(ident)
    rec = bytearray(length + (length % 2)); rec[0] = len(rec); struct.pack_into('<I', rec, 2, lba); struct.pack_into('>I', rec, 6, lba)
    struct.pack_into('<I', rec, 10, size); struct.pack_into('>I', rec, 14, size); rec[25] = 2 if directory else 0
    rec[32] = len(ident); rec[33:33 + len(ident)] = ident
    return bytes(rec)


def make_iso(folder, exe='SLUS_013.28', name='dcb.iso'):
    files = {exe: b'PS-X EXE'.ljust(2048, b'\0'), 'B.DRV': make_drv({'CARD2.CDD': make_cards()}),
             'F.DRV': make_drv({'189.PAK': make_pak()})}
    total = 20 + sum((len(d) + 2047) // 2048 for d in files.values()) + 2
    sectors = [bytearray(2048) for _ in range(total)]
    root = dir_record('\x00', 18, 2048, True) + dir_record('\x01', 18, 2048, True)
    lba = 20
    for name, data in files.items():
        root += dir_record(name + ';1', lba, len(data))
        for i in range((len(data) + 2047) // 2048):
            chunk = data[i * 2048:(i + 1) * 2048]; sectors[lba + i][:len(chunk)] = chunk
        lba += (len(data) + 2047) // 2048
    sectors[18][:len(root)] = root
    pvd = sectors[16]; pvd[0] = 1; pvd[1:6] = b'CD001'; pvd[40:72] = b'DCBTEST'.ljust(32)
    pvd[156:190] = dir_record('\x00', 18, 2048, True)[:34].ljust(34, b'\0')
    path = Path(folder) / name; path.write_bytes(b''.join(bytes(s) for s in sectors))
    return path


# --------------------------------------------------------------------------- LZ + Huffman encoder for the test
def compress(tokens, size):
    """TOKENS: ints 0-255 (literal) or ('copy', length 3-18, ring position). One Huffman block."""
    symbols = sorted({t if isinstance(t, int) else 0xFD + t[1] for t in tokens})
    bits, codes = [], {}

    def tree(syms, prefix):
        if len(syms) == 1:
            bits.append('0' + format(syms[0], '09b')); codes[syms[0]] = prefix; return
        bits.append('1'); half = len(syms) // 2
        tree(syms[:half], prefix + '0'); tree(syms[half:], prefix + '1')
    if len(symbols) == 1:
        symbols = symbols + [symbols[0] ^ 1]
    tree(symbols, '')
    stream = format(size >> 16, '016b') + format(size & 0xFFFF, '016b') + ''.join(bits)
    for t in tokens:
        if isinstance(t, int):
            stream += codes[t]
        else:
            stream += codes[0xFD + t[1]] + format(t[2], '012b')
    stream += '0' * (-len(stream) % 8)
    return bytes(int(stream[i:i + 8], 2) for i in range(0, len(stream), 8))


def test_decompress_literals_and_overlapping_copy():
    data = compress([ord('A'), ord('B'), ord('C'), ('copy', 6, 0xFEE)], 9)
    assert F.decompress(data) == b'ABCABCABC'
    with pytest.raises(ValueError):
        F.decompress(data[:3])


def test_model_strips_fans_hierarchy_and_motions():
    m = F.model(make_pak())
    assert [p for p, _ in m['nodes']] == [1, -1]
    faces = m['objects'][0]['faces']
    quads = [[c[0] for c in f['corners']] for f in faces if f['quad']]
    tris = [[c[0] for c in f['corners']] for f in faces if not f['quad']]
    # strip (kind 1): the first continuation replaces slots 2 and 3; fan (kind 0): slot 2 first
    assert quads == [[0, 1, 2, 3], [0, 1, 4, 5]]
    assert tris == [[0, 1, 2], [0, 1, 3]]
    assert faces[1]['corners'][2][2:] == (0, 15)                   # UVs travel with their slot
    assert sorted(m['motions']) == list(range(8)) and m['motions'][0][1][0] == 6
    assert m['tims'] and m['tims'][0]['x'] == 640


def test_sample_loop_is_seamless_and_short_way_round():
    keys = F.model(make_pak())['motions'][0]
    frames = F.sample(keys, True)
    assert len(frames) == 6 + 6 + 4                                # each key reached in its own frame count
    y = [f[0][0][1] for f in frames]
    assert max(abs(b - a) for a, b in zip(y, y[1:] + [y[0] + 4096 * round((y[-1] - y[0]) / 4096)])) < 600
    once = F.sample(F.model(make_pak())['motions'][1], False)
    assert len(once) == 5 + 1 and once[-1][0][0][1] == 512


def test_source_matches_dw3_converter_schema(tmp_path):
    source = dcb.convert(make_pak(), tmp_path, 'Testmon')
    assert [b['parent'] for b in source['bones']] == [-1, 0, 1]     # node 1 (root) first, then node 0
    assert source['bones'][1]['dcb_node'] == 1
    assert len(source['images']) == 1 and (tmp_path / 'tex0.png').is_file() and source['pages'][0] == [10, 480 << 6]
    quad = source['bones'][1]['faces'][0]
    assert quad['indices'] == [0, 1, 3, 2] or quad['indices'] == [0, 2, 3, 1]  # PS1 'Z' order -> fan order
    v = np.asarray(source['bones'][1]['vertices'], float)
    p = v[quad['indices']]
    normal = sum(np.cross(p[i], p[(i + 1) % 4]) for i in range(4))
    assert normal @ np.array([0, 0, -1]) > 0                       # counter-clockwise seen along the normals
    ids = [m['id'] for m in source['motions']]
    assert ids == list(range(1, 9)) and source['motions'][0]['end'] == 'loop' and source['motions'][6]['end'] == 'hold'
    rows = np.asarray(source['motions'][0]['frames'][0], float)
    assert rows.shape == (3, 16) and len(source['motions'][0]['frames']) == 16
    table = dw3_actions.motion_table(source)
    assert table[1]['end'] == 'loop' and table[2]['end'] == 'idle'
    glb = (tmp_path / 'model.glb').read_bytes()
    assert glb[:4] == b'glTF' and b'motion_8' in glb


def test_native_encoding_of_card_battle_source(tmp_path):
    from dw2studio.core.dw3_native import encode_model, encode_animation
    from dw2studio.core.native_anim import parse_anim_file
    from dw2studio.core.native_model import NativeModel
    source = dcb.convert(make_pak(), tmp_path, 'Testmon')
    native, hd, report = encode_model(source, tmp_path, 1., 2)
    assert NativeModel(native).bone_count == 2 and report['triangles'] == 12   # 2 nodes x (2 quads + 2 tris)
    places = [('A', 0), ('F', 0), ('K', 0), ('J', 0)]
    acts = dcb_actions.defaults(source, places, ['Plasma Shot', 'Plasma Blast', 'Aura Barrier'])
    assert acts[('A', 0)]['end'] == 'loop' and acts[('A', 0)]['status'] == 'data'
    assert 'Plasma Shot' in acts[('F', 0)]['reason'] and acts[('F', 0)]['end'] == 'loop'   # then standby
    assert acts[('K', 0)]['segments'][0]['motion'] == 7 and acts[('J', 0)]['status'] == 'open'
    anim = encode_animation(source, {0: acts[('A', 0)], 1: acts[('F', 0)]})
    parsed = parse_anim_file(anim, 2)
    assert len(parsed.clips) == 2 and parsed.clips[0].loop_row == 0


@pytest.fixture
def dcb_open(tmp_path, monkeypatch):
    monkeypatch.setattr(api, 'DW3', None)
    monkeypatch.setattr(api, 'CACHE', tmp_path / 'viewer')
    api.CACHE.mkdir()
    image = make_iso(tmp_path)
    return image, api.open_dcb(str(image))


def test_open_catalog_and_prepare(dcb_open):
    image, info = dcb_open
    assert info['game'] == 'dcb' and len(info['models']) == 1
    m = info['models'][0]
    assert m['digimon'] == 'Magnamon' and m['aliases'] == ['Testmon'] and m['attacks'][0] == 'Plasma Shot'
    assert m['fighter_ids'] == [1, 2] and m['code'] == 'F189' and m['status'] == 'unique'
    r = api.prepare_dw3(0)
    assert Path(r['path']).is_file() and (Path(r['path']).parent / 'native_source.json').is_file()
    assert api.prepare_dw3(0)['path'] == r['path']                 # cached
    assert api.dw3_models()['game'] == 'dcb' and api.dw3_find('magna')[0]['id'] == 0
    with pytest.raises(ValueError, match='Card-Battle'):
        api.open_dcb(str(make_iso(Path(r['path']).parent, 'SLUS_011.93', 'other.iso')))
    assert api.dw3_models()['game'] == 'dcb'                         # the open source stays


def test_field_slot_import_from_card_battle(tmp_path, monkeypatch):
    """The whole DW3 pipeline (plan, apply, editor, project, port mod) with a Card Battle source."""
    from fixtures017 import make_pak as make_dw2
    from test_015_native import source as dw3_source
    from test_native_anim import modeldt
    from dw2studio.core.dw3_native import encode_model, encode_animation
    ids = json.loads((Path(__file__).resolve().parents[1] / 'data/native_file_ids_us.json').read_text())
    src = dw3_source(tmp_path)
    src['motions'][0].update(end='loop', loop_key=1)
    model, _, _ = encode_model(src, tmp_path)
    anim = encode_animation(src, {0: 0, 1: 0}, loops=[0, 1])
    fid = ids['E304QTNK.BIN']
    files = {ids['M304QTNK.BIN']: model, fid: anim,
             3258: modeldt([(304, 'Fieldmon', ids['M304QTNK.BIN'], [fid, 0, 0, fid, fid])])}
    image = make_dw2(tmp_path / 'game', files)
    monkeypatch.setattr(api, 'S', api.State())
    monkeypatch.setattr(api, 'UNDO', []); monkeypatch.setattr(api, 'REDO', [])
    monkeypatch.setattr(api, 'CACHE', tmp_path / 'viewer'); api.CACHE.mkdir()
    monkeypatch.setattr(api, 'DW3', None)
    api.open_image(str(image))
    original = hashlib.sha256(image.read_bytes()).hexdigest()
    api.open_dw3(str(make_iso(tmp_path)))                          # auto-detects the Card Battle disc
    plan = api.dw3_native_plan(0, 304)
    assert plan['game'] == 'dcb' and plan['source_bones'] == 2
    assert any(m['role'] == 'Attacke ⭘' for m in plan['motions'])
    result = api.dw3_native_apply(0, 304, plan['assignments'])
    assert result['files'] == 2
    labels = [e.label for e in api.S.session.edits.values()]
    assert any('Card-Battle-Modell' in label for label in labels)
    assert api.S.dw3_imports[304]['game'] == 'dcb'
    editor = api.anim_editor(304)
    assert editor['game'] == 'dcb' and editor['attacks'][0] == 'Plasma Shot'
    api.anim_apply(304, editor['places'])
    saved = api.save_project('dcb.dw2mod')
    api.open_image(str(image)); api.load_project(saved['path'])
    assert api.S.dw3_imports[304]['game'] == 'dcb'
    port = tmp_path / 'port'; port.mkdir()
    (port / 'dw2_mod_api.json').write_text('{"mod_api":2}')
    assert api.export_port_mod(str(port))['count'] == 2
    assert hashlib.sha256(image.read_bytes()).hexdigest() == original


def test_dw3_job_needs_the_matching_source(dcb_open):
    api.S.dw3_imports = {304: {'source_name': 'M000TEST', 'game': 'dw3', 'assignments': []}}
    with pytest.raises(ValueError, match='DW3-Abbild'):
        api._dw3_job(304)
