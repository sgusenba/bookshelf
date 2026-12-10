// Barcode scanning on the phone: the ISBN is decoded in the browser and only the
// number is sent to the server. Uses the native BarcodeDetector where the browser
// has one (Chrome on Android) and the zxing-wasm build of it everywhere else
// (iPhone, desktop). Live camera scanning needs HTTPS; reading a photo does not.
(function () {
  var section = document.getElementById("scanner");
  if (!section) return;
  var rapid = section.dataset.rapid === "1";
  var reader = document.getElementById("reader");
  var video = document.getElementById("scan-video");
  var startBtn = document.getElementById("start-scan");
  var stopBtn = document.getElementById("stop-scan");
  var torchBtn = document.getElementById("torch");
  var status = document.getElementById("scan-status");
  var toggle = document.getElementById("rapid-toggle");
  var photoForm = document.getElementById("photo-form");
  var photoInput = photoForm.querySelector("input[type=file]");
  var FORMATS = ["ean_13", "ean_8", "upc_a", "upc_e", "qr_code"];
  var MAX_SIDE = 1280; // frames are scaled down to this before decoding with zxing-wasm

  var detectorPromise = null;
  var nativeDetector = false;
  var stream = null;
  var running = false;
  var done = false;
  var session = 0; // bumped on every stop, so a camera that opens late gets closed
  var canvas = document.createElement("canvas");
  var ctx2d = canvas.getContext("2d", { willReadFrequently: true });
  var audio = null;
  var lastMiss = "";

  toggle.addEventListener("change", function () {
    location.href = "/scan?rapid=" + (toggle.checked ? 1 : 0);
  });

  // ---- ISBN handling -----------------------------------------------------

  function isbn13Valid(d) {
    var sum = 0;
    for (var i = 0; i < 12; i++) sum += (+d[i]) * (i % 2 ? 3 : 1);
    return (10 - (sum % 10)) % 10 === +d[12];
  }

  function isbn10Valid(d) {
    var sum = 0;
    for (var i = 0; i < 10; i++) {
      var c = d[i].toUpperCase();
      if (c === "X" && i !== 9) return false;
      sum += (c === "X" ? 10 : +c) * (10 - i);
    }
    return sum % 11 === 0;
  }

  // Returns a checksum-valid ISBN (10 or 13 digits) found in the text, or null.
  function isbnFrom(text) {
    var digits = text.replace(/[^0-9Xx]/g, "");
    if (/^97[89]\d{10}$/.test(digits) && isbn13Valid(digits)) return digits;
    if (/^\d{9}[\dXx]$/.test(digits) && isbn10Valid(digits)) return digits;
    var m = text.match(/97[89](?:[ -]?\d){10}/g) || [];
    for (var i = 0; i < m.length; i++) {
      var d = m[i].replace(/\D/g, "");
      if (isbn13Valid(d)) return d;
    }
    return null;
  }

  function firstIsbn(codes) {
    for (var i = 0; i < codes.length; i++) {
      var isbn = isbnFrom(codes[i].rawValue || "");
      if (isbn) return isbn;
    }
    return null;
  }

  // ---- Feedback: flash, beep, vibrate -------------------------------------

  // Browsers only allow sound after a tap, so the audio context is created/resumed
  // on the first tap on the page (the start button, the photo button, anything).
  function unlockAudio() {
    var AC = window.AudioContext || window.webkitAudioContext;
    if (!AC) return;
    try {
      audio = audio || new AC();
      if (audio.state === "suspended") audio.resume();
    } catch (e) {
      audio = null;
    }
  }
  document.addEventListener("pointerdown", unlockAudio, { capture: true });
  document.addEventListener("keydown", unlockAudio, { capture: true });

  function beep() {
    if (!audio) unlockAudio();
    if (!audio || audio.state !== "running") return;
    var t = audio.currentTime;
    var osc = audio.createOscillator();
    var gain = audio.createGain();
    osc.type = "square";
    osc.frequency.setValueAtTime(1800, t);
    gain.gain.setValueAtTime(0.0001, t);
    gain.gain.exponentialRampToValueAtTime(0.25, t + 0.01);
    gain.gain.setValueAtTime(0.25, t + 0.12);
    gain.gain.exponentialRampToValueAtTime(0.0001, t + 0.16);
    osc.connect(gain).connect(audio.destination);
    osc.start(t);
    osc.stop(t + 0.17);
  }

  function flash() {
    var el = document.createElement("div");
    el.className = "scan-flash";
    document.body.appendChild(el);
    setTimeout(function () { el.remove(); }, 700);
    reader.classList.add("scan-hit");
  }

  function success(isbn) {
    done = true;
    flash();
    beep();
    if (navigator.vibrate) navigator.vibrate(80);
    status.textContent = "✓ ISBN " + isbn;
    status.classList.add("scan-ok");
    stopCamera();
    status.textContent = "✓ ISBN " + isbn + " · " + section.dataset.msgAdding;
    // Leave the flash visible for a moment, then add the book right away.
    setTimeout(function () {
      var form = document.createElement("form");
      form.method = "post";
      form.action = "/isbn/add";
      [["isbn", isbn], ["rapid", rapid ? "1" : ""]].forEach(function (f) {
        var input = document.createElement("input");
        input.type = "hidden";
        input.name = f[0];
        input.value = f[1];
        form.appendChild(input);
      });
      document.body.appendChild(form);
      form.submit();
    }, 350);
  }

  // ---- Detector -----------------------------------------------------------

  function getDetector() {
    if (detectorPromise) return detectorPromise;
    detectorPromise = (async function () {
      if ("BarcodeDetector" in window) {
        try {
          var supported = await window.BarcodeDetector.getSupportedFormats();
          if (supported.indexOf("ean_13") !== -1) {
            nativeDetector = true;
            return new window.BarcodeDetector({
              formats: FORMATS.filter(function (f) { return supported.indexOf(f) !== -1; }),
            });
          }
        } catch (e) { /* fall through to zxing-wasm */ }
      }
      var api = window.BarcodeDetectionAPI;
      if (!api) throw new Error("no barcode decoder available");
      var wasmUrl = section.dataset.wasm;
      api.prepareZXingModule({
        overrides: {
          locateFile: function (path, prefix) {
            return path.endsWith(".wasm") ? wasmUrl : prefix + path;
          },
        },
        fireImmediately: true, // start downloading/compiling the wasm right away
      });
      return new api.BarcodeDetector({ formats: FORMATS });
    })();
    detectorPromise.catch(function () { detectorPromise = null; });
    return detectorPromise;
  }

  // Draws the source scaled down so its longer side is at most maxSide.
  function toCanvas(source, w, h, maxSide) {
    var scale = Math.min(1, maxSide / Math.max(w, h));
    canvas.width = Math.round(w * scale);
    canvas.height = Math.round(h * scale);
    ctx2d.drawImage(source, 0, 0, canvas.width, canvas.height);
    return canvas;
  }

  // ---- Live camera --------------------------------------------------------

  function setScanning(on) {
    reader.hidden = !on;
    startBtn.hidden = on;
    stopBtn.hidden = !on;
    if (!on) torchBtn.hidden = true;
  }

  function stopCamera() {
    session++;
    running = false;
    if (stream) {
      stream.getTracks().forEach(function (t) { t.stop(); });
      stream = null;
    }
    video.srcObject = null;
  }

  function stop() {
    stopCamera();
    setScanning(false);
  }

  async function loop(detector) {
    while (running && !done) {
      if (video.readyState >= 2 && video.videoWidth) {
        try {
          var source = nativeDetector ? video : toCanvas(video, video.videoWidth, video.videoHeight, MAX_SIDE);
          var codes = await detector.detect(source);
          if (!running || done) return;
          var isbn = firstIsbn(codes);
          if (isbn) return success(isbn);
          if (codes.length && codes[0].rawValue !== lastMiss) {
            lastMiss = codes[0].rawValue;
            status.textContent = section.dataset.msgNotIsbn.replace("{code}", lastMiss);
          }
        } catch (e) { /* a frame that could not be read; try the next one */ }
      }
      // Yield to the browser between frames so the preview stays smooth.
      await new Promise(function (r) { setTimeout(r, nativeDetector ? 60 : 30); });
    }
  }

  async function start() {
    unlockAudio();
    if (!window.isSecureContext || !navigator.mediaDevices || !navigator.mediaDevices.getUserMedia) {
      status.textContent = section.dataset.msgInsecure;
      return;
    }
    done = false;
    lastMiss = "";
    status.textContent = "";
    setScanning(true);
    // The wasm decoder compiles while the camera starts.
    var detectorReady = getDetector();
    var mine = ++session;
    var camera = null;
    var detector;
    try {
      camera = await navigator.mediaDevices.getUserMedia({
        audio: false,
        video: {
          facingMode: { ideal: "environment" },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
      });
      detector = await detectorReady;
    } catch (e) {
      if (camera) camera.getTracks().forEach(function (t) { t.stop(); });
      if (mine !== session) return;
      status.textContent = e && e.name === "NotAllowedError" ? section.dataset.msgDenied : section.dataset.msgFailed;
      stop();
      return;
    }
    if (mine !== session || done) {
      camera.getTracks().forEach(function (t) { t.stop(); });
      return;
    }
    stream = camera;
    video.srcObject = stream;
    try { await video.play(); } catch (e) { /* autoplay with muted+playsinline normally works */ }
    var track = stream.getVideoTracks()[0];
    var caps = track && track.getCapabilities ? track.getCapabilities() : {};
    if (caps.focusMode && caps.focusMode.indexOf("continuous") !== -1) {
      track.applyConstraints({ advanced: [{ focusMode: "continuous" }] }).catch(function () {});
    }
    torchBtn.hidden = !caps.torch;
    torchBtn.setAttribute("aria-pressed", "false");
    running = true;
    loop(detector);
  }

  torchBtn.addEventListener("click", function () {
    var track = stream && stream.getVideoTracks()[0];
    if (!track) return;
    var on = torchBtn.getAttribute("aria-pressed") !== "true";
    track.applyConstraints({ advanced: [{ torch: on }] }).then(function () {
      torchBtn.setAttribute("aria-pressed", on ? "true" : "false");
    }, function () {});
  });

  // ---- Photo of a barcode -------------------------------------------------

  async function loadImage(file) {
    if (window.createImageBitmap) {
      try {
        return await createImageBitmap(file, { imageOrientation: "from-image" });
      } catch (e) { /* older Safari: fall back to an <img> */ }
    }
    return new Promise(function (resolve, reject) {
      var img = new Image();
      var url = URL.createObjectURL(file);
      img.onload = function () { URL.revokeObjectURL(url); resolve(img); };
      img.onerror = function () { URL.revokeObjectURL(url); reject(new Error("not an image")); };
      img.src = url;
    });
  }

  async function decodePhoto(file) {
    var detector = await getDetector();
    var img = await loadImage(file);
    var w = img.width || img.naturalWidth;
    var h = img.height || img.naturalHeight;
    // Try a moderate size first (fast), then a larger one for small barcodes.
    var sizes = [1600, 2600];
    for (var i = 0; i < sizes.length; i++) {
      var codes = await detector.detect(toCanvas(img, w, h, sizes[i]));
      var isbn = firstIsbn(codes);
      if (isbn) return isbn;
      if (Math.max(w, h) <= sizes[i]) break;
    }
    return null;
  }

  photoForm.addEventListener("click", unlockAudio);
  photoInput.removeAttribute("onchange");
  photoInput.addEventListener("change", async function () {
    var file = photoInput.files && photoInput.files[0];
    if (!file) return;
    status.classList.remove("scan-ok");
    status.textContent = section.dataset.msgReading;
    var isbn = null;
    try {
      isbn = await decodePhoto(file);
    } catch (e) { /* decoder or image problem: let the server try */ }
    if (isbn) return success(isbn);
    // Not found on the phone: send the photo, the server makes one more attempt
    // and shows a proper message if that fails too.
    photoForm.submit();
  });

  startBtn.addEventListener("click", start);
  stopBtn.addEventListener("click", stop);
  window.addEventListener("pagehide", stopCamera);
  // Coming back with the Back button restores the old page from cache: reset it.
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted) return;
    done = false;
    status.textContent = "";
    status.classList.remove("scan-ok");
    reader.classList.remove("scan-hit");
    photoInput.value = "";
    stop();
  });
  // Warm up the decoder so the first scan is quick.
  getDetector().catch(function () {});
  if (rapid && new URLSearchParams(location.search).has("added")) start();
})();
