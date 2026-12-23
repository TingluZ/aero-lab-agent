"""An OpenFOAM case directory for one airfoil at one angle and speed.

Physics follows AirfRANS (Bonnet et al. 2022, section 3 and table 7), so the solver answers
the same question the surrogate was trained on:
- incompressible steady RANS, simpleFoam with SIMPLEC, k-omega SST, nu = 1.56e-5 m^2/s
  (plain SIMPLE let the lift oscillate for thousands of iterations on the medium mesh;
  SIMPLEC settled it in under a thousand);
- angle of attack set by turning the inflow (the mesh stays aligned with the chord);
- freestream conditions on the whole outer boundary; no-slip wall resolved to y+ ~ 1;
- inflow turbulence k = 1e-3 U^2 / Re and omega = 5 U / c (AirfRANS table 7);
- the flow starts from potential flow (potentialFoam), which simpleFoam needed on finer
  meshes to get through its first iterations.
Numerical schemes are not in the paper; these are standard second-order choices for external
aerodynamics with a bounded upwind-biased convection term.

Forces come from OpenFOAM's forceCoeffs function object: lift normal to the inflow, drag along
it, reference area chord x span, and pressure as kinematic pressure (rho = 1), which is how
simpleFoam's p is defined, so the coefficients need no rescaling.
"""

import math
from pathlib import Path

from app.cfd.mesh import HEADER, SPAN, MeshLevel, build_grid, write_polymesh
from app.surrogate.envelope import CHORD, NU
from app.surrogate.naca import NacaAirfoil


def inflow(u_inf: float, aoa_deg: float) -> dict:
    a = math.radians(aoa_deg)
    reynolds = u_inf * CHORD / NU
    k = 1e-3 * u_inf**2 / reynolds
    omega = 5 * u_inf / CHORD
    return {
        "U": (u_inf * math.cos(a), u_inf * math.sin(a), 0.0),
        "lift_dir": (-math.sin(a), math.cos(a), 0.0),
        "drag_dir": (math.cos(a), math.sin(a), 0.0),
        "k": k,
        "omega": omega,
        "nut": k / omega,
        "reynolds": reynolds,
    }


def _vec(v) -> str:
    return "(" + " ".join(f"{c:.12g}" for c in v) + ")"


def _field(name: str, cls: str, dims: str, internal: str, boundary: str) -> str:
    return (
        HEADER.format(note="", cls=cls, obj=name)
        + f"\ndimensions {dims};\ninternalField uniform {internal};\n"
        + "boundaryField\n{\n"
        + boundary
        + "    frontAndBack { type empty; }\n}\n"
    )


def write_case(
    directory: Path,
    foil: NacaAirfoil,
    aoa_deg: float,
    u_inf: float,
    level: MeshLevel,
    *,
    iterations: int,
    procs: int = 1,
) -> dict:
    """Write mesh, fields, models and controls. Returns the mesh info plus the inflow values."""
    flow = inflow(u_inf, aoa_deg)
    for sub in ("0", "constant", "system"):
        (directory / sub).mkdir(parents=True, exist_ok=True)

    grid = build_grid(foil, level)
    write_polymesh(grid, directory)
    mesh_info = grid.info
    files = {
        "system/controlDict": _control_dict(flow, u_inf, iterations),
        "system/fvSchemes": _FV_SCHEMES,
        "system/fvSolution": _FV_SOLUTION,
        "system/decomposeParDict": HEADER.format(note="", cls="dictionary", obj="decomposeParDict")
        + f"\nnumberOfSubdomains {procs};\nmethod scotch;\n",
        "constant/transportProperties": HEADER.format(
            note="", cls="dictionary", obj="transportProperties"
        )
        + f"\ntransportModel Newtonian;\nnu {NU};\n",
        "constant/turbulenceProperties": HEADER.format(
            note="", cls="dictionary", obj="turbulenceProperties"
        )
        + "\nsimulationType RAS;\nRAS\n{\n    RASModel kOmegaSST;\n    turbulence on;\n"
        + "    printCoeffs off;\n}\n",
        "0/U": _field(
            "U",
            "volVectorField",
            "[0 1 -1 0 0 0 0]",
            _vec(flow["U"]),
            "    airfoil { type noSlip; }\n"
            "    freestream { type freestreamVelocity; "
            f"freestreamValue uniform {_vec(flow['U'])}; }}\n",
        ),
        "0/p": _field(
            "p",
            "volScalarField",
            "[0 2 -2 0 0 0 0]",
            "0",
            "    airfoil { type zeroGradient; }\n"
            "    freestream { type freestreamPressure; freestreamValue uniform 0; }\n",
        ),
        "0/k": _field(
            "k",
            "volScalarField",
            "[0 2 -2 0 0 0 0]",
            f"{flow['k']:.9g}",
            "    airfoil { type fixedValue; value uniform 1e-14; }\n"
            f"    freestream {{ type inletOutlet; inletValue uniform {flow['k']:.9g}; "
            f"value uniform {flow['k']:.9g}; }}\n",
        ),
        "0/omega": _field(
            "omega",
            "volScalarField",
            "[0 0 -1 0 0 0 0]",
            f"{flow['omega']:.9g}",
            f"    airfoil {{ type omegaWallFunction; value uniform {flow['omega']:.9g}; }}\n"
            f"    freestream {{ type inletOutlet; inletValue uniform {flow['omega']:.9g}; "
            f"value uniform {flow['omega']:.9g}; }}\n",
        ),
        "0/nut": _field(
            "nut",
            "volScalarField",
            "[0 2 -1 0 0 0 0]",
            f"{flow['nut']:.9g}",
            "    airfoil { type nutLowReWallFunction; value uniform 0; }\n"
            "    freestream { type calculated; value uniform 0; }\n",
        ),
    }
    for rel, text in files.items():
        (directory / rel).write_text(text)
    return {**mesh_info, "reynolds": flow["reynolds"]}


def _control_dict(flow: dict, u_inf: float, iterations: int) -> str:
    return (
        HEADER.format(note="", cls="dictionary", obj="controlDict")
        + f"""
application simpleFoam;
startFrom startTime;
startTime 0;
stopAt endTime;
endTime {iterations};
deltaT 1;
writeControl timeStep;
writeInterval {iterations};
purgeWrite 1;
writeFormat ascii;
writePrecision 8;
writeCompression off;
timeFormat general;
runTimeModifiable false;

functions
{{
    forceCoeffs
    {{
        type forceCoeffs;
        libs ("libforces.so");
        writeControl timeStep;
        writeInterval 1;
        log false;
        patches (airfoil);
        rho rhoInf;
        rhoInf 1;
        CofR (0.25 0 0);
        liftDir {_vec(flow["lift_dir"])};
        dragDir {_vec(flow["drag_dir"])};
        pitchAxis (0 0 1);
        magUInf {u_inf:.12g};
        lRef {CHORD};
        Aref {CHORD * SPAN};
    }}
    forces
    {{
        type forces;
        libs ("libforces.so");
        writeControl timeStep;
        writeInterval 1;
        log false;
        patches (airfoil);
        rho rhoInf;
        rhoInf 1;
        CofR (0.25 0 0);
    }}
    // Stop once lift has settled: the running average of Cl over the last 200 iterations
    // changes by less than 5e-4 (relative). The cap is endTime.
    converged
    {{
        type runTimeControl;
        libs ("libutilityFunctionObjects.so");
        conditions
        {{
            lift
            {{
                type average;
                functionObject forceCoeffs;
                fields (Cl);
                tolerance 5e-4;
                window 200;
                windowType approximate;
            }}
        }}
        satisfiedAction end;
    }}
    yPlus
    {{
        type yPlus;
        libs ("libfieldFunctionObjects.so");
        writeControl writeTime;
        log false;
    }}
    wallShearStress
    {{
        type wallShearStress;
        libs ("libfieldFunctionObjects.so");
        writeControl writeTime;
        patches (airfoil);
        log false;
    }}
}}
"""
    )


_FV_SCHEMES = (
    HEADER.format(note="", cls="dictionary", obj="fvSchemes")
    + """
ddtSchemes { default steadyState; }
gradSchemes
{
    default Gauss linear;
    grad(U) cellLimited Gauss linear 1;
    grad(k) cellLimited Gauss linear 1;
    grad(omega) cellLimited Gauss linear 1;
}
divSchemes
{
    default none;
    div(phi,U) bounded Gauss linearUpwind grad(U);
    div(phi,k) bounded Gauss linearUpwind grad(k);
    div(phi,omega) bounded Gauss linearUpwind grad(omega);
    div((nuEff*dev2(T(grad(U))))) Gauss linear;
}
laplacianSchemes { default Gauss linear limited corrected 0.5; }
interpolationSchemes { default linear; }
snGradSchemes { default limited corrected 0.5; }
wallDist { method meshWave; }
"""
)

_FV_SOLUTION = (
    HEADER.format(note="", cls="dictionary", obj="fvSolution")
    + """
solvers
{
    p
    {
        solver GAMG;
        smoother GaussSeidel;
        tolerance 1e-8;
        relTol 0.05;
    }
    Phi
    {
        solver GAMG;
        smoother GaussSeidel;
        tolerance 1e-8;
        relTol 0.01;
    }
    "(U|k|omega)"
    {
        solver smoothSolver;
        smoother symGaussSeidel;
        tolerance 1e-10;
        relTol 0.1;
    }
}
potentialFlow
{
    nNonOrthogonalCorrectors 3;
}
SIMPLE
{
    consistent yes;  // SIMPLEC, as AirfRANS
    nNonOrthogonalCorrectors 1;
    residualControl
    {
        p 1e-6;
        U 1e-7;
        "(k|omega)" 1e-7;
    }
}
relaxationFactors
{
    fields { p 1; }
    equations
    {
        U 0.9;
        k 0.7;
        omega 0.7;
    }
}
"""
)
