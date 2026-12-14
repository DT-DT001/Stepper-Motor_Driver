"""Run motion_cases.c on a host C compiler or the ESP-IDF RV32 compiler."""

import os
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest


HERE = Path(__file__).resolve().parent
CASES = HERE / "motion_cases.c"
MAIN = HERE.parent / "firmware" / "main"


def rv_tools():
    basename = "riscv32-esp-elf-gcc"
    found = shutil.which(basename)
    if found:
        return Path(found)
    root = os.getenv("IDF_TOOLS_PATH", "C:/Espressif" if os.name == "nt" else "~/.espressif")
    folder = Path(root).expanduser() / "tools" / "riscv32-esp-elf"
    return next(folder.rglob(basename + (".exe" if os.name == "nt" else "")), None)


class MotionTest(unittest.TestCase):
    def test_actual_motion_c(self):
        with tempfile.TemporaryDirectory() as name:
            temp = Path(name)
            # SDK definitions live in motion_cases.c. Leave the source unchanged.
            for stub in ("driver/gpio.h", "driver/gptimer.h", "esp_rom_sys.h", "freertos/FreeRTOS.h"):
                path = temp / stub
                path.parent.mkdir(exist_ok=True)
                path.touch()
            args = ["-std=c11", "-Os", "-I", MAIN, "-I", temp, CASES]
            native = shutil.which("cc") or shutil.which("gcc") or shutil.which("clang")
            if native:
                target = subprocess.check_output([native, "-dumpmachine"], text=True)
                if "esp" not in target and "xtensa" not in target:
                    exe = temp / "cases.exe"
                    subprocess.run([native, *args, "-o", exe], check=True)
                    subprocess.run([exe], check=True, timeout=10)
                    return
            gcc = rv_tools()
            if not gcc:
                self.skipTest("Install a host C compiler or set IDF_TOOLS_PATH to use ESP-IDF's RISC-V GCC")
            if __package__:
                from .motion_rv32 import run_image
            else:
                from motion_rv32 import run_image
            elf = temp / "cases.elf"
            binary = temp / "cases.bin"
            objcopy = gcc.with_name(gcc.name.replace("-gcc", "-objcopy"))
            subprocess.run([gcc, *args, "-march=rv32im", "-mabi=ilp32", "-ffreestanding",
                            "-fno-builtin", "-nostdlib", "-msmall-data-limit=0",
                            "-Wl,--no-relax,-Ttext=0x1000,--entry=entry", "-o", elf], check=True)
            subprocess.run([objcopy, "-O", "binary", elf, binary], check=True)
            entry = struct.unpack_from("<I", elf.read_bytes(), 24)[0]
            line = run_image(binary.read_bytes(), entry)
            if line:
                self.fail(f"{CASES.name}:{line}  {CASES.read_text().splitlines()[line - 1].strip()}")


if __name__ == "__main__":
    unittest.main()
