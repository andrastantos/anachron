"""Types shared by the Ristretto modules."""
import sys
from pathlib import Path
try:
    from silicon import *
except ImportError:
    sys.path.append(str((Path(__file__).parent / ".." / ".." / ".." / ".." / "silicon").absolute()))
    from silicon import *

Addr = Unsigned(32)
WordAddr = Unsigned(31)       # byte address bits 31..1: the bus works in 16-bit words
Data = Unsigned(32)
Half = Unsigned(16)
Byte = Unsigned(8)
RegAddr = Unsigned(4)
MemBase = Unsigned(18)        # base and limit registers: byte address bits 27..10
CsrAddr = Unsigned(16)

class ExternalBusIf(Interface):
    """The pins of the external bus: Espresso's members, so the generated ports are the same, plus the RAS pins'
    driver enables and inputs (docs/cpu_espresso/dma.rst, "Pin drivers and bus-interface signals"): the pad ring or
    the FPGA wrapper drives n_ras_X while n_ras_X_en is high and returns the pin's level in n_ras_X_in (shared with
    an external master in split-bus operation). The other strobes, the address and n_we are driven while bus_en is
    high, the data while data_out_en is."""
    n_ras_a       = logic
    n_ras_b       = logic
    n_ras_a_en    = logic
    n_ras_b_en    = logic
    n_ras_a_in    = Reverse(logic)
    n_ras_b_in    = Reverse(logic)
    n_cas_0       = logic
    n_cas_1       = logic
    addr          = Unsigned(11)
    n_we          = logic
    data_in       = Reverse(Byte)
    data_out      = Byte
    data_out_en   = logic
    n_nren        = logic
    n_wait        = Reverse(logic)
    n_dack        = Unsigned(4)
    tc            = logic
    bus_en        = logic

class BusRequestIf(ReadyValid):
    """A bus request: one 16-bit beat. A requester keeps 'valid' up for consecutive beats of a burst (DRAM only,
    within one 512-byte page); dropping 'valid' ends the burst."""
    addr           = WordAddr
    read_not_write = logic
    byte_en        = Unsigned(2)
    data           = Half

class BusResponseIf(Interface):
    """Read data for the requester that owns the bus, in request order."""
    valid = logic
    data  = Half

class DmaRequestIf(ReadyValid):
    """A DMA transfer (or a bus-master grant) from the DMA controller to the bus interface: one 8-bit transfer per
    accepted request ('ready' in the bus's idle state). For a bus-master channel 'valid' is the master's request
    level: the bus stays released while it is up."""
    addr           = Addr               # byte address, wait states in bits 31..28
    read_not_write = logic              # 1: from memory (DRAM read cycle), 0: to memory (DRAM write cycle)
    channel        = Unsigned(4)        # one-hot: the n_dack to assert
    tc             = logic              # the channel's last transfer
    is_master      = logic              # bus-master request: release the bus instead of a transfer

class SplitBusIf(Interface):
    """Split-bus operation of channel 0's pins (split_bus.py) to the bus interface: whether it is enabled, the
    request level (polarity and synchronization applied; 0 while disabled), the bank it takes (1: n_ras_a) and the
    I/O window (mask and values for address bits 9..22)."""
    enable  = logic
    request = logic
    bank_a  = logic
    io_mask = Unsigned(14)
    io_test = Unsigned(14)

class CsrPortIf(Interface):
    """CSR accesses for blocks outside the core (timer, DMA, event counters later): the core drives address,
    strobes and write data in the cycle of the access; a block that implements the address sets 'claimed' and
    returns 'rdata' combinationally."""
    addr    = CsrAddr
    read    = logic
    write   = logic
    wdata   = Data
    rdata   = Reverse(Data)
    claimed = Reverse(logic)
