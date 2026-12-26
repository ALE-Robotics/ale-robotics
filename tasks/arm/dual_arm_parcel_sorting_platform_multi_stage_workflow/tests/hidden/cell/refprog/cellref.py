"""The assembly cell's privileged program: what a run started with the reference token executes on
`reference_assemble` ("privileged_program": "cellref:program" in the cell's hidden configuration; this folder is the
configuration's "privileged_program_dir").

The assembly routine is the registered dual-Panda assembly program (arm/assembly_openarm/reference.py and motion.py,
arm/assembly_full/panda_ik.py), unchanged, with its two imports of cell helpers answered by the works' cell
(arm/assembly_openarm/cell.py and coupling.py re-export them).
"""


def program(fa, plan, log):
    from arm.assembly_openarm import reference as ref
    A = ref.Assembler(fa, log=log)
    if A.power_hold in fa.hooks:
        fa.hooks.remove(A.power_hold)
    seq = ref.sequence(fa.kit, fa.pandas)
    return A.run(seq, plan=plan)
