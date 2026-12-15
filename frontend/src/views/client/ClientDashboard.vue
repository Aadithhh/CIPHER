<script setup>
import { ref } from 'vue'

const cameraStatus = ref('CONNECTING')

function cameraConnected() {
  cameraStatus.value = 'LIVE'
}

function cameraDisconnected() {
  cameraStatus.value = 'OFFLINE'
}
</script>
<template>
  <main class="client-dashboard">

    <!-- Dashboard Header -->
    <div class="dashboard-container">
    <header class="camera-header">
      <div class="camera-info">
        <div class="camera-icon">
          ▣
        </div>

        <div>
          <h1>CIPHER CAM-01</h1>
          <p>Main Camera Feed</p>
        </div>
      </div>

      <div class="live-status" :class="cameraStatus.toLowerCase()">
      <span class="live-dot"></span>
      {{ cameraStatus }}
      </div>
    </header>

    <!-- Camera Display -->
    <section class="camera-display">

      <img
  class="camera-feed"
  src="http://127.0.0.1:5001/"
  alt="Live camera feed"
  @load="cameraConnected"
  @error="cameraDisconnected"
  />
    </section>

    <!-- Camera Information -->
    <section class="camera-information">

      <div class="info-item">
        <span class="info-label">CAMERA ID</span>
        <span class="info-value">CIPHER-CAM-01</span>
      </div>

      <div class="info-item">
        <span class="info-label">CONNECTION</span>
        <span class="info-value">{{ cameraStatus }}</span>
      </div>

      <div class="info-item">
        <span class="info-label">STREAM SOURCE</span>
        <span class="info-value">LOCAL CAMERA SERVER</span>
      </div>

    </section>

    </div>

  </main>
</template>


<style scoped>

.dashboard-container {
  width: 90%;
  max-width: 1050px;
  display: flex;
  flex-direction: column;
}
.camera-info {
  display: flex;
  align-items: center;
  gap: 14px;
}

.camera-icon {
  width: 42px;
  height: 42px;
  display: flex;
  align-items: center;
  justify-content: center;
  background: #edf0e8;
  color: #244a38;
  font-size: 23px;
  border-radius: 4px;
}

.camera-info h1 {
  margin: 0;
  font-size: 16px;
  font-weight: 600;
  letter-spacing: 1px;
  color: #263b30;
}

.camera-info p {
  margin: 5px 0 0;
  font-size: 12px;
  color: #85877d;
}

.live-status {
  display: flex;
  align-items: center;
  gap: 8px;
  color: #326b43;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 1px;
}

.live-dot {
  width: 8px;
  height: 8px;
  border-radius: 50%;
  background: #39a45b;
}
.live-status.connecting {
  color: #c58b32;
}

.live-status.connecting .live-dot {
  background: #c58b32;
}

.live-status.offline {
  color: #d34b4b;
}

.live-status.offline .live-dot {
  background: #d34b4b;
}

.live-status.live {
  color: #326b43;
}

.live-status.live .live-dot {
  background: #39a45b;
}

.camera-header,
.camera-display {
  width: 100%;
}

.camera-display {
  height: 660px;
}

.client-dashboard {
  min-height: 100vh;
  width: 100%;
  background: #f4f1e8;
  display: flex;
  justify-content: center;
  align-items: center;
  padding: 40px;
}

.camera-header,
.camera-display {
  width: 100%;
  max-width: 1170px;
}

.camera-header {
  background: #fffefa;
  border: 1px solid #deded4;
  padding: 18px 24px;

  display: flex;
  align-items: center;
  justify-content: space-between;
}

.camera-display {
  height: 590px;
  background: #14211b;
  border: 1px solid #deded4;

  display: flex;
  justify-content: center;
  align-items: center;
  position: relative;
}
.connecting-message {
  display: flex;
  flex-direction: column;
  align-items: center;
  text-align: center;
  color: #e8e9e3;
}

.connecting-icon {
  font-size: 38px;
  margin-bottom: 18px;
  color: #aab5a9;
}

.connecting-message h2 {
  font-size: 14px;
  font-weight: 500;
  letter-spacing: 2px;
  margin: 0 0 12px;
}

.connecting-message p {
  font-size: 11px;
  color: #9da89e;
  margin: 0;
}
.camera-feed {
  width: 100%;
  height: 100%;
  object-fit: contain;
  display: block;
  background: #14211b;
}
.camera-information {
  width: 100%;
  display: flex;
  justify-content: space-between;
  align-items: center;
  background: #fffefa;
  border: 1px solid #deded4;
  border-top: none;
  padding: 18px 24px;
}

.info-item {
  display: flex;
  flex-direction: column;
  gap: 6px;
}

.info-label {
  font-size: 10px;
  letter-spacing: 1.2px;
  color: #85877d;
  font-weight: 600;
}

.info-value {
  font-size: 12px;
  color: #263b30;
  font-weight: 600;
}
</style>
