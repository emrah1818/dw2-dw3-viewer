"""Digimon Digital Card Battle (USA, SLUS_013.28) as a second import source next to DW3.

DcbDisc offers the interface of dw3.Dw3Disc (path, entries, cache, catalog, save_thumb, prepare),
so the existing import page, the batch import, the animation editor and 'Größe ändern' work with
it unchanged. prepare() writes, without any external converter:
  native_source.json  same schema as the DW3 converter (bones, faces, images, motions as 30 fps
                      local matrices), consumed by dw3_native.encode_model / encode_animation
  tex<i>.png          one picture per texture page + palette the model uses
  model.glb           skinned preview with every DCB motion for the 3D viewer
Nothing of the game is written anywhere but the user's local cache.
"""
from dataclasses import dataclass
import hashlib
import io
import json
import shutil
import struct
import tempfile
from pathlib import Path

import numpy as np

from .core.disc import Disc
from . import dcb_format as F

GAME = 'dcb'
GAME_NAME = 'Digimon Digital Card Battle'
FORMAT = 'dcb-source-v1'
# DCB motion index -> role (from the motions themselves: idle loops, the three attacks are the
# card's circle / triangle / cross, 6 ends lying on the ground, 7 grows in from scale 0)
MOTION_ROLES = {0: 'Standby', 1: 'Attacke ⭘', 2: 'Attacke △', 3: 'Attacke ✕', 4: 'Treffer',
                5: 'Abgang (Bedeutung unsicher)', 6: 'Niederlage', 7: 'Erscheinen'}
MOTION_END = {0: 'loop', 6: 'hold'}           # all others blend back into standby
C = np.diag([1., -1., -1.])                   # PS1 -> glTF (Y up), as the DW3 viewer models


@dataclass
class DcbEntry:
    path: str
    model: int
    card: int | None


def is_dcb(path):
    disc = Disc(path)
    try:
        return any(e.path.upper().rstrip(';1').endswith('SLUS_013.28') for e in disc.entries)
    finally:
        disc.close()


class DcbDisc:
    game = GAME
    game_name = GAME_NAME

    def __init__(self, path, cache):
        disc = Disc(path)
        try:
            names = {Path(e.path).name.upper().split(';')[0]: e for e in disc.entries if not e.directory}
            if 'SLUS_013.28' not in names:
                raise ValueError('Digimon Digital Card Battle (USA, SLUS_013.28) erforderlich.')
            for need in ('B.DRV', 'F.DRV'):
                if need not in names:
                    raise ValueError(f'{need} fehlt im Card-Battle-Abbild.')
            self.path = disc.path.resolve()
            st = self.path.stat()
            self.stamp = (st.st_size, st.st_mtime_ns)
            self.key = hashlib.sha256(f'{FORMAT}:{self.path}:{self.stamp}'.encode()).hexdigest()
            self.cache = Path(cache) / 'dcb' / self.key
            self.cache.mkdir(parents=True, exist_ok=True)
            self._f = names['F.DRV']
            b = names['B.DRV']
            bdata = disc.read(b.lba, b.size)
            bfiles = F.drv_files(bdata)
            card_file = next((k for k in bfiles if k.endswith('CARD2.CDD')), None)
            if card_file is None:
                raise ValueError('Kartentabelle CARD2.CDD fehlt.')
            o, s = bfiles[card_file]
            self.cards = F.cards(bdata[o:o + s])
            fdata = disc.read(self._f.lba, self._f.size)
            self._files = {k: v for k, v in F.drv_files(fdata).items() if k[:3].isdigit() and k.endswith('.PAK')}
        finally:
            disc.close()
        models = {int(k[:3]): k for k in self._files}
        entries, seen = [], {}
        for c in self.cards:
            if c['model'] in models and c['model'] not in seen:
                seen[c['model']] = len(entries)
                entries.append(DcbEntry(models[c['model']], c['model'], c['card']))
        for number in sorted(set(models) - set(seen)):
            entries.append(DcbEntry(models[number], number, None))
        self.entries = entries
        self.names = {'version': 1, 'source': 'CARD2.CDD (Kartentabelle des Spiels)', 'note': None}

    # ------------------------------------------------------------------ listing
    def card_of(self, i):
        e = self.entries[i]
        return [c for c in self.cards if c['model'] == e.model]

    def catalog(self):
        out = []
        for i, e in enumerate(self.entries):
            cards = self.card_of(i)
            first = cards[0] if cards else None
            name = first['name'] if first else f'Sondermodell {e.model:03d}'
            item = {'id': i, 'name': f'DCB{e.model:03d}', 'size': self._files[e.path][1], 'game': GAME,
                    'digimon': name, 'code': f'F{e.model:03d}', 'file': e.path, 'file_number': e.model,
                    'fighter_ids': [c['card'] + 1 for c in cards], 'name_index': first['card'] if first else None,
                    'aliases': [c['name'] for c in cards[1:]],
                    'attacks': first['attacks'] if first else [],
                    'variant': '' if first else 'Sondermodell ohne Karte',
                    'status': 'unique' if first else 'special',
                    'status_text': (f'Karte #{first["card"] + 1:03d}' if first else 'Kein Kartenname (Film-/Bossmodell)')}
            thumb = self.cache / 'thumbs' / f'{i}.png'
            if thumb.is_file():
                item['thumb'] = thumb.relative_to(self.cache.parents[1]).as_posix() + f'?v={thumb.stat().st_mtime_ns}'
            out.append(item)
        return out

    def save_thumb(self, identifier, png):
        if type(identifier) is not int or not 0 <= identifier < len(self.entries):
            raise ValueError('Unbekanntes Card-Battle-Modell')
        if not png.startswith(b'\x89PNG\r\n\x1a\n') or len(png) > 256 * 1024:
            raise ValueError('Vorschaubild muss ein PNG bis 256 KB sein.')
        folder = self.cache / 'thumbs'
        folder.mkdir(parents=True, exist_ok=True)
        tmp = folder / f'{identifier}.tmp'
        tmp.write_bytes(png)
        tmp.replace(folder / f'{identifier}.png')
        return True

    def read_model(self, identifier):
        st = self.path.stat()
        if (st.st_size, st.st_mtime_ns) != self.stamp:
            raise ValueError('Card-Battle-Abbild wurde verändert. Bitte erneut öffnen.')
        e = self.entries[identifier]
        o, s = self._files[e.path]
        disc = Disc(self.path)
        try:
            return disc.read(self._f.lba, o + s)[o:o + s]
        finally:
            disc.close()

    def prepare(self, identifier):
        if type(identifier) is not int or not 0 <= identifier < len(self.entries):
            raise ValueError('Unbekanntes Card-Battle-Modell')
        target = self.cache / f'model_{identifier:04d}'
        result = target / 'model.glb'
        if not (result.is_file() and (target / 'native_source.json').is_file()):
            with tempfile.TemporaryDirectory(prefix='dcb-', dir=self.cache) as tmp:
                out = Path(tmp) / 'out'
                out.mkdir()
                convert(self.read_model(identifier), out, name=self.catalog()[identifier]['digimon'])
                shutil.rmtree(target, ignore_errors=True)
                out.rename(target)
        cat = self.catalog()[identifier]
        return {'path': str(result), 'name': cat['name'], 'digimon': cat['digimon'],
                'url': result.relative_to(self.cache.parents[1]).as_posix()}


# --------------------------------------------------------------------------- conversion
def _polygon(face):
    """Corner order for a fan (0, i, i + 1): PS1 quads are drawn as 0-1-2 / 1-3-2 (a 'Z')."""
    c = face['corners']
    return [c[0], c[1], c[3], c[2]] if face['quad'] else list(c)


def _orient(poly, verts, normals):
    """Counter-clockwise seen from outside (the DW3 source convention): by the vertex normals,
    or for unlit parts by the direction from the part's centre."""
    p = verts[[q[0] for q in poly]]
    n = np.zeros(3)
    for i in range(len(p)):
        a, b = p[i], p[(i + 1) % len(p)]
        n += np.cross(a, b)
    ref = np.zeros(3)
    if len(normals):
        for q in poly:
            if 0 <= q[1] < len(normals):
                ref += normals[q[1]]
    if not ref.any():
        ref = p.mean(0) - verts.mean(0)
    if float(n @ ref) < 0:
        poly = [poly[0]] + poly[1:][::-1]
    return poly


def build_source(m):
    """native_source.json (DW3 converter schema) and the page pictures of a parsed DCB model."""
    from PIL import Image
    vram = F.Vram(m['tims'])
    pages, images, keys = [], [], {}
    swatches = {}
    nodes = m['nodes']
    # the DW3 schema lists a parent before its children: depth-first order of the DCB nodes
    order = []
    def visit(i):
        order.append(i)
        for j, (p, _) in enumerate(nodes):
            if p == i:
                visit(j)
    for i, (p, _) in enumerate(nodes):
        if p < 0:
            visit(i)
    new = {old: k + 1 for k, old in enumerate(order)}
    bones = [{'parent': -1, 'vertices': [], 'faces': []}]
    for i in order:
        parent, obj = nodes[i][0], m['objects'][i]
        verts = np.asarray(obj['vertices'], float).reshape(-1, 3)
        normals = np.asarray(obj['normals'], float).reshape(-1, 3)
        faces = []
        for face in obj['faces']:
            poly = _orient(_polygon(face), verts, normals)
            if len({q[0] for q in poly}) < 3:
                continue                                   # degenerate (9 of 98 000 on the disc)
            if face['tex']:
                key = (face['tpage'] & 0x19F, face['clut'])
                if key not in keys:
                    keys[key] = len(images)
                    images.append(Image.fromarray(vram.page(face['tpage'], face['clut']), 'RGBA'))
                    pages.append([key[0], key[1]])
                img, uv = keys[key], [[q[2], q[3]] for q in poly]
            else:
                col = tuple(obj['colours'][poly[0][1]]) if obj['colours'] and 0 <= poly[0][1] < len(obj['colours']) else (128, 128, 128)
                if col not in swatches:
                    swatches[col] = len(images)
                    images.append(Image.new('RGBA', (8, 8), (*col, 255)))
                    pages.append([-1, -1])
                img, uv = swatches[col], [[4, 4] for _ in poly]
            abr = (((face['tpage'] >> 5) & 3) + 1) if face['semi'] else 0
            faces.append({'image': img, 'abr': abr, 'indices': [q[0] for q in poly], 'uv': uv})
        bones.append({'parent': new[parent] if parent >= 0 else 0, 'dcb_node': i, 'vertices': verts.tolist(), 'faces': faces})
    if not images:
        raise ValueError('Card-Battle-Modell ohne Polygone.')
    if len(images) > 64:
        raise ValueError('Card-Battle-Modell mit mehr als 64 Texturseiten.')
    motions = []
    for index in sorted(m['motions']):
        keys_ = m['motions'][index]
        end = MOTION_END.get(index, 'idle') if len(m['motions']) > 1 else 'loop'
        frames = []
        for rot, tra, sca in F.sample(keys_, end == 'loop'):
            row = [np.eye(4).T.ravel().tolist()]
            for b in order:
                row.append(F.local_matrix(nodes[b][1], rot[b], tra[b], sca[b]).T.ravel().tolist())
            frames.append(row)
        motions.append({'id': index + 1, 'dcb_motion': index, 'role': MOTION_ROLES.get(index, f'Bewegung {index}'),
                        'end': end, 'loop_key': 1 if end == 'loop' else -1, 'lead_blend': 0,
                        'keys': len(keys_), 'frames': frames})
    if not motions:
        raise ValueError('Card-Battle-Modell ohne Bewegungen.')
    source = {'format': 1, 'fps': 30, 'game': GAME, 'bones': bones,
              'images': [f'tex{i}.png' for i in range(len(images))], 'pages': pages, 'tex_origin': [0, 0],
              'motions': motions}
    return source, images


def convert(pak, out, name='DCB'):
    m = F.model(pak)
    source, images = build_source(m)
    out = Path(out)
    for i, image in enumerate(images):
        image.save(out / f'tex{i}.png')
    (out / 'native_source.json').write_text(json.dumps(source, separators=(',', ':')), encoding='utf-8')
    (out / 'model.glb').write_bytes(preview_glb(source, images, name))
    return source


# --------------------------------------------------------------------------- preview GLB
def _quat(R):
    t = np.trace(R)
    if t > 0:
        s = np.sqrt(t + 1) * 2; q = [(R[2, 1] - R[1, 2]) / s, (R[0, 2] - R[2, 0]) / s, (R[1, 0] - R[0, 1]) / s, s / 4]
    elif R[0, 0] > R[1, 1] and R[0, 0] > R[2, 2]:
        s = np.sqrt(1 + R[0, 0] - R[1, 1] - R[2, 2]) * 2; q = [s / 4, (R[0, 1] + R[1, 0]) / s, (R[0, 2] + R[2, 0]) / s, (R[2, 1] - R[1, 2]) / s]
    elif R[1, 1] > R[2, 2]:
        s = np.sqrt(1 + R[1, 1] - R[0, 0] - R[2, 2]) * 2; q = [(R[0, 1] + R[1, 0]) / s, s / 4, (R[1, 2] + R[2, 1]) / s, (R[0, 2] - R[2, 0]) / s]
    else:
        s = np.sqrt(1 + R[2, 2] - R[0, 0] - R[1, 1]) * 2; q = [(R[0, 2] + R[2, 0]) / s, (R[1, 2] + R[2, 1]) / s, s / 4, (R[1, 0] - R[0, 1]) / s]
    q = np.asarray(q); return q / np.linalg.norm(q)


def _decompose(M):
    t = M[:3, 3].copy()
    s = np.linalg.norm(M[:3, :3], axis=0)
    R = M[:3, :3] / np.where(s > 1e-9, s, 1)
    if np.linalg.det(R) < 0:
        s[0] = -s[0]; R[:, 0] = -R[:, 0]
    return t, _quat(R), s


def preview_glb(source, images, name):
    """Skinned GLB (one atlas, every motion) for the viewer. Rigid: each vertex 100 % on its bone."""
    from PIL import Image
    bones = source['bones']
    n = len(bones)
    # atlas: pictures side by side in rows of at most 1024
    sizes = [im.size for im in images]
    W = 1024 if sum(w for w, _ in sizes) > 1024 else max(16, 1 << (sum(w for w, _ in sizes) - 1).bit_length())
    x = y = rh = 0
    offs = []
    for w, h in sizes:
        if x + w > W:
            x, y, rh = 0, y + rh, 0
        offs.append((x, y)); x += w; rh = max(rh, h)
    H = max(16, 1 << (y + rh - 1).bit_length())
    atlas = Image.new('RGBA', (W, H), (0, 0, 0, 0))
    for im, o in zip(images, offs):
        atlas.paste(im, o)
    first = np.asarray(source['motions'][0]['frames'][0], float).reshape(n, 4, 4).transpose(0, 2, 1)
    world = []
    for i, b in enumerate(bones):
        world.append(first[i] if b['parent'] < 0 else world[b['parent']] @ first[i])
    P, UV, J, I = [], [], [], []
    for i, b in enumerate(bones):
        V = np.asarray(b['vertices'], float).reshape(-1, 3)
        for f in b['faces']:
            ox, oy = offs[f['image']]
            idx = f['indices']
            for k in range(1, len(idx) - 1):
                for c in (0, k, k + 1):
                    p = world[i] @ np.r_[V[idx[c]], 1]
                    P.append(C @ p[:3]); J.append(i)
                    u, v = f['uv'][c]
                    UV.append(((ox + u + .5) / W, (oy + v + .5) / H)); I.append(len(I))
    P = np.asarray(P, np.float32); UV = np.asarray(UV, np.float32)
    JN = np.zeros((len(P), 4), np.uint16); JN[:, 0] = J
    WT = np.zeros((len(P), 4), np.float32); WT[:, 0] = 1
    IDX = np.asarray(I, np.uint32)
    conv = [np.block([[C @ M[:3, :3] @ C, (C @ M[:3, 3])[:, None]], [np.zeros((1, 3)), np.ones((1, 1))]]) for M in world]
    IBM = np.asarray([np.linalg.inv(M).T.ravel() for M in conv], np.float32)
    buf, views, accs = bytearray(), [], []

    def add(arr, typ, comp=5126, target=None, mm=False):
        while len(buf) % 4:
            buf.append(0)
        b = np.ascontiguousarray(arr).tobytes(); views.append({'buffer': 0, 'byteOffset': len(buf), 'byteLength': len(b)})
        if target:
            views[-1]['target'] = target
        buf.extend(b)
        a = {'bufferView': len(views) - 1, 'componentType': comp, 'count': int(arr.shape[0]), 'type': typ}
        if mm:
            flat = arr.reshape(arr.shape[0], -1)
            a['min'] = [float(v) for v in flat.min(0)]; a['max'] = [float(v) for v in flat.max(0)]
        accs.append(a); return len(accs) - 1
    attrs = {'POSITION': add(P, 'VEC3', target=34962, mm=True), 'TEXCOORD_0': add(UV, 'VEC2', target=34962),
             'JOINTS_0': add(JN, 'VEC4', 5123, 34962), 'WEIGHTS_0': add(WT, 'VEC4', target=34962)}
    ind = add(IDX, 'SCALAR', 5125, 34963)
    ibm = add(IBM, 'MAT4')
    nodes = []
    local0 = [np.linalg.inv(conv[b['parent']]) @ conv[i] if b['parent'] >= 0 else conv[i] for i, b in enumerate(bones)]
    for i, b in enumerate(bones):
        t, q, s = _decompose(local0[i])
        node = {'name': f'bone_{i}', 'translation': t.tolist(), 'rotation': q.tolist(), 'scale': s.tolist()}
        kids = [j for j, c in enumerate(bones) if c['parent'] == i]
        if kids:
            node['children'] = kids
        nodes.append(node)
    nodes.append({'name': name, 'mesh': 0, 'skin': 0})
    animations = []
    for mo in source['motions']:
        frames = np.asarray(mo['frames'], float).reshape(len(mo['frames']), n, 4, 4).transpose(0, 1, 3, 2)
        if mo['end'] == 'loop':
            frames = np.concatenate([frames, frames[:1]])
        T = (np.arange(len(frames)) / 30.).astype(np.float32).reshape(-1, 1)
        ti = add(T, 'SCALAR', mm=True)
        ch, sm = [], []
        for b in range(n):
            tr, ro, sc = [], [], []
            for fr in frames:
                t, q, s = _decompose(np.block([[C @ fr[b][:3, :3] @ C, (C @ fr[b][:3, 3])[:, None]],
                                               [np.zeros((1, 3)), np.ones((1, 1))]]))
                if ro and np.dot(q, ro[-1]) < 0:
                    q = -q
                tr.append(t); ro.append(q); sc.append(s)
            for path, arr, typ in (('translation', tr, 'VEC3'), ('rotation', ro, 'VEC4'), ('scale', sc, 'VEC3')):
                sm.append({'input': ti, 'output': add(np.asarray(arr, np.float32), typ), 'interpolation': 'LINEAR'})
                ch.append({'sampler': len(sm) - 1, 'target': {'node': b, 'path': path}})
        animations.append({'name': f'motion_{mo["id"]}', 'channels': ch, 'samplers': sm})
    png = io.BytesIO(); atlas.save(png, 'PNG'); png = png.getvalue()
    while len(buf) % 4:
        buf.append(0)
    views.append({'buffer': 0, 'byteOffset': len(buf), 'byteLength': len(png)}); buf.extend(png)
    while len(buf) % 4:
        buf.append(0)
    doc = {'asset': {'version': '2.0', 'generator': 'DW2 Mod Studio – Card Battle'}, 'scene': 0,
           'scenes': [{'nodes': [0, n]}], 'nodes': nodes,
           'meshes': [{'name': name, 'primitives': [{'attributes': attrs, 'indices': ind, 'material': 0}]}],
           'skins': [{'joints': list(range(n)), 'inverseBindMatrices': ibm, 'skeleton': 0}],
           'materials': [{'name': 'dcb', 'pbrMetallicRoughness': {'baseColorTexture': {'index': 0}, 'metallicFactor': 0,
                                                                   'roughnessFactor': 1}, 'alphaMode': 'MASK', 'doubleSided': True}],
           'textures': [{'source': 0, 'sampler': 0}], 'samplers': [{'magFilter': 9728, 'minFilter': 9728, 'wrapS': 33071, 'wrapT': 33071}],
           'images': [{'bufferView': len(views) - 1, 'mimeType': 'image/png'}],
           'animations': animations, 'accessors': accs, 'bufferViews': views, 'buffers': [{'byteLength': len(buf)}]}
    js = json.dumps(doc, separators=(',', ':')).encode()
    js += b' ' * (-len(js) % 4)
    return (struct.pack('<III', 0x46546C67, 2, 28 + len(js) + len(buf)) + struct.pack('<II', len(js), 0x4E4F534A) + js
            + struct.pack('<II', len(buf), 0x004E4942) + bytes(buf))
