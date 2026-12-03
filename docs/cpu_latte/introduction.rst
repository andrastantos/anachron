Latte in a nutshell
===================

Latte is a second generation processor based on the Brew ISA. It is targeting 1u process, roughly in line in terms of timeline with the i386 processor. Target clock speed of 20MHz, with support for FPM memories.

Latte is intended to be pin-compatible with Espresso, which means, still only an 8-bit external bus, albeit at ~twice the speed. This is enabled by FPM memories.

Latte - just as Ristretto - uses a double-speed clock. So, for an 8MHz bus, it would be using a 16MHz clock. The major changes are as follows:

- Internal pipeline is single-cycle; that is up to twice as fast as the bus, which stays at clk/2 rate
- Memory stores are posted, don't block the pipeline
- Memory loads are non-blocking as well: they finish asynchronously and write back their result (potentially stalling the pipeline in case of a conflict) for one cycle. They however don't block subsequent instructions unless there is a data-dependency.
- Memory accesses are still serialized and blocking, in other words the memory unit is considered a structural hazard if any read or write operation is in progress.
- There is a small (probably < 1kB) ICache. This is direct-mapped (maybe 2-way set-associative) with line size of a single burst. It is not coherent with the load/store unit so flushes must be implemented. I think it meant a CSR, but I could be wrong.

These changes should largely allow the execution core to get de-coupled from the bus interface and while probably not getting the full 2x boost of the clock, should get close.

These changes, one would think would push the core size to about 50mm^2 in 1.5u, still acceptable, comparable to a '286.

Latte++
==========

The next step would be a '386 competitor. This would mean:

- Introduction of data-cache. Probably still very small, around 1kB as well. This cache would be write-back with the proper cache-invalidation logic in SW. It would be 2-way set-associative and have the same line-size as the ICache. If the ICache was direct-mapped, it should certainly become set-associative here.
- Proper MMU: 1k pages, 2-level page-table probably as we're still dealing with small memory footprints. I'm not sure how to deal with TLB. Ideally you want it in the cache (i.e. logical addressing, phyisical tagging), but that breaks for non-cachable areas for obvious reasons.
- Ability to handle faster clocks, we should see how much we can push that. Maybe not initially, as in: still 16MHz for the 1.5u node.
-