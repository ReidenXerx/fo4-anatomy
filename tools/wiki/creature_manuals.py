"""Wiki Framework manuals for the Immersive creature packs and Anatomy Servitron (Dudu 12-03 order).

For each archive: unpack, write Core/WikiFramework/<Mod>.json from the FOMOD's own (published) descriptions, repack as
the next patch version, and check the new archive holds exactly the old files plus the manual.
Usage: python -I make.py   (paths below; 7z on PATH)
"""
import json
import pathlib
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET

ROOT = pathlib.Path('D:/F4Output/wiki1220')
IMM = pathlib.Path('D:/F4Output/immersive')
PACKS = [  # (archive, mod id, nexus id)
    (IMM / 'pack1109c/Immersive Behemoths - Anatomical Genitals 1.0.0.7z', 'ImmersiveBehemoths', 111175),
    (IMM / 'pack1116/Immersive Deathclaws - Anatomical Genitals 1.0.2.7z', 'ImmersiveDeathclaws', 111181),
    (IMM / 'pack1216/Immersive Dogs - Anatomical Genitals 1.1.2.7z', 'ImmersiveDogs', 111173),
    (IMM / 'pack1109c/Immersive Ghouls - Rotten Skin and Anatomical Genitals 1.0.0.7z', 'ImmersiveGhouls', 111185),
    (IMM / 'pack1216/Immersive Mole Rats - Anatomical Genitals 1.1.2.7z', 'ImmersiveMoleRats', 111178),
    (IMM / 'pack1116/Immersive Radstags - Anatomical Genitals 1.1.1.7z', 'ImmersiveRadstags', 111177),
    (IMM / 'pack1109c/Immersive Super Mutants - Anatomical Genitals 1.0.0.7z', 'ImmersiveSuperMutants', 111174),
    (IMM / 'pack1109c/Immersive Synths - Anatomical Genitals for Nick and Gen 2 Synths 1.0.0.7z', 'ImmersiveSynths', 111179),
    (IMM / 'pack1216/Immersive Yao Guai - Anatomical Genitals 1.1.2.7z', 'ImmersiveYaoGuai', 111176),
    (pathlib.Path('D:/F4Output/ServitronPack/Anatomy Servitron 1.1.1.7z'), 'AnatomyServitron', 109862),
]


def run(*args):
    subprocess.run(args, check=True, stdout=subprocess.DEVNULL)


def listing(archive):
    out = subprocess.run(['7z', 'l', '-slt', str(archive)], check=True, capture_output=True, text=True,
                         encoding='utf-8', errors='replace').stdout
    files = {}
    for block in out.split('\n\n'):
        f = dict(line.split(' = ', 1) for line in block.splitlines() if ' = ' in line)
        if 'Path' in f and 'Size' in f and 'D' not in f.get('Attributes', '') and f.get('Folder') != '+' \
                and 'Physical Size' not in f:
            files[f['Path'].replace('\\', '/')] = (f['Size'], f['CRC'])
    return files


NAMES = {'AnatomyServitron': 'Anatomy Servitron - Engineered Robot Bodies'}


def lines(text, creature):
    out = []
    for t in text.strip().splitlines():
        t = t.strip()
        if creature:
            # creature pages are anatomy only (Dudu): no AAF or scene talk, sentence by sentence
            t = ' '.join(s for s in re.split(r'(?<=\.)\s+', t) if not re.search(r'\bAAF\b|scene', s, re.I))
        # the installer's own check wording reads wrong in a manual
        t = re.sub(r': found$', '', t)
        t = re.sub(r': check this yourself\s*-+\s*', ': ', t)
        t = re.sub(r': check this yourself$', '', t)
        if t:
            out.append(t)
    return out


def manual(cfg, mod, nexus, version):
    name = NAMES.get(mod) or cfg.findtext('moduleName').strip()
    creature = mod.startswith('Immersive')
    setup, features = [], []
    for step in cfg.iter('installStep'):
        for plugin in step.iter('plugin'):
            desc = lines(plugin.findtext('description') or '', creature)
            if step.get('name') == 'Checking your setup':
                setup += desc
            else:
                features.append((plugin.get('name'), desc))
    title = name.split(' - ')[0]
    overview = [f'# {title}', name.split(' - ', 1)[1] + '.' if ' - ' in name else name, '']
    for fname, desc in features:
        overview += [f'## {fname}'] + desc + ['']
    overview += ['See [[install]] for what it needs and how it installs.']
    install = ['# Installing'] + [f'- {d}' for d in setup] + [
        '', '> Bugs go to the Bugs tab of the mod page.']
    return {'mod': mod, 'name': name, 'version': version, 'author': 'DuduPhudu', 'nexus': nexus,
            'pages': [{'id': 'overview', 'title': 'Overview', 'text': overview},
                      {'id': 'install', 'title': 'Install', 'text': install}]}


def bump(v):
    a, b, c = map(int, v.split('.'))
    return f'{a}.{b}.{c + 1}'


def main():
    out_dir = ROOT / 'out'
    out_dir.mkdir(exist_ok=True)
    for src, mod, nexus in PACKS:
        m = re.match(r'(.*) (\d+\.\d+\.\d+)\.7z$', src.name)
        base, old = m.group(1), m.group(2)
        new = bump(old)
        work = ROOT / 'work' / mod
        shutil.rmtree(work, ignore_errors=True)
        work.mkdir(parents=True)
        plain = work.parent / f'{mod}.7z'                       # 7z shim: no apostrophes / long names
        shutil.copyfile(src, plain)
        run('7z', 'x', '-y', f'-o{work}', str(plain))
        cfg = ET.parse(work / 'fomod/ModuleConfig.xml').getroot()
        core = [f.get('source') for f in cfg.find('requiredInstallFiles').iter('folder')]
        assert core == ['Core'], (mod, core)
        doc = manual(cfg, mod, nexus, new)
        target = work / 'Core/WikiFramework' / f'{mod}.json'
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(doc, indent=2, ensure_ascii=False) + '\n', encoding='utf-8')
        dest = out_dir / f'{base} {new}.7z'
        if dest.exists():
            dest.unlink()
        tops = sorted(p.name for p in work.iterdir())
        subprocess.run(['7z', 'a', '-t7z', '-mx=9', str(dest)] + tops, cwd=work, check=True, stdout=subprocess.DEVNULL)
        run('7z', 't', str(dest))
        before, after = listing(plain), listing(dest)
        added = sorted(set(after) - set(before))
        lost = sorted(set(before) - set(after))
        changed = sorted(k for k in set(before) & set(after) if before[k] != after[k])
        ok = added == [f'Core/WikiFramework/{mod}.json'] and not lost and not changed
        print(f'{"OK " if ok else "BAD"} {dest.name}: {len(after)} files, added {added}, lost {lost}, changed {changed}')
        if not ok:
            sys.exit(1)
        shutil.copyfile(target, ROOT / f'{mod}.json')        # a loose copy to check with WikiFrameworkTests


if __name__ == '__main__':
    main()
