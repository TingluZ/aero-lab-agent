# 0021 · A cap per run, and continuing an unsettled one

## Context

A run stopped at 3000 iterations whether or not it was close to settling, and its case directory
was deleted. The only way on was to start again, at the same limit.

## Options

**Where the solver state lives between runs**
1. The case directory, moved aside on the worker's disk (a Docker volume).
2. Only the last fields, mapped onto a new case when continuing.
3. Object storage.

**What a continue is**
1. A new job that takes the state over from the old one.
2. The old job put back in the queue.

## Decision

The case directory in `cfd-runs/kept/` (1), and a new job (1).

- `OpenFoamRunner.run` moves an unsettled case to `keep_dir`; `resume` carries on in place, with
  the same mesh, ranks and stopping rule. `aero-lab-state.json` holds what OpenFOAM's files don't:
  residual history, timings, mesh level and rank count.
- `jobs.max_iterations` is the cap in total (null: `OPENFOAM_ITERATIONS`, 3000), 1000 to 20,000.
- `jobs.saved_state` names the kept directory. A continue moves the name to the new job, so one
  state always has one owner, and copies the progress so the curves go on.
- The worker deletes a state once its job is no longer the case's newest, beyond the 5 newest
  (`OPENFOAM_KEEP_UNSETTLED`), or when the study is gone. A run that crashed or diverged is not
  kept: more iterations won't fix it.

## Why

- `simpleFoam` already restarts from its last write (the runner's segments rely on it), so keeping
  the directory needs no new solver setup, and the forces table continues too.
- Mapping fields would lose the force history the stopping rule compares, for a smaller file.
- A new job keeps the first attempt in the record, with its own cap and outcome.

A settled Cl is still a steady RANS answer. Past stall it is a rough number however many
iterations it took; the stopping rule can't tell.
