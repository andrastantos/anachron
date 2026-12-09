"""Generators of the Anachron FPGA system's SystemVerilog (FpgaSystem: ROM, DRAM model, APB bus; the UART and the
GPIOs), for Ristretto's test bench (tb/gen_system.py). Copied on 2026-12-09 from Espresso's gen_anacron_fpga.py
(now rtl/espresso_v0), without the CPU generator (Espresso's BrewV1Top: Ristretto's comes from rtl/ristretto.py),
the Quartus project and the generation at import time."""
import sys
from pathlib import Path
import itertools

sys.path.append(str(Path(__file__).parent / ".." / ".." / ".." / ".." / "silicon"))
sys.path.append(str(Path(__file__).parent / ".." / ".." / ".." / ".." / "silicon" / "unit_tests"))

try:
    from .brew_types import *
    from .scan import *
    from .synth import *
    from .fpga_system import FpgaSystem
    from .apb_uart import ApbUart
    from .apb_gpio import ApbGpio
except ImportError:
    from brew_types import *
    from scan import *
    from synth import *
    from fpga_system import FpgaSystem
    from apb_uart import ApbUart
    from apb_gpio import ApbGpio

from silicon import *

target_dir="anacron_fpga"   # tb/gen_system.py sets it to its output directory

def create_back_end():
    back_end = SystemVerilog()
    back_end.support_unique_case = False
    return back_end

def generate_system(
    file_name: Union[str, Path],
    rom_content: str,
    dram0_content: str = None,
    dram1_content: str = None,
    dram_size: int=128*1024,
    rom_size: int=8*1024
) :
    def copy_file(source: str) -> str:
        """
        Copies the file 'source' to the destination folder (if exists) and returns it's name
        """
        from shutil import copyfile
        dst_name = str(Path(target_dir) / Path(source).name)
        try:
            copyfile(source, dst_name)
        except FileNotFoundError:
            pass
        return Path(source).name

    if rom_content is not None: rom_content = copy_file(rom_content)
    if dram0_content is not None: dram0_content = copy_file(dram0_content)
    if dram1_content is not None: dram1_content = copy_file(dram1_content)

    def top():
        return FpgaSystem(
            rom_content=rom_content,
            dram0_content=dram0_content,
            dram1_content=dram1_content,
            dram_size=dram_size,
            rom_size=rom_size
        )

    netlist = Build.generate_rtl(
        top,
        Path(target_dir) / file_name,
        back_end=create_back_end(),
        name_prefix = "fpga_system",
        top_level_prefix = None
    )
    top_level_name = netlist.get_module_class_name(netlist.top_level)
    return top_level_name

def generate_uart(file_name: Union[str, Path]):
    class ApbUart(globals()["ApbUart"]):
        def construct(self):
            self.bus_if.paddr.set_net_type(Unsigned(3))

    def top(): return ApbUart()

    netlist = Build.generate_rtl(
        top,
        Path(target_dir) / file_name,
        back_end=create_back_end(),
        name_prefix = "apb_uart",
        top_level_prefix = None
    )
    top_level_name = netlist.get_module_class_name(netlist.top_level)
    return top_level_name

def generate_gpio(file_name: Union[str, Path]):
    class ApbGpio(globals()["ApbGpio"]):
        def construct(self):
            self.bus_if.paddr.set_net_type(Unsigned(3))

    def top(): return ApbGpio()

    netlist = Build.generate_rtl(
        top,
        Path(target_dir) / file_name,
        back_end=create_back_end(),
        name_prefix = "apb_gpio",
        top_level_prefix = None
    )
    top_level_name = netlist.get_module_class_name(netlist.top_level)
    return top_level_name
