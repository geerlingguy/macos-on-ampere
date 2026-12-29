"""Where Malum's tests find the code. Malum's own file, with our two folders.

    KEXT / "irq_wait.hpp"       the file, from malum-kext
    *KEXT.includes              the -I options for a compiler
    KEXT.glob("*.cpp")          every file that fits, from all of them

KEXT is the code that runs in the kernel, XLATE what makes and packs the kernel. Importing this module also puts the
folders with Python modules on sys.path.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class Folders:
    def __init__(self, *patterns: str) -> None:
        self.folders = [f for p in patterns for f in sorted(ROOT.glob(p)) if f.is_dir()]

    def __truediv__(self, name: str) -> Path:
        for folder in self.folders:
            if (folder / name).exists():
                return folder / name
        raise FileNotFoundError(f"{name} is in none of {', '.join(str(f.relative_to(ROOT)) for f in self.folders)}")

    def glob(self, pattern: str) -> list:
        return [path for folder in self.folders for path in folder.glob(pattern)]

    @property
    def includes(self) -> list:
        return [f"-I{folder}" for folder in self.folders]

    @property
    def python_path(self) -> str:
        """PYTHONPATH for a script that a test starts."""
        return os.pathsep.join(str(folder) for folder in self.folders)


KEXT = Folders("malum-kext")
XLATE = Folders("malum-xlate")


for _folder in {f.parent for f in (*KEXT.glob("*.py"), *XLATE.glob("*.py"))}:
    if str(_folder) not in sys.path:
        sys.path.insert(1, str(_folder))
