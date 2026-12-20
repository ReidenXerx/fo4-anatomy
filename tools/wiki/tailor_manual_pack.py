"""Anatomy Tailor's Wiki Framework manual as its own small FOMOD (one file shared by 109602, 109603 and 109645)."""
import pathlib
import shutil
import subprocess

ROOT = pathlib.Path('D:/F4Output/wiki1220')
SRC = pathlib.Path('C:/Users/DuduPhudu/Documents/Projects/fo4-refit/wiki/AnatomyTailor.json')
NAME = 'Anatomy Tailor - Wiki Framework Manual'
CONFIG = '''<?xml version="1.0" encoding="UTF-8"?>
<config xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance" xsi:noNamespaceSchemaLocation="http://qconsulting.ca/fo3/ModConfig5.0.xsd">
  <moduleName>Anatomy Tailor - Wiki Framework Manual</moduleName>
  <requiredInstallFiles>
    <folder source="Core" destination="" priority="0"/>
  </requiredInstallFiles>
  <installSteps order="Explicit">
    <installStep name="Checking your setup">
      <optionalFileGroups order="Explicit">
        <group name="Checking your setup" type="SelectAll">
          <plugins order="Explicit">
            <plugin name="The in-game manual">
              <description>Anatomy Tailor's manual for Wiki Framework: building the refits, the light plugins and distribution, compatibility. Open it in game with F1. No plugin; without Wiki Framework installed the file does nothing.
Install with Vortex or MO2; manual installs are not supported.</description>
              <typeDescriptor><type name="Required"/></typeDescriptor>
            </plugin>
          </plugins>
        </group>
      </optionalFileGroups>
    </installStep>
  </installSteps>
</config>
'''

work = ROOT / 'work' / 'tailor'
shutil.rmtree(work, ignore_errors=True)
(work / 'Core/WikiFramework').mkdir(parents=True)
(work / 'fomod').mkdir()
shutil.copyfile(SRC, work / 'Core/WikiFramework/AnatomyTailor.json')
(work / 'fomod/ModuleConfig.xml').write_text(CONFIG, encoding='utf-8')
dest = ROOT / 'out' / f'{NAME} 1.0.0.7z'
if dest.exists():
    dest.unlink()
subprocess.run(['7z', 'a', '-t7z', '-mx=9', str(dest), 'Core', 'fomod'], cwd=work, check=True, stdout=subprocess.DEVNULL)
subprocess.run(['7z', 't', str(dest)], check=True, stdout=subprocess.DEVNULL)
print(dest, dest.stat().st_size)
