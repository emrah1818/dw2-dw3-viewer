"""Digimon Digital Card Battle (PS1, SLUS_013.28): archives, card table and 3D battle models.

Read only. Everything here was taken from the game's own code (SLUS_013.28, USA):
  DRV archive      32-byte directory records: flag (0x80 folder, 1 file), 3-char extension,
                   u32 sector offset (2048 bytes, relative to the folder's start), u32 size,
                   u32 time, 16-char name; a zero flag ends a folder.
  CARD2.CDD        'Digimon card' records of 316 bytes after an 8-byte header (magic '0ACD',
                   u16 count). Name at +3, attack names at +38 / +66 / +94, HP at +30,
                   battle model number (F.DRV/NNN.PAK) at +229.
  F.DRV/NNN.PAK    a battle model: sections (s16 type, s16 id, u32 size, data), the first one
                   (type 0) is the model:
                     +0x00 texture name (16), +0x10 u32 node count N, +0x14 parent bytes (32),
                     +0x34 N x (i32 parent, i16 x, y, z, pad) bind offsets,
                     then one OMD0 object per node (0x80023408 / 0x80023454).
                   type 1 = motion (0x80023094), type 2 = attack script, type 5 = TIM.
  OMD0             +8 object count, objects of 0x18 bytes (bounding box, +0x14 data offset);
                   data: u32 group count, per group: u32 vertex count + SVECTORs, u32 normal
                   block count + per block (u8 count, RGB) + SVECTORs, then primitive sections:
                   u32 header (GPU code | kind-1 group count << 8 | kind-0 group count << 20)
                   followed by groups (u16 strips, u16 polygons per strip), 0 ends the list.
                   A vertex reference is (u16 colour offset = 8*nv + 4*normal, u16 8*vertex)
                   (0x8001f518..0x8001f694). Continuations replace the GPU's vertex slots
                   (0x8001f94c): triangles kind 1 slots 2,0,1,2..., kind 0 slots 2,1,2,1...;
                   quads kind 1 slots (2,3),(0,1)..., kind 0 (2,3),(1,3)...
  motion           LZ+Huffman (0x8001bff8) or raw: u32 key count, per key u32 (frames in the
                   low 16 bits) and 32 slots of 12 x s16: rotation x, y, z (4096 = 360 degrees),
                   pad, translation x, y, z (added to the bind offset), pad, scale x, y, z (4096 = 1),
                   pad. Node matrix = T * RotMatrixYXZ (Ry Rx Rz) * S (0x80021df8).
"""
import struct
import sys

import numpy as np

RECORD = 316
KEY_BYTES = 4 + 32 * 24


# --------------------------------------------------------------------------- archives
def drv_files(data):
    """{'DIR/NAME.EXT': (offset, size)} of a DRV archive (bytes)."""
    out = {}

    def walk(base, prefix, depth):
        if depth > 8:
            raise ValueError('DRV-Verzeichnis zu tief verschachtelt.')
        i = 0
        while True:
            o = base * 2048 + i * 32
            rec = data[o:o + 32]
            if len(rec) < 32 or rec[0] == 0:
                return
            flag = rec[0]
            ext = rec[1:4].split(b'\0')[0].decode('latin1')
            sec, size = struct.unpack_from('<II', rec, 4)
            name = rec[16:32].split(b'\0')[0].decode('latin1')
            if flag & 0x80:
                walk(base + sec, prefix + name + '/', depth + 1)
            else:
                start = (base + sec) * 2048
                if start + size <= len(data):          # the game ships a few dangling records
                    out[f'{prefix}{name}.{ext}'.upper()] = (start, size)
            i += 1
            if i > 4096:
                raise ValueError('DRV-Verzeichnis zu groß.')
    walk(0, '', 0)
    return out


def cards(data):
    """Digimon cards of CARD2.CDD: [{'card', 'name', 'hp', 'model', 'attacks'}]."""
    if data[:4] != b'0ACD':
        raise ValueError('CARD2.CDD hat ein unbekanntes Format.')
    count = struct.unpack_from('<H', data, 4)[0]
    out = []
    for i in range(count):
        r = data[8 + RECORD * i: 8 + RECORD * (i + 1)]
        if len(r) < RECORD or r[2] != 0:
            continue
        name = r[3:23].split(b'\0')[0].decode('latin1').split(' *')[0].strip()
        hp = struct.unpack_from('<H', r, 30)[0]
        if not name or not hp:
            continue
        attacks = [r[o:o + 22].split(b'\0')[0].decode('latin1').strip() for o in (38, 66, 94)]
        out.append({'card': i, 'name': name, 'hp': hp, 'model': r[229], 'attacks': attacks})
    return out


# --------------------------------------------------------------------------- LZ + Huffman (0x8001bff8)
class _Bits:
    def __init__(self, data):
        self.d, self.p, self.left, self.cur = data, 0, 0, 0

    def read(self, n):
        r = 0
        while self.left < n:
            n -= self.left
            r |= (self.cur & ((1 << self.left) - 1)) << n
            if self.p >= len(self.d):
                raise ValueError('Komprimierte Bewegungsdaten sind abgeschnitten.')
            self.cur = self.d[self.p]; self.p += 1; self.left = 8
        self.left -= n
        return r | ((self.cur >> self.left) & ((1 << n) - 1))


def decompress(data, limit=1 << 22):
    bits = _Bits(data)
    size = (bits.read(16) << 16) | bits.read(16)
    if size > limit:
        raise ValueError('Bewegungsdaten zu groß.')
    left, right, out = {}, {}, bytearray()
    ring, pos = bytearray(0x1000), 0xFEE
    counter = [0]

    def tree():
        # iterative pre-order: internal node = bit 1, leaf = bit 0 + 9-bit symbol
        stack, root = [], None
        def attach(value):
            nonlocal root
            while stack:
                node, side = stack[-1]
                if side == 0:
                    left[node] = value; stack[-1] = (node, 1); return
                right[node] = value; stack.pop(); value = node
            root = value
        while True:
            if bits.read(1):
                n = counter[0]; counter[0] += 1
                if n >= 0x21F:
                    raise ValueError('Ungültiger Huffman-Baum.')
                stack.append((n, 0))
                continue
            attach(bits.read(9))
            if root is not None and not stack:
                return root
    done = 0x1000
    root = 0
    while len(out) < size:
        if done == 0x1000:
            left.clear(); right.clear(); counter[0] = 0x110
            root = tree(); done = 0
        s = root
        while s >= 0x110:
            s = (right if bits.read(1) else left)[s]
        done += 1
        if s < 0x100:
            out.append(s); ring[pos] = s; pos = (pos + 1) & 0xFFF
        else:
            at = bits.read(12)
            for i in range(s - 0xFD):
                c = ring[(at + i) & 0xFFF]
                out.append(c); ring[pos] = c; pos = (pos + 1) & 0xFFF
    return bytes(out[:size])


# --------------------------------------------------------------------------- model
GPU_QUAD, GPU_TEX, GPU_SEMI = 8, 4, 2


def _group(d, p):
    nv = struct.unpack_from('<I', d, p)[0]; p += 4
    if nv > 4096:
        raise ValueError('OMD0: zu viele Vertices.')
    verts = [struct.unpack_from('<hhh', d, p + 8 * i) for i in range(nv)]; p += 8 * nv
    blocks = struct.unpack_from('<I', d, p)[0]; p += 4
    if blocks > 256:
        raise ValueError('OMD0: zu viele Normalenblöcke.')
    normals, colours = [], []
    for _ in range(blocks):
        count, col = d[p], tuple(d[p + 1:p + 4]); p += 4
        for i in range(count):
            normals.append(struct.unpack_from('<hhh', d, p)); colours.append(col); p += 8
    base = 8 * nv
    faces = []
    while True:
        head = struct.unpack_from('<I', d, p)[0]; p += 4
        if head == 0:
            break
        code = head & 0xFF
        if code & 0xE0 != 0x20:
            raise ValueError(f'OMD0: unbekannter Polygontyp {code:#x}.')
        quad, tex = bool(code & GPU_QUAD), bool(code & GPU_TEX)
        k, add = (4, 2) if quad else (3, 1)
        for kind, groups in ((0, head >> 20), (1, (head >> 8) & 0xFFF)):
            for _ in range(groups):
                strips, per = struct.unpack_from('<HH', d, p); p += 4
                for _ in range(strips):
                    refs = [struct.unpack_from('<HH', d, p + 4 * i) for i in range(k)]; p += 4 * k
                    uvs = [(0, 0, 0)] * k
                    if tex:
                        uvs = [struct.unpack_from('<BBH', d, p + 4 * i) for i in range(k)]; p += 4 * k
                    clut, tpage = (uvs[0][2], uvs[1][2]) if tex else (0, 0)

                    def corner(r, uv):
                        return ((r[1] // 8), (r[0] - base) // 4, uv[0], uv[1])
                    slots = [corner(refs[i], uvs[i]) for i in range(k)]
                    polys = [list(slots)]
                    for j in range(per - 1):
                        rs = [struct.unpack_from('<HH', d, p + 4 * i) for i in range(add)]; p += 4 * add
                        us = [(0, 0, 0)] * add
                        if tex:
                            us = [struct.unpack_from('<BBH', d, p + 4 * i) for i in range(add)]; p += 4 * add
                        new = [corner(rs[i], us[i]) for i in range(add)]
                        if quad:
                            places = ((2, 3), (0, 1))[j % 2] if kind else ((2, 3), (1, 3))[j % 2]
                            slots[places[0]], slots[places[1]] = new
                        else:
                            slots[(2, 0, 1)[j % 3] if kind else (2, 1)[j % 2]] = new[0]
                        polys.append(list(slots))
                    for pl in polys:
                        faces.append({'corners': pl, 'quad': quad, 'tex': tex, 'semi': bool(code & GPU_SEMI),
                                      'clut': clut, 'tpage': tpage})
    return verts, normals, colours, faces, p


def _omd(d, o):
    if d[o:o + 4] != b'OMD0':
        raise ValueError('OMD0-Kennung fehlt.')
    objects = struct.unpack_from('<I', d, o + 8)[0]
    if not 1 <= objects <= 16:
        raise ValueError('OMD0: ungültige Objektanzahl.')
    verts, normals, colours, faces, end = [], [], [], [], o
    for obj in range(objects):
        p = o + struct.unpack_from('<I', d, o + 0x0C + 0x18 * obj + 0x14)[0]
        groups = struct.unpack_from('<I', d, p)[0]; p += 4
        if groups > 64:
            raise ValueError('OMD0: zu viele Gruppen.')
        for _ in range(groups):
            v, n, c, f, p = _group(d, p)
            vo, no = len(verts), len(normals)
            for face in f:
                face['corners'] = [(a + vo, b + no, u, w) for a, b, u, w in face['corners']]
            verts += v; normals += n; colours += c; faces += f
        end = max(end, p)
    for face in faces:
        if any(not 0 <= c[0] < len(verts) for c in face['corners']):
            raise ValueError('OMD0: Vertexverweis außerhalb des Objekts.')
    return {'vertices': verts, 'normals': normals, 'colours': colours, 'faces': faces}, end


def sections(d, o):
    out = []
    while o + 8 <= len(d):
        t, i, s = struct.unpack_from('<hhI', d, o)
        if t < 0 or s > len(d) - o - 8:
            break
        out.append((t, i, o + 8, s)); o += 8 + s
    return out


def tim(data):
    flag = struct.unpack_from('<I', data, 4)[0]
    if data[:4] != b'\x10\0\0\0':
        raise ValueError('TIM-Kennung fehlt.')
    o, clut = 8, None
    if flag & 8:
        size, x, y, w, h = struct.unpack_from('<IHHHH', data, o)
        clut = (x, y, np.frombuffer(data, '<u2', w * h, o + 12).reshape(h, w)); o += size
    size, x, y, w, h = struct.unpack_from('<IHHHH', data, o)
    return {'x': x, 'y': y, 'pixels': np.frombuffer(data, '<u2', w * h, o + 12).reshape(h, w), 'clut': clut}


def motion(data, nodes):
    raw = data
    if len(data) >= 8:
        count = struct.unpack_from('<I', data, 0)[0]
        if 4 + count * KEY_BYTES != len(data):
            raw = decompress(data)
    count = struct.unpack_from('<I', raw, 0)[0]
    if count == 0:
        return []
    if not 1 <= count <= 1024 or 4 + count * KEY_BYTES > len(raw):
        raise ValueError('Ungültige Bewegungsdaten.')
    keys = []
    for k in range(count):
        o = 4 + k * KEY_BYTES
        frames = struct.unpack_from('<I', raw, o)[0] & 0xFFFF
        slots = []
        for j in range(nodes):
            v = struct.unpack_from('<12h', raw, o + 4 + 24 * j)
            slots.append((v[0:3], v[4:7], v[8:11]))
        keys.append((frames, slots))
    return keys


def model(data):
    """A battle model PAK: {'nodes': [(parent, (x, y, z))], 'objects', 'motions': {id: keys},
    'tims', 'scripts': ids}."""
    secs = sections(data, 0)
    if not secs or secs[0][0] != 0:
        raise ValueError('Kein DCB-Kampfmodell.')
    _, _, mo, msize = secs[0]
    d = data[mo:mo + msize]
    n = struct.unpack_from('<I', d, 0x10)[0]
    if not 1 <= n <= 32:
        raise ValueError('DCB-Modell: ungültige Knotenanzahl.')
    nodes = []
    for i in range(n):
        parent, x, y, z = struct.unpack_from('<ihhh', d, 0x34 + 12 * i)
        if not (parent == -1 or 0 <= parent < n) or parent == i:
            raise ValueError('DCB-Modell: ungültige Hierarchie.')
        nodes.append((parent, (x, y, z)))
    o = 0x34 + 12 * n
    objects = []
    for i in range(n):
        obj, o = _omd(d, o)
        objects.append(obj)
    motions, tims, scripts = {}, [], []
    for t, i, p, s in secs[1:]:
        if t == 1 and s >= 8:
            keys = motion(data[p:p + s], n)
            if keys:
                motions[i] = keys
        elif t == 5:
            tims.append(tim(data[p:p + s]))
        elif t == 2:
            scripts.append(i)
    # a parent cycle would make every later step loop
    for i in range(n):
        seen, j = set(), i
        while j >= 0:
            if j in seen:
                raise ValueError('DCB-Modell: zyklische Hierarchie.')
            seen.add(j); j = nodes[j][0]
    return {'nodes': nodes, 'objects': objects, 'motions': motions, 'tims': tims, 'scripts': scripts}


# --------------------------------------------------------------------------- textures
class Vram:
    def __init__(self, tims):
        self.m = np.zeros((512, 1024), np.uint16)
        for t in tims:
            h, w = t['pixels'].shape
            self.m[t['y']:t['y'] + h, t['x']:t['x'] + w] = t['pixels'][:512 - t['y'], :1024 - t['x']]
            if t['clut'] is not None:
                x, y, c = t['clut']
                self.m[y:y + c.shape[0], x:x + c.shape[1]] = c[:512 - y, :1024 - x]

    def page(self, tpage, clut):
        """256 x 256 RGBA picture of texture page TPAGE seen through CLUT (as the GPU samples it)."""
        tx, ty, mode = (tpage & 15) * 64, ((tpage >> 4) & 1) * 256, (tpage >> 7) & 3
        cx, cy = (clut & 0x3F) * 16, (clut >> 6) & 0x1FF
        rows = self.m[ty:ty + 256]
        u = np.arange(256)
        if mode == 0:
            words = rows[:, np.minimum(tx + u // 4, 1023)]
            idx = (words >> ((u % 4) * 4)) & 15
            colour = self.m[cy, np.minimum(cx + idx, 1023)]
        elif mode == 1:
            words = rows[:, np.minimum(tx + u // 2, 1023)]
            idx = (words >> ((u % 2) * 8)) & 255
            colour = self.m[cy, np.minimum(cx + idx, 1023)]
        else:
            colour = rows[:, np.minimum(tx + u, 1023)]
        if colour.shape[0] < 256:
            colour = np.vstack([colour, np.zeros((256 - colour.shape[0], 256), np.uint16)])
        return rgba(colour)


def rgba(c):
    c = c.astype(np.uint32)
    r, g, b = (c & 31) << 3, ((c >> 5) & 31) << 3, ((c >> 10) & 31) << 3
    out = np.stack([r | r >> 5, g | g >> 5, b | b >> 5, np.where(c == 0, 0, 255)], -1)
    return out.astype(np.uint8)


# --------------------------------------------------------------------------- poses
K = 2 * np.pi / 4096


def local_matrix(bind, rot, tra, sca):
    a, b, c = (x * K for x in rot)
    ca, sa, cb, sb, cc, sc = np.cos(a), np.sin(a), np.cos(b), np.sin(b), np.cos(c), np.sin(c)
    rx = np.array([[1, 0, 0], [0, ca, -sa], [0, sa, ca]])
    ry = np.array([[cb, 0, sb], [0, 1, 0], [-sb, 0, cb]])
    rz = np.array([[cc, -sc, 0], [sc, cc, 0], [0, 0, 1]])
    m = np.eye(4)
    # a scale of 0 (motion 7 grows from nothing) would make the matrix singular: keep 1/4096
    sca = np.where(np.abs(np.asarray(sca, float)) < 1, 1., np.asarray(sca, float))
    m[:3, :3] = ry @ rx @ rz @ np.diag(sca / 4096.)
    m[:3, 3] = np.asarray(bind, float) + np.asarray(tra, float)
    return m


def sample(keys, loop):
    """Per game frame (30 per second) the (rotation, translation, scale) of every node.

    The duration of key i is the number of frames the game takes to reach it (key 0's is the blend
    in from the motion before); between keys a Catmull-Rom curve as smooth as the game's quadratic
    stepping (0x80021aa8). Rotations take the short way round. LOOP: the last key leads back to key 0
    and the returned frames end just before key 0 again, so repeating them has no seam."""
    n = len(keys)
    R = np.array([[s[0] for s in k[1]] for k in keys], float)
    T = np.array([[s[1] for s in k[1]] for k in keys], float)
    S = np.array([[s[2] for s in k[1]] for k in keys], float)
    for i in range(1, n):
        R[i] = R[i - 1] + (R[i] - R[i - 1] + 2048) % 4096 - 2048
    wrap = 0.
    if loop:
        wrap = R[-1] + (R[0] - R[-1] + 2048) % 4096 - 2048 - R[0]
    dur = [max(1, k[0]) for k in keys]

    def at(A, i):
        if not loop:
            return A[min(max(i, 0), n - 1)]
        q, r = divmod(i, n)
        return A[r] + (q * wrap if A is R else 0)
    frames = []
    for k in range(n if loop else n - 1):
        steps = dur[(k + 1) % n]
        for f in range(steps):
            t = f / steps
            pose = []
            for A in (R, T, S):
                p0, p1, p2, p3 = at(A, k - 1), at(A, k), at(A, k + 1), at(A, k + 2)
                pose.append(0.5 * (2 * p1 + (p2 - p0) * t + (2 * p0 - 5 * p1 + 4 * p2 - p3) * t * t
                                   + (3 * p1 - p0 - 3 * p2 + p3) * t ** 3))
            frames.append(pose)
    if not loop or not frames:
        frames.append([R[-1], T[-1], S[-1]])
    return frames


if __name__ == '__main__':  # pragma: no cover - manual check: python -m dw2studio.dcb_format F.PAK
    m = model(open(sys.argv[1], 'rb').read())
    print(len(m['nodes']), 'nodes', sum(len(o['faces']) for o in m['objects']), 'polygons',
          {k: len(v) for k, v in m['motions'].items()}, 'motions')
