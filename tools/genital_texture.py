"""The body texture for the genitals: Nahka's painted inside, in the owner's skin, nothing else touched.

Nahka's new triangles sample a corner of the body atlas that CBBE does not use (tools/uv_check.py),
and the owner's skin maps are flat filler there, so the lips and canals render as plain skin. The
body's shader names a material (basehumanFemaleskin.bgsm), and the material decides the textures,
so the only way in is the same texture files, patched, at the same paths: a mod that wins that
conflict (Anatomy-dev, after the skin mod).

  mask     the genital triangles' UVs rasterised at the texture's size, padded 8 texels (filtering
           and mips reach past a triangle's edge); texels any OTHER triangle samples are left out.
  colour   the diffuse is matched in linear light: per-channel gains that carry Nahka's skin tone
           onto the owner's, measured on the ring of crotch skin around the genitals in both
           textures (same UVs: shared vertices keep CBBE's UVs, A-4). Her mucosa keeps its shift
           relative to her skin. The specular map is matched by OFFSET, not gain: the owner's skin
           has almost no specular (red ~0.3 of 255 against Nahka's ~48), so a gain would make her
           wet mucosa as matte as skin. Her skin level lands on the owner's, and only what she
           painted ABOVE her skin level is added. Normals are copied as she drew them (her genital
           vertices keep her tangents, A-4).
  seam     the island's edge meets the crotch skin across a UV seam (116 points). Colour and
           specular are corrected there to match the skin side exactly, the correction fading
           inward over FEATHER texels (Gaussian-weighted from the nearest seam points), so the
           edge carries no line. Normals fade to flat at the edge instead: the two sides of a UV
           seam use different tangent frames, so equal values would not be equal normals, and
           flat is continuous in any frame.
  blocks   DXT1/BC5 are 4x4 blocks. Only blocks the padded mask reaches are re-encoded, on every
           mip level (each level from the patched top level, box-filtered). Every other block of
           every level keeps the owner's bytes, and the check proves it.

Inputs are read, never written: the deployed textures in Data and Nahka's archive. Outputs (they
carry both of theirs, A-2: never in git) go to D:\\F4Output\\AnatomyLab\\textures.

    python tools/genital_texture.py            # build + verify all six maps (clean and dirty)
"""
import io
import json
import math
import pathlib
import struct
import sys

from PIL import Image, ImageDraw, ImageFilter

import align_body as ab
import nif

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKIN = ab.DEFAULT_DATA / 'Textures/Actors/Character/BaseHumanFemale'
NAHKA = ROOT / 'build/nahka_tex/Data/Body Textures/Textures/Actors/Character/BaseHumanFemale'
# What ships (A-23): only her island, cut out by make_patch.textures(), and her crotch-skin means. The
# builder points CROPS at its own data folder; FULL_NAHKA=True uses her whole files (dev, for the proof).
CROPS = ROOT / 'build/patch/tex'
FULL_NAHKA = False
OUT = pathlib.Path(r'D:\F4Output\AnatomyLab\textures')
CORNER = (0.15, 0.80, 0.55, 1.0)      # u0, v0, u1, v1: where the genital island lies (uv_check.py)
PAD = 8                               # texels of padding around the island, at the top level
RING = 3.0                            # crotch skin within this of the genitals sets the colour match
FEATHER = 32                          # texels over which the seam correction fades out
SIGMA = 10.0                          # Gaussian reach of one seam point's correction, in texels
# Zero-touch (A-21): the genitals are their own shape with their own material. Its textures are the
# player's skin, AS THE BODY'S MATERIAL NAMES IT, with Nahka's island patched in, written to OUR paths.
# (Before A-21 the patch went over Textures/Actors/Character/BaseHumanFemale, but the owner's body
# material, CBBE Holy Fix's, names Actors/Character/custombody/: that patch was never shown.)
SKIN_MATERIAL = 'Materials/actors/Character/BaseHumanFemale/basehumanFemaleskin.bgsm'
ANATOMY_OUT = OUT / 'Anatomy'
# (material slot, our file, Nahka file, kind); the dirty variants are not ours (accepted, A-21)
MAPS = [('diffuse', 'FemaleBody_d.dds', 'femalebody_d.dds', 'colour'),
        ('normal', 'FemaleBody_n.dds', 'femalebody_n.dds', 'normal'),
        ('smoothspec', 'FemaleBody_s.dds', 'femalebody_s.dds', 'specular')]


# --------------------------------------------------------------------------
# DDS: every format a Fallout 4 skin ships in (a player's report, 2026-09-26: an UNCOMPRESSED diffuse stopped the
# builder with "unexpected format b'\x00\x00\x00\x00'"; only DXT1 and BC5 were read until then)
#   block formats Pillow encodes: DXT1, DXT3, DXT5, BC5 (legacy FourCC or a DX10 header) -> patched in place, block
#       by block, every block outside the island byte for byte the skin's
#   uncompressed 24/32-bit (legacy RGB masks, or DX10 R8G8B8A8 / B8G8R8A8) -> patched in place, texel by texel
#   anything else Pillow can read but not write (BC7, ...) -> OUR copy re-encoded whole, with every mip: the colour
#       map UNCOMPRESSED (32-bit BGRA, lossless), normal and specular as BC5. Only the genital shape samples our
#       copy, on its island, so the format is never seen; the island itself is checked instead of every block.
#       The colour map was DXT5 until 2026-09-28: Pillow's encoder darkens red and blue by 2-3 levels on average
#       (measured on the owner's skin and on a BC7 texture), and a BC7 skin's player saw the genitals' tone differ.
# --------------------------------------------------------------------------

DXGI = {71: ('DXT1', 8), 72: ('DXT1', 8), 74: ('DXT3', 16), 75: ('DXT3', 16), 77: ('DXT5', 16), 78: ('DXT5', 16),
        83: ('BC5', 16), 84: ('BC5', 16)}
DXGI_RAW = {28: 'RGBA', 29: 'RGBA', 87: 'BGRA', 91: 'BGRA'}
FOURCC = {b'DXT1': ('DXT1', 8), b'DXT3': ('DXT3', 16), b'DXT5': ('DXT5', 16), b'BC5U': ('BC5', 16),
          b'ATI2': ('BC5', 16)}
FALLBACK = {'colour': 'BGRA', 'specular': 'BC5', 'normal': 'BC5'}


class Dds:
    def __init__(self, path, data=None):
        """A file, or (a label, the bytes) for a texture read out of an archive (gamedata)."""
        self.path = pathlib.Path(path)
        self.b = bytearray(data if data is not None else self.path.read_bytes())
        if bytes(self.b[:4]) != b'DDS ':
            raise SystemExit(f'{path}: not a DDS file (it starts {bytes(self.b[:4])!r}); the skin mod ships a broken '
                             f'texture, or another mod replaces it with one')
        self.h, self.w = struct.unpack_from('<II', self.b, 12)
        self.mips = max(1, struct.unpack_from('<I', self.b, 28)[0])
        pf_flags, self.fourcc, bits = struct.unpack_from('<I4sI', self.b, 80)
        masks = struct.unpack_from('<4I', self.b, 92)
        self.data_off = 128
        self.pil_format, self.block, self.bw, self.raw, self.fallback = None, None, 4, None, False
        self.name = self.fourcc.decode('latin-1')
        if self.fourcc == b'DX10':
            self.data_off = 148
            dxgi = struct.unpack_from('<I', self.b, 128)[0]
            self.name = f'DX10 format {dxgi}'
            if dxgi in DXGI:
                self.pil_format, self.block = DXGI[dxgi]
            elif dxgi in DXGI_RAW:
                self.raw, self.block, self.bw = DXGI_RAW[dxgi], 4, 1
            else:
                self.fallback = True
        elif self.fourcc in FOURCC:
            self.pil_format, self.block = FOURCC[self.fourcc]
        elif self.fourcc == b'\x00\x00\x00\x00' and pf_flags & 0x40 and bits in (24, 32):
            # uncompressed, the channels where its masks say: the byte each 8-bit mask sits in
            order = {}
            for ch, m in zip('RGBA', masks):
                if m in (0xFF, 0xFF00, 0xFF0000, 0xFF000000):
                    order[ch] = {0xFF: 0, 0xFF00: 1, 0xFF0000: 2, 0xFF000000: 3}[m]
            if not all(ch in order for ch in 'RGB'):
                raise SystemExit(f'{path}: an uncompressed texture with channel masks {[hex(m) for m in masks]} '
                                 f'is not handled')
            self.raw, self.block, self.bw, self.name = order, bits // 8, 1, f'uncompressed {bits}-bit'
        else:
            self.fallback = True
        if self.fallback:
            try:
                self.top()
            except Exception as e:
                raise SystemExit(f'{path}: its format ({self.name}) cannot be read ({e})')
        if isinstance(self.raw, str):                      # DX10 R8G8B8A8 / B8G8R8A8 -> byte order
            self.raw = {'R': 0, 'G': 1, 'B': 2, 'A': 3} if self.raw == 'RGBA' else {'B': 0, 'G': 1, 'R': 2, 'A': 3}

    def level(self, L):
        """(width, height, units across, units down, byte offset) of mip level L; a unit is a 4x4 block, or a
        texel for an uncompressed texture."""
        off = self.data_off
        for k in range(L + 1):
            w, h = max(1, self.w >> k), max(1, self.h >> k)
            if self.bw == 1:
                bx, by = w, h
            else:
                bx, by = max(1, (w + 3) // 4), max(1, (h + 3) // 4)
            if k == L:
                return w, h, bx, by, off
            off += bx * by * self.block

    def top(self):
        return Image.open(io.BytesIO(bytes(self.b))).convert('RGB')

    def top_alpha(self):
        im = Image.open(io.BytesIO(bytes(self.b)))
        return im.getchannel('A') if 'A' in im.getbands() else Image.new('L', im.size, 255)


def encode_blocks(img, pil_format):
    """Pillow's encoder, stripped of its header: the image's 4x4 blocks in raster order."""
    buf = io.BytesIO()
    if pil_format == 'BC5':
        img = img.convert('RGB')
    img.save(buf, 'DDS', pixel_format=pil_format)
    data = buf.getvalue()
    return data[148:] if pil_format == 'BC5' else data[128:]


def uncompressed(levels):
    """A lossless DDS with every mip: legacy 32-bit A8R8G8B8 (bytes B, G, R, A), which the game and BodySlide read."""
    w, h = levels[0].size
    head = bytearray(128)
    head[0:4] = b'DDS '
    struct.pack_into('<7I', head, 4, 124, 0x1 | 0x2 | 0x4 | 0x8 | 0x1000 | 0x20000, h, w, w * 4, 1, len(levels))
    struct.pack_into('<2I4s5I', head, 76, 32, 0x41, b'\0\0\0\0', 32, 0x00FF0000, 0x0000FF00, 0x000000FF, 0xFF000000)
    struct.pack_into('<I', head, 108, 0x401008)                                         # COMPLEX | TEXTURE | MIPMAP
    return bytes(head) + b''.join(im.convert('RGBA').tobytes('raw', 'BGRA') for im in levels)


def reencoded(levels, pil_format):
    """A whole DDS with every mip: a legacy 128-byte header (FourCC DXT5, or BC5U for BC5), its mip count, flags
    and linear size set, then each level's blocks.

    Pillow's own header is not usable as it is (a player's BC7 skin, 2026-09-27: BodySlide's preview died with
    "Fatal exception" on the re-encoded maps). Pillow 12 writes pitchOrLinearSize 16396 for a 4096x4096 block
    texture (16777216 is right), and BC5 as a DX10 header with DXGI format 82, BC5_TYPELESS, which nothing can
    sample. So the header is Pillow's first 128 bytes with the FourCC and the size corrected. BC5U is what the owner's
    tested maps carry (their _n and _s: flags 0xA1007, linear size, caps 0x401008, the same as this header now)."""
    buf = io.BytesIO()
    first = levels[0].convert('RGB') if pil_format == 'BC5' else levels[0]
    first.save(buf, 'DDS', pixel_format=pil_format)
    head = bytearray(buf.getvalue()[:128])
    struct.pack_into('<4s', head, 84, b'BC5U' if pil_format == 'BC5' else b'DXT5')     # DDPF_FOURCC
    struct.pack_into('<I', head, 80, 0x4)
    w, h = first.size
    struct.pack_into('<I', head, 20, max(1, (w + 3) // 4) * max(1, (h + 3) // 4) * 16)  # level 0's size in bytes
    struct.pack_into('<I', head, 8, (struct.unpack_from('<I', head, 8)[0] & ~0x8) | 0x80000 | 0x20000)
    struct.pack_into('<I', head, 28, len(levels))                                       # DDSD_LINEARSIZE, MIPMAPCOUNT
    struct.pack_into('<I', head, 24, 1)                                                 # depth 1, as the tested maps
    struct.pack_into('<I', head, 108, struct.unpack_from('<I', head, 108)[0] | 0x400008)  # COMPLEX | MIPMAP
    return bytes(head) + b''.join(encode_blocks(im, pil_format) for im in levels)


# --------------------------------------------------------------------------
# geometry: which texels the genitals sample, which the crotch ring samples
# --------------------------------------------------------------------------

def islands(size):
    body = nif.Nif(ab.OUT / 'ShapeData/AnatomyBodyZeX/AnatomyBodyZeX.nif')
    s = body.shape(ab.SHAPE)
    pos = s.positions()
    uv = [s.uv(j) for j in range(s.count)]
    tris = s.triangles()
    shared = {int(j) for j in json.loads((ab.OUT / 'mapping.json').read_text())['output_to_cbbe']}
    genital = Image.new('L', (size, size), 0)
    other = Image.new('L', (size, size), 0)
    ring = Image.new('L', (size, size), 0)
    dg, do, dr = ImageDraw.Draw(genital), ImageDraw.Draw(other), ImageDraw.Draw(ring)
    centres = [(0.0, 1.55, -55.58), (0.0, -1.58, -54.07)]          # physics_design.OPENINGS
    n_gen = n_ring = 0
    for t in tris:
        cu = sum(uv[v][0] for v in t) / 3
        cv = sum(uv[v][1] for v in t) / 3
        poly = [(uv[v][0] * size, uv[v][1] * size) for v in t]
        in_corner = CORNER[0] <= cu <= CORNER[2] and CORNER[1] <= cv <= CORNER[3]
        if in_corner and any(v not in shared for v in t):       # Nahka's triangles only, never CBBE's
            dg.polygon(poly, fill=255)
            n_gen += 1
            continue
        do.polygon(poly, fill=255)
        near = min(math.dist(pos[v], c) for v in t for c in centres)
        if near <= RING:
            dr.polygon(poly, fill=255)
            n_ring += 1
    padded = genital.filter(ImageFilter.MaxFilter(2 * PAD + 1))
    # texels another triangle samples stay the owner's, however close to the island they are
    clash = sum(1 for a, b in zip(padded.get_flattened_data(), other.get_flattened_data()) if a and b)
    core_clash = sum(1 for a, b in zip(genital.get_flattened_data(), other.get_flattened_data()) if a and b)
    mask = Image.composite(Image.new('L', (size, size), 0), padded, other)
    return mask, genital, ring, dict(genital_triangles=n_gen, ring_triangles=n_ring,
                                     padded_texels_other_samples=clash, island_texels_other_samples=core_clash)


# --------------------------------------------------------------------------
# colour
# --------------------------------------------------------------------------

def to_linear(c):
    c /= 255.0
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def to_srgb(c):
    c = max(0.0, min(1.0, c))
    c = c * 12.92 if c <= 0.0031308 else 1.055 * c ** (1 / 2.4) - 0.055
    return int(round(c * 255))


LIN = [to_linear(float(i)) for i in range(256)]


def ring_means(img, ring, linear):
    sums, n = [0.0, 0.0, 0.0], 0
    for px, m in zip(img.get_flattened_data(), ring.get_flattened_data()):
        if m:
            for k in range(3):
                sums[k] += LIN[px[k]] if linear else px[k]
            n += 1
    return [s / max(n, 1) for s in sums], n


def matched(nahka, fit, kind):
    """Nahka's texels carried onto the owner's tone. colour: linear gains (fit = gains);
    specular: her level onto the owner's plus what she painted above it (fit = (owner, hers))."""
    if kind == 'normal':
        return nahka
    if kind == 'colour':
        lut = [[to_srgb(LIN[i] * g) for i in range(256)] for g in fit]
    else:
        own, hers = fit
        lut = [[max(0, min(255, int(round(own[k] + max(0.0, i - hers[k]))))) for i in range(256)] for k in range(3)]
    r, g, b = nahka.split()
    return Image.merge('RGB', (r.point(lut[0]), g.point(lut[1]), b.point(lut[2]) if kind == 'colour' else b))


# --------------------------------------------------------------------------
# build one map
# --------------------------------------------------------------------------

def nahka_texture(nahka_name):
    """(her map as a full-size image, her crotch-skin means by size or None). From the shipped island
    crop: a blank canvas with the crop pasted where it was cut. The island never reaches the blank:
    the crop has a margin on a 64-texel grid, so every reduction keeps its blocks inside it."""
    if FULL_NAHKA:
        return Image.open(NAHKA / nahka_name).convert('RGB'), None
    meta = json.loads((CROPS / 'crops.json').read_text())
    x0, y0, _, _ = meta['box']
    canvas = Image.new('RGB', (meta['size'], meta['size']), 0)
    canvas.paste(Image.open(CROPS / f'{pathlib.Path(nahka_name).stem}.png').convert('RGB'), (x0, y0))
    return canvas, meta['ring'].get(nahka_name)


def build(src, nahka_name, kind, geometry):
    mask, island, ring, facts = geometry(src.w)
    own = src.top()
    nah_full, rings = nahka_texture(nahka_name)
    # her maps are 4K: a smaller skin takes a box reduction, a bigger one (8K skins) or an odd size a resample
    full = nah_full.size[0]
    if full == src.w:
        nah = nah_full
    elif full > src.w and full % src.w == 0:
        nah = nah_full.reduce(full // src.w)
    else:
        nah = nah_full.resize((src.w, src.h), Image.BICUBIC if src.w > full else Image.BOX)
    report = dict(facts)
    fit = None
    if kind != 'normal':
        om, n = ring_means(own, ring, kind == 'colour')
        if rings is not None:
            # a mean over the crotch ring hardly depends on the size: an unlisted size takes the nearest one's
            near = min(rings, key=lambda k: abs(int(k) - src.w))
            nm = rings[near]
            report['nahka_ring_size'] = int(near)
        else:
            nm, _ = ring_means(nah, ring, kind == 'colour')
        report.update(ring_texels=n, owner_ring=[round(x, 4) for x in om], nahka_ring=[round(x, 4) for x in nm])
        if kind == 'colour':
            fit = [om[k] / nm[k] if nm[k] > 1e-6 else 1.0 for k in range(3)]
            report['gains'] = [round(g, 3) for g in fit]
        else:
            fit = (om, nm)
    patched = Image.composite(matched(nah, fit, kind), own, mask)
    raw = seam_difference(own, patched, src.w)
    patched = feather_seam(patched, mask, kind, src.w)
    report['seam'] = dict(raw, feathered=seam_difference(own, patched, src.w)['after'])
    alpha = src.top_alpha()
    if src.fallback:                                   # our copy, whole, in a format Pillow writes (see Dds)
        fmt = FALLBACK[kind]
        levels, L = [], 0
        while True:
            w, h = max(1, src.w >> L), max(1, src.h >> L)
            im = patched if L == 0 else patched.resize((w, h), Image.BOX)
            if fmt != 'BC5':
                im = im.convert('RGBA')
                im.putalpha(alpha if L == 0 else alpha.resize((w, h), Image.BOX))
            levels.append(im)
            if w == 1 and h == 1 or L + 1 >= max(src.mips, 1) and src.mips > 1:
                break
            L += 1
        report['reencoded_as'] = f'{fmt}, {len(levels)} mips (the skin is {src.name}, which Pillow cannot write)'
        data = uncompressed(levels) if fmt == 'BGRA' else reencoded(levels, fmt)
        return src, bytearray(data), report, mask
    out = bytearray(src.b)
    changed = 0
    for L in range(src.mips):
        w, h, bx, by, off = src.level(L)
        f = 1 << L
        m = mask if L == 0 else mask.reduce(f) if src.w % f == 0 else mask.resize((w, h), Image.BOX)
        target = patched if L == 0 else patched.reduce(f) if src.w % f == 0 else patched.resize((w, h), Image.BOX)
        mp = m.load()
        if src.bw == 1:                                # uncompressed: the texels themselves, the skin's alpha kept
            tp = target.load()
            for j in range(h):
                for i in range(w):
                    if mp[i, j]:
                        at = off + (j * w + i) * src.block
                        for ch, v in zip('RGB', tp[i, j]):
                            out[at + src.raw[ch]] = v
                        changed += 1
            continue
        if src.pil_format in ('DXT3', 'DXT5'):          # carry the skin's alpha through the re-encoded blocks
            a_lvl = alpha if L == 0 else alpha.reduce(f) if src.w % f == 0 else alpha.resize((w, h), Image.BOX)
            target = target.convert('RGBA')
            target.putalpha(a_lvl)
        blocks = [(x, y) for y in range(by) for x in range(bx)
                  if any(mp[i, j] for j in range(4 * y, min(h, 4 * y + 4)) for i in range(4 * x, min(w, 4 * x + 4)))]
        if not blocks:
            continue
        x0, x1 = min(b[0] for b in blocks), max(b[0] for b in blocks)
        y0, y1 = min(b[1] for b in blocks), max(b[1] for b in blocks)
        crop = target.crop((4 * x0, 4 * y0, min(w, 4 * x1 + 4), min(h, 4 * y1 + 4)))
        enc = encode_blocks(crop, src.pil_format)
        cw = x1 - x0 + 1
        for x, y in blocks:
            k = (y - y0) * cw + (x - x0)
            dst = off + (y * bx + x) * src.block
            out[dst:dst + src.block] = enc[k * src.block:(k + 1) * src.block]
            changed += 1
    report['blocks_reencoded'] = changed
    return src, out, report, mask


SEAM = {}


def seam_pairs():
    """Copies of one point split by the UV seam where the genital island meets the crotch skin:
    (the genital copy's uv, the skin copy's uv)."""
    if 'pairs' not in SEAM:
        body = nif.Nif(ab.OUT / 'ShapeData/AnatomyBodyZeX/AnatomyBodyZeX.nif')
        s = body.shape(ab.SHAPE)
        pos = s.positions()
        wid = nif.weld(pos)
        groups = {}
        for j, g in enumerate(wid):
            groups.setdefault(g, []).append(j)
        corner = (lambda uv: CORNER[0] <= uv[0] <= CORNER[2] and CORNER[1] <= uv[1] <= CORNER[3])
        pairs = []
        for js in groups.values():
            gen = [s.uv(j) for j in js if corner(s.uv(j))]
            skin = [s.uv(j) for j in js if not corner(s.uv(j))]
            if gen and skin:
                pairs.append((gen[0], skin[0]))
        SEAM['pairs'] = pairs
    return SEAM['pairs']


def seam_difference(before, after, size):
    """Mean |difference| across the seam (0-255 per channel), before and after the patch."""
    pairs = seam_pairs()
    if not pairs:
        return 'no seam pairs'
    pb, pa = before.load(), after.load()
    at = (lambda uv: (min(size - 1, int(uv[0] * size)), min(size - 1, int(uv[1] * size))))
    diff = (lambda img: [sum(abs(img[at(g)][k] - img[at(sk)][k]) for g, sk in pairs) / len(pairs) for k in range(3)])
    return dict(pairs=len(pairs), before=[round(x, 1) for x in diff(pb)], after=[round(x, 1) for x in diff(pa)])


def feather_seam(img, mask, kind, size):
    """Pull the island's edge onto the skin across the seam, fading inward (see the docstring)."""
    pairs = seam_pairs()
    at = (lambda uv: (min(size - 1, int(uv[0] * size)), min(size - 1, int(uv[1] * size))))
    px, mp = img.load(), mask.load()
    lin = kind == 'colour'
    val = (lambda c: [LIN[x] for x in c] if lin else [float(x) for x in c])
    pts = []
    for g, sk in pairs:
        gp, sp = at(g), at(sk)
        if kind == 'normal':
            d = [128 - px[gp][0], 128 - px[gp][1], 0.0]                  # towards flat
        else:
            a, b = val(px[sp]), val(px[gp])
            d = [a[k] - b[k] for k in range(3)]
        pts.append((gp, d))
    cell = FEATHER
    grid = {}
    for i, ((x, y), _) in enumerate(pts):
        grid.setdefault((x // cell, y // cell), []).append(i)
    xs = [p[0][0] for p in pts]
    ys = [p[0][1] for p in pts]
    for y in range(max(0, min(ys) - FEATHER), min(size, max(ys) + FEATHER + 1)):
        for x in range(max(0, min(xs) - FEATHER), min(size, max(xs) + FEATHER + 1)):
            if not mp[x, y]:
                continue
            near = [i for gx in (x // cell - 1, x // cell, x // cell + 1) for gy in (y // cell - 1, y // cell, y // cell + 1)
                    for i in grid.get((gx, gy), ())]
            if not near:
                continue
            dist = [((pts[i][0][0] - x) ** 2 + (pts[i][0][1] - y) ** 2) ** 0.5 for i in near]
            r = min(dist)
            if r > FEATHER:
                continue
            fade = (1 - r / FEATHER) ** 2
            ws = [math.exp(-(d * d) / (2 * SIGMA * SIGMA)) for d in dist]
            tot = sum(ws) or 1.0
            corr = [sum(w * pts[i][1][k] for w, i in zip(ws, near)) / tot * fade for k in range(3)]
            c = px[x, y]
            if lin:
                v = [to_srgb(LIN[c[k]] + corr[k]) for k in range(3)]
            else:
                v = [max(0, min(255, int(round(c[k] + corr[k])))) for k in range(3)]
            if kind != 'colour':
                v[2] = c[2]
            px[x, y] = tuple(v)
    return img


def verify(src, out, mask):
    """Every block (or texel) the padded mask does not reach, on every level, is the owner's byte for byte. A copy
    re-encoded whole (src.fallback) has no bytes of the skin's to keep: its island is checked instead (verify_island)."""
    if src.fallback:
        return verify_island(src, out, mask)
    bad = 0
    for L in range(src.mips):
        w, h, bx, by, off = src.level(L)
        f = 1 << L
        m = mask if L == 0 else mask.reduce(f) if src.w % f == 0 else mask.resize((w, h), Image.BOX)
        mp = m.load()
        for y in range(by):
            for x in range(bx):
                if src.bw == 1:
                    hit = bool(mp[x, y])
                else:
                    hit = any(mp[i, j] for j in range(4 * y, min(h, 4 * y + 4)) for i in range(4 * x, min(w, 4 * x + 4)))
                a = off + (y * bx + x) * src.block
                if not hit and src.b[a:a + src.block] != out[a:a + src.block]:
                    bad += 1
    return bad


def verify_island(src, out, mask):
    """A re-encoded copy: its top level decodes, its size is the skin's, and outside the island it stays within the
    encoder's error of the skin (it is sampled only on the island, but a gross error means a broken copy)."""
    img = Image.open(io.BytesIO(bytes(out))).convert('RGB')
    if img.size != (src.w, src.h):
        return 1
    own = src.top()
    # BC5 carries red and green only (Pillow decodes blue as 0), so blue is not compared; the normal map's blue is
    # rebuilt from both. (rijan_m's specular, 10-15, had no blue: it failed on red, see below)
    channels = 2 if bytes(out[84:88]) == b'BC5U' else 3
    step = max(1, src.w // 256)
    errs = []
    mp = mask.load()
    for y in range(0, src.h, step):
        for x in range(0, src.w, step):
            if not mp[x, y]:
                pairs = zip(own.getpixel((x, y))[:channels], img.getpixel((x, y))[:channels])
                errs.append(max(abs(a - b) for a, b in pairs))
    # a broken copy is wrong almost everywhere; Pillow's BC5 encoder alone misses by up to 51 on a noisy block, and
    # 1.2.9 still failed rijan_m's specular on ONE texel over 48 of 65536. Measured on noise and on smooth maps: a
    # sound copy keeps the share over 48 at 0 (smooth) and its mean at 1; a sixteenth wrong, a shift, swapped
    # channels or a black copy go over 1% or a mean of 16 (scratchpad bc5_stats_probe.py, 10-15). His real file:
    # red off by 51 at one texel, mean 2.66, 0.017% over 48 (D:\F4Output\fixtures\rijan_m)
    over = sum(e > 48 for e in errs) / max(1, len(errs))
    mean = sum(errs) / max(1, len(errs))
    print(f'   re-encoded copy against the skin outside the patch: mean error {mean:.2f}, '
          f'{100 * over:.3f}% of {len(errs)} sampled texels over 48')
    return 0 if over <= 0.01 and mean <= 16 else 1


def main(data=None):
    """Zero-touch (A-21): read the skin the BODY'S MATERIAL names (loose or in an archive, the copy
    the game would load), patch Nahka's island in, and write our textures plus our material:
        ANATOMY_OUT/FemaleBody_d/n/s.dds   -> Data/Textures/Anatomy/
        ANATOMY_OUT/AnatomyGenitals.bgsm   -> Data/Materials/Anatomy/  (the skin material, our paths)"""
    import bgsm
    import gamedata
    game = gamedata.Game(data or ab.DEFAULT_DATA)
    material = game.read(SKIN_MATERIAL)
    slots, _ = bgsm.textures(material)
    names = dict(zip(bgsm.NAMES, slots))
    print(f'skin material: {game.describe(SKIN_MATERIAL)}; textures {[names[m[0]] for m in MAPS]}')
    ANATOMY_OUT.mkdir(parents=True, exist_ok=True)
    cache = {}

    def geometry(size):
        if size not in cache:
            cache[size] = islands(size)
        return cache[size]
    problems = []
    for slot, ours, nahka_name, kind in MAPS:
        rel = 'Textures/' + names[slot]
        if not names[slot] or game.find(rel) is None:
            problems.append(f'{slot}: the skin material names {names[slot]!r}, which the game does not have')
            continue
        src = Dds(rel, game.read(rel))
        src, out, report, mask = build(src, nahka_name, kind, geometry)
        bad = verify(src, out, mask)
        (ANATOMY_OUT / ours).write_bytes(out)
        print(f'{ours} from {game.describe(rel)} ({src.w}x{src.h} {src.name} {src.mips} mips, {kind}): '
              f'{report}; blocks outside the patch that differ from the skin\'s: {bad}')
        if bad:
            problems.append(ours)
        if report['island_texels_other_samples']:
            problems.append(f'{ours}: another triangle samples the island itself')
    ours_material = bgsm.with_textures(material, {m[0]: f'Anatomy/{m[1]}' for m in MAPS})
    (ANATOMY_OUT / 'AnatomyGenitals.bgsm').write_bytes(ours_material)
    back, _ = bgsm.textures(ours_material)
    print(f'AnatomyGenitals.bgsm: the skin material with textures {back[:3]}')
    if problems:
        print('\nFAIL - ' + '; '.join(problems))
        if any('which the game does not have' in p for p in problems):
            # dwarfakiin 12-07: Cute Preset (DonJunk) ships this material pointing at Actors/Character/CBBE/...
            # with no textures there; "back to plain CBBE" did not help because that material still won
            print(f'\nThe skin material in use comes from {game.describe(SKIN_MATERIAL)}. It names skin textures '
                  f'that nothing in your load order provides, so it is a leftover from a skin, texture or preset mod '
                  f'(Cute Preset by DonJunk is one known case). If it is loose, delete or rename that one .bgsm; if '
                  f'it is in an archive or an MO2 mod, disable that mod or hide the file. Then run the builder '
                  f'again (MO2: launch it from MO2).')
        sys.exit(1)
    print(f'\nPASS - wrote {ANATOMY_OUT}; outside the genital patch every block of every mip is the skin\'s '
          f'(a map re-encoded whole: within its encoder\'s error there, exact for an uncompressed colour map).')


if __name__ == '__main__':
    main()
