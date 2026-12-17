"""The range of inputs the surrogate was trained on (AirfRANS, Bonnet et al. 2022).

Reynolds 2e6 to 6e6 on a unit chord with nu = 1.56e-5 m^2/s, angle of attack -5 to 15 degrees.
Same constants as airfrans-fno-gnn's serving code. A request outside this box is the first and
cheapest reason not to trust a prediction: this is signal 1 of the trust gate.
"""

from dataclasses import dataclass, field

NU = 1.56e-5  # kinematic viscosity, m^2/s
CHORD = 1.0  # m
U_MIN, U_MAX = 2e6 * NU / CHORD, 6e6 * NU / CHORD  # ~31.2 to ~93.6 m/s
AOA_MIN_DEG, AOA_MAX_DEG = -5.0, 15.0


@dataclass
class EnvelopeCheck:
    in_envelope: bool
    reasons: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {"in_envelope": self.in_envelope, "reasons": self.reasons}


def check_envelope(aoa_deg: float, u_inf: float) -> EnvelopeCheck:
    reasons = []
    if not AOA_MIN_DEG <= aoa_deg <= AOA_MAX_DEG:
        reasons.append(
            f"angle of attack {aoa_deg:g} deg is outside the training range "
            f"{AOA_MIN_DEG:g} to {AOA_MAX_DEG:g} deg"
        )
    if not U_MIN <= u_inf <= U_MAX:
        reasons.append(
            f"inflow speed {u_inf:g} m/s is outside the training range "
            f"{U_MIN:.1f} to {U_MAX:.1f} m/s"
        )
    return EnvelopeCheck(in_envelope=not reasons, reasons=reasons)
