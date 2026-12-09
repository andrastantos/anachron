Clock
=====

The :code:`sys_clk` pin (the core's :code:`clk` port) carries twice the core clock: 16 MHz for an 8 MHz core. Its rising edges
alternate between the start of a core cycle and its middle; Ristretto tells them apart by itself (:doc:`Clocking <impl_clocking>`,
"Clocking"). The core doesn't depend on the duty cycle of :code:`sys_clk`, but the bus pins change on both of its edges, and
the quarter-cycle margins of the DRAM timing assume 50% (a 40/60 duty cycle takes about 6 ns off them at 8 MHz).

The core clock is limited by the timing requirements of the attached DRAM. Some standard core clock rates by DRAM
speed grade:

.. list-table::
   :header-rows: 1

   * - Part number
     - uPD41464
     -
     -
     - KM41256
     -
     -
   * - Speed grade
     - -80
     - -10
     - -12
     - -10
     - -12
     - -15
   * - t_rcd
     - 40 ns
     - 50 ns
     - 60 ns
     - 50 ns
     - 60 ns
     - 75 ns
   * - t_cas
     - 40 ns
     - 50 ns
     - 60 ns
     - 50 ns
     - 60 ns
     - 75 ns
   * - t_cp
     - 30 ns
     - 40 ns
     - 50 ns
     - 45 ns
     - 50 ns
     - 60 ns
   * - t_rp
     - 70 ns
     - 90 ns
     - 90 ns
     - 90 ns
     - 100 ns
     - 100 ns
   * - Core clock
     - 12.5 MHz
     - 10 MHz
     - 8.3 MHz
     - 10 MHz
     - 8.3 MHz
     - 6.6 MHz

(The pin and pad delays of an actual implementation reduce these: :ref:`DRAM margins with pads <impl_bus-bus-interface>`.)

Ristretto is a static device: the clock can be arbitrarily slow, even stopped, without losing state. DRAM refresh
stops with the clock, though: unless external means maintain the DRAM content, stopping or slowing the clock is
ill-advised.
