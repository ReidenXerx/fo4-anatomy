"""Rebuild the zeroed woman and man bodies into D:\\F4Output\\Bodyslides (woman\\, man\\), headless.

Silhouette's release verifier (fo4-silhouette tools/verify_bodygen.py, base_body.measure) fits these two bodies
against their slider sets' ShapeData reference + their .tri diffs and refuses any baked shape. The folder was lost
on 2026-12-20; this puts back exactly what it reads, built the way the 09-23 builds were:

    woman  "CBBE Body Physics" (CBBE.osp)  preset "CBBE Zeroed Sliders"  Build Morphs on  -> FemaleBody.nif + .tri
    man    "BodyTalk4" (Nude)               preset "BT - Zero"            Build Morphs on  -> MaleBody.nif + .tri

A private BodySlide (tools/garments.py workspace: the program and presets copied, ShapeData hardlinked) builds one
set per sex into its own folder, so the owner's BodySlide and the game folder are never touched. Only the body
outputs are kept; tools/rebuild_all.py rebuilds the garments when those are wanted too.

    python tools/zero_bodies.py [--data <AE Data>] [--out D:/F4Output/Bodyslides] [--work D:/F4Output/ZeroBodies]
"""
import argparse
import pathlib
import shutil
import sys
import xml.etree.ElementTree as ET

import garments as g
from rebuild_all import link_tree

AE_DATA = pathlib.Path(r'D:\SteamFreeGames\Fallout 4 AE\Data')
BUILDS = {   # sex: (slider set, zero preset, body)
    'woman': ('CBBE Body Physics', 'CBBE Zeroed Sliders', 'FemaleBody'),
    'man': ('BodyTalk4', 'BT - Zero', 'MaleBody'),
}
ASSETS = pathlib.Path('Meshes/Actors/Character/CharacterAssets')


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--data', type=pathlib.Path, default=AE_DATA)
    ap.add_argument('--out', type=pathlib.Path, default=pathlib.Path(r'D:\F4Output\Bodyslides'))
    ap.add_argument('--work', type=pathlib.Path, default=pathlib.Path(r'D:\F4Output\ZeroBodies'))
    args = ap.parse_args()
    bs = args.data / 'Tools/BodySlide'
    failed = []
    for sex, (name, preset, body) in BUILDS.items():
        work = args.work / sex
        stage = work / 'built'
        if stage.exists():
            shutil.rmtree(stage)
        stage.mkdir(parents=True)
        home = g.workspace(bs, work, stage)
        shutil.rmtree(home / 'SliderSets')
        shutil.copytree(bs / 'SliderSets', home / 'SliderSets')
        link_tree(bs / 'ShapeData', home / 'ShapeData')
        root = ET.Element('SliderGroups')
        ET.SubElement(ET.SubElement(root, 'Group', name=f'Zero {sex}'), 'Member', name=name)
        ET.ElementTree(root).write(home / 'SliderGroups' / f'Zero {sex}.xml', encoding='UTF-8', xml_declaration=True)
        cmd = [str(home / 'BodySlide.exe'), '--groupbuild', f'Zero {sex}', '--targetdir', str(stage),
               '--preset', preset, '--trimorphs']
        run, answered = g.run_bodyslide(cmd, home, 1800)
        log = home / 'Log_BS.txt'
        text = log.read_text(encoding='utf-8', errors='replace') if log.exists() else ''
        ok = any(f'All {k} build sets processed successfully!' in text for k in ('group', 'command-line'))
        built = [p for p in stage.rglob('*') if p.is_file() and p.stem.lower() == body.lower()
                 and p.suffix.lower() in ('.nif', '.tri')]
        print(f'{sex}: "{name}" + "{preset}": BodySlide exit {run.returncode}, '
              f'{"built" if ok else "NOT built"}; {", ".join(answered) or "no dialogs"}; '
              f'{len(built)} of 2 body files')
        if not ok or len(built) != 2:
            failed.append(sex)
            continue
        dst = args.out / sex / ASSETS
        dst.mkdir(parents=True, exist_ok=True)
        for p in built:
            target = dst / (body + p.suffix.lower())
            shutil.copy2(p, target)
            print(f'   {target} ({target.stat().st_size} bytes)')
    if failed:
        sys.exit(f'not built: {", ".join(failed)} (see {args.work}\\<sex>\\BodySlide\\Log_BS.txt)')


if __name__ == '__main__':
    main()
