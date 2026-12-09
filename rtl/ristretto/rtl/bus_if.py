"""
Ristretto's bus interface: the external DRAM / non-DRAM bus, shared by the data port and the fetch port.

Pin behaviour is the Anachron bus (docs/cpu_espresso/memory.rst, bus_interface.rst; exact timing in docs/cpu_espresso/impl_bus.rst):

* DRAM (any address whose bits 27..26 differ from nram_base): page-mode bursts. Row address on the falling edge of
  n_ras_a or n_ras_b (the bank comes from an address bit chosen by bus_if_cfg_reg.dram_bank_size, swapped by
  dram_bank_swap), then one column per clock, the low byte with n_cas_0 in the first half of the cycle and the high
  byte with n_cas_1 in the second half. A burst ends when the requester drops 'valid'; then one precharge cycle.
* Non-DRAM (bits 27..26 == nram_base): no bursts; 8-bit transfers (a 16-bit request becomes two), n_nren qualifies
  the cycle, at least one wait state: (address bits 31..28) - 1 internal ones, then n_wait.
* Refresh (with the refresh generator, refresh.py): RAS-only cycles on both banks, every bus_if_cfg_reg.
  refresh_counter cycles (default 0x80), with an 11-bit row counter; bus_if_cfg_reg.refresh_disable turns it off.

* DMA (with a DMA controller, dma.py): one 8-bit transfer per request, as a DRAM cycle with non-DRAM timing that
  asserts the channel's n_dack and leaves the data bus to the peripheral (dma_first, dma_wait for the wait states of
  address bits 31..28 and n_wait, dma_last). RAS, n_dack and n_we for the whole cycle; CAS (on the lane of address
  bit 0) from dma_wait on for a read (memory to I/O: the DRAM drives the data, the peripheral takes it when n_dack
  rises), only in dma_last for a write (I/O to memory: the DRAM latches the peripheral's data when CAS falls, after
  the wait states that gave the peripheral time to drive it). tc with n_dack on a channel's last transfer.
* Bus master (a DMA channel in master mode): the bus is released (bus_en low, every strobe inactive, the data bus not
  driven) with the channel's n_dack low, for as long as the request stays up.

Requesters are served in priority order refresh, DMA, data, fetch; arbitration happens in the idle state only, and
the winner keeps the bus until its burst (or bus-master grant) ends. Read data comes back on the owner's response
port in the cycle after the beat's column cycle, from the middle of that cycle (a register loaded at E1).

bus_if_cfg_reg (CSR 0x0200): bits 7..0 refresh divider, 8 refresh disable, 10..9 DRAM bank size (0: 128k, 1: 512k,
2: 2M, 3: 8M per bank: the bank select is word-address bit 16, 18, 20 or 22), 11 bank swap, 12 single bank (both
n_ras signals select the same bank).
"""
try:
    from .rt_types import *
    from .cells import CasGate, EnFSM
    from .refresh import Refresh
    from .cells import ClockEnable
except ImportError:
    from rt_types import *
    from cells import CasGate, EnFSM
    from refresh import Refresh
    from cells import ClockEnable


class BusIf(GenericModule):
    clk = ClkPort()
    clk_b = ClkPort(auto_port_names="clk_b", optional=True)   # the latch window clock (cells.py, "Clocking")
    clk_en = ClkEnPort()                 # the core clock's enable (cells.py, "Clocking"): its registers bind to it
    rst = RstPort()

    data_req = Input(BusRequestIf)
    data_rsp = Output(BusResponseIf)
    fetch_req = Input(BusRequestIf)
    fetch_rsp = Output(BusResponseIf)
    dma_req = Input(DmaRequestIf)        # tie valid to 0 without a DMA controller
    master_grant = Output(logic)         # the bus is released to a bus master
    split = Input(SplitBusIf)            # split-bus operation of channel 0's pins (split_bus.py)

    # bus_if_cfg_reg
    cfg_write = Input(logic)
    cfg_wdata = Input(Data)
    cfg_rdata = Output(Data)

    dram = Output(ExternalBusIf)

    clk16 = Input(logic)                 # the pin clock (twice the core clock's frequency; cells.py "Clocking")
    phase = Input(logic)                 # cells.ClockPhase's

    def construct(self, nram_base: int = 0, refresh: bool = True, cfg_latches: bool = False, gating: bool = False):
        self.nram_base = nram_base
        self.gating = gating              # clock-gated load registers (cells.ClockEnable; needs gated clocks)
        self.refresh = refresh            # with the refresh generator (refresh.py); without it no refresh cycles
        self.cfg_latches = cfg_latches    # bus_if_cfg_reg in latches (cells.ClockEnable.cfg_latch)

    def body(self):
        # ---- configuration register
        # (written in a CSR write's access cycle, cfg_write; reset value 0x80: refresh every 128 cycles)
        cfg = Wire(Unsigned(13))
        cfg <<= ClockEnable(clk_en=self.clk_en, clk=self.clk, clk_b=self.clk_b, rst=self.rst, en=self.cfg_write, gating=False,
                            latches=self.cfg_latches).cfg_latch(self.cfg_wdata[12:0], 13, reset_value=0x80)
        refresh_divider = cfg[7:0]
        refresh_disable = Wire(logic)
        refresh_disable <<= cfg[8]
        bank_size = cfg[10:9]
        bank_swap = Wire(logic)
        bank_swap <<= cfg[11]
        single_bank = Wire(logic)
        single_bank <<= cfg[12]

        # ---- refresh requests (refresh.py)
        refresh_done = Wire(logic)
        if self.refresh:
            rgen = Refresh()
            rgen.divider <<= refresh_divider
            rgen.off <<= refresh_disable
            rgen.done <<= refresh_done
            refresh_req = rgen.req
            refresh_row = rgen.row
        else:
            refresh_req = 0
            refresh_row = 0
        refresh_cnt = refresh_divider          # read back in bus_if_cfg_reg bits 7..0
        self.cfg_rdata <<= concat("19'b0", single_bank, bank_swap, bank_size, refresh_disable, refresh_cnt)

        # ---- state machine
        class BusState(Enum):
            idle = 0
            first = 1           # DRAM: row cycle and first column
            middle = 2          # DRAM: further columns
            precharge = 3
            nr_first = 4        # non-DRAM: address cycle
            nr_wait = 5         # non-DRAM: wait states, then the (first) byte
            nr_dual = 6         # non-DRAM 16-bit: gap between the two bytes
            nr_dual_first = 7
            nr_dual_wait = 8
            nr_last = 9
            refresh = 10
            dma_first = 11      # DMA: RAS, n_dack (row address in the first half, then the column)
            dma_wait = 12       # DMA: wait states (address bits 31..28 minus one, then n_wait)
            dma_last = 13       # DMA: the last cycle (CAS for a write to memory)
            external = 14       # bus released to a bus master

        # Reset in a DRAM burst (first, middle) ends it the way a dropped request does: the request is masked, the
        # beat in flight completes (RAS, WE, column address and write data unchanged under its CAS pulses), then
        # precharge and idle. An immediate reset would cut the CAS pulses short (runt pulses, a byte written with
        # whatever is on the bus). brst resets the state machine and the pin timing registers outside a burst; the
        # registers of the access itself (address, write data, direction) reset only once the bus is idle (drst).
        # Non-DRAM cycles and refresh are cut at the reset edge (their strobes are plain flip-flops: no runt).
        brst = Wire(logic)
        drst = Wire(logic)
        fsm = EnFSM()
        fsm.reset_port <<= brst
        fsm.reset_value <<= BusState.idle
        fsm.default_state <<= BusState.idle
        state = Wire()
        next_state = Wire()
        state <<= fsm.state
        next_state <<= fsm.next_state
        idle = state == BusState.idle
        dma_cycle = (state == BusState.dma_first) | (state == BusState.dma_wait) | (state == BusState.dma_last)
        brst <<= self.rst & (state != BusState.first) & (state != BusState.middle) & ~dma_cycle
        drst <<= self.rst & idle

        # ---- split-bus operation of channel 0's pins (split_bus.py; docs/cpu_espresso/dma.rst, "Split-bus support").
        # An external master on the same clock requests one RAS bank with drq_0 (split.request: synchronized or not,
        # polarity applied, 0 while disabled). From the edge that sees the request, no new cycle starts that would
        # use the bank's RAS pin (single-bank operation: either pin), fall in the I/O window, refresh, or release the
        # bus to a bus master; a running burst on the bank ends after its current beat. The grant (n_dack_0 low, the
        # bank's RAS driver off) follows one cycle in which the bank's RAS, a non-DRAM cycle in the I/O window and a
        # bus-master grant are all inactive, so n_dack_0 falls exactly one cycle after the last of them (the external
        # master may infer the grant one cycle after it saw RAS and its chip select inactive). When the request drops,
        # n_dack_0 rises and the RAS driver comes back on with the pin high; the cycle after that the bus is the CPU's
        # again, but no cycle drives the bank's RAS low before the pin (n_ras_X_in) has been seen high at two
        # consecutive edges (the external master's precharge).
        SP_IDLE, SP_WAIT, SP_GRANT, SP_RELEASE = 0, 1, 2, 3
        sp = Wire(Unsigned(2))
        split_req = self.split.request
        blocking = split_req | (sp != SP_IDLE)
        guard_blk = Wire(logic)              # the precharge guard after a grant (below)
        lock_a = self.split.bank_a | single_bank
        lock_b = ~self.split.bank_a | single_bank

        def bank_of(a):
            return Select(bank_size, a[16], a[18], a[20], a[22])

        def on_locked_pin(b):
            """a DRAM cycle in bank b drives a locked RAS pin (the pin selection of ras_a / ras_b below)"""
            return ((lock_a & ((b == bank_swap) | (~bank_swap & single_bank))) |
                    (lock_b & ((b != bank_swap) | (bank_swap & single_bank))))

        def in_io_window(a):
            """word address a (byte address bits 31..1) in the I/O window: byte address bits 22..9 = a[21:8]"""
            return ((a[21:8] ^ self.split.io_test) & self.split.io_mask) == 0

        def blocked(a):
            """a CPU access (fetch or data) to word address a may not start (or continue its burst)"""
            return Select(a[26:25] == self.nram_base,
                          (blocking | guard_blk) & on_locked_pin(bank_of(a)),
                          blocking & in_io_window(a))
        fetch_blk = blocked(self.fetch_req.addr)
        data_blk = blocked(self.data_req.addr)
        dma_blk = Select(self.dma_req.is_master,
                         (blocking | guard_blk) & on_locked_pin(bank_of(self.dma_req.addr[31:1])),
                         blocking | guard_blk)
        refresh_blk = blocking | guard_blk
        fetch_valid = self.fetch_req.valid & ~fetch_blk
        data_valid = self.data_req.valid & ~data_blk
        dma_valid = self.dma_req.valid & ~dma_blk

        # owner: 0 fetch, 1 data, 2 refresh, 3 DMA (chosen in idle, held until the bus is idle again)
        owner_comb = SelectFirst(refresh_req & ~refresh_blk, 2, dma_valid, 3, data_valid, 1, default_port=0)
        owner = Wire(Unsigned(2))
        owner <<= Select(idle, Reg(owner_comb, clock_en=idle & self.clk_en, reset_port=brst), owner_comb)
        is_fetch = owner == 0
        is_data = owner == 1
        is_refresh = owner == 2
        is_dma = owner == 3
        dma_master = is_dma & self.dma_req.is_master

        # row_gate: a cycle with a row phase starts from idle only if its row has been on the pins since Q3 (below)
        row_gate = Wire(logic)
        req_waiting = Select(owner, fetch_valid, data_valid, 1, dma_valid) & ~self.rst     # (before row_gate)
        req_valid = req_waiting & row_gate
        req_addr = Select(owner, self.fetch_req.addr, self.data_req.addr, 0, self.dma_req.addr[31:1])
        req_rnw = Select(owner, self.fetch_req.read_not_write, self.data_req.read_not_write, 1, self.dma_req.read_not_write)
        dma_lane = concat(self.dma_req.addr[0], ~self.dma_req.addr[0])
        req_byte_en = Select(owner, self.fetch_req.byte_en, self.data_req.byte_en, 0, dma_lane)
        req_data = Select(owner, self.fetch_req.data, self.data_req.data, 0, 0)

        accept = Wire(logic)
        accept_states = idle | (state == BusState.first) | (state == BusState.middle)
        self.fetch_req.ready <<= accept_states & is_fetch & ~fetch_blk & row_gate
        self.data_req.ready <<= accept_states & is_data & ~data_blk & row_gate
        self.dma_req.ready <<= idle & is_dma & ~dma_blk & row_gate
        start = idle & req_valid
        accept <<= req_valid & accept_states & ~is_refresh
        refresh_done <<= state == BusState.refresh

        req_nram = (req_addr[26:25] == self.nram_base) & ~is_refresh & ~is_dma
        req_dram = ~req_nram & ~is_refresh & ~is_dma          # DMA cycles have their own states, with DRAM addressing
        req_dma = is_dma & ~self.dma_req.is_master
        # the registers loaded at the start of a bus cycle (reset by brst) and at each accepted beat (reset by drst),
        # each group behind one clock gate with `gating` (or a clock enable)
        on_start = ClockEnable(clk=self.clk, rst=brst, en=start, gating=self.gating, clk_en=self.clk_en)
        on_accept = ClockEnable(clk=self.clk, rst=drst, en=accept, gating=self.gating, clk_en=self.clk_en)
        dram_muxing = Select(start, on_start.reg(req_dram | req_dma, reset_port=brst), req_dram | req_dma)
        # a non-DRAM cycle in the split-bus I/O window (held for the cycle's duration)
        cur_io = on_start.reg(in_io_window(req_addr) & req_nram, reset_port=brst)

        # wait states: address bits 31..28 minus one (0 -> 15)
        req_ws = (req_addr[30:27] - 1)[3:0]
        ws_store = on_start.reg(req_ws, reset_port=brst)
        ws = Wire(Unsigned(4))
        waiting_state = (state == BusState.nr_wait) | (state == BusState.nr_dual_wait) | (state == BusState.dma_wait)
        ws <<= Reg(Select(start,
                          Select(ws == 0,
                                 (ws - waiting_state)[3:0],
                                 Select(state == BusState.nr_dual, 0, ws_store)),
                          req_ws))
        waiting = ~self.dram.n_wait | (ws != 0)
        nr_16bit = Wire(logic)
        nr_16bit <<= on_start.reg((req_byte_en == 3) & req_nram, reset_port=brst)
        nr_access = Wire(logic)
        nr_access <<= on_start.reg(req_nram, reset_port=brst)

        fsm.add_transition(BusState.idle, req_valid & is_refresh, BusState.refresh)
        fsm.add_transition(BusState.idle, req_valid & req_nram, BusState.nr_first)
        fsm.add_transition(BusState.idle, req_valid & req_dram, BusState.first)
        fsm.add_transition(BusState.idle, req_valid & req_dma, BusState.dma_first)
        fsm.add_transition(BusState.idle, req_valid & dma_master, BusState.external)
        fsm.add_transition(BusState.dma_first, 1, BusState.dma_wait)
        fsm.add_transition(BusState.dma_wait, waiting, BusState.dma_wait)
        fsm.add_transition(BusState.dma_wait, ~waiting, BusState.dma_last)
        fsm.add_transition(BusState.dma_last, 1, BusState.idle)
        fsm.add_transition(BusState.external, self.dma_req.valid & self.dma_req.is_master, BusState.external)
        fsm.add_transition(BusState.external, ~(self.dma_req.valid & self.dma_req.is_master), BusState.idle)
        fsm.add_transition(BusState.first, ~req_valid, BusState.precharge)
        fsm.add_transition(BusState.first, req_valid, BusState.middle)
        fsm.add_transition(BusState.middle, ~req_valid, BusState.precharge)
        fsm.add_transition(BusState.precharge, 1, BusState.idle)
        fsm.add_transition(BusState.nr_first, 1, BusState.nr_wait)
        fsm.add_transition(BusState.nr_wait, waiting, BusState.nr_wait)
        fsm.add_transition(BusState.nr_wait, ~waiting & nr_16bit, BusState.nr_dual)
        fsm.add_transition(BusState.nr_wait, ~waiting & ~nr_16bit, BusState.nr_last)
        fsm.add_transition(BusState.nr_dual, 1, BusState.nr_dual_first)
        fsm.add_transition(BusState.nr_dual_first, 1, BusState.nr_dual_wait)
        fsm.add_transition(BusState.nr_dual_wait, waiting, BusState.nr_dual_wait)
        fsm.add_transition(BusState.nr_dual_wait, ~waiting, BusState.nr_last)
        fsm.add_transition(BusState.nr_last, 1, BusState.idle)
        fsm.add_transition(BusState.refresh, 1, BusState.idle)

        # ---- address
        bank_sel = Select(bank_size, req_addr[16], req_addr[18], req_addr[20], req_addr[22])
        bank = Select(start, on_start.reg(bank_sel, reset_port=brst), bank_sel)
        row_in = Select(dram_muxing,
                        req_addr[21:11],
                        concat(req_addr[21], req_addr[19], req_addr[17], req_addr[15:8]))
        row = Wire(Unsigned(11))
        row <<= on_start.reg(Select(is_refresh, row_in, refresh_row), reset_port=brst)
        # the row a cycle starting from idle at the next E0 will use (computed without `start`, which row_gate gates),
        # and for row_gate the same per requester, from its own address (in parallel with the arbitration, which
        # then picks one of four bits, instead of comparing behind the owner's multiplexers)
        def row_of(a, dram):
            return Select(dram, a[21:11], concat(a[21], a[19], a[17], a[15:8]))
        row_next = Select(is_refresh, row_of(req_addr, req_dram | req_dma), refresh_row)
        col = Wire(Unsigned(11))
        col <<= on_accept.reg(Select(dram_muxing,
                                     req_addr[10:0],
                                     concat(req_addr[20], req_addr[18], req_addr[16], req_addr[7:0])),
                              reset_port=drst)
        rnw = Wire(logic)
        # a bus-master grant releases the bus: n_we stays inactive (the channel's read_not_write bit means nothing there)
        rnw <<= Reg(req_rnw | dma_master, clock_en=start & self.clk_en, reset_port=drst, reset_value_port=1)
        drive_data = Wire(logic)
        drive_data <<= Reg(~req_rnw & ~is_dma, clock_en=start & self.clk_en, reset_port=drst)     # DMA: the peripheral's data
        byte_en = Wire(Unsigned(2))
        byte_en <<= Select(accept, on_accept.reg(req_byte_en, reset_port=drst), req_byte_en)
        wdata = Wire(Half)
        wdata <<= on_accept.reg(Select(req_byte_en[0], concat(req_data[7:0], req_data[7:0]), req_data), reset_port=drst)

        # ---- control pins, registered (glitch-free)
        ras_active = ((next_state == BusState.first) | (next_state == BusState.middle) | (next_state == BusState.precharge) |
                      (next_state == BusState.dma_first) | (next_state == BusState.dma_wait) | (next_state == BusState.dma_last))
        ras_a = Reg((ras_active & ((bank == bank_swap) | (~bank_swap & single_bank))) | (next_state == BusState.refresh), reset_port=brst)
        ras_b = Reg((ras_active & ((bank != bank_swap) | (bank_swap & single_bank))) | (next_state == BusState.refresh), reset_port=brst)
        n_nren = Wire(logic)
        n_nren <<= Reg((next_state != BusState.nr_first) & (next_state != BusState.nr_wait) &
                       (next_state != BusState.nr_dual_first) & (next_state != BusState.nr_dual_wait), reset_value_port=1)
        nr_cas = ((state == BusState.nr_dual_first) | (state == BusState.nr_first) |
                  (waiting & ((state == BusState.nr_dual_wait) | (state == BusState.nr_wait))))
        # DMA: CAS in the next cycle (registered below): a read from dma_wait on (after dma_first and each dma_wait
        # cycle), a write in dma_last only (after the last dma_wait cycle). From the current state, the wait count and
        # n_wait, not from next_state, which depends on the requests (the memory unit's comes late, and nr_cas_1 feeds
        # the falling-edge data_out_low: a half-cycle path). Under reset a write's CAS doesn't fall (the peripheral no
        # longer drives the data): a RAS-only cycle instead
        dma_cas = Select(rnw, (state == BusState.dma_wait) & ~waiting & ~self.rst,
                         (state == BusState.dma_first) | (state == BusState.dma_wait))
        nr_cas_0 = (nr_cas & (~nr_16bit | (state == BusState.nr_first) | (state == BusState.nr_wait))) | dma_cas
        nr_cas_1 = (nr_cas & (~nr_16bit | (state == BusState.nr_dual_first) | (state == BusState.nr_dual_wait))) | dma_cas
        nr_n_cas_0 = Wire(logic)
        nr_n_cas_0 <<= Reg(~nr_cas_0 | ~byte_en[0], reset_value_port=1)
        nr_n_cas_1 = Wire(logic)
        nr_n_cas_1 <<= Reg(~nr_cas_1 | ~byte_en[1], reset_value_port=1)
        no_col = ((next_state == BusState.idle) | (next_state == BusState.precharge) | (next_state == BusState.nr_first) |
                  (next_state == BusState.nr_wait) | (next_state == BusState.nr_dual) | (next_state == BusState.nr_dual_first) |
                  (next_state == BusState.nr_dual_wait) | (next_state == BusState.nr_last) | (next_state == BusState.refresh) |
                  (next_state == BusState.dma_first) | (next_state == BusState.dma_wait) | (next_state == BusState.dma_last) |
                  (next_state == BusState.external))
        win_a_0 = Wire(logic)
        win_a_0 <<= Reg(~byte_en[0] | no_col, reset_value_port=1, reset_port=brst)
        win_a_1 = Wire(logic)
        win_a_1 <<= Reg(~byte_en[1] | no_col, reset_value_port=1, reset_port=brst)

        self.dram.n_ras_a <<= ~ras_a
        self.dram.n_ras_b <<= ~ras_b

        # split-bus state: waiting for the bank (and the I/O window) to be free, then granted until the request drops
        io_running = cur_io & ((state == BusState.nr_first) | (state == BusState.nr_wait) | (state == BusState.nr_dual) |
                               (state == BusState.nr_dual_first) | (state == BusState.nr_dual_wait))
        split_busy = (ras_a & lock_a) | (ras_b & lock_b) | io_running | (state == BusState.external)
        sp_next = SelectFirst((sp == SP_IDLE) & split_req, SP_WAIT,
                              (sp == SP_WAIT) & ~split_req, SP_IDLE,
                              (sp == SP_WAIT) & ~split_busy, SP_GRANT,
                              (sp == SP_GRANT) & ~split_req, SP_RELEASE,
                              sp == SP_RELEASE, SP_IDLE,
                              default_port=sp)
        sp <<= Reg(sp_next)
        split_grant_next = sp_next == SP_GRANT
        # the precharge guard: armed by a grant, cleared once the locked pin(s) read high at two consecutive edges
        in_a_1 = Reg(self.dram.n_ras_a_in, reset_value_port=1)
        in_a_2 = Reg(in_a_1, reset_value_port=1)
        in_b_1 = Reg(self.dram.n_ras_b_in, reset_value_port=1)
        in_b_2 = Reg(in_b_1, reset_value_port=1)
        guard_ok = (~lock_a | (in_a_1 & in_a_2)) & (~lock_b | (in_b_1 & in_b_2))
        guard_armed = Wire(logic)
        guard_armed <<= Reg(SelectFirst(sp == SP_GRANT, 1, guard_ok, 0, default_port=guard_armed))
        guard_blk <<= guard_armed & ~guard_ok
        self.dram.n_we <<= rnw
        self.dram.data_out_en <<= drive_data
        self.dram.n_nren <<= n_nren

        second_byte = Wire(logic)
        second_byte <<= Reg(Select(n_nren, second_byte | nr_cas_1, 0))
        read_beat = ((state == BusState.first) | (state == BusState.middle) |
                     ((state == BusState.nr_wait) & ~waiting & ~nr_16bit) |
                     ((state == BusState.nr_dual_wait) & ~waiting)) & rnw
        # rsp_be: the beat's byte enables, held from its column cycle (byte_en already shows the next beat's in C+1)
        rsp_be = Reg(byte_en)
        din_low_en = (state == BusState.nr_wait) | (state == BusState.first) | (state == BusState.middle)
        nr_din_high_en = state == BusState.nr_dual_wait

        def rsp_mux(din_low, din_high):
            return Select(rsp_be, 0, concat("8'b0", din_low), concat("8'b0", din_high), concat(din_high, din_low))

        rsp_data = Wire(Half)
        # ---- Pin timing. clk16, the pin clock, has its rising edges at E0 (the start of a core cycle, where clk_a
        # rises) and E1 (the middle, where clk_b rises): `phase` is 0 / 1 there; its falling edges at the quarter
        # points Q1 and Q3 (`phase` 1 / 0 there). Every strobe comes from flip-flops on clk16 or clk_a, with no clock
        # in a gate (CAS: see below); the strobes change at E0/E1, the address and the write data at Q1/Q3, a quarter
        # cycle (31 ns at 8 MHz) from every strobe edge:
        #   n_cas_0 low from E1 to the next E0, n_cas_1 from E0 to E1 of the next cycle;
        #   the column address at Q1 of its column cycle: set up a quarter before CAS0 falls (E1), held a quarter
        #   after the previous beat's CAS1 fell (E0); the row (from E0 of a row-phase cycle, with RAS) until Q1;
        #   write data: the low byte at Q1 (CAS0 falls at E1), the high byte at Q3 (CAS1 falls at E0).
        #   Read data is sampled on clk16 where its CAS rises: the low byte at E0, the high byte at E1.
        # The clk16 register the core reads (rsp_data) changes only at E1, so clk_a never samples it at the edge it
        # changes (scripts/ristretto.sdc: no hold check from clk16 to clk_a); the fetch queue's latches (open from E1
        # to Q3) take it in the window that starts as it changes.
        ph = self.phase
        at_e1 = ph               # at a clk16 rising edge: E1 (else E0)
        at_q1 = ph               # at a clk16 falling edge: Q1 (else Q3)
        # CAS: the DRAM window (dram_n_cas_*, clk16 flip-flops loaded from win_a_*: CAS0 low from E1 to E0, CAS1
        # from E0 to E1) ANDed with the non-DRAM strobe (nr_n_cas_*, clk_a flip-flops: their inputs include the
        # memory unit's late request, a full-cycle path that a clk16 register loaded at E0 would make a half-cycle
        # one in STA). Glitch-free: at any edge at most one of the
        # two inputs changes (DRAM beats and non-DRAM/DMA strobes never meet at an edge: a precharge or idle
        # cycle separates them). An explicit gate (cells.CasGate).
        dram_n_cas_0 = Wire(logic)
        dram_n_cas_0 <<= Reg(Select(at_e1, 1, win_a_0), clock_port=self.clk16, clock_en=1, reset_port=0)
        dram_n_cas_1 = Wire(logic)
        dram_n_cas_1 <<= Reg(Select(at_e1, win_a_1 | brst, 1), clock_port=self.clk16, clock_en=1, reset_port=0)
        cas = CasGate()
        cas.win_0 <<= dram_n_cas_0
        cas.nr_0 <<= nr_n_cas_0
        cas.win_1 <<= dram_n_cas_1
        cas.nr_1 <<= nr_n_cas_1
        self.dram.n_cas_0 <<= cas.n_cas_0
        self.dram.n_cas_1 <<= cas.n_cas_1
        # address: the row of a row-phase cycle (RAS or n_nren falls at its E0) from Q3 of the cycle before to Q1 of the
        # row-phase cycle: a quarter cycle of setup and of hold around the strobe. At Q3 (a falling edge of clk16) the
        # next state is known if the request has settled by then: row_early takes the row the cycle will use (in idle
        # the arbitration winner's, row_next; before the second byte of a 16-bit non-DRAM access, the access's) and
        # row_shown whether a row phase follows. A cycle that would start from idle at E0 with a row that isn't the
        # one shown (a request that came or changed after Q3) waits for the next cycle (row_gate, above). Then the
        # column (col_q, at every falling edge; col changes at E0 only) from Q1.
        row_phase_next = ((next_state == BusState.first) | (next_state == BusState.nr_first) |
                          (next_state == BusState.nr_dual_first) | (next_state == BusState.refresh) |
                          (next_state == BusState.dma_first))
        row_early = NegReg(Select(idle, row, row_next), clock_port=self.clk16, clock_en=~at_q1, reset_port=0)
        row_shown = Wire(logic)
        # (in idle: whether a request with a row phase is waiting, not next_state, which row_gate holds in idle)
        row_phase_coming = Select(idle, row_phase_next, req_waiting & ~dma_master)
        row_shown <<= NegReg(Select(at_q1, row_phase_coming, 0), clock_port=self.clk16, clock_en=1, reset_port=0)
        row_match = Select(owner,
                           row_early == row_of(self.fetch_req.addr, self.fetch_req.addr[26:25] != self.nram_base),
                           row_early == row_of(self.data_req.addr, self.data_req.addr[26:25] != self.nram_base),
                           row_early == refresh_row,
                           row_early == row_of(self.dma_req.addr[31:1], 1))
        row_gate <<= ~idle | dma_master | (row_shown & row_match)
        col_q = NegReg(col, clock_port=self.clk16, clock_en=1, reset_port=0)
        self.dram.addr <<= Select(row_shown, col_q, row_early)
        # write data: the low byte at Q1 (it goes out with CAS0), the high byte at Q3 (with CAS1), one register
        # loading at both, so STA times both selections against the quarter cycle from E0 to Q1: they come from
        # registers only. A non-DRAM 16-bit write (nr_access & nr_16bit) sends the low byte in the first transfer and
        # the high byte in the second, which starts after nr_dual_first (second_byte is set from the cycle after).
        dual_first = state == BusState.nr_dual_first
        dout_low = Select(nr_access,
                          wdata[7:0],
                          Select(nr_16bit & (second_byte | dual_first | ~nr_n_cas_1), wdata[7:0], wdata[15:8]))
        dout_high = Select(nr_access,
                           wdata[15:8],
                           Select(nr_16bit & (second_byte | dual_first), wdata[7:0], wdata[15:8]))
        self.dram.data_out <<= NegReg(Select(at_q1, dout_high, dout_low), clock_port=self.clk16, clock_en=1, reset_port=0)

        # ---- read data, where its CAS rises: din_low (and a non-DRAM 16-bit read's second byte) at E0 at the end
        # of the beat's cycle C, the response at E1 of C+1 (a DRAM beat's high byte straight from the pins, CAS1
        # rising there), valid from the middle of C+1. With `gating`, without hold multiplexers: din_low and
        # nr_din_high each behind a clock gate on clk16 (enabled at E0), rsp_data on clk_b (every E1); otherwise on
        # clk16 with clock enables. Not on clk_a: the data is held only until its CAS has risen (t_OFF, possibly 0),
        # and clk_a's gates sit behind its clock tree, deeper than the CAS pins' clock (about 1.5 ns later at the
        # typical corner).
        din_low = Wire(Byte)
        if self.gating:
            din_low <<= ClockEnable(clk=self.clk16, rst=0, en=~at_e1 & din_low_en).reg(self.dram.data_in, reset_port=0)
            nr_din_high = ClockEnable(clk=self.clk16, rst=0, en=~at_e1 & nr_din_high_en).reg(self.dram.data_in, reset_port=0)
        else:
            din_low <<= Reg(self.dram.data_in, clock_port=self.clk16, clock_en=~at_e1 & din_low_en, reset_port=0)
            nr_din_high = Reg(self.dram.data_in, clock_port=self.clk16, clock_en=~at_e1 & nr_din_high_en, reset_port=0)
        din_high = Select(nr_access, self.dram.data_in, Select(nr_16bit, din_low, nr_din_high))
        if self.gating:
            rsp_data <<= Reg(rsp_mux(din_low, din_high), clock_port=self.clk_b, reset_port=0)
        else:
            rsp_data <<= Reg(rsp_mux(din_low, din_high), clock_port=self.clk16, clock_en=at_e1, reset_port=0)

        # DMA handshake pins, registered (glitch-free): n_dack and tc for the cycles of a DMA transfer (tc on a
        # channel's last one) or a bus-master grant; bus_en low while the bus is released. n_dack and tc reset at once
        # (rst, not brst): a DMA cycle that completes under reset (its RAS and a read's CAS run on, see brst) must not
        # acknowledge a peripheral, nor must the random state after power-on
        dack_next = ((next_state == BusState.dma_first) | (next_state == BusState.dma_wait) |
                     (next_state == BusState.dma_last) | (next_state == BusState.external))
        dma_ch = Select(start, on_start.reg(self.dma_req.channel, reset_port=brst), self.dma_req.channel)
        dma_tc = Select(start, on_start.reg(self.dma_req.tc & req_dma, reset_port=brst), self.dma_req.tc & req_dma)
        # n_dack[0] belongs to split-bus operation while it is enabled: selected in front of the register, so the
        # pin is a flip-flop output whatever the mode bit does
        split_grant = split_grant_next
        dma_n_dack = Wire(Unsigned(4))
        dma_n_dack <<= ~Select(dack_next, 0, dma_ch)
        n_dack_0 = Select(self.split.enable, dma_n_dack[0], ~split_grant)
        self.dram.n_dack <<= Reg(concat(dma_n_dack[3:1], n_dack_0), reset_value_port=0xf)
        self.dram.tc <<= Reg(dack_next & dma_tc)
        bus_en = Reg(next_state != BusState.external, reset_value_port=1)
        self.dram.bus_en <<= bus_en
        # RAS driver enables: released with the rest of the bus during a bus-master grant, and the locked bank's during a
        # split-bus grant; each switches only while its RAS is high (both grants follow a cycle of the pin high, and
        # the pin is high when they end)
        not_external = next_state != BusState.external
        self.dram.n_ras_a_en <<= Reg(not_external & ~(split_grant_next & lock_a), reset_value_port=1)
        self.dram.n_ras_b_en <<= Reg(not_external & ~(split_grant_next & lock_b), reset_value_port=1)
        self.master_grant <<= state == BusState.external

        self.data_rsp.valid <<= Reg(read_beat & is_data)
        self.fetch_rsp.valid <<= Reg(read_beat & is_fetch)
        self.data_rsp.data <<= rsp_data
        self.fetch_rsp.data <<= rsp_data
