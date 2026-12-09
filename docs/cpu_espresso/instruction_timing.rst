Instruction timing
==================

This page lists how many core cycles instructions take on Espresso. The numbers were measured on the RTL in the test system (:code:`rtl/espresso/tb`, Verilated) with :code:`rtl/espresso/tb/itime.py`, which runs a short instruction sequence and prints the cycle in which each instruction retires; the sequences are in :code:`rtl/espresso/tests/itime/`. A cost is the distance between an instruction's retirement and the previous one's.

The numbers assume:

* code and data in DRAM, the default build (:doc:`uarch`, "Parameters": multiplier with 4 bits per step, 8-word fetch queue);
* no DMA, and DRAM refresh switched off (refresh takes the bus for one cycle every 128 cycles by default; see `Refresh`_ below).

Summary
-------

Espresso executes one instruction per cycle in order, decoding, computing and writing back in the same cycle, so an instruction can use the result of the one before it without waiting. What sets the pace is instruction fetch: the bus delivers one 16-bit word per cycle, so straight-line code runs at one cycle per 16-bit word. A taken branch costs 3-5 cycles, loads and stores hold the execute stage until the bus has done its part, and a multiply takes 9 cycles. For a compiler: code size is speed, taken branches are moderately expensive, and there is no result latency to schedule around.

Instruction fetch
-----------------

.. list-table::
   :header-rows: 1
   :widths: 30 12 58

   * - Item
     - Cycles
     - Notes
   * - 16-bit instruction (straight-line)
     - 1
     - Fetch keeps up: a burst delivers one word per cycle, and the 8-word queue holds what the execute stage hasn't used yet.
   * - 32-bit instruction
     - 2
     - Fetch-bound: two words.
   * - 48-bit instruction
     - 3
     - Fetch-bound: three words.
   * - 512-byte DRAM page boundary
     - +6
     - A fetch burst ends at the last word of a DRAM page; the next one starts with a new row (precharge, row and column cycles). Measured on a run of 16-bit instructions: the first one after the boundary retires 7 cycles after the last one before it.

Execution
---------

.. list-table::
   :header-rows: 1
   :widths: 30 12 58

   * - Instruction
     - Cycles
     - Notes
   * - ALU, move, immediate, compare
     - 1
     - The result is available to the next instruction (no latency, no dependency stall).
   * - Shift
     - 1
     - One shifter for both directions (left shifts through bit reversal).
   * - Multiply
     - 9
     - :code:`mul_bits` = 4: 32/4 steps after the decode cycle (33 cycles with :code:`mul_bits` = 1, 2 with 32; :doc:`uarch`, "Multiplier"). The result is available to the next instruction.
   * - CSR read
     - 1
     - Fetch-bound for the 32-bit form (2 in a run of them).
   * - CSR write
     - 2
     - Two-phase: the decode cycle and an access cycle (configuration registers in latches, :doc:`impl_clocking`).
   * - :code:`woi`
     - until an interrupt
     - The execute stage waits for :code:`n_int` (or an internal interrupt).

Loads and stores
----------------

A load or store holds the execute stage until the bus interface has taken its last beat (stores) or returned its data (loads); the next instruction can use the loaded value at once. The first table assumes the bus is idle when the access is decoded (in the measurements a multiply before it lets the fetch queue fill up, so fetch is not bursting).

.. list-table:: DRAM, bus idle
   :header-rows: 1
   :widths: 30 12 58

   * - Instruction
     - Cycles
     - Notes
   * - 32-bit load
     - 5
     - Decode (address), then a two-beat burst; the data is valid in the middle of the cycle after the last beat.
   * - 16-bit or 8-bit load
     - 4
     - One beat.
   * - 32-bit store
     - 3
     - The instruction completes once the bus has accepted both beats; the burst and its precharge finish behind it.
   * - 16-bit or 8-bit store
     - 2
     -
   * - :code:`memll32`, :code:`memsc32`
     - 5, 3
     - As a 32-bit load and store.
   * - :code:`$pc <- mem32[…]`, :code:`call mem32[…]`
     - 7, then 4
     - The load, then the jump: the target retires 4 cycles after the jump (a taken branch with fetch idle).

When fetch is bursting, the access waits for the burst to end. Fetch ends its burst for a waiting access only once the queue, counting the words on their way, holds at least 4 words; so in straight-line code a load costs one or two cycles more than in the table, and a load or store right after a taken branch waits for the refill. Measured in straight-line code (:code:`tests/itime/ldstream.s`): 32-bit loads 7 cycles each, also three in a row; 16-bit and 8-bit loads 6; stores 2-10 (a run of three 32-bit stores 3, 4 and 10: the third waits for a fetch burst that started between them), a 32-bit load after a run of stores 12. With the fetch queue full (bus idle), three 32-bit loads in a row take 5, 5 and 7 cycles: the third waits while fetch refills the queue.

.. list-table:: Non-DRAM (ROM, I/O), bus idle; *w* internal wait states, no external ones
   :header-rows: 1
   :widths: 30 12 58

   * - Instruction
     - Cycles
     - Notes
   * - 8-bit load
     - 5 + *w*
     - One 8-bit transfer (3 + *w* cycles on the bus: :doc:`external_bus_timing`).
   * - 16-bit load
     - 8 + 2 *w*
     - Two 8-bit transfers in one bus cycle, the even byte first.
   * - 32-bit load
     - 15 + 4 *w*
     - Two 16-bit bus cycles.
   * - 8-bit or 16-bit store
     - 2
     - Posted: the instruction completes when the bus accepts it; the transfers (3 + *w* or 6 + 2 *w* cycles) finish behind it, and a following access or fetch waits for them.
   * - 32-bit store
     - 9 + 2 *w*
     - The second half waits for the first half's bus cycle.

The internal wait states come from address bits 31..28 (:doc:`memory`, "Wait states": 0 means 15, any other value one less than the value). External wait states (:code:`n_wait`) add to the transfers.

Branches
--------

Every taken branch, jump, call, return, :code:`stm` and exception redirects fetch: the queue is flushed and fetch restarts at the target. There is no prediction and nothing to resolve late: the branch is decided in its execute cycle.

.. list-table::
   :header-rows: 1
   :widths: 30 12 58

   * - Instruction
     - Cycles
     - Notes
   * - Taken branch, jump, call, return, register jump
     - 4-6
     - The target retires 6 cycles after the branch when a fetch burst is running (it has to end and precharge first: the usual case in straight-line code), 4 when fetch is idle. A branch to another 512-byte page costs the same.
   * - Not-taken conditional branch
     - 2
     - Fetch only (32-bit forms).
   * - :code:`stm`, exception (to SCHEDULER mode)
     - 4
     - Measured with fetch idle; the first instruction in the new mode retires 4 cycles later.

Loops
-----

Two measured loops: a count-down loop (:code:`$r4 <- tiny $r4 + -1`, :code:`if $r4 != 0 $pc <- …`) takes 8 cycles per iteration (1 + 2 for the instructions, 5 for the refill), and a loop of a 32-bit load, an add, the decrement and the branch 16 (the load waits for the refill burst).

Refresh
-------

Every :code:`refresh_counter` cycles (default 128) the bus interface owes a refresh and serves it at the highest priority between its other cycles: a one-cycle refresh cycle plus an idle cycle. It delays only a fetch burst or an access that wants the bus at that moment; in the load loop above, one iteration in eight takes 2 cycles longer.

Compared with Espresso V0
-------------------------

Espresso V0's timing is in the archived book (:code:`docs/cpu_espresso_v0`, "Instruction timing").

.. list-table::
   :header-rows: 1
   :widths: 40 30 30

   * - Item
     - Espresso V0
     - Espresso
   * - ALU result latency
     - 3
     - 1 (next instruction)
   * - Multiply
     - 2 (blocks the next instruction a cycle), latency 3
     - 9
   * - Straight-line 16-bit instructions
     - 1.2 per instruction (10 words per 12 cycles)
     - 1
   * - Taken branch: target executes after
     - 10 cycles
     - 4-6 cycles
   * - 32-bit load (bus idle)
     - 5, latency 6
     - 5, result usable next
   * - 32-bit store (bus idle)
     - 2 (posted)
     - 3
