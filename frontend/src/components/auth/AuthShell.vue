<!-- Shared frame for Login and Register: the AEROLAB brand top left, a pitch for the product
     over a live flow figure, and the form card (slot) on the right. -->
<template>
  <div class="auth">
    <section class="pitch">
      <div class="brand">
        <svg viewBox="0 0 24 24" class="logo">
          <path d="M2 14c5-6 14-7 20-3-6-1-13 0-20 3z" />
          <path d="M2 14c6 1 13 1 20-3" />
        </svg>
        <span>AERO<b>LAB</b></span>
      </div>

      <div class="figure">
        <FlowHero :alpha="6" />
      </div>

      <div class="copy">
        <p class="kicker"><i class="live" />Engineering agent for airfoil aerodynamics</p>
        <h1>
          Ask the flow.<br />
          <span class="grad">Trust what's verified.</span>
        </h1>
        <p class="lede">
          Describe a wing section in plain words. A graph neural network predicts the flow field in
          seconds, a trust gate scores how far to believe it, and OpenFOAM re-solves the cases it
          can't vouch for.
        </p>
        <ol class="pipeline">
          <li><span class="num">01</span><b>Parse</b><small>LLM agent</small></li>
          <li><span class="num">02</span><b>Predict</b><small>GNN surrogate</small></li>
          <li><span class="num">03</span><b>Gate</b><small>Trust score</small></li>
          <li><span class="num">04</span><b>Verify</b><small>OpenFOAM RANS</small></li>
        </ol>
      </div>

      <p class="caption num">
        Joukowski section · α 6° · potential flow, Kutta condition · surface coloured by Cp
      </p>
    </section>

    <section class="panel">
      <div class="card">
        <slot />
      </div>
    </section>
  </div>
</template>

<script setup lang="ts">
import FlowHero from './FlowHero.vue'
</script>

<style scoped>
.auth {
  min-height: 100vh;
  display: grid;
  grid-template-columns: minmax(0, 1.25fr) minmax(400px, 1fr);
  background: var(--bg);
}

/* left: brand, figure, pitch */
.pitch {
  position: relative;
  overflow: hidden;
  display: flex;
  flex-direction: column;
  padding: 22px 48px 26px;
  border-right: 1px solid var(--line);
  background:
    linear-gradient(var(--line) 1px, transparent 1px) 0 0 / 48px 48px,
    linear-gradient(90deg, var(--line) 1px, transparent 1px) 0 0 / 48px 48px,
    var(--bg);
}
.pitch::after {
  /* fade the grid towards the edges */
  content: '';
  position: absolute;
  inset: 0;
  background: radial-gradient(ellipse at 50% 40%, transparent 30%, var(--bg) 85%);
  pointer-events: none;
}
.pitch > * {
  position: relative;
  z-index: 1;
}
.brand {
  display: flex;
  align-items: center;
  gap: 9px;
  letter-spacing: 0.16em;
  font-size: 13px;
  color: var(--text-2);
}
.brand b {
  color: var(--text);
  font-weight: 700;
}
.logo {
  width: 26px;
  height: 26px;
  fill: none;
  stroke: var(--accent);
  stroke-width: 1.6;
}
.figure {
  position: absolute;
  inset: 0 0 36% 0;
  z-index: 0;
  mask-image: linear-gradient(to bottom, #000 70%, transparent);
}
.copy {
  margin-top: auto;
  max-width: 620px;
}
.kicker {
  display: flex;
  align-items: center;
  gap: 8px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.12em;
  text-transform: uppercase;
  color: var(--accent);
}
.live {
  width: 6px;
  height: 6px;
  border-radius: 50%;
  background: var(--accent);
  box-shadow: 0 0 10px var(--accent);
}
h1 {
  margin-top: 14px;
  font-size: clamp(34px, 4.2vw, 56px);
  line-height: 1.05;
  font-weight: 650;
  letter-spacing: -0.025em;
  color: var(--text);
}
.grad {
  background: linear-gradient(90deg, var(--upper), var(--accent) 55%, var(--lower));
  -webkit-background-clip: text;
  background-clip: text;
  color: transparent;
}
.lede {
  margin-top: 18px;
  max-width: 540px;
  font-size: 15px;
  line-height: 1.6;
  color: var(--text-2);
}
.pipeline {
  list-style: none;
  margin: 26px 0 0;
  padding: 0;
  display: grid;
  grid-template-columns: repeat(4, 1fr);
  border: 1px solid var(--line-2);
  border-radius: var(--radius);
  background: rgba(13, 16, 21, 0.75);
  backdrop-filter: blur(6px);
}
.pipeline li {
  display: grid;
  gap: 2px;
  padding: 12px 14px;
  border-right: 1px solid var(--line);
}
.pipeline li:last-child {
  border-right: 0;
}
.pipeline .num {
  font-size: 10.5px;
  color: var(--text-3);
}
.pipeline b {
  font-size: 13px;
  font-weight: 600;
  color: var(--text);
}
.pipeline small {
  font-size: 11.5px;
  color: var(--text-2);
}
.pipeline li:last-child b {
  color: var(--accent);
}
.caption {
  margin-top: 18px;
  font-size: 10.5px;
  color: var(--text-3);
}

/* right: form */
.panel {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: 40px 32px;
  background: var(--panel);
}
.card {
  width: 100%;
  max-width: 380px;
}

@media (max-width: 900px) {
  .auth {
    grid-template-columns: 1fr;
  }
  .pitch {
    min-height: 0;
    border-right: 0;
    border-bottom: 1px solid var(--line);
  }
  .figure,
  .lede,
  .pipeline,
  .caption {
    display: none;
  }
  .copy {
    margin-top: 28px;
  }
}
</style>

<!-- Form styling shared by the two pages that fill the slot -->
<style>
.auth-form h2 {
  font-size: 22px;
  font-weight: 650;
  letter-spacing: -0.01em;
  color: var(--text);
}
.auth-form .sub {
  margin: 6px 0 28px;
  font-size: 13.5px;
  line-height: 1.5;
  color: var(--text-2);
}
.auth-form label {
  display: block;
  margin-bottom: 6px;
  font-size: 11px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text-3);
}
.auth-form .el-form-item {
  margin-bottom: 20px;
}
.auth-form .el-input__wrapper {
  background: var(--bg);
  box-shadow: 0 0 0 1px var(--line-2) inset;
}
.auth-form .el-input__wrapper.is-focus {
  box-shadow:
    0 0 0 1px var(--accent) inset,
    0 0 0 3px var(--accent-dim);
}
/* Element Plus' dark theme sets its own primary on html.dark, so pin the accent here */
.auth-form .submit,
.auth-form .submit:hover,
.auth-form .submit:focus-visible {
  --el-button-bg-color: var(--accent);
  --el-button-border-color: var(--accent);
  --el-button-hover-bg-color: #5ee6d5;
  --el-button-hover-border-color: #5ee6d5;
  --el-button-active-bg-color: #2fbfae;
  --el-button-text-color: #04110f;
  --el-button-hover-text-color: #04110f;
}
.auth-form .submit {
  width: 100%;
  margin-top: 8px;
  height: 42px;
  font-weight: 600;
  color: #04110f;
}
.auth-form .switch {
  margin-top: 22px;
  padding-top: 18px;
  border-top: 1px solid var(--line);
  font-size: 13px;
  color: var(--text-2);
  text-align: center;
}
.auth-form .switch a {
  font-weight: 600;
}
.auth-form .or {
  display: flex;
  align-items: center;
  gap: 10px;
  margin: 18px 0 12px;
  font-size: 11px;
  letter-spacing: 0.08em;
  text-transform: uppercase;
  color: var(--text-3);
}
.auth-form .or::before,
.auth-form .or::after {
  content: '';
  flex: 1;
  border-top: 1px solid var(--line);
}
.auth-form .turnstile {
  display: flex;
  justify-content: center;
  margin-bottom: 10px;
}
.auth-form .guest {
  width: 100%;
  height: 42px;
  font-weight: 600;
  --el-button-bg-color: transparent;
  --el-button-border-color: var(--line-2);
  --el-button-text-color: var(--text);
  --el-button-hover-bg-color: var(--accent-dim);
  --el-button-hover-border-color: var(--accent);
  --el-button-hover-text-color: var(--text);
}
.auth-form .note {
  margin-top: 10px;
  font-size: 12px;
  line-height: 1.5;
  color: var(--text-3);
}
</style>
