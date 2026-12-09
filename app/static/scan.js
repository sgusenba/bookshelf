// Live barcode scanning with the phone camera (html5-qrcode; uses the native
// BarcodeDetector where the browser has one). Needs HTTPS.
(function () {
  var section = document.getElementById("scanner");
  if (!section) return;
  var rapid = section.dataset.rapid === "1";
  var reader = document.getElementById("reader");
  var startBtn = document.getElementById("start-scan");
  var stopBtn = document.getElementById("stop-scan");
  var status = document.getElementById("scan-status");
  var toggle = document.getElementById("rapid-toggle");
  var scanner = null;
  var done = false;

  toggle.addEventListener("change", function () {
    location.href = "/scan?rapid=" + (toggle.checked ? 1 : 0);
  });

  function isbnFrom(text) {
    var digits = text.replace(/[^0-9Xx]/g, "");
    if (/^97[89]\d{10}$/.test(digits)) return digits;
    if (/^\d{9}[\dXx]$/.test(digits)) return digits;
    var m = text.match(/97[89][\d -]{10,16}/);
    return m ? m[0].replace(/[^0-9]/g, "").slice(0, 13) : null;
  }

  function onScan(text) {
    if (done) return;
    var isbn = isbnFrom(text);
    if (!isbn) {
      status.textContent = text;
      return;
    }
    done = true;
    if (navigator.vibrate) navigator.vibrate(80);
    status.textContent = isbn;
    var go = function () {
      location.href = "/isbn?isbn=" + encodeURIComponent(isbn) + "&rapid=" + (rapid ? 1 : 0);
    };
    scanner.stop().then(go, go);
  }

  function stop() {
    var reset = function () {
      reader.hidden = true;
      startBtn.hidden = false;
      stopBtn.hidden = true;
    };
    if (scanner && scanner.isScanning) scanner.stop().then(reset, reset);
    else reset();
  }

  function start() {
    if (!window.isSecureContext || !window.Html5Qrcode) {
      status.textContent = section.dataset.msgInsecure;
      return;
    }
    reader.hidden = false;
    startBtn.hidden = true;
    stopBtn.hidden = false;
    status.textContent = "";
    var F = window.Html5QrcodeSupportedFormats;
    scanner = scanner || new window.Html5Qrcode("reader", {
      formatsToSupport: [F.EAN_13, F.EAN_8, F.UPC_A, F.CODE_128, F.QR_CODE],
      experimentalFeatures: { useBarCodeDetectorIfSupported: true },
      verbose: false,
    });
    scanner.start(
      { facingMode: "environment" },
      {
        fps: 10,
        qrbox: function (w, h) {
          return { width: Math.floor(w * 0.9), height: Math.floor(Math.min(h * 0.6, w * 0.5)) };
        },
      },
      onScan,
      function () {}
    ).catch(function () {
      status.textContent = section.dataset.msgDenied;
      stop();
    });
  }

  startBtn.addEventListener("click", start);
  stopBtn.addEventListener("click", stop);
  if (rapid && new URLSearchParams(location.search).has("added")) start();
})();
