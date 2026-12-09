Address translation and protection
==================================

In TASK mode Ristretto translates logical addresses by an offset:

::

    <physical address> = <logical address> + <base register>

with one base register for instruction fetches (:code:`csr_pmem_base`) and one for loads and stores (:code:`csr_dmem_base`). Each
TASK-mode logical address is also compared with a limit register (:code:`csr_pmem_limit`, :code:`csr_dmem_limit`): if its bits
27..10 exceed the limit, the access raises an access violation (:code:`exc_inst_av`, :code:`exc_mem_av`). The exact arithmetic is
in :doc:`spec`, "Memory and protection".

In SCHEDULER mode logical and physical addresses are the same and there is no protection.

The registers keep bits 27..10; the low 10 bits read 0, so base and limit are 1 KB aligned. A limit of 0 still gives a
TASK-mode process 1 KB: there is no way to deny it all memory. To give a task the whole physical address space, set the
bases to 0 and the limits to 0xffff_fc00.

This enables basic process isolation, with obvious limits: a task reaches two contiguous regions (code and data),
which in practice means DRAM only, so I/O goes through SCHEDULER mode (or a fully trusted task); fragmentation needs
defragmentation by copying; shared memory between processes is impractical, and so are virtual memory and
memory-mapped files. A paging MMU doesn't fit the 1.5 µm silicon budget. Separate code and data registers allow
shared code: a library or program loaded several times shares its code segment and only needs new data segments.
