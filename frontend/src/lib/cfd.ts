// Iteration limits offered for an OpenFOAM run. The server checks them (backend/app/schemas/case.py).
export const CONTINUE_BY = 1000
export const CONTINUE_CHOICES = [500, 1000, 2000]
export const DEFAULT_CAP = 3000
export const MIN_CAP = 1000
export const MAX_CAP = 20000
