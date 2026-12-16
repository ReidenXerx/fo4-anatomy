"""Nodes and shapes no node lists as a child ("orphans"), and a copy of the nif with the root adopting them.

2026-12-16 (bug 1186643): General-mods' 11-28 re-export of Ilham's four Servitron heads left AnatSrvMouth_R out of every
node's children; only IlhamHead_Armor's skin named it. Confirming any of those heads at the Robot Workbench crashed the
game within a second, at a different place each time (TESNPC::InstanceData::PostAttach3D calling a freed child of the
skeleton root, BSConnectPoint::Connect -> AttachChild): the orphan bone dies while the skin still writes to it. The same
head with the root adopting it ran clean (Fo4-mcp run H); nothing else about the head mattered (runs A-F).

    python tools/nif_orphans.py <nif>...                 list orphans
    python tools/nif_orphans.py --fix <in.nif> <out.nif>
"""
import pathlib
import struct
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import nif  # noqa: E402

KINDS = ('NiNode', 'BSFadeNode', 'BSLeafAnimNode', 'BSTriShape', 'BSSubIndexTriShape', 'BSDynamicTriShape')


def orphans(n):
    """block indices of nodes/shapes (not the root) that no node lists as a child"""
    kids = {k for v in n.nodes.values() for k in v['kids']}
    return [i for i, t in enumerate(n.types) if t in KINDS and i != 0 and i not in kids]


def adopted(n):
    """the nif's bytes with every orphan appended to the root's children (refs of other blocks do not move)"""
    lost = orphans(n)
    if not lost:
        return bytes(n.b)
    o, size = n.offsets[0]
    root = bytes(n.b[o:o + size])
    c = nif.Cursor(n.b, o)
    n._av(c)                                      # name, extra data, controller, flags, transform, collision
    at = c.o - o
    count = struct.unpack_from('<I', root, at)[0]
    kids = list(struct.unpack_from(f'<{count}i', root, at + 4)) + lost
    new_root = root[:at] + struct.pack('<I', len(kids)) + struct.pack(f'<{len(kids)}i', *kids) + root[at + 4 + 4 * count:]
    return n.with_edits(replace={0: new_root})


def main():
    if sys.argv[1] == '--fix':
        n = nif.Nif(sys.argv[2])
        lost = [n.nodes[i]['name'] if i in n.nodes else n.types[i] for i in orphans(n)]
        pathlib.Path(sys.argv[3]).write_bytes(adopted(n))
        if orphans(nif.Nif(sys.argv[3])):
            raise SystemExit(f'{sys.argv[3]}: orphans left')
        print(f'{sys.argv[3]}: root adopted {lost or "nothing"}')
        return
    for f in sys.argv[1:]:
        n = nif.Nif(f)
        print(f, [n.nodes[i]['name'] if i in n.nodes else n.types[i] for i in orphans(n)])


if __name__ == '__main__':
    main()
