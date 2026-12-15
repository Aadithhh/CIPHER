
<script setup>
import cameraImage from '../../assets/images/camera_curved.png'
import { ref } from 'vue'
import { useRouter } from 'vue-router'

const router = useRouter()

const selectedRole = ref('Client')
const email = ref('')
const password = ref('')
const showPassword = ref(false)

function switchRole(role) {
  selectedRole.value = role
}

const errorMessage = ref('')
const isLoading = ref(false)

async function handleLogin() {
  errorMessage.value = ''

  if (isLoading.value) return

  isLoading.value = true

  try {
    const response = await fetch('http://127.0.0.1:8000/auth/login', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json'
      },
      body: JSON.stringify({
        email: email.value,
        password: password.value
      })
    })

    const data = await response.json()

    if (!response.ok) {
      throw new Error(data.detail || 'Login failed. Please try again.')
    }

    // Check the role returned by FastAPI
    if (data.role?.toLowerCase() !== selectedRole.value.toLowerCase()) {
      throw new Error(
        `This account does not have ${selectedRole.value} access.`
      )
    }

    // Save the authentication token for later dashboard requests
    sessionStorage.setItem('cipherToken', data.accesstoken)

    console.log('Login successful:', data.message)

    // Navigate to the client dashboard
    await router.push('/client')

  } catch (error) {
    errorMessage.value = error.message || 'Unable to connect to the server.'
  } finally {
    isLoading.value = false
  }
}

</script>

<template>
  <main class="cipher-page">
  <div class="camera-visual">
  <img :src="cameraImage" alt="CIPHER surveillance camera" />
  </div>

    <!-- Decorative background -->
    <div class="large-circle"></div>
    <div class="bottom-curve"></div>
    <div class="foliage foliage-one"></div>
    <div class="foliage foliage-two"></div>

    <!-- Dotted decorations -->
    <div class="dots dots-left"></div>
    <div class="dots dots-top"></div>
    <div class="dots dots-bottom"></div>

    <!-- Left technical details -->
    <div class="left-line">
      <span>01</span>
      <span class="line"></span>
      <span>SECURE<br />INTELLIGENT<br />RELIABLE</span>
      <span>01</span>
    </div>

    <!-- Top message -->
    <div class="evidence-text">
      REAL EVIDENCE<br />
      REAL IMPACT
      <span></span>
    </div>

    <!-- Brand -->
    <section class="brand">
      <h1>CIPHER</h1>
      <p>SURVEILLANCE&nbsp;&nbsp; INTEGRITY&nbsp;&nbsp; ACCOUNTABILITY</p>
      <p>A SAFER TOMORROW</p>
      <span class="brand-dash"></span>
    </section>

    <!-- Centre divider -->
    <div class="centre-line">
      <span></span>
      <span></span>
      <span></span>
    </div>

    <!-- Login -->
    <section class="login-panel">

      <div class="login-heading">
        <p> {{ selectedRole.toUpperCase() }} LOGIN </p>
        <span></span>
        <h2>Welcome to CIPHER</h2>
        <p class="subheading">Sign in to continue</p>
      </div>

      <form @submit.prevent="handleLogin" class="login-form">   

        
<div class="input-wrapper">
  <svg viewBox="0 0 24 24" aria-hidden="true">
    <rect x="3" y="5" width="18" height="14" rx="2"/>
    <path d="M3 7l9 6 9-6"/>
  </svg>

  <input
    v-model="email"
    type="email"
    placeholder="Email Address"
    autocomplete="email"
    required
  />
</div>


        <div class="input-wrapper">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <rect x="4" y="10" width="16" height="11" rx="2"/>
            <path d="M8 10V7a4 4 0 0 1 8 0v3"/>
            <circle cx="12" cy="15" r="1"/>
          </svg>

          <input
            v-model="password"
            :type="showPassword ? 'text' : 'password'"
            placeholder="Password"
            autocomplete="current-password"
            required
          />

          <button
          type="button"
          class="visibility-button"
          @click="showPassword = !showPassword"
          :aria-label="showPassword ? 'Hide password' : 'Show password'"
          >
          <svg v-if="showPassword" viewBox="0 0 24 24">
          <path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12Z"/>
          <circle cx="12" cy="12" r="3"/>
          </svg>
          <svg v-else viewBox="0 0 24 24">
          <path d="M3 3l18 18"/>
          <path d="M10.6 10.6a2 2 0 0 0 2.8 2.8"/>
          <path d="M9.9 5.2A10.8 10.8 0 0 1 12 5c6.5 0 10 7 10 7a15 15 0 0 1-3 3.8"/>
          <path d="M6.2 6.2C3.5 8 2 12 2 12s3.5 7 10 7c1 0 2-.2 2.9-.5"/>
          </svg>
          </button>
        </div>

        <button
        type="submit"
        class="login-button"
        :disabled="isLoading"
        >
        {{ isLoading ? 'LOGGING IN...' : 'LOG IN' }}
        <span v-if="!isLoading">→</span>
        </button>

      </form>
      <p v-if="errorMessage" class="login-error">
      {{ errorMessage }}
      </p>

      <div class="role-switch">
        <button
          v-if="selectedRole !== 'Client'"
          @click="switchRole('Client')"
        >
          Switch to Client login
        </button>

        <button
          v-if="selectedRole !== 'Admin'"
          @click="switchRole('Admin')"
        >
          Switch to Admin login
        </button>

        <button
          v-if="selectedRole !== 'Auditor'"
          @click="switchRole('Auditor')"
        >
          Switch to Auditor login
        </button>
      </div>

    </section>

    <div class="right-number">01</div>

  </main>
</template>

<style>

.camera-visual {
  position: absolute;
  z-index: 1;
  left: 8%;
  right: 50%;
  bottom: 0%;
  width: auto;
  max-width: none;
  pointer-events: none;
}

.camera-visual img {
  display: block;
  width: 100%;
  height: auto;
  object-fit: contain;
}

@font-face {
  font-family: 'AlphaPixels';
  src: url('../../assets/fonts/alphapixels.ttf') format('truetype');
  font-display: swap;
}

@import url('https://fonts.googleapis.com/css2?family=IBM+Plex+Mono:wght@400;500;600&display=swap');

* {
  box-sizing: border-box;
}

html, body, #app {
  margin: 0;
  min-height: 100%;
}

body {
  font-family: 'IBM Plex Mono', monospace;
}

.cipher-page {
  --ink: #193c30;
  --green: #174332;
  --cream: #f4f0e6;

  position: relative;
  width: 100%;
  min-height: 100vh;
  overflow: hidden;
  background: var(--cream);
  color: var(--ink);
}

/* Large curved shapes */

.large-circle {
  position: absolute;
  width: 480px;
  height: 480px;
  left: -240px;
  top: -240px;
  border-radius: 50%;
  background: rgba(255, 255, 255, 0.42);
  border-right: 1px solid rgba(75, 83, 69, 0.3);
  pointer-events: none;
}

.bottom-curve {
  position: absolute;
  width: 900px;
  height: 550px;
  left: 8%;
  bottom: -440px;
  border: 1px solid rgba(44,64,53,.55);
  border-radius: 50% 50% 0 0;
  transform: rotate(-12deg);
}

.bottom-curve::before {
  content: '';
  position: absolute;
  inset: 25px;
  border: 1px solid rgba(44,64,53,.3);
  border-radius: inherit;
}

/* Soft foliage-like shadows */

.foliage {
  position: absolute;
  pointer-events: none;
  filter: blur(13px);
  opacity: .25;
  background:
    radial-gradient(ellipse at 20% 20%, #55594d 0 5%, transparent 6%),
    radial-gradient(ellipse at 42% 30%, #55594d 0 7%, transparent 8%),
    radial-gradient(ellipse at 60% 12%, #55594d 0 5%, transparent 6%),
    radial-gradient(ellipse at 75% 45%, #55594d 0 8%, transparent 9%),
    radial-gradient(ellipse at 30% 65%, #55594d 0 7%, transparent 8%),
    radial-gradient(ellipse at 80% 80%, #55594d 0 5%, transparent 6%);
}

.foliage-one {
  display: none;
}


.foliage-two {
  width: 440px;
  height: 330px;
  left: 15%;
  bottom: -100px;
  transform: rotate(-25deg);
}

/* Dotted patterns */

.dots {
  position: absolute;
  width: 90px;
  height: 100px;
  background-image: radial-gradient(#85877c 1px, transparent 1px);
  background-size: 13px 13px;
  opacity: .55;
}

.dots-left {
  left: 75px;
  top: 190px;
  width: 75px;
  height: 85px;
}

.dots-top {
  right: 45px;
  top: 35px;
}

.dots-bottom {
  right: 45px;
  bottom: 35px;
}

/* Technical labels */

.evidence-text {
  position: absolute;
  top: 8%;
  left: 39%;
  font-size: 12px;
  line-height: 1.5;
  letter-spacing: 1.3px;
  color: #77796f;
}

.evidence-text span,
.brand-dash {
  display: block;
  width: 17px;
  height: 1px;
  margin-top: 12px;
  background: #7b8075;
}

.left-line {
  position: absolute;
  top: 5%;
  left: 3.3%;
  height: 91%;
  display: flex;
  flex-direction: column;
  justify-content: space-between;
  align-items: flex-start;
  font-size: 13px;
  letter-spacing: 1px;
  color: #797c71;
  position:absolute;
  
}


.left-line .line {
  width: 1px;
  flex: 1;
  margin: 10px 0;
  background: #7b8075;
}
.left-line span:nth-of-type(3) {
  display: block;
  transform: translateY(5px);
  line-height: 1.6;
  position:absolute;
  left: 15px;
  top: 69%;
  transform: translateY(35px);
  line-height: 1.8;
  white-space: nowrap;
  
}

.centre-line {
  position: absolute;
  left:  50%;
  height:450px;
  width: 1px;
  background: rgba(62,75,62,.35);
  display: flex;
  flex-direction: column;
  align-items: center;
  justify-content: flex-end;
  gap: 5px;
}

.centre-line span {
  width: 10px;
  height: 10px;
  background: #174332;
}

.centre-line span:nth-child(2) {
  background: #99998d;
}

.centre-line span:nth-child(3) {
  background: #777b70;
}

/* Brand */

.brand {
  position: absolute;
  left: 8%;
  top: 38%;
  width: 31%;
  text-align: center;
}

.brand h1 {
  font-family: 'AlphaPixels', monospace;
  font-size: clamp(100px, 12vw, 160px);
  font-weight: normal;
  margin: 0 0 12px;
  color: #111710;
  transform: translateY(-150px);
}

.brand p {
  font-size: 15px;
  letter-spacing: 1.5px;
  color: #74766c;
  line-height: 2;
  margin: 3px 0;
  transform: translateY(-199px);
}

.brand-dash {
  margin: 10px auto;
}

/* Login panel */


.login-panel {
  transform: scale(1.25);
  transform-origin: center center;
}

.login-panel {
  position: absolute;
  left: 61%;
  top: 31%;
  width: 35%;
  max-width: 470px;
}

.login-heading > p:first-child {
  font-size: 18px;
  font-weight: 600;
  letter-spacing: 1.5px;
}

.login-heading > span {
  display: block;
  width: 13px;
  height: 1px;
  background: var(--green);
  margin: 7px 0;
}

.login-heading h2 {
  font-size: clamp(19px, 2vw, 25px);
  margin: 10px 0 3px;
}

.subheading {
  color: #85877d;
  font-size: 11px;
}

.login-form {
  margin-top: 25px;
  display: flex;
  flex-direction: column;
  gap: 9px;
}

.input-wrapper {
  display: flex;
  align-items: center;
  height: 43px;
  border: 1px solid #ded9cb;
  border-radius: 3px;
  background: rgba(255,255,255,.25);
  padding: 0 10px;
}

.input-wrapper:focus-within {
  border-color: var(--green);
}

.input-wrapper svg {
  width: 20px;
  height: 20px;
  flex-shrink: 0;
  fill: none;
  stroke: var(--ink);
  stroke-width: 1.8;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.input-wrapper input {
  flex: 1;
  min-width: 0;
  border: none;
  outline: none;
  background: transparent;
  padding: 10px;
  font-family: inherit;
  font-size: 10px;
  color: var(--ink);
}

.input-wrapper input::placeholder {
  color: #96968b;
}

.visibility-button svg {
  width: 23px;
  height: 23px;
  fill: none;
  stroke: #173f32;
  stroke-width: 2;
  stroke-linecap: round;
  stroke-linejoin: round;
}

.login-button {
  height: 43px;
  background: #153d2d;
  color: white;
  border: none;
  border-radius: 3px;
  font-family: inherit;
  font-size: 13px;
  letter-spacing: 1.5px;
  cursor: pointer;
}

.login-button span {
  margin-left: 8px;
}

.login-button:hover {
  background: #24543d;
}

.role-switch {
  display: flex;
  flex-direction: column;
  gap: 10px;
  margin-top: 23px;
}

.role-switch button {
  width: fit-content;
  padding: 0;
  border: none;
  background: none;
  color: #69786b;
  font-family: inherit;
  font-size: 10px;
  text-decoration: underline;
  cursor: pointer;
}

.right-number {
  position: absolute;
  right: 5%;
  bottom: 7%;
  font-size: 10px;
  color: #85877d;
}

/* Mobile */

@media (max-width: 760px) {
  .cipher-page {
    min-height: 100vh;
    overflow-y: auto;
  }

  .brand {
    top: 15%;
    left: 8%;
    width: 84%;
  }

  .brand h1 {
    font-size: 42px;
  }

  .evidence-text {
    top: 5%;
    left: 8%;
  }

  .centre-line,
  .left-line {
    display: none;
  }

  .login-panel {
    position: relative;
    left: auto;
    top: auto;
    width: 84%;
    max-width: none;
    margin: 65vh auto 50px;
  }

  .bottom-curve {
    bottom: 10%;
  }
}
</style>
