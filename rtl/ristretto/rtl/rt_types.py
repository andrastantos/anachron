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
    """The pins of the external bus: the same members as Espresso's, so the generated ports are the same."""
    n_ras_a       = logic
    n_ras_b       = logic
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
