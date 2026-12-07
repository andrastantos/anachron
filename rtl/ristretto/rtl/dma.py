"""
Ristretto's DMA controller: up to 4 channels (cpu_espresso/dma.rst, csr_summary.rst, uarch.rst; written from the
documentation, with Espresso's cpu_dma.py consulted only where the documentation is silent or contradicts itself:
see doc/design.md, "DMA").

Each channel transfers bytes between a peripheral (selected by its n_dack pin; it provides or takes the data on the
bus) and memory (the controller generates the DRAM cycle and the address; it never touches the data): I/O to memory
(a DRAM write cycle) or memory to I/O (a DRAM read cycle). One byte per transfer, on the lane of address bit 0; the
address counts up by one. A channel is active from the write of its address register until its last transfer, the
one at which address >= limit: that transfer asserts the tc pin with n_dack, the channel goes inactive and, with its
interrupt enabled, sets its interrupt pending bit (dma_int_stat, write 1 to clear), which requests a CPU interrupt.

Requests: drq pins, through two synchronizer flip-flops unless the channel's no-CDC bit is set, and of the polarity
its config selects. Single mode: one transfer per rising request edge (the edge is remembered until served).
Burst mode: transfers as long as the request is up. Bus-master mode: the request is a bus request; the bus
interface releases the bus (n_dack low, bus_en low) until it drops. Channels are high or low priority; within each
group the grant rotates (round robin), and high priority wins.

CSRs (SCHEDULER mode only, as all addresses below 0x8000):
  0x0300 + 4i  dma_cha_i_addr    R/W  current address (32 bits; wait states in bits 31..28); writing it activates the
                                      channel (and forgets a remembered single-mode request edge)
  0x0301 + 4i  dma_cha_i_limit   R/W  address of the last transfer
  0x0302 + 4i  dma_cha_i_config  R/W  bit 0 single, 1 read_not_write (from memory), 2 int_enable, 3 is_master,
                                      4 high_priority, 5 req_polarity (1: active high), 6 req_no_cdc; writing it
                                      deactivates the channel (program config, limit, then addr)
  0x0303 + 4i  dma_cha_i_status  R    bit 0 active, 1 req_pending, 2 int_pending
  0x0310       dma_int_stat      R/W1C one interrupt pending bit per channel
All reset to 0.
"""
try:
    from .rt_types import *
    from .cells import ClockEnable
except ImportError:
    from rt_types import *
    from cells import ClockEnable

CSR_DMA_BASE = 0x0300
CSR_DMA_INT_STAT = 0x0310


def _one_hot_select(sels, values, w):
    acc = 0
    for s, v in zip(sels, values):
        acc = acc | Select(s, 0, v)
    return acc


class Dma(GenericModule):
    clk = ClkPort()
    clk_b = ClkPort(auto_port_names="clk_b", optional=True)   # the latch window clock (cells.py, "Clocking")
    clk_en = ClkEnPort()                 # the core clock's enable (cells.py, "Clocking"): its registers bind to it
    rst = RstPort()

    drq = Input(Unsigned(4))
    csr = Input(CsrPortIf)               # the core's extension CSR port (claimed / rdata are returned)
    bus_req = Output(DmaRequestIf)
    master_grant = Input(logic)          # the bus interface has released the bus to a master
    ch0_off = Input(logic)               # channel 0's pins belong to split-bus operation: the channel sees no requests
    interrupt = Output(logic)

    def construct(self, channels: int = 4, clock_gating: bool = True, latches: bool = False):
        assert 1 <= channels <= 4
        self.channels = channels
        self.clock_gating = clock_gating
        self.latches = latches            # limit and config in latches (cells.ClockEnable.cfg_latch)

    def body(self):
        n = self.channels
        clk, rst, gating = self.clk, self.rst, self.clock_gating
        c = self.csr
        rel = (c.addr - CSR_DMA_BASE)[15:0]
        in_window = (c.addr >= CSR_DMA_BASE) & (c.addr < CSR_DMA_BASE + 4 * n)
        is_int_stat = c.addr == CSR_DMA_INT_STAT

        accept = self.bus_req.valid & self.bus_req.ready
        sel = [Wire(logic) for _ in range(n)]            # one-hot: the channel presented to the bus
        lock = [Wire(logic) for _ in range(n)]           # the channel holding a bus-master grant

        addrs, limits, actives, pendings, int_pends, cfgs = [], [], [], [], [], []
        highs, masters, rnws, levels = [], [], [], []
        sel_addr = Wire(Addr)
        sel_limit = Wire(Addr)
        tc = sel_addr >= sel_limit
        next_addr = (sel_addr + 1)[31:0]
        for i in range(n):
            wr = lambda k: c.write & in_window & (rel[15:2] == i) & (rel[1:0] == k)
            def cfg_reg(en, d, w):
                ce = ClockEnable(clk_en=self.clk_en, clk=clk, clk_b=self.clk_b, rst=rst, en=en, gating=gating, latches=self.latches)
                return ce.cfg_latch(d, w) if self.latches else ce.reg(d)
            cfg = cfg_reg(wr(2), c.wdata[6:0], 7)
            def bit(b):
                w = Wire(logic)                     # logic, so that ~ inverts (on an Unsigned it is -x-1)
                w <<= cfg[b]
                return w
            single, rnw, int_en, master, high, polarity, no_cdc = (bit(b) for b in range(7))
            limit = cfg_reg(wr(1), c.wdata, 32)
            served = accept & sel[i] & ~master
            addr = ClockEnable(clk_en=self.clk_en, clk=clk, rst=rst, en=wr(0) | served, gating=gating).reg(
                Select(wr(0), next_addr, c.wdata))
            last = served & tc
            active = Wire(logic)
            active <<= Reg(SelectFirst(wr(0), 1, wr(2) | last, 0, default_port=active))
            int_pend = Wire(logic)
            int_pend <<= Reg(SelectFirst(last & int_en, 1,
                                         c.write & is_int_stat & c.wdata[i], 0, default_port=int_pend))
            # request: synchronized (or not), polarity applied
            pin = Wire(logic)
            pin <<= self.drq[i]
            raw = Wire(logic)
            raw <<= Select(no_cdc, Reg(Reg(pin, reset_port=0), reset_port=0), pin)
            level = Select(polarity, ~raw, raw)
            if i == 0:
                level = level & ~self.ch0_off
            prev = Reg(level)
            # single mode: a rising edge is remembered (`edge`) until a transfer serves it; it is a request in the
            # cycle it appears already. A transfer serves the remembered edge if there is one, else the new edge.
            req_edge = Wire(logic)                  # (not `edge`: a Verilog keyword)
            new = level & ~prev
            req_edge <<= Reg(Select(wr(0), (req_edge & ~(served & req_edge)) | (new & ~(served & ~req_edge)), 0))
            pending = active & Select(single & ~master, level, req_edge | new)
            levels.append(level)
            addrs.append(addr); limits.append(limit); actives.append(active); pendings.append(pending)
            int_pends.append(int_pend); cfgs.append(cfg); highs.append(high); masters.append(master); rnws.append(rnw)
            setattr(self, f"ch{i}_active", active)

        # arbitration: round robin within the high- and the low-priority group, high priority first
        def rr(req, last):
            """One-hot grant among req (n requests), rotating: the first requester after the one-hot `last`."""
            grant = []
            for i in range(n):
                any_term = 0
                for l in range(n):
                    order = [(l + k) % n for k in range(1, n + 1)]      # l+1, ..., l (l itself last)
                    ahead = order[:order.index(i)]
                    if not ahead:
                        any_term = any_term | last[l]
                        continue
                    blocked = req[ahead[0]]
                    for j in ahead[1:]:
                        blocked = blocked | req[j]
                    any_term = any_term | (last[l] & ~blocked)
                grant.append(req[i] & any_term)
            return grant
        high = [pendings[i] & highs[i] for i in range(n)]
        low = [pendings[i] & ~highs[i] for i in range(n)]
        any_high = 0
        for h in high:
            any_high = any_high | h
        last_high = [Wire(logic) for _ in range(n)]
        last_low = [Wire(logic) for _ in range(n)]
        g_high = rr(high, last_high)
        g_low = rr(low, last_low)
        for i in range(n):
            # the last granted channel of each group (one-hot; reset: the highest channel, so channel 0 goes first)
            last_high[i] <<= Reg(Select(accept & any_high, last_high[i], g_high[i]), reset_value_port=int(i == n - 1))
            last_low[i] <<= Reg(Select(accept & ~any_high, last_low[i], g_low[i]), reset_value_port=int(i == n - 1))
            lock[i] <<= Reg(Select(accept, Select(self.master_grant, 0, lock[i]), sel[i] & masters[i]))
            sel[i] <<= Select(self.master_grant, Select(any_high, g_low[i], g_high[i]), lock[i])

        sel_addr <<= _one_hot_select(sel, addrs, 32)
        sel_limit <<= _one_hot_select(sel, limits, 32)
        # during a bus-master grant the request is the master's request level alone: deactivating the channel (a
        # config write) doesn't take the bus back from a master that still holds it
        any_pending = 0
        for i in range(n):
            any_pending = any_pending | (sel[i] & Select(self.master_grant, pendings[i], levels[i]))
        # With configuration latches: while a limit or config register is being written (a CSR write's access cycle)
        # its latch is transparent and its new value settles during the cycle, so in that cycle the controller presents
        # nothing new to the bus (no transfer starts) and holds a running bus-master grant; registers inside the
        # controller that may take a mid-cycle value (request level history) belong to the channel being written,
        # which a config write deactivates and the activating address write resets. scripts/ristretto.sdc relies on
        # this (two-cycle paths from these latches). Without latches the freeze isn't needed.
        if self.latches:
            cfg_wr = c.write & in_window & ((rel[1:0] == 1) | (rel[1:0] == 2))
            self.bus_req.valid <<= Select(cfg_wr, any_pending, self.master_grant)
            self.bus_req.is_master <<= Select(cfg_wr, _one_hot_select(sel, masters, 1), self.master_grant)
        else:
            self.bus_req.valid <<= any_pending
            self.bus_req.is_master <<= _one_hot_select(sel, masters, 1)
        self.bus_req.addr <<= sel_addr
        self.bus_req.read_not_write <<= _one_hot_select(sel, rnws, 1)
        self.bus_req.channel <<= concat(*(["1'b0"] * (4 - n)), *reversed(sel)) if n < 4 else concat(*reversed(sel))
        self.bus_req.tc <<= tc

        intr = 0
        for p in int_pends:
            intr = intr | p
        self.interrupt <<= intr

        # CSR reads (combinational, like the core's own CSRs)
        reads = []
        for i in range(n):
            status = concat(int_pends[i], pendings[i], actives[i])
            reads += [(in_window & (rel[15:2] == i) & (rel[1:0] == 0), addrs[i]),
                      (in_window & (rel[15:2] == i) & (rel[1:0] == 1), limits[i]),
                      (in_window & (rel[15:2] == i) & (rel[1:0] == 2), concat("25'b0", cfgs[i])),
                      (in_window & (rel[15:2] == i) & (rel[1:0] == 3), concat("29'b0", status))]
        int_bits = concat(*reversed(int_pends))
        reads.append((is_int_stat, concat(f"{32 - n}'b0", int_bits)))
        rd = 0
        for s, v in reads:
            rd = rd | Select(s, 0, v)
        self.csr.rdata <<= rd
        self.csr.claimed <<= in_window | is_int_stat
