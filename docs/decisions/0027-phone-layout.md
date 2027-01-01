# 27. The Studio on phones: one panel at a time

Date: 2026-12-31 · Status: accepted

**Context.** The Studio is one CSS grid of three columns (studies, centre, agent) whose minimum
widths add up to about 960 px, with the parameter panel, charts and case cards stacked in the
centre. The hosted demo is opened from phones (about 390 px wide), where the grid scrolled
sideways and panels drew over each other, for example the Cp chart's legend over the sliders.
There were no rules for small screens at all.

**Options.** (1) Media queries that stack every panel into one long scrolling page. (2) Shrink
the desktop grid with smaller minimums. (3) Below a width, show one panel at a time and pick it
from a tab bar, reusing the same components.

**Decision.** (3). `useLayout()` reports `compact` when the window is under 900 px
(`COMPACT_BELOW`). In compact mode the Studio shows a top bar, one panel and a bottom tab bar:
Agent, Flow (the viewport), Charts (parameters, then the chart tabs at full width) and Cases
(the study list, then the case cards as a column). The centre becomes `display: contents`, so
its sections are rows of the outer grid and the hidden ones take no space. Dividers and hide
rails are not drawn; the stored desktop sizes are untouched and come back when the window is
wide again. Picking a case by hand (case list, card, agent table) opens Flow; queuing or opening
an OpenFOAM run opens Charts; a tab that gets a new case or reply while another is showing gets
a dot. The viewer moves its camera back on a tall, narrow canvas so the inflow arrows and the
wake still fit, pans with one finger in 2D, and reads the flow on a tap. The page height is
`100dvh` and the tab bar keeps clear of the home indicator (`env(safe-area-inset-bottom)`);
on touch screens the chat box uses a 16 px font so iOS doesn't zoom in when it is tapped.

**Why.** A long stacked page (1) puts the viewport, a WebGL canvas that takes drags, in the way
of scrolling, and the chat box far from the answers it produces. Smaller minimums (2) can't fit
three columns in 390 px. Tabs keep each panel at full size, need no second set of components
(a resize just shows or hides the same ones, so state such as a half-written message is kept),
and leave the desktop layout as it was.
