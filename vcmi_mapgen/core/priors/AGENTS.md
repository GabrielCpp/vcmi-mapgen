# core/priors/

The corpus priors as frozen values the steps read. `corpus/` loads and saves them, and `corpus/mine/` mines them.

`army.py` is the `ArmyCurve`, the army a seat fields on a day, and the `Ladder` that maps a guard
level to its strength through the toll. The guard stacks read the curve through `Priors.army`.
