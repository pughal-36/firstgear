(function () {
  "use strict";

  var llSelect = document.getElementById("has_existing_ll");
  if (llSelect) {
    function syncLlFields() {
      var show = llSelect.value === "yes";
      var fields = document.querySelectorAll(".ll-fields");
      for (var i = 0; i < fields.length; i++) {
        fields[i].classList.toggle("d-none", !show);
      }
    }
    llSelect.addEventListener("change", syncLlFields);
    syncLlFields();
  }

  var canvas = document.getElementById("signature-canvas");
  if (!canvas) {
    return;
  }

  var ctx = canvas.getContext("2d");
  var hiddenInput = document.getElementById("signature_data");
  var clearBtn = document.getElementById("signature-clear");
  var form = document.getElementById("signature-form");
  var drawing = false;
  var hasStroke = false;

  ctx.fillStyle = "#ffffff";
  ctx.fillRect(0, 0, canvas.width, canvas.height);
  ctx.strokeStyle = "#111827";
  ctx.lineWidth = 2.5;
  ctx.lineCap = "round";
  ctx.lineJoin = "round";

  if (hiddenInput && hiddenInput.value && hiddenInput.value.indexOf("data:image/") === 0) {
    var savedImg = new Image();
    savedImg.onload = function () {
      ctx.drawImage(savedImg, 0, 0, canvas.width, canvas.height);
      hasStroke = true;
    };
    savedImg.src = hiddenInput.value;
  }

  function getPoint(evt) {
    var rect = canvas.getBoundingClientRect();
    var scaleX = canvas.width / rect.width;
    var scaleY = canvas.height / rect.height;
    var clientX = evt.touches ? evt.touches[0].clientX : evt.clientX;
    var clientY = evt.touches ? evt.touches[0].clientY : evt.clientY;
    return {
      x: (clientX - rect.left) * scaleX,
      y: (clientY - rect.top) * scaleY
    };
  }

  function startDraw(evt) {
    evt.preventDefault();
    drawing = true;
    var pt = getPoint(evt);
    ctx.beginPath();
    ctx.moveTo(pt.x, pt.y);
  }

  function moveDraw(evt) {
    if (!drawing) {
      return;
    }
    evt.preventDefault();
    hasStroke = true;
    var pt = getPoint(evt);
    ctx.lineTo(pt.x, pt.y);
    ctx.stroke();
  }

  function endDraw() {
    if (!drawing) {
      return;
    }
    drawing = false;
    ctx.closePath();
    if (hiddenInput && hasStroke) {
      hiddenInput.value = canvas.toDataURL("image/png");
    }
  }

  canvas.addEventListener("mousedown", startDraw);
  canvas.addEventListener("mousemove", moveDraw);
  window.addEventListener("mouseup", endDraw);

  canvas.addEventListener("touchstart", startDraw, { passive: false });
  canvas.addEventListener("touchmove", moveDraw, { passive: false });
  window.addEventListener("touchend", endDraw);

  if (clearBtn) {
    clearBtn.addEventListener("click", function () {
      ctx.fillStyle = "#ffffff";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      hasStroke = false;
      if (hiddenInput) {
        hiddenInput.value = "";
      }
    });
  }

  if (form) {
    form.addEventListener("submit", function () {
      if (hiddenInput && hasStroke) {
        hiddenInput.value = canvas.toDataURL("image/png");
      }
    });
  }
})();
