// What a trust badge's "why" panel can do beyond explaining: queue an OpenFOAM run, or hand the
// question to the agent. The Studio provides these; a badge without them only explains.

import type { InjectionKey, Ref } from 'vue'

export interface TrustActions {
  compact: Ref<boolean> // the phone layout: the panel opens as a sheet from the bottom
  cfdLocked: Ref<string | undefined> // why OpenFOAM can't be started here, if it can't
  verify: (caseId: number) => void
  ask: (text: string) => void // fills the agent's message box (it doesn't send)
}

export const TRUST_ACTIONS: InjectionKey<TrustActions> = Symbol('trust-actions')
