"""
Espresso's fetch unit: bursts instruction words from the bus into a small queue; the execute stage decodes straight
out of the queue's first three entries (no instruction register).

* Queue: a circular buffer of `queue_words` 16-bit words (a power of two), each with an access-violation flag; in
  latches (latches=True, the default) or flip-flops.
  The window w0, w1, w2 is the head and the two words after it; `count` says how many are valid. The execute stage
  pops 1..3 words when it completes an instruction.
* Bursts: a burst starts when the queue has room for `min_burst` words, counting words still on their way, and the
  data port isn't about to use the bus (`hold`). It continues while there is room, until the last word of a
  512-byte DRAM page, a redirect, or `hold` (unless the queue, counting words on their way, has fewer than 4). The bus interface ends a burst when 'valid' drops.
* Redirect (taken branch, mode change, exception, reset): the execute stage gives the new logical address and mode;
  the queue is emptied in the next cycle and words still on their way from the old stream are dropped.
* TASK mode: the physical word address is the logical one plus csr_pmem_base (bits 27..10 of the byte address); a
  logical address above csr_pmem_limit (compared on bits 27..10) is an access violation: no bus access, the word
  enters the queue marked AV (the execute stage raises exc_inst_av if it reaches it). Address bits 31..28 (wait
  states) pass through untranslated.
"""
try:
    from .rt_types import *
    from .cells import latch_enable
    from .fpga_ram import QueueRam
except ImportError:
    from rt_types import *
    from cells import latch_enable
    from fpga_ram import QueueRam


class Fetch(GenericModule):
    clk = ClkPort()
    clk_b = ClkPort(auto_port_names="clk_b", optional=True)   # the latch window clock (cells.py, "Clocking")
    clk_en = ClkEnPort()                 # the core clock's enable (cells.py, "Clocking"): its registers bind to it
    rst = RstPort()

    bus_req = Output(BusRequestIf)
    bus_rsp = Input(BusResponseIf)

    # redirect from the execute stage (one cycle)
    redirect = Input(logic)
    redirect_addr = Input(Addr)          # logical byte address of the next instruction
    redirect_task_mode = Input(logic)
    hold = Input(logic)                  # the data port needs the bus: start no burst, end the running one

    pmem_base = Input(MemBase)
    pmem_limit = Input(MemBase)

    # queue window towards the execute stage
    w0 = Output(Half)
    w1 = Output(Half)
    w2 = Output(Half)
    av0 = Output(logic)
    av1 = Output(logic)
    av2 = Output(logic)
    count = Output(Unsigned(4))          # valid words in the queue (0 .. queue_words)
    pop = Input(Unsigned(2))             # words the execute stage consumes this cycle

    def construct(self, queue_words: int = 8, min_burst: int = 4, latches: bool = True, ram: bool = False):
        assert queue_words in (4, 8), "queue_words must be 4 or 8"
        assert 1 <= min_burst <= queue_words
        self.queue_words = queue_words
        self.latches = latches
        self.min_burst = min_burst
        assert not (ram and (latches or queue_words != 8))
        self.ram = ram                    # FPGA builds: LUT RAM (fpga_ram.QueueRam), one copy per window word

    def body(self):
        n = self.queue_words
        pbits = (n - 1).bit_length()
        Ptr = Unsigned(pbits)
        Cnt = Unsigned(4)

        # ---- fetch address and mode (logical, in 16-bit words)
        fetch_addr = Wire(WordAddr)
        task_mode = Wire(logic)
        accept = self.bus_req.valid & self.bus_req.ready
        av_push = Wire(logic)
        advance = accept | av_push
        fetch_addr <<= Reg(Select(self.redirect,
                                  Select(advance, fetch_addr, (fetch_addr + 1)[30:0]),
                                  self.redirect_addr[31:1]))
        task_mode <<= Reg(Select(self.redirect, task_mode, self.redirect_task_mode))

        # TASK-mode translation and protection: byte address bits 27..10 = word address bits 26..9
        logical_page = fetch_addr[26:9]
        av = task_mode & (logical_page > self.pmem_limit)
        phys = Select(task_mode, fetch_addr,
                      concat(fetch_addr[30:27], (logical_page + self.pmem_base)[17:0], fetch_addr[8:0]))

        # ---- queue bookkeeping
        count = Wire(Cnt)
        inflight = Wire(Unsigned(3))      # requests accepted, response not yet received
        drop = Wire(Unsigned(3))          # responses still to come from the stream before a redirect
        rsp_keep = self.bus_rsp.valid & (drop == 0)
        push = (rsp_keep | av_push) & ~self.redirect
        room = Wire(Unsigned(4))          # free entries not yet promised to a request (count + inflight <= n)
        room <<= (n - count - inflight)[3:0]

        inflight <<= Reg((inflight + accept - self.bus_rsp.valid)[2:0])
        drop <<= Reg(Select(self.redirect,
                            Select(self.bus_rsp.valid & (drop != 0), drop, (drop - 1)[2:0]),
                            (inflight + accept - self.bus_rsp.valid)[2:0]))

        # ---- bursts
        # A burst is running once its first beat is accepted; it goes on while each cycle's beat is accepted and
        # the next one may follow. When it ends, 'valid' stays low for a cycle, so that the bus interface ends
        # the burst (precharge) instead of continuing it at the next address. The beat requested in a redirect
        # cycle still goes out; its response is dropped.
        bursting = Wire(logic)
        gap = Wire(logic)
        page_end = fetch_addr[7:0] == 0xff
        can_start = (room >= self.min_burst) & ~self.hold & ~gap
        # A data access ends the running burst, except while the queue (with the words on their way) holds fewer
        # than 4 words: the instruction after the access would then not be complete, and a new burst after the
        # access costs more than the beat the access waits (sort_insertion's inner loop: a load and a store each
        # cut the burst, the store one word before the end of the 32-bit loop branch). 4 is the best of 3..6 on the
        # opt kernels; 3 changes nothing, 5 and 6 delay the accesses too often.
        short = (count + inflight) < 4
        can_continue = (room != 0) & (~self.hold | short)
        want = Select(bursting, can_start, can_continue)
        # an access violation needs no bus: push one AV word per cycle instead, once the words requested before it
        # have arrived (they must enter the queue first)
        av_push <<= av & ~bursting & (room != 0) & (inflight == 0)
        self.bus_req.valid <<= want & ~av
        next_bursting = Select(self.redirect, accept & ~page_end, 0)
        bursting <<= Reg(next_bursting)
        gap <<= Reg((bursting | accept) & ~next_bursting)    # also after a one-beat burst
        self.bus_req.addr <<= phys
        self.bus_req.read_not_write <<= 1
        self.bus_req.byte_en <<= 3
        self.bus_req.data <<= 0

        # ---- storage
        wr_ptr = Wire(Ptr)
        rd_ptr = Wire(Ptr)
        words = [Wire(Half) for _ in range(n)]
        avs = [Wire(logic) for _ in range(n)]
        if self.ram:
            pass
        elif self.latches:
            # Latches, transparent from E1 to Q3 (while clk_b is high). Their enables (response valid, drop,
            # av_push, the write pointer) all come from flip-flops, so they have settled before E1; the redirect
            # (late, from the execute stage) is left out: a word written into an entry that a redirect empties is
            # never used. A word written in the window is counted at the next edge, so the execute stage only uses it
            # once the latch has closed: no bypass. The data must be stable from E1 to Q3: the bus interface's
            # response is loaded at E1 (and holds until the next E1), the AV flag comes from clk_a flip-flops.
            # The enable's last gate is an explicit library AND2 with clk_b on one input (cells.LatchEnable).
            for i in range(n):
                we = latch_enable(self.clk_b, (rsp_keep | av_push) & (wr_ptr == i), drive=2)
                words[i] <<= HighLatch(self.bus_rsp.data, we, reset_port=0)
                avs[i] <<= HighLatch(av_push, we, reset_port=0)
        else:
            for i in range(n):
                we = push & (wr_ptr == i)
                words[i] <<= Reg(self.bus_rsp.data, clock_en=we & self.clk_en)
                avs[i] <<= Reg(av_push, clock_en=we & self.clk_en)
        wr_ptr <<= Reg(Select(self.redirect, Select(push, wr_ptr, (wr_ptr + 1)[pbits-1:0]), 0))
        rd_ptr <<= Reg(Select(self.redirect, (rd_ptr + self.pop)[pbits-1:0], 0))
        count <<= Reg(Select(self.redirect, (count + push - self.pop)[3:0], 0))

        def at(k):
            return (rd_ptr + k)[pbits-1:0]
        if self.ram:
            q = QueueRam()
            q.wr_en <<= push
            q.wr_addr <<= wr_ptr
            q.wr_data <<= concat(av_push, self.bus_rsp.data)
            q.rd_addr_0 <<= at(0)
            q.rd_addr_1 <<= at(1)
            q.rd_addr_2 <<= at(2)
            self.w0 <<= q.rd_data_0[15:0]
            self.w1 <<= q.rd_data_1[15:0]
            self.w2 <<= q.rd_data_2[15:0]
            self.av0 <<= q.rd_data_0[16]
            self.av1 <<= q.rd_data_1[16]
            self.av2 <<= q.rd_data_2[16]
            self.count <<= count
            return
        self.w0 <<= Select(at(0), *words)
        self.w1 <<= Select(at(1), *words)
        self.w2 <<= Select(at(2), *words)
        self.av0 <<= Select(at(0), *avs)
        self.av1 <<= Select(at(1), *avs)
        self.av2 <<= Select(at(2), *avs)
        self.count <<= count
