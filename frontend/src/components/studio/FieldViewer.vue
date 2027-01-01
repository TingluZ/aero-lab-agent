<!-- The flow field around the airfoil, drawn with three.js.
     The field is a regular grid from the surrogate (GET /api/cases/{id}/field). It goes to the GPU
     once as a float texture; a small shader maps each value through a colour lookup table, so
     switching the colour range is a uniform change, not a re-upload. In 3D the 2D field becomes a
     mid-span slice through an extruded wing, which is exactly what a 2D RANS case is: the flow on
     one spanwise section of an infinitely long wing. -->
<template>
  <div
    ref="host"
    class="viewer"
    :class="{ grab: overStation }"
    @pointerdown.capture="onDown"
    @pointermove="onMove"
    @pointerup="dragging = false"
    @lostpointercapture="dragging = false"
    @pointerleave="$event.pointerType === 'mouse' && emit('probe', null)"
  >
    <canvas ref="canvas" />
  </div>
</template>

<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as THREE from 'three'
import { OrbitControls } from 'three/examples/jsm/controls/OrbitControls.js'
import { STATION_MAX, STATION_MIN, type FlowField } from '@/lib/field'
import { lut, type ColormapName } from '@/lib/colormap'

const props = defineProps<{
  field: FlowField | null
  quantity: string
  range: [number, number]
  colormap: ColormapName
  outline: [number, number][]
  aoaDeg: number
  mode: '2d' | '3d'
  streamlines: boolean
  station: number | null // x/c of the profile line, or null to hide it
}>()
const emit = defineEmits<{
  probe: [p: { x: number; y: number; value: number } | null]
  'update:station': [x: number]
  'context-lost': [] // the WebGL context is gone and didn't come back: remount this viewer
}>()

const host = ref<HTMLDivElement>()
const canvas = ref<HTMLCanvasElement>()

const SPAN = 0.9
let renderer: THREE.WebGLRenderer
let camera: THREE.PerspectiveCamera
let controls: OrbitControls
let frame = 0
let observer: ResizeObserver
const scene = new THREE.Scene()
const raycaster = new THREE.Raycaster()

// --- field slice ------------------------------------------------------------------------------
const lutTexture = new THREE.DataTexture(lut(props.colormap), 256, 1, THREE.RGBAFormat)
lutTexture.magFilter = THREE.LinearFilter
lutTexture.needsUpdate = true
let dataTexture: THREE.DataTexture | null = null

const sliceMaterial = new THREE.ShaderMaterial({
  transparent: true,
  side: THREE.DoubleSide,
  uniforms: {
    data: { value: null },
    lut: { value: lutTexture },
    lo: { value: props.range[0] },
    hi: { value: props.range[1] },
    hasData: { value: 0 }
  },
  vertexShader: /* glsl */ `
    varying vec2 vUv;
    void main() { vUv = uv; gl_Position = projectionMatrix * modelViewMatrix * vec4(position, 1.0); }
  `,
  fragmentShader: /* glsl */ `
    uniform sampler2D data; uniform sampler2D lut;
    uniform float lo; uniform float hi; uniform float hasData;
    varying vec2 vUv;
    void main() {
      // faint 0.1-chord grid, always visible, so an empty viewport still reads as a domain
      vec2 g = abs(fract(vUv * vec2(20.0, 10.0) - 0.5) - 0.5) / fwidth(vUv * vec2(20.0, 10.0));
      float grid = 1.0 - min(min(g.x, g.y), 1.0);
      vec4 base = vec4(vec3(0.11, 0.13, 0.16), 0.35 * grid);
      if (hasData < 0.5) { gl_FragColor = base; return; }
      vec2 s = texture2D(data, vUv).rg;           // r = value, g = 1 in fluid / 0 in the body
      if (s.g < 0.5) discard;
      float t = clamp((s.r - lo) / (hi - lo), 0.0, 1.0);
      vec3 c = texture2D(lut, vec2(t, 0.5)).rgb;
      gl_FragColor = vec4(mix(c, vec3(0.6), 0.12 * grid), 1.0);
    }
  `
})
const slice = new THREE.Mesh(new THREE.PlaneGeometry(1, 1), sliceMaterial)
scene.add(slice)

// --- wing, streamlines, inflow arrows, floor ---------------------------------------------------
const wingGroup = new THREE.Group()
const lineGroup = new THREE.Group()
const arrowGroup = new THREE.Group()
scene.add(wingGroup, lineGroup, arrowGroup)
const floor = new THREE.GridHelper(4, 32, 0x2a313c, 0x161b22)
floor.position.set(0.5, -0.62, 0)
scene.add(floor)
scene.add(new THREE.HemisphereLight(0xcfe3ff, 0x0b0d10, 1.6))
const sun = new THREE.DirectionalLight(0xffffff, 1.4)
sun.position.set(-1, 2, 3)
scene.add(sun)

// The profile line. It lies in the slice, so the airfoil hides the part inside the body.
const stationLine = new THREE.Line(
  new THREE.BufferGeometry().setFromPoints([
    new THREE.Vector3(0, -0.5, 0),
    new THREE.Vector3(0, 0.5, 0)
  ]),
  new THREE.LineBasicMaterial({ color: 0xffffff })
)
scene.add(stationLine)
function placeStation() {
  stationLine.visible = props.station != null
  stationLine.position.set(props.station ?? 0, 0, 0.006)
}

function disposeGroup(group: THREE.Group) {
  for (const child of [...group.children]) {
    group.remove(child)
    const m = child as THREE.Mesh
    m.geometry?.dispose()
    ;(m.material as THREE.Material | undefined)?.dispose?.()
  }
}

function buildWing() {
  disposeGroup(wingGroup)
  if (props.outline.length < 3) return
  const shape = new THREE.Shape(props.outline.map(([x, y]) => new THREE.Vector2(x, y)))
  const solid = new THREE.Mesh(
    new THREE.ExtrudeGeometry(shape, { depth: SPAN, bevelEnabled: false, curveSegments: 1 }),
    new THREE.MeshStandardMaterial({ color: 0x8a939e, metalness: 0.55, roughness: 0.35 })
  )
  solid.position.z = -SPAN / 2
  const edge = new THREE.LineLoop(
    new THREE.BufferGeometry().setFromPoints(
      props.outline.map(([x, y]) => new THREE.Vector3(x, y, 0.002))
    ),
    new THREE.LineBasicMaterial({ color: 0xe6ebf0 })
  )
  wingGroup.add(solid, edge)
}

function buildSlice() {
  const f = props.field
  dataTexture?.dispose()
  dataTexture = null
  if (!f || !f.has(props.quantity)) {
    slice.scale.set(2, 1, 1)
    slice.position.set(0.5, 0, 0)
    sliceMaterial.uniforms.hasData!.value = 0
    return
  }
  const { grid, values } = f.scalar(props.quantity)
  const rg = new Float32Array(grid.nx * grid.ny * 2)
  for (let i = 0; i < values.length; i++) {
    const v = values[i]!
    const fluid = Number.isFinite(v)
    rg[2 * i] = fluid ? v : 0
    rg[2 * i + 1] = fluid ? 1 : 0
  }
  dataTexture = new THREE.DataTexture(rg, grid.nx, grid.ny, THREE.RGFormat, THREE.FloatType)
  const linear = renderer?.extensions.has('OES_texture_float_linear')
  dataTexture.minFilter = dataTexture.magFilter = linear ? THREE.LinearFilter : THREE.NearestFilter
  dataTexture.needsUpdate = true
  sliceMaterial.uniforms.data!.value = dataTexture
  sliceMaterial.uniforms.hasData!.value = 1
  slice.scale.set(grid.x1 - grid.x0, grid.y1 - grid.y0, 1)
  slice.position.set((grid.x0 + grid.x1) / 2, (grid.y0 + grid.y1) / 2, 0)
}

function buildStreamlines() {
  disposeGroup(lineGroup)
  if (!props.streamlines || !props.field) return
  const material = new THREE.LineBasicMaterial({ color: 0xffffff, transparent: true, opacity: 0.4 })
  for (const line of props.field.streamlines()) {
    const geo = new THREE.BufferGeometry().setFromPoints(
      line.map(([x, y]) => new THREE.Vector3(x, y, 0.003))
    )
    lineGroup.add(new THREE.Line(geo, material))
  }
}

// Inflow direction: the freestream is turned by alpha; the airfoil stays put (AirfRANS frame).
function buildArrows() {
  disposeGroup(arrowGroup)
  const a = (props.aoaDeg * Math.PI) / 180
  const dir = new THREE.Vector3(Math.cos(a), Math.sin(a), 0)
  for (const y of [-0.3, -0.1, 0.1, 0.3]) {
    const arrow = new THREE.ArrowHelper(
      dir,
      new THREE.Vector3(-0.42, y, 0.004),
      0.22,
      0x3fd8c5,
      0.05,
      0.03
    )
    arrowGroup.add(arrow)
  }
}

// --- camera -----------------------------------------------------------------------------------
function applyMode() {
  const target = new THREE.Vector3(0.45, 0, 0)
  // Flat in 2D: seen in perspective, the wing's near end would draw larger than the section and
  // cover the field next to the wall.
  // Just in front of the slice, so it still hides the lines that cross the body.
  wingGroup.scale.z = props.mode === '2d' ? 0.001 : 1
  wingGroup.position.z = props.mode === '2d' ? 0.01 : 0
  if (props.mode === '2d') {
    camera.position.set(0.45, 0, 3.3)
    controls.enableRotate = false
    controls.mouseButtons.LEFT = THREE.MOUSE.PAN
    controls.touches.ONE = THREE.TOUCH.PAN
    floor.visible = false
  } else {
    camera.position.set(-0.75, 0.95, 2.35)
    controls.enableRotate = true
    controls.mouseButtons.LEFT = THREE.MOUSE.ROTATE
    controls.touches.ONE = THREE.TOUCH.ROTATE
    floor.visible = true
  }
  // The distances above suit a landscape view. A tall, narrow one (a phone held upright) moves
  // back until the inflow arrows and the wake still fit across it.
  camera.position.sub(target).multiplyScalar(widthFit()).add(target)
  controls.target.copy(target)
  controls.update()
}

// How much further back than the landscape distance the camera sits: enough that the view is at
// least FIT_WIDTH chords wide at the 2D distance.
const FIT_WIDTH = 1.75
function widthFit() {
  const across = 2 * 3.3 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)) * camera.aspect
  return Math.max(1, FIT_WIDTH / across)
}

// A viewer that starts hidden (a phone showing another panel) has no size yet; it is framed the
// first time it has one (set once the scene is built, in onMounted).
let framed = true
function resize() {
  const el = host.value
  if (!el || !renderer) return
  const { clientWidth: w, clientHeight: h } = el
  if (!w || !h) return
  renderer.setSize(w, h, false)
  camera.aspect = w / h
  camera.updateProjectionMatrix()
  if (!framed) {
    framed = true
    applyMode()
  }
}

// Dragging the profile line, 2D only (in 3D the left button turns the view). Handled in the
// capture phase so the orbit controls on the canvas don't start a pan as well.
const GRAB_PX = 7
const dragging = ref(false)
const overStation = ref(false)
function onDown(ev: PointerEvent) {
  if (ev.pointerType !== 'mouse') onMove(ev) // a touch has no hover: a tap reads the flow
  if (ev.button !== 0 || !nearStation(ev)) return
  ev.stopPropagation()
  dragging.value = true
  host.value!.setPointerCapture(ev.pointerId)
}
function nearStation(ev: PointerEvent): boolean {
  if (props.station == null || props.mode !== '2d') return false
  const rect = host.value!.getBoundingClientRect()
  const p = new THREE.Vector3(props.station, 0, 0).project(camera)
  return Math.abs(((p.x + 1) / 2) * rect.width - (ev.clientX - rect.left)) <= GRAB_PX
}
const plane = new THREE.Plane(new THREE.Vector3(0, 0, 1), 0)

function onMove(ev: PointerEvent) {
  const el = host.value
  const f = props.field
  if (!el || !f || !f.has(props.quantity)) return
  overStation.value = dragging.value || nearStation(ev)
  const rect = el.getBoundingClientRect()
  const ndc = new THREE.Vector2(
    ((ev.clientX - rect.left) / rect.width) * 2 - 1,
    -((ev.clientY - rect.top) / rect.height) * 2 + 1
  )
  raycaster.setFromCamera(ndc, camera)
  if (dragging.value) {
    const at = raycaster.ray.intersectPlane(plane, new THREE.Vector3())
    if (at) {
      const x = Math.max(STATION_MIN, Math.min(STATION_MAX, at.x))
      emit('update:station', Math.round(x * 100) / 100)
    }
    return
  }
  const hit = raycaster.intersectObject(slice)[0]
  if (!hit) return emit('probe', null)
  const value = f.sample(f.scalar(props.quantity).values, hit.point.x, hit.point.y)
  emit('probe', Number.isFinite(value) ? { x: hit.point.x, y: hit.point.y, value } : null)
}

defineExpose({ resetView: applyMode })

// iOS can take a page's WebGL context away while the page is in the background. three.js stops
// drawing, and when the browser gives the context back it rebuilds its GPU state and the loop
// below draws again (the field and colour table are kept in memory and re-uploaded). If the page
// is showing and no context has come back after a few seconds, the parent remounts the viewer,
// which starts on a new canvas.
const RESTORE_WAIT_MS = 3000
let contextLost = false
let restoreTimer = 0
function onContextLost() {
  contextLost = true
  armRemount()
}
function onContextRestored() {
  contextLost = false
  window.clearTimeout(restoreTimer)
}
function armRemount() {
  window.clearTimeout(restoreTimer)
  if (!contextLost || document.hidden) return // wait until the page shows again
  restoreTimer = window.setTimeout(() => contextLost && emit('context-lost'), RESTORE_WAIT_MS)
}

onMounted(() => {
  canvas.value!.addEventListener('webglcontextlost', onContextLost)
  canvas.value!.addEventListener('webglcontextrestored', onContextRestored)
  document.addEventListener('visibilitychange', armRemount)
  renderer = new THREE.WebGLRenderer({ canvas: canvas.value!, antialias: true, alpha: true })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
  camera = new THREE.PerspectiveCamera(30, 1, 0.01, 50)
  controls = new OrbitControls(camera, renderer.domElement)
  controls.enableDamping = true
  controls.screenSpacePanning = true
  observer = new ResizeObserver(resize)
  observer.observe(host.value!)
  resize()
  buildSlice()
  buildWing()
  buildStreamlines()
  buildArrows()
  placeStation()
  applyMode()
  framed = host.value!.clientWidth > 0
  const loop = () => {
    frame = requestAnimationFrame(loop)
    controls.update()
    renderer.render(scene, camera)
  }
  loop()
})

onBeforeUnmount(() => {
  cancelAnimationFrame(frame)
  window.clearTimeout(restoreTimer)
  canvas.value?.removeEventListener('webglcontextlost', onContextLost)
  canvas.value?.removeEventListener('webglcontextrestored', onContextRestored)
  document.removeEventListener('visibilitychange', armRemount)
  observer?.disconnect()
  controls?.dispose()
  disposeGroup(wingGroup)
  disposeGroup(lineGroup)
  disposeGroup(arrowGroup)
  stationLine.geometry.dispose()
  stationLine.material.dispose()
  dataTexture?.dispose()
  lutTexture.dispose()
  renderer?.dispose()
})

watch(() => [props.field, props.quantity], buildSlice)
watch(() => [props.field, props.streamlines], buildStreamlines)
watch(() => props.outline, buildWing)
watch(() => props.aoaDeg, buildArrows)
watch(() => props.mode, applyMode)
watch(() => props.station, placeStation)
watch(
  () => props.range,
  ([lo, hi]) => {
    sliceMaterial.uniforms.lo!.value = lo
    sliceMaterial.uniforms.hi!.value = hi
  }
)
watch(
  () => props.colormap,
  (name) => {
    lutTexture.image.data = lut(name)
    lutTexture.needsUpdate = true
  }
)
</script>

<style scoped>
.viewer {
  position: absolute;
  inset: 0;
  cursor: crosshair;
}
.viewer.grab {
  cursor: ew-resize;
}
canvas {
  display: block;
  width: 100%;
  height: 100%;
}
</style>
