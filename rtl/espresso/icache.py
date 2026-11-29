#!/usr/bin/python3
"""
Instruction cache: a drop-in replacement for InstBuffer (fetch.py), with the same ports.

InstBuffer streams bursts from the bus into the instruction queue and starts over after every taken branch, so a
branch costs the bus latency every time. ICache keeps the last LINES lines of LINE_WORDS 16-bit words (direct-mapped,
in flip-flops) and feeds the queue from them, one word per cycle, as InstBuffer does:

* Lookup: the address is the fetch pointer, or the branch target in the cycle do_branch is high (the target is
  available in that cycle, so a taken branch's target is looked up at once). A hit is read into an output register and
  enters the queue in the next cycle; a word still in that register when do_branch comes is dropped, like InstBuffer's
  outstanding responses.
* Flow control: as InstBuffer, ICache ignores the queue's ready and paces itself with queue_free_cnt: it only reads
  while the queue can take the word already in the output register and the new one.
* Access violations: the lookup address is checked against mem_limit in TASK mode, as InstBuffer checks its fetch
  address. Such a word goes to the queue marked av (the assembler turns it into a fetch AV) without touching the cache.
* Misses: a miss fills the line with one burst of LINE_WORDS beats on the fetch port (a line never crosses a page).
  With critical_word_first, the burst starts at the missed word and wraps around within the line (the bus allows any
  addresses within a page in a burst); otherwise it starts at the line's first word. Like InstBuffer's bursts, a fill
  only starts when break_burst and fetch_hold allow it (no load or store about to need the bus). Each word has a
  valid bit, set as it arrives, so the lookup waits for the word it needs, not the line.
* Abandoning: with abandon_fill, a taken branch to another line stops the running fill from requesting more words,
  from the cycle after do_branch. The bus can't cancel requests, so the requested words still arrive and are kept;
  the fill ends when the last of them is in. A later miss on one of the line's missing words fills it again,
  keeping the words it has. Without abandon_fill, a fill always completes, through any taken branch.
* Not handled: coherency. Code written by stores (self-modifying code, a loader) needs an invalidate first; there is
  none yet.

The cache works on physical addresses (InstBuffer's fetch_addr), so a TASK switch with a different mem_base doesn't
alias.
"""
from typing import *
try:
    from silicon import *
except ImportError:
    import sys
    from pathlib import Path
    sys.path.append(str((Path() / ".." / ".." / ".." / "silicon").absolute()))
    from silicon import *

try:
    from .brew_types import *
    from .brew_utils import *
    from .fetch import FetchQueueIf, QueuePointerType
except ImportError:
    from brew_types import *
    from brew_utils import *
    from fetch import FetchQueueIf, QueuePointerType


class ICache(GenericModule):
    clk = ClkPort()
    rst = RstPort()

    # Bus interface
    bus_if_request = Output(BusIfRequestIf)
    bus_if_response = Input(BusIfResponseIf)

    # Interface towards fetch
    queue = Output(FetchQueueIf)
    queue_free_cnt = Input(QueuePointerType)

    # Side-band interfaces (as InstBuffer)
    mem_base = Input(BrewMemBase)
    mem_limit = Input(BrewMemBase)
    spc  = Input(BrewInstAddr)
    tpc  = Input(BrewInstAddr)
    task_mode  = Input(logic)
    do_branch = Input(logic) # active for one cycle; in the same cycle the new spc/tpc/task_mode values are available
    break_burst = Input(logic) # a load/store passed decode: don't start a line fill in this cycle
    fetch_hold = Input(logic) # a load/store is on its way to the memory unit: don't start a line fill

    # Events
    event_fetch = Output(logic)
    event_drop = Output(logic)

    def construct(self, page_bits: int = 7, lines: int = 8, line_words: int = 8, critical_word_first: bool = True, abandon_fill: bool = True):
        assert lines >= 2 and (lines & (lines - 1)) == 0, "lines must be a power of two, at least 2"
        assert line_words >= 2 and (line_words & (line_words - 1)) == 0, "line_words must be a power of two, at least 2"
        assert line_words <= (1 << page_bits), "a line must not cross a page"
        self.page_bits = page_bits
        self.lines = lines
        self.line_words = line_words
        self.critical_word_first = critical_word_first
        self.abandon_fill = abandon_fill

    def body(self):
        word_bits = (self.line_words - 1).bit_length()
        idx_bits = (self.lines - 1).bit_length()
        tag_bits = BrewInstAddr.get_length() - word_bits - idx_bits
        WordIdx = Unsigned(word_bits)
        LineIdx = Unsigned(idx_bits)
        Tag = Unsigned(tag_bits)
        WordCnt = Unsigned(word_bits + 1)

        def truncate_addr(a):
            return a[BrewInstAddr.get_length()-1:0]

        # Branch target and AV, as InstBuffer
        branch_target = Wire(BrewInstAddr)
        branch_target <<= Select(
            self.task_mode,
            self.spc,
            get_phy_addr(concat(self.tpc, "1'b0"), self.mem_base)[31:1]
        )
        task_mode_fetch = Wire(logic)
        task_mode_fetch <<= Reg(Select(self.do_branch, task_mode_fetch, self.task_mode))

        fetch_addr = Wire(BrewInstAddr)
        look_addr = Wire(BrewInstAddr)
        look_addr <<= Select(self.do_branch, fetch_addr, branch_target)
        look_task_mode = Select(self.do_branch, task_mode_fetch, self.task_mode)
        look_av = Wire(logic)
        look_av <<= look_task_mode & is_over_limit(concat(look_addr, "1'b0"), self.mem_limit)
        look_word = Wire(WordIdx)
        look_idx = Wire(LineIdx)
        look_tag = Wire(Tag)
        look_word <<= look_addr[word_bits-1:0]
        look_idx <<= look_addr[word_bits+idx_bits-1:word_bits]
        look_tag <<= look_addr[BrewInstAddr.get_length()-1:word_bits+idx_bits]

        # Line fill state
        fill_active = Wire(logic)
        fill_stop = Wire(logic)   # abandoned: no more requests, wait for the outstanding responses
        fill_idx = Wire(LineIdx)
        fill_tag = Wire(Tag)
        fill_start = Wire(WordIdx) # word requested first
        fill_req_cnt = Wire(WordCnt) # words requested
        fill_rsp_cnt = Wire(WordCnt) # words received (and written)

        # Storage: a tag per line, a valid bit per word
        tags = [Wire(Tag) for _ in range(self.lines)]
        word_valid = [[Wire(logic) for _ in range(self.line_words)] for _ in range(self.lines)]
        data = [[Wire(BrewBusData) for _ in range(self.line_words)] for _ in range(self.lines)]

        # Lookup: the line holds the tag and the word has arrived
        tag_match = Wire(logic)
        tag_match <<= Select(look_idx, *[tags[i] == look_tag for i in range(self.lines)])
        word_present = Select(look_idx, *[Select(look_word, *word_valid[i]) for i in range(self.lines)])
        hit = Wire(logic)
        hit <<= tag_match & word_present
        filling_this_line = fill_active & (fill_idx == look_idx) & (fill_tag == look_tag)

        # Flow control: the queue must take the word in the output register and the new one. After a branch the queue
        # is flushed, so there is room.
        out_valid = Wire(logic)
        space_ok = self.do_branch | (self.queue_free_cnt > out_valid)

        read = Wire(logic)
        read <<= space_ok & (look_av | hit)
        miss = space_ok & ~look_av & ~hit & ~filling_this_line
        start_fill = Wire(logic)
        start_fill <<= miss & ~fill_active & ~self.break_burst & ~self.fetch_hold

        line_data = [Select(look_word, *data[i]) for i in range(self.lines)]
        read_data = Select(look_idx, *line_data)

        # Output register towards the queue
        out_valid <<= Reg(read)
        out_data = Wire(BrewBusData)
        out_data <<= Reg(read_data, clock_en=read)
        out_av = Wire(logic)
        out_av <<= Reg(look_av, clock_en=read)

        fetch_addr <<= Reg(Select(read, look_addr, truncate_addr(look_addr + 1)))

        # Line fill: one burst, from fill_start, wrapping around
        rsp = fill_active & self.bus_if_response.valid
        advance_request = self.bus_if_request.valid & self.bus_if_request.ready
        fill_done = Wire(logic)
        fill_done <<= fill_active & Select(fill_stop,
            rsp & (fill_rsp_cnt == self.line_words - 1),
            fill_req_cnt == (fill_rsp_cnt + rsp)[word_bits:0]
        )
        fill_active <<= Reg(Select(start_fill, Select(fill_done, fill_active, 0), 1))
        if self.abandon_fill:
            branch_away = self.do_branch & fill_active & (
                (branch_target[word_bits+idx_bits-1:word_bits] != fill_idx) |
                (branch_target[BrewInstAddr.get_length()-1:word_bits+idx_bits] != fill_tag))
            fill_stop <<= Reg(Select(start_fill, fill_stop | branch_away, 0))
        else:
            fill_stop <<= 0
        fill_idx <<= Reg(Select(start_fill, fill_idx, look_idx))
        fill_tag <<= Reg(Select(start_fill, fill_tag, look_tag))
        fill_start <<= Reg(Select(start_fill, fill_start, look_word if self.critical_word_first else 0))
        fill_req_cnt <<= Reg(Select(start_fill, Select(advance_request, fill_req_cnt, (fill_req_cnt + 1)[word_bits:0]), 0))
        fill_rsp_cnt <<= Reg(Select(start_fill, Select(rsp, fill_rsp_cnt, (fill_rsp_cnt + 1)[word_bits:0]), 0))
        req_word = (fill_start + fill_req_cnt[word_bits-1:0])[word_bits-1:0]
        rsp_word = Wire(WordIdx)
        rsp_word <<= (fill_start + fill_rsp_cnt[word_bits-1:0])[word_bits-1:0]

        self.bus_if_request.valid           <<= fill_active & ~fill_stop & (fill_req_cnt != self.line_words)
        self.bus_if_request.read_not_write  <<= 1
        self.bus_if_request.byte_en         <<= 3
        self.bus_if_request.addr            <<= concat(fill_tag, fill_idx, req_word)
        self.bus_if_request.data            <<= None

        # Tags, valid bits and data. A fill of a line with another tag clears its valid bits; a refill of the same
        # line (after an abandoned fill) keeps them.
        for i in range(self.lines):
            starting = start_fill & (look_idx == i)
            new_tag = starting & (tags[i] != look_tag)
            tags[i] <<= Reg(look_tag, clock_en=starting)
            for w in range(self.line_words):
                write = rsp & (fill_idx == i) & (rsp_word == w)
                word_valid[i][w] <<= Reg(Select(new_tag, Select(write, word_valid[i][w], 1), 0))
                data[i][w] <<= Reg(self.bus_if_response.data, clock_en=write)

        self.queue.data <<= out_data
        self.queue.av <<= out_av
        self.queue.valid <<= out_valid & ~self.do_branch

        self.event_fetch <<= self.bus_if_response.valid
        self.event_drop <<= out_valid & self.do_branch
