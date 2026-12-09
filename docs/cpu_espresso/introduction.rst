Introduction
============

For the Anachronistic Computer, we need a properly anachronistic processor. As it turns out, I just have the design! I have been toying around with an instruction set design lately: the `Brew <https://github.com/andrastantos/brew>`_ architecture. Espresso, the main processor of the Anachronistic Computer is a simple, low-end implementation of this architecture.

Espresso is a bit more than just a Brew implementation however. It contains a memory controller, a refresh generator and a DMA controller as well.

Just like the Anachron project as a whole, the Espresso processor is aimed as an imaginary design from the early '80s. It has to adhere to the technological limitations of the age, and be a 'good citizen' in the ecosystem of the era.

I imagine Espresso to be manufactured in 1.5um (N)MOS technology and to have a target clock rate of about 8-10MHz. It is intended to be a contemporary of the Intel 80286 and the Motorola 68010 processors, while being smaller (in die area) and faster. Espresso fits in a 40-pin DIP package, running from a single 5V power supply and a simple 50% duty-cycle clock source.

Putting all these features together, Espresso should have been a cheaper, higher-performance option for the time.

.. admonition:: Why?

    So, why Brew for this project? Mostly because ... why not? It's a riff on a variable-instruction-length RISC architecture, which straddles the RISC vs. CISC divide that started to emerge around that time in CPU architecture. It fits right in. It's also a 32-bit ISA with a 16-bit instruction encoding, something that would have been rather valuable in those memory-constrained days.

    One of the biggest, if not *the* biggest obstacle for improving performance of processors is memory speed. The traditional answer to this problem is the introduction of ever deeper levels of cache hierarchy. For our design target, however caches are not really possible: they are too big to have them on die and require too many pins to have them off.

    What's left? Getting the memory interface as fast as possible. The technology landscape, being what it was, forces us to use page-mode (not even fast-page-mode) DRAM memories with access times of 100ns or so.

    I decided the best way to maximize memory bandwidth is to directly interface to DRAM and generate page-mode bursts wherever possible. The consequence of that decision is that the memory controller (including refresh generation) became part of the processor.

    The benefit is highly reduced pin-count; not only I was able to (forced, really) to multiplex the address-bus, I had the opportunity to address two banks of memory in alternating halves of the clock-cycle: effectively implementing DDR access.

    To further improve efficiency (on the system level), spending as little time on bus arbitration as possible is also important. We need some way of accepting request from and granting bus-accesses to external peripherals anyway (chiefly the display controller). Integrating a DMA controller is not that big a leap from there. Such integration is beneficial as we save a lot on package cost (no need for yet another package) and add relatively small amount of silicon to the processor.

The core
--------

The current implementation (:code:`rtl/espresso`) replaces the original Espresso core, now called Espresso V0 (its RTL
is archived in :code:`rtl/espresso_v0`, its documentation in :code:`docs/cpu_espresso_v0`). It was developed under the
name Ristretto and took over the Espresso name on 2026-12-09. It was written from scratch to be small: two pipeline stages, a fetch unit that bursts instruction words into an 8-word queue and an execute stage
that decodes, reads registers, computes and writes back in one cycle straight out of the queue. It integrates the
DRAM / non-DRAM memory controller, a refresh generator, a DMA controller with split-bus operation and a timer, and it
has about half the original core's area (see :doc:`results`).

These pages describe what a system designer and system software see of the processor: :doc:`pinout`, :doc:`clock`,
:doc:`boot`, the :doc:`memory interface and memory map <memory>` with its :doc:`bus cycles <external_bus_timing>`,
:doc:`address_translation`, :doc:`exceptions`, the :doc:`CSRs <csr_summary>` and the integrated peripherals
(:doc:`bus_interface`, :doc:`dma`, :doc:`timer`), and the :doc:`instruction_timing`. The implementation follows:
:doc:`uarch`, :doc:`impl_clocking`, :doc:`impl_bus` and :doc:`tried`, then the :doc:`results` (area, timing, performance).

The instructions Espresso implements, with the Brew instruction-set simulator as the primary source, are listed in
:doc:`spec`; the places where that simulator should say more are in :doc:`iss_followups`. What is left of retiring Espresso V0, and what is unfinished in the current core, is in :doc:`open_work`.
