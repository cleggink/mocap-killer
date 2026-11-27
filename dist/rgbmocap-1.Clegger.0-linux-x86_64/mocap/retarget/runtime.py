"""Dedicated character I/O runtime; never changes an AI environment."""
import os,shutil
from pathlib import Path
from mocap.paths import ROOT

def blender():
    # Windows ships a managed Blender next to the app; Linux uses the system build,
    # whose executable has no `.exe` suffix (Blender 4.5+ from the distribution, flatpak,
    # snap or a hand-installed tarball all end up on PATH or in RGBMOCAP_BLENDER).
    name='blender.exe' if os.name=='nt' else 'blender'
    explicit=os.environ.get('RGBMOCAP_BLENDER')
    candidates=[]
    if explicit:candidates+=[Path(explicit),Path(explicit)/name]
    candidates.append(ROOT/'runtime_character'/name)
    found=shutil.which('blender')
    if found:candidates.append(Path(found))
    # Development discovery only; packaged applications use the managed runtime.
    if os.name=='nt' and not getattr(__import__('sys'),'frozen',False):
        candidates+=sorted(Path('C:/BlenderLauncher/Blender/stable').glob('blender-4.5*/blender.exe'))
        candidates+=sorted(Path('C:/Program Files/Blender Foundation').glob('Blender 4.5/blender.exe'))
    for p in candidates:
        # absolute(), not resolve(): /snap/bin/blender is a symlink to the snap launcher,
        # and resolving it hands the caller snapd instead of Blender.
        if p.is_file():return p.absolute()
    raise RuntimeError('Character runtime is missing. Install the character-enabled application package, or set RGBMOCAP_BLENDER to the Blender executable.')
