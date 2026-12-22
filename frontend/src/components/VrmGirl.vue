<template>
  <div ref="wrapEl" class="vrm-wrap">
    <canvas ref="cnvEl" class="vrm-canvas"></canvas>
    <div v-if="status" class="vrm-status" role="status">
      {{ status }}<span v-if="progress" aria-hidden="true"> {{ progress }}%</span>
    </div>
    <div v-else class="vrm-hint">拖动旋转 · 点击互动</div>
  </div>
</template>

<script setup>
/**
 * VrmGirl —— 3D 聊天角色（JK 元气少女「柚子」）
 *
 * 方案（参考 pixiv/three-vrm、pixiv/ChatVRM、moeru-ai/airi 的开源实现）：
 *   1) three-vrm 按形象选择器给出的顺序加载模型，
 *      用 normalized humanoid 骨骼 + expression 表情做情绪驱动；
 *   2) 兜底：Three.js 程序化建模（几何体拼装），模型加载失败时自动启用，永不空白。
 *
 * 上身使用 VRMA 表演层，眼神和表情实时更新，双脚由逆运动学保持接地。
 */
import { onBeforeUnmount, onMounted, ref, watch } from 'vue'
import * as THREE from 'three'
import { GLTFLoader } from 'three/examples/jsm/loaders/GLTFLoader.js'
import { VRMLoaderPlugin, VRMUtils } from '@pixiv/three-vrm'
import { createMotion, createSpeechMotion } from './vrmMotion'
import { createVrmRig } from './vrmRig'
import { createAvatarPerformance } from './vrmPerformance'

const props = defineProps({
  modelFiles: { type: Array, required: true },
  closeUp: Boolean,
  listening: Boolean,
  ambientMotion: { type: Boolean, default: true },
})
const emit = defineEmits(['poke', 'model-ready', 'motion-change'])

const wrapEl = ref(null)
const cnvEl = ref(null)
const status = ref('正在加载 3D 形象…')
const progress = ref(0)

const COL = {
  skin: 0xffe3d0, hair: 0x7a4a2f, white: 0xf7f8fc, navy: 0x2b3a67,
  skirt: 0x31406f, red: 0xd94f5c, sock: 0xf2f3fa, shoe: 0x6b4a35,
  eye: 0x5b3b2a, blush: 0xff9fb0, pack: 0x9fc3e8, mouthIn: 0xb23b4e,
}
const motion = createMotion()
let renderer, scene, camera, clock, rafId, wrap
const disposeFns = []
let model, J = {}, rig, shadow
let performanceLayer
const assetLoad = new AbortController()
let mode = 'loading'
let userYaw = 0
let viewYaw = 0
let drag = null
let dragged = false
let pointerFocus = false
const mouse = { x: 0, y: 0 }
const pointer = { x: 0, y: 0 }
const attention = { x: 0, y: 0, nextAt: 3, returnAt: 0 }
const lookDirection = new THREE.Vector3(0, 0, 1)
const lookOrigin = new THREE.Vector3()
const up = new THREE.Vector3(0, 1, 0)
let listenWeight = 0
let previousAction = null
let gazeX = 0
let gazeY = 0
let blinkAt = 2
let doubleBlink = false
let speech = null
let speakTimer
let modelTimer
let utterance
let gradientMap
let lookTarget
let fallbackDone = false
let reducedMotion
const cameraLook = new THREE.Vector3()
let cameraFrame
let modelBase = 0
let modelHeight = 1.6
const EXP = {}
/* ---------- 工具 ---------- */
const toon = (color) => new THREE.MeshToonMaterial({ color, gradientMap })
const mesh = (geo, mat, x = 0, y = 0, z = 0) => {
  const m = new THREE.Mesh(geo, mat)
  m.position.set(x, y, z)
  return m
}
/* ---------- 程序化兜底建模 ---------- */
function buildGradient() {
  const data = new Uint8Array([70, 128, 190, 255])
  const tex = new THREE.DataTexture(data, 4, 1, THREE.RedFormat)
  tex.needsUpdate = true
  return tex
}

function buildGirl() {
  const g = new THREE.Group()
  const skinM = toon(COL.skin), hairM = toon(COL.hair), whiteM = toon(COL.white)
  const navyM = toon(COL.navy), redM = toon(COL.red), sockM = toon(COL.sock)
  const shoeM = toon(COL.shoe), eyeM = toon(COL.eye), packM = toon(COL.pack)

  for (const s of [-1, 1]) {
    const leg = new THREE.Group()
    leg.position.set(0.09 * s, 0.72, 0)
    leg.add(mesh(new THREE.CapsuleGeometry(0.056, 0.28, 4, 10), sockM, 0, -0.16, 0))
    leg.add(mesh(new THREE.CapsuleGeometry(0.05, 0.14, 4, 10), skinM, 0, 0.02, 0))
    const shoe = mesh(new THREE.BoxGeometry(0.11, 0.07, 0.17), shoeM, 0, -0.33, 0.025)
    shoe.rotation.x = 0.06
    leg.add(shoe)
    const toe = mesh(new THREE.SphereGeometry(0.055, 12, 8), shoeM, 0, -0.335, 0.09)
    toe.scale.set(1, 0.55, 0.9)
    leg.add(toe)
    g.add(leg)
    J[s < 0 ? 'legL' : 'legR'] = leg
  }

  const skirtGeo = new THREE.CylinderGeometry(0.155, 0.30, 0.30, 18, 1, true)
  const skirtM = new THREE.MeshToonMaterial({
    color: COL.skirt, gradientMap, flatShading: true, side: THREE.DoubleSide,
  })
  g.add(mesh(skirtGeo, skirtM, 0, 0.585, 0))

  const torso = new THREE.Group()
  torso.position.set(0, 0.72, 0)
  torso.add(mesh(new THREE.CylinderGeometry(0.155, 0.185, 0.34, 14), whiteM, 0, 0.17, 0))
  torso.add(mesh(new THREE.BoxGeometry(0.46, 0.02, 0.30), navyM, 0, 0.325, -0.01))
  for (const s of [-1, 1]) {
    const flap = mesh(new THREE.BoxGeometry(0.16, 0.20, 0.02), navyM, 0.105 * s, 0.235, 0.125)
    flap.rotation.z = -0.55 * s
    torso.add(flap)
    const stripe = mesh(new THREE.BoxGeometry(0.03, 0.19, 0.022), whiteM, 0.175 * s, 0.235, 0.126)
    stripe.rotation.z = -0.55 * s
    torso.add(stripe)
  }
  const backFlap = mesh(new THREE.BoxGeometry(0.34, 0.22, 0.02), navyM, 0, 0.23, -0.14)
  backFlap.rotation.x = 0.25
  torso.add(backFlap)
  const knot = mesh(new THREE.ConeGeometry(0.07, 0.13, 4), redM, 0, 0.28, 0.135)
  knot.rotation.x = Math.PI
  knot.rotation.y = Math.PI / 4
  torso.add(knot)
  torso.add(mesh(new THREE.SphereGeometry(0.028, 10, 8), redM, 0, 0.31, 0.14))
  for (const s of [-1, 1]) {
    const tail = mesh(new THREE.BoxGeometry(0.035, 0.13, 0.014), redM, 0.045 * s, 0.21, 0.15)
    tail.rotation.z = 0.3 * s
    torso.add(tail)
  }
  torso.add(mesh(new THREE.CylinderGeometry(0.05, 0.055, 0.09, 10), skinM, 0, 0.375, 0))
  torso.add(mesh(new THREE.BoxGeometry(0.27, 0.30, 0.10), packM, 0, 0.16, -0.20))
  for (const s of [-1, 1]) {
    const strap = mesh(new THREE.BoxGeometry(0.035, 0.20, 0.02), navyM, 0.115 * s, 0.27, 0.115)
    strap.rotation.z = 0.35 * s
    torso.add(strap)
  }
  g.add(torso)
  J.torso = torso

  for (const s of [-1, 1]) {
    const arm = new THREE.Group()
    arm.position.set(0.195 * s, 0.30, 0)
    arm.rotation.z = -0.14 * s
    arm.add(mesh(new THREE.CapsuleGeometry(0.048, 0.12, 4, 10), whiteM, 0, -0.075, 0))
    const fore = new THREE.Group()
    fore.position.set(0, -0.16, 0)
    fore.add(mesh(new THREE.CapsuleGeometry(0.038, 0.13, 4, 10), skinM, 0, -0.08, 0))
    fore.add(mesh(new THREE.SphereGeometry(0.05, 10, 8), skinM, 0, -0.175, 0.01))
    arm.add(fore)
    torso.add(arm)
    J[s < 0 ? 'armL' : 'armR'] = arm
    J[s < 0 ? 'foreL' : 'foreR'] = fore
  }

  const head = new THREE.Group()
  head.position.set(0, 0.40, 0)
  head.add(mesh(new THREE.SphereGeometry(0.30, 28, 22), skinM, 0, 0.26, 0))
  const hairTop = mesh(
    new THREE.SphereGeometry(0.315, 24, 16, 0, Math.PI * 2, 0, Math.PI * 0.56),
    hairM, 0, 0.27, -0.01)
  hairTop.scale.set(1.03, 1.1, 1.03)
  head.add(hairTop)
  const hairBack = mesh(new THREE.SphereGeometry(0.295, 20, 14), hairM, 0, 0.24, -0.07)
  hairBack.scale.set(1.02, 1.12, 0.92)
  head.add(hairBack)
  const bangLens = [0.1, 0.13, 0.11, 0.13, 0.1]
  bangLens.forEach((L, i) => {
    const a = (i - 2) * 0.42
    const bang = mesh(new THREE.CapsuleGeometry(0.034, L, 4, 8), hairM,
      Math.sin(a) * 0.26, 0.40 - L * 0.35, Math.cos(a) * 0.245 - 0.03)
    bang.rotation.z = -a * 0.55
    bang.rotation.x = 0.12
    head.add(bang)
  })
  for (const s of [-1, 1]) {
    const lock = mesh(new THREE.CapsuleGeometry(0.032, 0.17, 4, 8), hairM, 0.265 * s, 0.13, 0.06)
    lock.rotation.z = 0.12 * s
    head.add(lock)
  }
  const tails = {}
  for (const s of [-1, 1]) {
    const tw = new THREE.Group()
    tw.position.set(0.30 * s, 0.32, -0.09)
    const tie = mesh(new THREE.TorusGeometry(0.05, 0.016, 8, 14), redM, 0, 0, 0)
    tie.rotation.y = Math.PI / 2 * s
    tw.add(tie)
    const t1 = mesh(new THREE.CapsuleGeometry(0.055, 0.20, 4, 10), hairM, 0.02 * s, -0.16, -0.01)
    t1.rotation.z = 0.28 * s
    tw.add(t1)
    const t2 = mesh(new THREE.CapsuleGeometry(0.042, 0.16, 4, 10), hairM, 0.05 * s, -0.36, -0.03)
    t2.rotation.z = 0.45 * s
    tw.add(t2)
    tw.add(mesh(new THREE.SphereGeometry(0.045, 10, 8), hairM, 0.07 * s, -0.46, -0.05))
    head.add(tw)
    tails[s < 0 ? 'L' : 'R'] = tw
  }
  J.tailL = tails.L
  J.tailR = tails.R

  const eyes = {}
  for (const s of [-1, 1]) {
    const eye = new THREE.Group()
    eye.position.set(0.105 * s, 0.26, 0.235)
    const white = mesh(new THREE.SphereGeometry(0.058, 14, 10), toon(COL.white), 0, 0, 0.02)
    white.scale.set(1, 1.25, 0.45)
    eye.add(white)
    const iris = mesh(new THREE.SphereGeometry(0.037, 14, 10), eyeM, 0, -0.004, 0.045)
    iris.scale.set(1, 1.45, 0.4)
    eye.add(iris)
    eye.add(mesh(new THREE.SphereGeometry(0.013, 8, 6), toon(0xffffff), -0.012 * s, 0.02, 0.065))
    const brow = mesh(new THREE.BoxGeometry(0.075, 0.010, 0.012), hairM, 0, 0.085, 0.02)
    brow.rotation.z = 0.1 * s
    eye.add(brow)
    head.add(eye)
    eyes[s < 0 ? 'L' : 'R'] = eye
  }
  J.eyeL = eyes.L
  J.eyeR = eyes.R

  for (const s of [-1, 1]) {
    const blush = mesh(new THREE.CircleGeometry(0.034, 12),
      new THREE.MeshBasicMaterial({ color: COL.blush, transparent: true, opacity: 0.45 }),
      0.155 * s, 0.175, 0.245)
    blush.rotation.y = -0.35 * s
    head.add(blush)
  }

  const smile = mesh(new THREE.TorusGeometry(0.05, 0.011, 8, 14, Math.PI), toon(COL.mouthIn),
    0, 0.115, 0.25)
  smile.rotation.z = Math.PI
  head.add(smile)
  J.smile = smile
  const mouth = mesh(new THREE.SphereGeometry(0.045, 12, 8), toon(COL.mouthIn), 0, 0.105, 0.245)
  mouth.scale.set(1, 0.22, 0.5)
  mouth.visible = false
  head.add(mouth)
  J.mouth = mouth

  torso.add(head)
  J.head = head
  return g
}

/* ---------- 模型加载（支持自有模型插槽） ---------- */
function tryLoadVRM() {
  const manager = new THREE.LoadingManager()
  const loader = new GLTFLoader(manager)
  disposeFns.push(() => manager.abort())
  loader.register((parser) => new VRMLoaderPlugin(parser))
  modelTimer = setTimeout(() => { if (mode === 'loading') enableProcedural() }, 30000)

  const attempt = (idx) => {
    if (mode !== 'loading') return
    if (idx >= props.modelFiles.length) { clearTimeout(modelTimer); enableProcedural(); return }
    const file = props.modelFiles[idx]
    const url = `${import.meta.env.BASE_URL}models/${file}`
    progress.value = 0
    loader.load(url, (gltf) => {
      if (mode !== 'loading') {
        VRMUtils.deepDispose(gltf.scene)
        return
      }
      const vrm = gltf.userData.vrm
      if (!vrm) {
        VRMUtils.deepDispose(gltf.scene)
        attempt(idx + 1)
        return
      }
      try {
        // VRM0 模型朝向修正
        if (vrm.meta?.metaVersion === '0') VRMUtils.rotateVRM0(vrm)
        VRMUtils.removeUnnecessaryVertices(gltf.scene)
        VRMUtils.combineSkeletons?.(gltf.scene)
        vrm.scene.traverse((o) => { o.frustumCulled = false })
        model = vrm.scene
        J = {
          vrm,
          em: vrm.expressionManager,
          facingYaw: model.rotation.y,
          exprNames: new Map(Object.keys(vrm.expressionManager?.expressionMap ?? {})
            .map(name => [name.toLowerCase(), name])),
          head: vrm.humanoid.getRawBoneNode('head'),
        }
        scene.add(vrm.scene)
        frameModel()
        rig = createVrmRig(vrm, modelHeight)
        rig.apply(motion.update(0, mouse, null, reducedMotion.matches), viewYaw, J.facingYaw)
        lookTarget = new THREE.Object3D()
        lookTarget.position.set(0, modelBase + modelHeight * 0.9, 1.6)
        scene.add(lookTarget)
        if (vrm.lookAt) vrm.lookAt.target = lookTarget
        model.updateMatrixWorld(true)
        vrm.update(0)
        vrm.springBoneManager?.reset()
        performanceLayer = createAvatarPerformance(vrm, assetLoad.signal)
        clearTimeout(modelTimer)
        mode = 'vrm'
        status.value = ''
        emit('model-ready', file)
        console.info('[VrmGirl] VRM 模型加载成功：', url)
      } catch (e) {
        console.warn('[VrmGirl] VRM 初始化失败，尝试兜底', e)
        gltf.scene.removeFromParent()
        VRMUtils.deepDispose(gltf.scene)
        lookTarget?.removeFromParent()
        rig = null
        model = null
        J = {}
        attempt(idx + 1)
      }
    }, (event) => {
      if (mode === 'loading' && event.lengthComputable && event.total > 0) {
        progress.value = Math.min(99, Math.floor(event.loaded * 100 / event.total))
      }
    }, () => {
      // 该路径不存在或损坏 → 尝试下一个模型
      attempt(idx + 1)
    })
  }
  attempt(0)
}

function enableProcedural() {
  if (fallbackDone) return
  fallbackDone = true
  mode = 'procedural'
  gradientMap = gradientMap || buildGradient()
  model = buildGirl()
  model.position.y = 0.02
  scene.add(model)
  frameModel()
  status.value = ''
  emit('model-ready', 'procedural')
  console.info('[VrmGirl] 使用程序化兜底建模')
}

function updateFraming() {
  if (!camera || !model) return
  const y = modelBase + modelHeight * (props.closeUp ? .824 : .54)
  const span = props.closeUp ? .48 : 1.22
  const distance = modelHeight * span / (2 * Math.tan(THREE.MathUtils.degToRad(camera.fov / 2)))
  cameraFrame = { y, z: distance / Math.min(1, camera.aspect) }
}

function frameModel() {
  const bounds = new THREE.Box3().setFromObject(model)
  modelBase = bounds.min.y
  modelHeight = Math.max(0.5, bounds.max.y - modelBase)
  shadow.scale.setScalar(modelHeight * .42)
  shadow.position.y = modelBase + .005
  updateFraming()
  cameraLook.set(0, cameraFrame.y, 0)
  camera.position.set(0, cameraFrame.y, cameraFrame.z)
  camera.lookAt(cameraLook)
}

watch(() => props.closeUp, updateFraming)

/* ---------- 场景 ---------- */
function buildShadow() {
  const cv = document.createElement('canvas')
  cv.width = cv.height = 128
  const ctx = cv.getContext('2d')
  const grad = ctx.createRadialGradient(64, 64, 4, 64, 64, 62)
  grad.addColorStop(0, 'rgba(40,30,60,0.42)')
  grad.addColorStop(1, 'rgba(40,30,60,0)')
  ctx.fillStyle = grad
  ctx.fillRect(0, 0, 128, 128)
  const tex = new THREE.CanvasTexture(cv)
  const m = new THREE.Mesh(
    new THREE.CircleGeometry(0.62, 24),
    new THREE.MeshBasicMaterial({ map: tex, transparent: true, depthWrite: false }),
  )
  m.rotation.x = -Math.PI / 2
  m.position.y = 0.01
  return m
}

function init() {
  wrap = wrapEl.value
  reducedMotion = window.matchMedia('(prefers-reduced-motion: reduce)')
  renderer = new THREE.WebGLRenderer({ canvas: cnvEl.value, antialias: true, alpha: true })
  renderer.setPixelRatio(Math.min(window.devicePixelRatio, 2))
  scene = new THREE.Scene()
  camera = new THREE.PerspectiveCamera(32, 1, 0.1, 60)
  camera.position.set(0.1, 1.15, 2.9)
  camera.lookAt(0, 1.02, 0)
  shadow = buildShadow()
  scene.add(shadow)
  scene.add(new THREE.HemisphereLight(0xf2f5ff, 0xc09bb9, .84))
  const key = new THREE.DirectionalLight(0xfff3e7, 1.35)
  key.position.set(-1.6, 2.4, 2.2)
  scene.add(key)
  const rim = new THREE.DirectionalLight(0xffebdc, .92)
  rim.position.set(1.8, 1.6, -2.0)
  scene.add(rim)
  const fill = new THREE.DirectionalLight(0xdee6ff, .12)
  fill.position.set(2, 1, 3)
  scene.add(fill)
  clock = new THREE.Timer()
  clock.connect(document)
  resize()
  const ro = new ResizeObserver(resize)
  ro.observe(wrap)
  disposeFns.push(() => ro.disconnect())
  rafId = requestAnimationFrame(tick)
  gradientMap = buildGradient() // 兜底建模提前准备好渐变贴图
  tryLoadVRM()
}

function applyPoseProcedural(pose) {
  const [cx, cy, cz] = pose.chest
  J.torso.rotation.set(cx, cy, cz)
  J.head.rotation.set(...pose.head)
  for (const [key, sign, side] of [['L', 1, 'left'], ['R', -1, 'right']]) {
    const [x, y, z] = pose[side]
    J['arm' + key].rotation.set(-z * .95, 0, (x - .45) * sign * 1.45)
    J['fore' + key].rotation.x = -.12 - Math.max(0, y + .9) * .95
    J['leg' + key].rotation.x = -pose['foot' + key][1] * 5
    J['tail' + key].rotation.set(-cx * 1.5, 0, cz * 1.7)
  }
  model.position.set(pose.hips[0] * modelHeight, .02 + pose.lift * modelHeight, pose.hips[2] * modelHeight)
  model.rotation.y = viewYaw + pose.yaw
}

function sampleBlink(t) {
  if (t > blinkAt + .19) {
    if (doubleBlink) {
      blinkAt = t + .11
      doubleBlink = false
    } else {
      blinkAt = t + 2.3 + Math.random() * 3.4
      doubleBlink = Math.random() < .19
    }
  }
  const phase = t - blinkAt
  if (phase < 0 || phase >= .17) return 0
  const close = Math.min(phase / .065, (.17 - phase) / .105)
  return close * close * (3 - 2 * close)
}

function setExpr(name, v) {
  const expression = J.exprNames.get(name.toLowerCase())
  if (expression) J.em.setValue(expression, v)
}

/* 表情平滑：让表情有淡入淡出的过渡，而不是硬切 */
function smoothExpr(name, target, dt, rate = 7) {
  const cur = EXP[name] === undefined ? target : EXP[name]
  EXP[name] = cur + (target - cur) * (1 - Math.exp(-rate * dt))
  setExpr(name, EXP[name])
}

function updateGaze(time, dt, turn) {
  if (time >= attention.nextAt) {
    const side = Math.random() < .5 ? -1 : 1
    attention.x = side * (.045 + Math.random() * .07)
    attention.y = (Math.random() - .7) * .09
    attention.returnAt = time + .48 + Math.random() * .75
    attention.nextAt = time + 3.1 + Math.random() * 3.8
  }
  const lookingAside = time < attention.returnAt && !reducedMotion.matches
  const x = pointerFocus ? pointer.x * .24 : lookingAside ? attention.x : 0
  const y = pointerFocus ? -pointer.y * .15 : lookingAside ? attention.y : -.025 * listenWeight
  gazeX = THREE.MathUtils.damp(gazeX, x, 16, dt)
  gazeY = THREE.MathUtils.damp(gazeY, y, 16, dt)
  const eyeOffset = J.vrm.lookAt?.offsetFromHeadBone
  if (J.head && eyeOffset) {
    J.head.localToWorld(lookOrigin.copy(eyeOffset))
  } else {
    lookOrigin.set(model.position.x, modelBase + modelHeight * .9, model.position.z)
  }
  lookDirection.set(gazeX, gazeY, 1).applyAxisAngle(up, viewYaw * .82 + turn)
  lookTarget.position.copy(lookOrigin).addScaledVector(lookDirection, modelHeight * 1.32)
}

function tick(timestamp) {
  rafId = requestAnimationFrame(tick)
  clock.update(timestamp)
  if (!model) { renderer.render(scene, camera); return }
  const dt = THREE.MathUtils.clamp(clock.getDelta(), 0, .05)
  const time = clock.getElapsed()
  const vocal = speech ? speech.motion.sample(time, speech.start) : null
  pointer.x = THREE.MathUtils.damp(pointer.x, reducedMotion.matches ? 0 : mouse.x, 7, dt)
  pointer.y = THREE.MathUtils.damp(pointer.y, reducedMotion.matches ? 0 : mouse.y, 7, dt)
  const pose = motion.update(dt, pointer, performanceLayer?.has('talk') ? null : vocal, reducedMotion.matches, {
    auto: props.ambientMotion,
    engaged: Boolean(speech || props.listening || drag),
  })
  if (motion.action !== previousAction) {
    previousAction = motion.action
    emit('motion-change', previousAction)
  }
  const isListening = props.listening && !motion.action
  listenWeight = THREE.MathUtils.damp(listenWeight, isListening ? 1 : 0, 5, dt)
  pose.head[0] += listenWeight * .046
  pose.head[2] += listenWeight * .032
  pose.chest[0] += listenWeight * .037
  viewYaw = THREE.MathUtils.damp(viewYaw, userYaw, 15, dt)
  const blink = sampleBlink(time)

  if (mode === 'vrm') {
    rig.apply(pose, viewYaw, J.facingYaw)
    performanceLayer.update(time, dt, {
      action: motion.action,
      progress: motion.progress,
      speaking: Boolean(speech),
      speechEnergy: vocal?.energy ?? 0,
      reduced: reducedMotion.matches,
    })
    rig.finishHands(pose, dt)
    for (const expr of ['happy', 'sad', 'angry', 'surprised', 'relaxed']) {
      const target = pose.face[expr] ?? 0
      smoothExpr(expr, expr === 'relaxed' ? Math.max(target, listenWeight * .14) : target, dt, 10)
    }
    smoothExpr('aa', vocal?.aa ?? pose.mouth, dt, 26)
    smoothExpr('oh', vocal?.oh ?? 0, dt, 22)
    smoothExpr('ee', vocal?.ee ?? 0, dt, 22)

    if (J.exprNames.has('blinkleft') && J.exprNames.has('blinkright')) {
      setExpr('blinkLeft', blink)
      setExpr('blinkRight', blink)
    } else {
      setExpr('blink', blink)
    }

    updateGaze(time, dt, pose.yaw)
    J.vrm.update(dt)
  } else {
    applyPoseProcedural(pose)
    const mouth = vocal ? vocal.aa + vocal.oh : pose.mouth
    J.mouth.visible = mouth > .05
    J.smile.visible = !J.mouth.visible
    J.mouth.scale.y = Math.max(.12, mouth)
    J.eyeL.scale.y = J.eyeR.scale.y = 1 - blink * .92
  }

  if (shadow) {
    shadow.material.opacity = 1 - pose.lift * 3
    shadow.position.x = model.position.x
    shadow.position.z = model.position.z
  }
  if (cameraFrame) {
    cameraLook.y = THREE.MathUtils.damp(cameraLook.y, cameraFrame.y, 8, dt)
    camera.position.y = cameraLook.y
    camera.position.z = THREE.MathUtils.damp(camera.position.z, cameraFrame.z, 8, dt)
    camera.lookAt(cameraLook)
  }
  renderer.render(scene, camera)
}

function playAnim(name) {
  motion.play(name)
}

function speak(text, enabled = true) {
  clearTimeout(speakTimer)
  if (utterance) {
    utterance = null
    window.speechSynthesis.cancel()
  }
  speech = null
  const line = text.replace(/[♪～]/g, '').trim()
  if (!line || !clock) return
  const duration = Math.min(12, Math.max(.55, Array.from(line).length * .155))
  const begin = () => {
    speech = { start: clock.getElapsed(), motion: createSpeechMotion(line, duration) }
  }
  const silent = () => {
    clearTimeout(speakTimer)
    begin()
    speakTimer = setTimeout(() => { speech = null }, duration * 1000)
  }
  if (!enabled || !window.speechSynthesis) {
    silent()
    return
  }

  try {
    const u = new SpeechSynthesisUtterance(line)
    u.lang = 'zh-CN'
    u.rate = 1.05
    u.pitch = 1.25
    const zh = window.speechSynthesis.getVoices().find((v) => v.lang?.startsWith('zh'))
    if (zh) u.voice = zh
    utterance = u
    u.onstart = () => {
      if (utterance !== u) return
      clearTimeout(speakTimer)
      begin()
    }
    u.onboundary = (event) => {
      if (utterance === u && speech) speech.motion.mark(clock.getElapsed(), event.charIndex)
    }
    u.onend = () => {
      if (utterance !== u) return
      clearTimeout(speakTimer)
      utterance = null
      speech = null
    }
    u.onerror = () => {
      if (utterance !== u) return
      utterance = null
      silent()
    }
    speakTimer = setTimeout(() => {
      if (utterance !== u) return
      utterance = null
      window.speechSynthesis.cancel()
      silent()
    }, 2500)
    window.speechSynthesis.speak(u)
  } catch {
    utterance = null
    silent()
  }
}

function getDebug() {
  return {
    mode,
    fingers: rig?.fingers ?? null,
    expressions: J.exprNames ? [...J.exprNames.values()] : [],
    motionAssets: performanceLayer?.loaded ?? [],
    anim: motion.action,
    rotationY: model ? Number(model.rotation.y.toFixed(3)) : null,
    speaking: Boolean(speech),
  }
}

defineExpose({ playAnim, speak, getDebug })

/* ---------- 交互 ---------- */
function onPointerMove(e) {
  const r = wrap.getBoundingClientRect()
  pointerFocus = true
  mouse.x = THREE.MathUtils.clamp(((e.clientX - r.left) / r.width) * 2 - 1, -1, 1)
  mouse.y = THREE.MathUtils.clamp(((e.clientY - r.top) / r.height) * 2 - 1, -1, 1)
  if (!drag || drag.id !== e.pointerId) return
  if (!dragged && Math.hypot(e.clientX - drag.x, e.clientY - drag.y) < 6) return
  dragged = true
  userYaw += (e.clientX - drag.lastX) * .010
  drag.lastX = e.clientX
}

function onDown(e) {
  if (!e.isPrimary || e.button !== 0) return
  dragged = false
  drag = { id: e.pointerId, x: e.clientX, y: e.clientY, lastX: e.clientX }
  e.target.setPointerCapture?.(e.pointerId)
}
function onUp(e) {
  if (drag?.id === e.pointerId) drag = null
}

function onLeave() {
  pointerFocus = false
  mouse.x = 0
  mouse.y = 0
}

function onClick(e) {
  if (!model || dragged) return
  const r = wrap.getBoundingClientRect()
  const ndc = new THREE.Vector2(
    ((e.clientX - r.left) / r.width) * 2 - 1,
    -(((e.clientY - r.top) / r.height) * 2 - 1),
  )
  const rc = new THREE.Raycaster()
  rc.setFromCamera(ndc, camera)
  if (rc.intersectObject(model, true).length) {
    playAnim('surprise')
    emit('poke')
  }
}

function resize() {
  const w = wrap.clientWidth || 320
  const h = wrap.clientHeight || 420
  renderer.setSize(w, h, false)
  camera.aspect = w / h
  camera.updateProjectionMatrix()
  updateFraming()
}

onMounted(() => {
  try {
    init()
  } catch (error) {
    console.warn('[VrmGirl] 无法初始化 3D 舞台', error)
    status.value = '当前浏览器无法显示 3D 形象'
    return
  }
  wrap.addEventListener('pointermove', onPointerMove)
  wrap.addEventListener('pointerdown', onDown)
  wrap.addEventListener('pointerup', onUp)
  wrap.addEventListener('pointercancel', onUp)
  wrap.addEventListener('pointerleave', onLeave)
  cnvEl.value.addEventListener('click', onClick)
  // 诊断钩子：模型加载后可在控制台/自动化中查看手指与表情能力
  if (typeof window !== 'undefined') window.__vrmDebug = getDebug
})

onBeforeUnmount(() => {
  mode = 'disposed'
  assetLoad.abort()
  clearTimeout(modelTimer)
  clearTimeout(speakTimer)
  if (utterance) {
    utterance = null
    window.speechSynthesis.cancel()
  }
  cancelAnimationFrame(rafId)
  clock?.dispose()
  wrap?.removeEventListener('pointermove', onPointerMove)
  wrap?.removeEventListener('pointerdown', onDown)
  wrap?.removeEventListener('pointerup', onUp)
  wrap?.removeEventListener('pointercancel', onUp)
  wrap?.removeEventListener('pointerleave', onLeave)
  cnvEl.value?.removeEventListener('click', onClick)
  disposeFns.forEach((f) => f())
  renderer?.dispose()
  if (scene) VRMUtils.deepDispose(scene)
  gradientMap?.dispose()
  if (window.__vrmDebug === getDebug) delete window.__vrmDebug
})
</script>

<style scoped>
.vrm-wrap { position: relative; width: 100%; height: 100%; overflow: hidden; cursor: grab; }
.vrm-wrap:active { cursor: grabbing; }
.vrm-canvas { width: 100%; height: 100%; display: block; touch-action: pan-y; }
.vrm-status {
  position: absolute; inset: 0; display: flex; align-items: center; justify-content: center;
  gap: 6px; color: var(--text-soft); font-size: 14px; pointer-events: none;
}
.vrm-hint {
  position: absolute; left: 12px; bottom: 10px; font-size: 12px;
  color: var(--text-soft); background: rgba(255, 255, 255, .72);
  padding: 4px 10px; border-radius: 20px; pointer-events: none;
  backdrop-filter: blur(4px);
}
</style>
