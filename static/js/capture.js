(function () {
  const messages = {
    CAMERA_DENIED: 'Camera access is blocked. Open browser site settings, allow camera access for this page, then reload.',
    LOCATION_DENIED: 'Location is unavailable. Enable Location Services and stand near a window if indoor GPS fails.',
    NETWORK_ERROR: 'Could not reach the server. Check your connection and try again.'
  };

  function showBanner(element, code, message, type) {
    element.hidden = false;
    element.className = 'banner ' + (type || 'error');
    element.textContent = (code ? code + ': ' : '') + (message || messages[code] || 'Something went wrong.');
  }

  function hideBanner(element) {
    element.hidden = true;
    element.textContent = '';
  }

  async function startCamera(video) {
    if (!navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      const error = new Error(messages.CAMERA_DENIED);
      error.code = 'CAMERA_DENIED';
      throw error;
    }
    const stream = await navigator.mediaDevices.getUserMedia({
      video: { facingMode: 'user', width: { ideal: 640 }, height: { ideal: 480 } },
      audio: false
    });
    video.srcObject = stream;
    await video.play();
    return stream;
  }

  function stopCamera(stream) {
    if (stream) {
      stream.getTracks().forEach(function (track) { track.stop(); });
    }
  }

  function captureFrame(video) {
    const canvas = document.createElement('canvas');
    canvas.width = video.videoWidth || 640;
    canvas.height = video.videoHeight || 480;
    canvas.getContext('2d').drawImage(video, 0, 0, canvas.width, canvas.height);
    return canvas.toDataURL('image/jpeg', 0.92);
  }

  function sleep(milliseconds) {
    return new Promise(function (resolve) { setTimeout(resolve, milliseconds); });
  }

  async function captureBurst(video, count, interval) {
    const frames = [];
    for (let index = 0; index < count; index += 1) {
      await sleep(interval);
      frames.push(captureFrame(video));
    }
    return frames;
  }

  function getLocation() {
    return new Promise(function (resolve, reject) {
      if (!navigator.geolocation) {
        const error = new Error(messages.LOCATION_DENIED);
        error.code = 'LOCATION_DENIED';
        reject(error);
        return;
      }
      navigator.geolocation.getCurrentPosition(
        function (position) {
          resolve({
            lat: position.coords.latitude,
            lon: position.coords.longitude,
            accuracy: position.coords.accuracy
          });
        },
        function (error) {
          const wrapped = new Error(messages.LOCATION_DENIED);
          wrapped.code = error.code === 3 ? 'LOCATION_TIMEOUT' : 'LOCATION_DENIED';
          reject(wrapped);
        },
        { enableHighAccuracy: true, timeout: 10000, maximumAge: 0 }
      );
    });
  }

  window.GeoFace = {
    messages: messages,
    showBanner: showBanner,
    hideBanner: hideBanner,
    startCamera: startCamera,
    stopCamera: stopCamera,
    captureFrame: captureFrame,
    captureBurst: captureBurst,
    getLocation: getLocation
  };
})();
