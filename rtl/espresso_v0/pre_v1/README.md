# Before Espresso V0's pipeline

An earlier start on Brew RTL (May to December 2022: a fetch/decode front end, `fe_decode.py`, with an instruction
FIFO, a cache and a register file), kept from the top of `rtl/` when Espresso V0 was archived (2026-12-09). Nothing
imports these files; Espresso V0's own `brew_types.py`, `brew_utils.py` and `reg_file.py` (one level up) are later,
different versions. Espresso V0's RTL starts on 2022-12-29 ("Lots of unverified work towards Brew V1 pipeline").
