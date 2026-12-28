<script setup lang="ts">
import { computed, ref } from 'vue'
import { ElMessage } from 'element-plus'
import { useRoute } from 'vue-router'

import { createHandoff, login, logout, type Role } from '@/api/auth'
import { toApiError } from '@/api/client'

const route = useRoute()
const username = ref('')
const password = ref('')
const errorMessage = ref('')
const fieldErrors = ref<Record<string, string>>({})
const submitting = ref(false)

const targetApps: Record<Role, { url: string; defaultPath: string }> = {
  student: {
    url: import.meta.env.VITE_STUDENT_APP_URL ?? 'http://127.0.0.1:5173',
    defaultPath: '/public',
  },
  staff: {
    url: import.meta.env.VITE_UNIT_APP_URL ?? 'http://127.0.0.1:5174',
    defaultPath: '/workbench',
  },
  admin: {
    url: import.meta.env.VITE_ADMIN_APP_URL ?? 'http://127.0.0.1:5175',
    defaultPath: '/accounts',
  },
}

const requestedPath = computed(() => {
  const value = route.query.redirect
  return typeof value === 'string' && value.startsWith('/') && !value.startsWith('//')
    ? value
    : null
})

interface WaveConfig {
  id: number
  amplitude: number
  base: number
  phase: number
  secondHarmonic: number
  thirdHarmonic: number
  duration: number
  startColor: string
  endColor: string
  crestColor: string
  opacity: number
}

const waveConfigs: WaveConfig[] = [
  {
    id: 1,
    amplitude: 0.075,
    base: 0.74,
    phase: 0,
    secondHarmonic: 0.4,
    thirdHarmonic: 0.2,
    duration: 26,
    startColor: '#17378c',
    endColor: '#42c8d6',
    crestColor: '#dff6ff',
    opacity: 0.55,
  },
  {
    id: 2,
    amplitude: 0.095,
    base: 0.56,
    phase: 1.7,
    secondHarmonic: 0.33,
    thirdHarmonic: 0.25,
    duration: 19,
    startColor: '#2661d4',
    endColor: '#9c7ef0',
    crestColor: '#eafaff',
    opacity: 0.48,
  },
  {
    id: 3,
    amplitude: 0.115,
    base: 0.38,
    phase: 3.4,
    secondHarmonic: 0.29,
    thirdHarmonic: 0.29,
    duration: 13,
    startColor: '#3583d4',
    endColor: '#62d5b4',
    crestColor: '#f0fffb',
    opacity: 0.42,
  },
  {
    id: 4,
    amplitude: 0.062,
    base: 0.92,
    phase: 4.6,
    secondHarmonic: 0.46,
    thirdHarmonic: 0.17,
    duration: 9.5,
    startColor: '#2bb8b8',
    endColor: '#8adcd0',
    crestColor: '#ffffff',
    opacity: 0.4,
  },
  {
    id: 5,
    amplitude: 0.048,
    base: 1.06,
    phase: 2.2,
    secondHarmonic: 0.52,
    thirdHarmonic: 0.14,
    duration: 7,
    startColor: '#a8e4de',
    endColor: '#ffffff',
    crestColor: '#ffffff',
    opacity: 0.3,
  },
]

function buildWaveLine(config: WaveConfig): string {
  const width = 2000
  const height = 900
  const period = width / 2
  const points: string[] = []

  for (let x = 0; x <= width; x += 8) {
    const phase = (x / period) * Math.PI * 2
    const y = height * config.base
      + Math.sin(phase + config.phase) * height * config.amplitude
      + Math.sin(phase * 2 + config.phase * 1.7)
        * height * config.amplitude * config.secondHarmonic
      + Math.sin(phase * 3 + config.phase * 2.3)
        * height * config.amplitude * config.thirdHarmonic
    points.push(`${x.toFixed(1)} ${y.toFixed(1)}`)
  }

  return `M ${points.join(' L ')}`
}

const waves = waveConfigs.map((config) => {
  const line = buildWaveLine(config)
  return {
    ...config,
    line,
    fill: `${line} L 2000 920 L 0 920 Z`,
  }
})

function buildCallbackUrl(role: Role, code: string): string {
  const target = targetApps[role]
  const url = new URL('/auth/callback', target.url)
  url.searchParams.set('redirect', requestedPath.value ?? target.defaultPath)
  url.hash = new URLSearchParams({ code }).toString()
  return url.toString()
}

async function submit(): Promise<void> {
  errorMessage.value = ''
  fieldErrors.value = {}
  if (!username.value || !password.value) {
    errorMessage.value = '请输入用户名与口令'
    return
  }

  submitting.value = true
  let refreshToken: string | null = null
  try {
    const result = await login(username.value, password.value)
    refreshToken = result.refresh_token
    const handoff = await createHandoff(result.access_token, result.user.role)
    const callbackUrl = buildCallbackUrl(result.user.role, handoff.code)
    try {
      await logout(refreshToken)
    } catch {
      // 交接令牌已经独立签发，门户刷新令牌注销失败不阻断本次跳转。
    }
    window.location.assign(callbackUrl)
  } catch (error) {
    if (refreshToken) {
      try {
        await logout(refreshToken)
      } catch {
        // 登录失败后不保留门户刚创建的刷新令牌。
      }
    }
    const apiError = toApiError(error)
    errorMessage.value = apiError.message
    fieldErrors.value = apiError.fieldErrors
    password.value = ''
    ElMessage.error(apiError.message)
  } finally {
    submitting.value = false
  }
}
</script>

<template>
  <main class="login-page">
    <section class="brand-panel" aria-label="校园事务通">
      <div class="brand-stage" aria-hidden="true">
        <div class="glow glow--a"></div>
        <div class="glow glow--b"></div>
        <div class="glow glow--c"></div>

        <svg
          v-for="wave in waves"
          :key="wave.id"
          class="wave"
          :class="`wave--${wave.id}`"
          :style="{ animationDuration: `${wave.duration}s` }"
          viewBox="0 0 2000 900"
          preserveAspectRatio="none"
          aria-hidden="true"
        >
          <defs>
            <linearGradient :id="`wave-fill-${wave.id}`" x1="0" y1="1" x2="1" y2="0">
              <stop offset="0%" :stop-color="wave.startColor" />
              <stop offset="100%" :stop-color="wave.endColor" />
            </linearGradient>
            <linearGradient :id="`wave-crest-${wave.id}`" x1="0" y1="0" x2="1" y2="0">
              <stop offset="0%" stop-color="#ffffff" stop-opacity=".08" />
              <stop offset="52%" :stop-color="wave.crestColor" stop-opacity=".72" />
              <stop offset="100%" stop-color="#ffffff" stop-opacity=".08" />
            </linearGradient>
          </defs>
          <g class="wave-shape">
            <path
              :d="wave.fill"
              :fill="`url(#wave-fill-${wave.id})`"
              :opacity="wave.opacity"
            />
            <path
              :d="wave.line"
              class="wave-crest"
              :stroke="`url(#wave-crest-${wave.id})`"
              :stroke-width="wave.id < 3 ? 1.8 : 2.2"
            />
          </g>
        </svg>

        <div class="vignette"></div>
      </div>

      <div class="brand-content">
        <div class="brand-lockup">
          <h1 class="brand-title" aria-label="校园事务通">
            <span aria-hidden="true">校</span>
            <span aria-hidden="true">园</span>
            <span aria-hidden="true">事</span>
            <span aria-hidden="true">务</span>
            <span class="brand-title-accent" aria-hidden="true">通</span>
          </h1>
          <p class="brand-en" aria-hidden="true">Campus Service Hub</p>
        </div>

        <div class="brand-help">
          <span class="brand-help-dot" aria-hidden="true"></span>
          <span class="brand-help-text">登录后按账号角色进入对应工作台</span>
        </div>
      </div>
    </section>

    <section class="form-panel">
      <div class="form-wrap">
        <p class="form-kicker">统一认证服务</p>
        <h2>登录校园事务通</h2>
        <p class="form-description">请输入学校统一导入的账号与口令</p>

        <el-form class="login-form" label-position="top" @submit.prevent="submit">
          <el-form-item label="账号" :error="fieldErrors.username">
            <el-input
              v-model="username"
              size="large"
              autocomplete="username"
              placeholder="请输入账号"
            />
          </el-form-item>
          <el-form-item label="密码" :error="fieldErrors.password">
            <el-input
              v-model="password"
              size="large"
              type="password"
              show-password
              autocomplete="current-password"
              placeholder="请输入密码"
            />
          </el-form-item>
          <el-alert
            v-if="errorMessage"
            class="login-error"
            :title="errorMessage"
            type="error"
            :closable="false"
            show-icon
          />
          <el-button
            class="submit-button"
            type="primary"
            size="large"
            native-type="submit"
            :loading="submitting"
          >
            登录并进入工作台
          </el-button>
        </el-form>

        <p class="form-note">账号由学校统一导入，系统不提供自助注册。</p>
      </div>
    </section>
  </main>
</template>

<style scoped>
.login-page {
  display: grid;
  grid-template-columns: minmax(420px, 44.6%) minmax(0, 1fr);
  min-height: 100vh;
  min-height: 100svh;
  color: #14181f;
  background: #fff;
  -webkit-font-smoothing: antialiased;
}

.brand-panel {
  position: relative;
  isolation: isolate;
  overflow: hidden;
  min-height: 100vh;
  min-height: 100svh;
  background:
    radial-gradient(112% 74% at 6% 106%, rgb(38 150 152 / 50%) 0%, transparent 58%),
    radial-gradient(84% 58% at 96% 4%, rgb(96 132 255 / 34%) 0%, transparent 58%),
    linear-gradient(158deg, #14316f 0%, #1a4494 26%, #215bb4 50%, #256fae 74%, #27899e 100%);
}

.brand-stage {
  position: absolute;
  z-index: -1;
  overflow: hidden;
  inset: 0;
}

.wave {
  position: absolute;
  top: 0;
  left: 0;
  width: 200%;
  height: 100%;
  animation: wave-drift linear infinite;
  will-change: transform;
}

.wave-shape {
  animation: wave-bob 18s ease-in-out infinite alternate;
  transform-box: fill-box;
  transform-origin: center;
}

.wave--2 .wave-shape,
.wave--5 .wave-shape {
  animation-duration: 12s;
}

.wave-crest {
  fill: none;
  stroke-linecap: round;
  vector-effect: non-scaling-stroke;
}

.glow {
  position: absolute;
  border-radius: 50%;
  filter: blur(70px);
  mix-blend-mode: screen;
  pointer-events: none;
}

.glow--a {
  top: 2%;
  left: -12%;
  width: 46%;
  height: 42%;
  background: rgb(110 150 255 / 50%);
  animation: glow-float-a 24s ease-in-out infinite alternate;
}

.glow--b {
  right: -14%;
  bottom: 0;
  width: 54%;
  height: 40%;
  background: rgb(64 222 210 / 40%);
  animation: glow-float-b 28s ease-in-out infinite alternate;
}

.glow--c {
  bottom: -10%;
  left: 30%;
  width: 34%;
  height: 28%;
  background: rgb(150 120 255 / 32%);
  animation: glow-float-a 19s ease-in-out infinite alternate-reverse;
}

.vignette {
  position: absolute;
  pointer-events: none;
  inset: 0;
  background: radial-gradient(118% 90% at 50% 40%, transparent 44%, rgb(8 22 66 / 40%) 100%);
}

.brand-content {
  position: relative;
  z-index: 1;
  display: flex;
  flex-direction: column;
  justify-content: center;
  height: 100%;
  min-height: 100vh;
  min-height: 100svh;
  padding: clamp(48px, 7vw, 104px) clamp(40px, 5.4vw, 86px);
  color: #fff;
}

.brand-lockup {
  display: flex;
  align-items: stretch;
  gap: clamp(22px, 2.8vw, 44px);
}

.brand-title {
  display: flex;
  flex: 0 0 auto;
  flex-direction: column;
  margin: 0;
  font-family: 'Source Han Serif SC', 'Noto Serif SC', 'Songti SC', 'SimSun', serif;
  font-size: clamp(50px, 5.2vw, 72px);
  font-weight: 700;
  line-height: 1.06;
  letter-spacing: 0.08em;
}

.brand-title span {
  display: block;
  background-image: linear-gradient(177deg, #fff 0%, #e9f6ff 52%, #a6e0ff 100%);
  background-clip: text;
  color: transparent;
  text-shadow: 0 10px 24px rgb(6 24 70 / 34%);
  animation: character-in 850ms cubic-bezier(0.22, 1, 0.36, 1) backwards;
}

.brand-title span:nth-child(1) {
  animation-delay: 50ms;
}

.brand-title span:nth-child(2),
.brand-title span:nth-child(4) {
  transform: translateX(15px);
  animation-delay: 140ms;
}

.brand-title span:nth-child(3) {
  transform: translateX(22px);
  animation-delay: 230ms;
}

.brand-title span:nth-child(5) {
  animation-delay: 410ms;
}

.brand-title .brand-title-accent {
  background-image: linear-gradient(177deg, #fff 0%, #d6f4ff 40%, #7fe6f0 100%);
  text-shadow: 0 0 26px rgb(126 230 240 / 62%), 0 10px 24px rgb(6 24 70 / 34%);
}

.brand-en {
  align-self: center;
  flex: 0 0 auto;
  margin: 0;
  padding-left: clamp(20px, 2.6vw, 40px);
  border-left: 1px solid rgb(255 255 255 / 24%);
  color: rgb(255 255 255 / 76%);
  font-size: 13px;
  font-weight: 500;
  letter-spacing: 0.44em;
  text-transform: uppercase;
  writing-mode: vertical-rl;
  text-orientation: mixed;
  animation: character-in 1s cubic-bezier(0.22, 1, 0.36, 1) 500ms backwards;
}

.brand-help {
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: 14px;
  margin-top: clamp(42px, 6vh, 78px);
  padding-top: clamp(22px, 3vh, 34px);
  border-top: 1px solid rgb(255 255 255 / 18%);
  animation: character-in 900ms cubic-bezier(0.22, 1, 0.36, 1) 580ms backwards;
}

.brand-help-dot {
  width: 7px;
  height: 7px;
  flex: 0 0 auto;
  border-radius: 50%;
  background: rgb(255 255 255 / 92%);
  box-shadow: 0 0 0 4px rgb(255 255 255 / 16%);
}

.brand-help-text {
  color: rgb(255 255 255 / 92%);
  font-size: clamp(15px, 1.25vw, 18px);
  line-height: 1.6;
}

.form-panel {
  display: flex;
  align-items: center;
  justify-content: center;
  padding: clamp(40px, 6vw, 86px) clamp(32px, 5vw, 74px);
  background: #fff;
}

.form-wrap {
  width: 100%;
  max-width: 452px;
}

.form-kicker {
  margin: 0 0 12px;
  color: #2a6ae0;
  font-size: 16px;
  font-weight: 600;
}

.form-wrap h2 {
  margin: 0;
  color: #14181f;
  font-size: clamp(30px, 3vw, 40px);
  font-weight: 800;
  letter-spacing: 0.01em;
}

.form-description {
  margin: 16px 0 0;
  color: #6b7280;
  font-size: 16px;
  line-height: 1.7;
}

.login-form {
  margin-top: 38px;
}

.login-form :deep(.el-form-item) {
  margin-bottom: 20px;
}

.login-form :deep(.el-form-item__label) {
  margin-bottom: 10px;
  color: #3a4150;
  font-size: 15px;
  font-weight: 600;
  line-height: 1.4;
}

.login-form :deep(.el-input__wrapper) {
  min-height: 48px;
  padding: 0 15px;
  border: 1px solid #e6e8ef;
  border-radius: 8px;
  background: #fff;
  box-shadow: none;
  transition: border-color 180ms ease, box-shadow 180ms ease;
}

.login-form :deep(.el-input__wrapper:hover) {
  border-color: #cfd4e0;
}

.login-form :deep(.el-input__wrapper.is-focus) {
  border-color: #2a6ae0;
  box-shadow: 0 0 0 4px rgb(42 106 224 / 14%);
}

.login-form :deep(.el-input__inner) {
  color: #14181f;
  font-family: inherit;
  font-size: 16px;
}

.login-form :deep(.el-input__inner::placeholder) {
  color: #a8adb8;
}

.login-error {
  margin-top: 4px;
}

.submit-button {
  display: flex;
  width: fit-content;
  min-width: 196px;
  height: 44px;
  margin: 30px auto 0;
  padding: 0 26px;
  border: 0;
  border-radius: 8px;
  background: linear-gradient(180deg, #2f6ae4 0%, #2459cf 100%);
  box-shadow: 0 4px 12px rgb(36 89 207 / 20%);
  color: #fff;
  font-family: inherit;
  font-size: 15px;
  font-weight: 500;
  letter-spacing: 0.04em;
  transition: transform 180ms ease, box-shadow 180ms ease, filter 180ms ease;
}

.submit-button:focus-visible {
  outline: 3px solid rgb(42 106 224 / 38%);
  outline-offset: 3px;
}

.form-note {
  margin: 24px 0 0;
  color: #98a0ad;
  font-size: 13.5px;
  line-height: 1.7;
  text-align: center;
}

@media (hover: hover) and (pointer: fine) {
  .submit-button:hover {
    transform: translateY(-1px);
    box-shadow: 0 8px 20px rgb(36 89 207 / 26%);
    filter: brightness(1.04);
  }
}

.submit-button:active {
  transform: translateY(0);
  box-shadow: 0 3px 8px rgb(36 89 207 / 20%);
}

@keyframes wave-drift {
  from {
    transform: translate3d(0, 0, 0);
  }

  to {
    transform: translate3d(-50%, 0, 0);
  }
}

@keyframes wave-bob {
  from {
    transform: translate3d(0, -1.2%, 0) scale(1.01);
  }

  to {
    transform: translate3d(0, 1.8%, 0) scale(1.035);
  }
}

@keyframes glow-float-a {
  from {
    transform: translate3d(-4%, -3%, 0) scale(1);
  }

  to {
    transform: translate3d(6%, 5%, 0) scale(1.18);
  }
}

@keyframes glow-float-b {
  from {
    transform: translate3d(4%, 3%, 0) scale(1.06);
  }

  to {
    transform: translate3d(-6%, -5%, 0) scale(0.92);
  }
}

@keyframes character-in {
  from {
    opacity: 0;
    translate: 0 30px;
  }

  to {
    opacity: 1;
    translate: 0 0;
  }
}

@media (max-width: 1080px) {
  .login-page {
    grid-template-columns: minmax(0, 1fr);
  }

  .brand-panel,
  .brand-content {
    min-height: 440px;
  }

  .brand-content {
    padding: 46px clamp(40px, 8vw, 86px);
  }

  .form-panel {
    align-items: flex-start;
    justify-content: flex-start;
    padding-top: 52px;
    padding-bottom: 64px;
  }
}

@media (max-width: 560px) {
  .brand-panel,
  .brand-content {
    min-height: 360px;
  }

  .brand-content {
    padding: 40px 28px;
  }

  .brand-title {
    font-size: clamp(42px, 12vw, 58px);
  }

  .brand-title span:nth-child(2),
  .brand-title span:nth-child(4) {
    transform: translateX(10px);
  }

  .brand-title span:nth-child(3) {
    transform: translateX(15px);
  }

  .brand-lockup {
    gap: 16px;
  }

  .brand-en {
    padding-left: 16px;
    font-size: 11px;
    letter-spacing: 0.34em;
  }

  .brand-help {
    margin-top: 30px;
    padding-top: 20px;
  }

  .form-panel {
    padding-right: 22px;
    padding-left: 22px;
  }
}

@media (prefers-reduced-motion: reduce) {
  .wave,
  .wave-shape,
  .glow,
  .brand-title span,
  .brand-en,
  .brand-help,
  .submit-button {
    animation: none !important;
    transition: none !important;
  }
}
</style>
